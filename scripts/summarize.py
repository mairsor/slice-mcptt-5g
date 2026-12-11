#!/usr/bin/env python3
"""Resume una corrida: P50/P95/P99 de la latencia de ida (uplink), perdida, jitter, goodput por slice y CPU.
Solo cuenta los paquetes de voz ENVIADOS dentro de la ventana de medicion [cnt_start, cnt_end]."""
import glob, gzip, json, os, sys
import numpy as np

out = sys.argv[1]
cfg = dict(kv.split('=', 1) for kv in open(os.path.join(out, 'config.txt')).read().split())
t0, mc0, be0 = map(float, open(os.path.join(out, 'cnt_start.txt')).read().split())
t1, mc1, be1 = map(float, open(os.path.join(out, 'cnt_end.txt')).read().split())
w0, w1 = t0 * 1e9, t1 * 1e9                      # ventana en ns (reloj de pared, el mismo que usa irtt)
N, pps = int(cfg['N']), 50                       # 50 paquetes/s = un paquete cada 20 ms

files = glob.glob(os.path.join(out, 'mc_*.json*'))   # .json o .json.gz (comprimidos tras la corrida)
send, sent, lost, jits, ipdvs = [], 0, 0, [], []
for f in files:
    d_prev, J = None, 0.0
    for rt in json.load((gzip.open if f.endswith('.gz') else open)(f, 'rt'))['round_trips']:
        if not w0 <= rt['timestamps']['client']['send']['wall'] <= w1:
            continue                             # fuera de la ventana
        sent += 1
        if rt['lost'] in ('true', 'true_up'):    # no llego al servidor (perdido en uplink)
            lost += 1
        elif 'send' in rt['delay']:
            d = rt['delay']['send'] / 1e6        # latencia de ida en ms (RFC 7679)
            send.append(d)
            if d_prev is not None:
                ipdvs.append(abs(d - d_prev))    # |IPDV| entre paquetes consecutivos (RFC 3393)
                J += (abs(d - d_prev) - J) / 16  # estimador de jitter RFC 3550 6.4.1
            d_prev = d
    jits.append(J)
# una llamada que no logro abrir su sesion cuenta como perdida completa
missing = N - len(files)
sent += missing * round((w1 - w0) / 1e9 * pps)
lost += missing * round((w1 - w0) / 1e9 * pps)
s = np.array(send)
assert len(s), f"sin muestras de latencia en {out}: revisar irtt"

# goodput por slice en el receptor (contadores iptables en dn, bytes de capa IP)
be_mbps = (be1 - be0) * 8 / (t1 - t0) / 1e6
mc_mbps = (mc1 - mc0) * 8 / (t1 - t0) / 1e6
c0 = list(map(int, open(os.path.join(out, 'cpu_start.txt')).read().split()[1:]))
c1 = list(map(int, open(os.path.join(out, 'cpu_end.txt')).read().split()[1:]))
dc = [b - a for a, b in zip(c0, c1)]
cpu = 100 * (1 - (dc[3] + dc[4]) / sum(dc))     # todo lo que no es idle ni iowait
row = dict(cfg, flows_ok=len(files), sent=sent, loss_pct=100 * lost / max(sent, 1),
           p50_ms=np.percentile(s, 50), p95_ms=np.percentile(s, 95), p99_ms=np.percentile(s, 99),
           jitter_ms=float(np.mean(jits)) if jits else 0.0, ipdv_ms=float(np.mean(ipdvs)) if ipdvs else 0.0,
           mc_goodput_mbps=mc_mbps, be_goodput_mbps=be_mbps, cpu_pct=cpu)
row['cumple'] = row['p99_ms'] <= 75 and row['loss_pct'] <= 1
csv = os.path.join(out, '..', '..', 'resultados.csv')
new = not os.path.exists(csv)
with open(csv, 'a') as f:
    if new:
        f.write(','.join(row) + '\n')
    f.write(','.join(f'{v:.3f}' if isinstance(v, float) else str(v) for v in row.values()) + '\n')
print({k: (round(v, 2) if isinstance(v, float) else v) for k, v in row.items() if k != 'date'})
