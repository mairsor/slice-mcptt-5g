#!/usr/bin/env python3
"""Panel en vivo del testbed. Solo LEE: no toca la red, las colas ni las corridas.
En la VM (desde ~/slice-mc):   python3 scripts/panel.py
En la laptop (otra terminal):  ssh -N -L 8765:127.0.0.1:8765 usuario@IP_DE_LA_VM
y abrir http://localhost:8765
Fuentes: tc -s class dev n6-dn (colas HTB, cada 1 s), la carpeta raw/ más reciente (corrida en curso),
<RES>/resultados.csv (una fila por corrida, la escribe summarize.py) y los mc_*.json de la última corrida (irtt)."""
import csv, glob, gzip, json, os, re, subprocess, sys, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

AQUI = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(AQUI)                       # ~/slice-mc
PUERTO = int(os.environ.get('PANEL_PORT', 8765))
RF = 214 * 8 * 50 / 1000                           # kb/s por llamada en N6 (trama de 214 B cada 20 ms)
NOMBRE = re.compile(r'(.+)_C(\d+)_R(\d+)_N(\d+)_BE(\d+)_r(\d+)$')


def num(s, base=1000):
    """'9914Kbit' -> 9914000 ; '1213Kb' (base 1024, como imprime tc los bytes) -> 1242112"""
    m = re.match(r'([\d.]+)([KMG]?)', s)
    return float(m[1]) * {'': 1, 'K': base, 'M': base ** 2, 'G': base ** 3}[m[2]]


def parse_tc(txt):
    """Clases HTB que crea OVS: 1:1 = cola 0 (best-effort, o cola única si R = 0), 1:2 = cola 1 (voz)."""
    colas = {}
    for blk in re.split(r'\n(?=class )', txt):
        m = re.match(r'class htb 1:(\w+)', blk)
        if not m or m[1] not in ('1', '2'):
            continue
        g = lambda p: re.search(p, blk)[1]
        colas['be' if m[1] == '1' else 'mc'] = dict(
            rate=num(g(r' rate (\S+)')), ceil=num(g(r' ceil (\S+)')),
            sent=int(g(r'Sent (\d+) bytes')), pkt=int(g(r'bytes (\d+) pkt')), dropped=int(g(r'dropped (\d+)')),
            backlog=num(g(r'backlog (\S+?)b? '), 1024), backlog_p=int(g(r'backlog \S+ (\d+)p')))
    return colas


def corridas():
    return sorted(glob.glob(os.path.join(BASE, '*', 'raw', '*')), key=os.path.getmtime)


def info(d):
    m = NOMBRE.match(os.path.basename(d))
    if not m:
        return None
    L, C, R, N, BE, rep = m.groups()
    C, R, N, BE = int(C), int(R), int(N), int(BE)
    return dict(dir=os.path.relpath(d, BASE), label=L, C=C, R=R, N=N, BE=BE, rep=int(rep),
                k=round(R / (N * RF), 3) if R else 0, inicio=os.path.getmtime(os.path.join(d, 'qos.txt'))
                if os.path.exists(os.path.join(d, 'qos.txt')) else os.path.getmtime(d))


UNID = {'ns': 1e-6, 'µs': 1e-3, 'us': 1e-3, 'ms': 1, 's': 1000}
def a_ms(v):
    m = re.match(r'([\d.]+)(ns|µs|us|ms|s)$', v)
    return float(m[1]) * UNID[m[2]] if m else None


def voz_vivo(d):
    """Retardo de ida por paquete de la llamada 1 (salida de irtt con LIVE=1): [[seq, ms|None], ...]"""
    f = os.path.join(d, 'mc_1.live')
    if not os.path.exists(f):
        return None
    pts = []
    for ln in open(f, encoding='utf-8', errors='replace'):
        m = re.match(r'seq=(\d+) (.*)', ln)
        if m:
            sd = re.search(r'\bsd=(\S+)', m[2])
            pts.append([int(m[1]), None if 'lost' in m[2] or not sd else a_ms(sd[1])])
    return pts


def vivo():
    txt = subprocess.run(['tc', '-s', 'class', 'show', 'dev', 'n6-dn'], capture_output=True, text=True).stdout
    ds = corridas()
    act = ds[-1] if ds and not os.path.exists(os.path.join(ds[-1], 'config.txt')) else None
    if act and time.time() - os.path.getmtime(act) > 600:
        act = None                                 # carpeta abandonada (corrida interrumpida)
    ult = act or (ds[-1] if ds else None)          # al terminar, la curva en vivo queda visible
    return dict(t=time.time(), colas=parse_tc(txt), corrida=info(act) if act else None,
                voz=dict(dir=os.path.relpath(ult, BASE), corrida=info(ult), pts=voz_vivo(ult)) if ult else None)


def resultados():
    csvs = glob.glob(os.path.join(BASE, '*', 'resultados.csv'))
    if not csvs:
        return dict(archivo=None, filas=[])
    f = max(csvs, key=os.path.getmtime)
    with open(f) as fh:
        filas = list(csv.DictReader(fh))
    for r in filas:
        r['k'] = round(float(r['R_kbps']) / (int(r['N']) * RF), 3) if float(r['R_kbps']) else 0
    return dict(archivo=os.path.relpath(f, BASE), total=len(filas), filas=filas[-40:][::-1])


_cache = {}
def ultima():
    """Retardo de ida real (irtt) de la última corrida terminada: máximo entre llamadas por bloque de 50 ms."""
    hechas = [d for d in corridas() if os.path.exists(os.path.join(d, 'config.txt'))]
    if not hechas:
        return dict(corrida=None)
    d = hechas[-1]
    if d in _cache:
        return _cache[d]
    pts = []
    for f in glob.glob(os.path.join(d, 'mc_*.json*')):
        for rt in json.load((gzip.open if f.endswith('.gz') else open)(f, 'rt'))['round_trips']:
            perdido = rt['lost'] in ('true', 'true_up')
            pts.append((rt['timestamps']['client']['send']['wall'] / 1e9,
                        None if perdido or 'send' not in rt['delay'] else rt['delay']['send'] / 1e6))
    if not pts:
        return dict(corrida=info(d), bloques=[])
    t0 = min(t for t, _ in pts)
    B = {}
    for t, dl in pts:
        b = B.setdefault(int((t - t0) / 0.05), [None, 0, 0])
        b[2] += 1
        if dl is None:
            b[1] += 1
        elif b[0] is None or dl > b[0]:
            b[0] = dl
    w = [float(open(os.path.join(d, x)).read().split()[0]) - t0 for x in ('cnt_start.txt', 'cnt_end.txt')
         if os.path.exists(os.path.join(d, x))]
    _cache[d] = r = dict(corrida=info(d), ventana=w,
                         bloques=[[round(k * 0.05, 2), v[0], v[1], v[2]] for k, v in sorted(B.items())])
    return r


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        ruta = self.path.split('?')[0]
        try:
            if ruta == '/':
                cuerpo, tipo = open(os.path.join(AQUI, 'panel.html'), 'rb').read(), 'text/html; charset=utf-8'
            elif ruta in ('/api/vivo', '/api/resultados', '/api/ultima'):
                fn = {'/api/vivo': vivo, '/api/resultados': resultados, '/api/ultima': ultima}[ruta]
                cuerpo, tipo = json.dumps(fn()).encode(), 'application/json'
            else:
                return self.send_error(404)
            self.send_response(200)
        except Exception as e:                      # el panel nunca debe caerse por un archivo a medio escribir
            cuerpo, tipo = json.dumps(dict(error=repr(e))).encode(), 'application/json'
            self.send_response(500)
        self.send_header('Content-Type', tipo)
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *a):
        pass


if __name__ == '__main__':
    if '--test' in sys.argv:                        # autoprueba del parser con salida real de tc
        ej = """class htb 1:fffe root rate 10Mbit ceil 10Mbit burst 1500b cburst 1500b
 Sent 9 bytes 1 pkt (dropped 0, overlimits 0 requeues 0)
 backlog 0b 0p requeues 0
class htb 1:1 parent 1:fffe prio 0 rate 9914Kbit ceil 10Mbit burst 1563b cburst 1563b
 Sent 37260000 bytes 30000 pkt (dropped 9123, overlimits 0 requeues 0)
 backlog 1213Kb 1000p requeues 0
class htb 1:2 parent 1:fffe prio 0 rate 85Kbit ceil 85Kbit burst 1599b cburst 1599b
 Sent 321000 bytes 1500 pkt (dropped 0, overlimits 0 requeues 0)
 backlog 214b 1p requeues 0
"""
        c = parse_tc(ej)
        assert c['be']['rate'] == 9914000 and c['be']['ceil'] == 10e6 and c['be']['dropped'] == 9123
        assert c['be']['backlog'] == 1213 * 1024 and c['be']['backlog_p'] == 1000
        assert c['mc']['backlog'] == 214 and c['mc']['sent'] == 321000 and len(c) == 2
        assert a_ms('555µs') == 0.555 and a_ms('1.08ms') == 1.08 and a_ms('1.2s') == 1200
        print('parse_tc OK'); sys.exit()
    print(f'Panel en http://127.0.0.1:{PUERTO}  (carpeta {BASE}). Ctrl+C para salir.')
    ThreadingHTTPServer(('127.0.0.1', PUERTO), H).serve_forever()
