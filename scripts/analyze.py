#!/usr/bin/env python3
"""Analisis de los barridos. Uso: analyze.py <salida> <barrido> [<barrido> ...]   (desde ~/slice-mc)
Entrada: <barrido>/resultados.csv (summarize.py, una fila por corrida) y <barrido>/raw/<corrida>/ (irtt, HTB).
Salida:  por_corrida.csv, eventos.csv (una fila por interrupcion), resumen.txt.
Definiciones:
  cumple        P99 de latencia de ida <= 75 ms y perdida <= 1 % (inspirado en el 5QI 65).
  interrupcion  lapso >= PDB (75 ms) en que llega a dn menos del 10 % de lo que envian las llamadas (todas juntas,
                bloques de 25 ms). Con k >= 1 la cola critica atiende a R >= D sin parar mientras tenga paquetes, asi
                que esa caida solo puede nacer ANTES de la cola (ARP de la UPF, UERANSIM). Si lo retenido llega tarde
                es una retencion; si se pierde, un corte. Solo tiene sentido con k >= 1.
  limpia        corrida sin interrupciones.
  T_rec         tras una interrupcion de h s con perdida p, tiempo hasta el ultimo paquete con retardo > PDB.
                Modelo fluido: quedan h(1-p)*N*lambda paquetes retenidos y la cola los vacia a (k-1)*N*lambda,
                T = (h(1-p) - k*PDB)/(k-1). Con k = 1 no se vacia nunca."""
import glob, gzip, json, os, sys
import numpy as np, pandas as pd
from scipy import stats

OUT, SRCS = sys.argv[1], sys.argv[2:]
os.makedirs(OUT, exist_ok=True)
PDB, LOSS_MAX = 75.0, 1.0      # ms y %
PPS, QLEN = 50, 1000           # paquetes/s por llamada (G.711, 20 ms); limite de la cola critica (paquetes)
GAP, BIN = PDB / 1000, 0.025   # interrupcion: >= 75 ms (3 bloques de 25 ms) en que llega a dn < 10 % de lo enviado


def htb_drops(path, cls):
    txt = open(path).read()
    if f'class htb 1:{cls} ' not in txt:          # sin reserva no existe la clase critica
        return np.nan
    return int(txt.split(f'class htb 1:{cls} ')[1].split('class htb')[0].split('dropped ')[1].split(',')[0])


def run(d, k):
    w0 = float(open(f'{d}/cnt_start.txt').read().split()[0]); w1 = float(open(f'{d}/cnt_end.txt').read().split()[0])
    S, RV, LO = [], [], []                         # toda la llamada: envio (cliente), llegada a dn (servidor), perdido en uplink
    for f in glob.glob(f'{d}/mc_*.json*'):
        for rt in json.load((gzip.open if f.endswith('.gz') else open)(f, 'rt'))['round_trips']:
            w = rt['timestamps']['server'].get('receive', {}).get('wall')
            S.append(rt['timestamps']['client']['send']['wall'] / 1e9); RV.append(np.nan if w is None else w / 1e9)
            LO.append(rt['lost'] in ('true', 'true_up'))   # como summarize.py; 'true_down' llego a dn pero sin hora conocida
    S, RV, lost = np.array(S), np.array(RV), np.array(LO); ok = ~np.isnan(RV) & ~lost; up = (RV - S) * 1e3
    known = ok | lost                              # paquetes con destino conocido en uplink
    # bloques de BIN s: un bloque es "malo" si a dn llega menos del 10 % de lo que se envio en el; >= GAP seguidos = interrupcion
    e = np.arange(S.min(), S.max() + BIN, BIN)
    env, lleg = np.histogram(S[known], e)[0], np.histogram(RV[ok], e)[0]
    malo = np.r_[(env > 0) & (lleg < 0.1 * env), False]
    ini = np.flatnonzero(malo & ~np.r_[False, malo[:-1]]); fin_ = np.flatnonzero(malo & ~np.r_[malo[1:], False])
    huecos = [(e[i], e[j + 1]) for i, j in zip(ini, fin_) if (j + 1 - i) * BIN >= GAP - 1e-9]
    ev, en_hueco = [], np.zeros(len(S), bool)
    for j, (g0, g1) in enumerate(huecos):
        m = (S >= g0) & (S < g1); en_hueco |= m
        fin = huecos[j + 1][0] if j + 1 < len(huecos) else S.max()   # hasta la siguiente interrupcion o el fin
        tarde = (S >= g1) & (S < fin) & ok & (up > PDB)
        h, p = g1 - g0, lost[m & known].mean() if (m & known).any() else 1.0
        T_mod = max(0.0, (h * (1 - p) - k * GAP) / (k - 1)) if k > 1 else np.inf
        ev.append(dict(dir=os.path.basename(d), t_s=round(g0 - w0, 2), h_s=round(h, 3), perdida=round(p, 3),
                       T_rec_s=round(S[tarde].max() - g1, 2) if tarde.any() else 0.0,
                       T_mod_s=round(min(T_mod, fin - g1), 2), disponible_s=round(fin - g1, 2)))
    win = (S >= w0) & (S <= w1)                    # ventana de medicion (como summarize.py)
    return dict(dir=os.path.basename(d), n_interrup=len(huecos), h_max_s=round(max([e['h_s'] for e in ev], default=0), 3),
                loss_interrup_pct=100 * (win & en_hueco & lost).sum() / win.sum(),
                htb_mc_drop=htb_drops(f'{d}/htb_stats.txt', 2)), ev


# ---------- por corrida ----------
rows, EV = [], []
for src in SRCS:
    b = os.path.basename(src.rstrip('/'))
    res = pd.read_csv(f'{src}/resultados.csv')
    res = res.drop_duplicates(['label', 'C_kbps', 'R_kbps', 'N', 'BE_kbps', 'rep'], keep='last')   # repetidas tras un fallo: vale la ultima
    for r in res.to_dict('records'):
        k = 0.0 if r['label'] == 'sin_dif' else float(r['label'][1:])
        x, ev = run(f"{src}/raw/{r['label']}_C{r['C_kbps']}_R{r['R_kbps']}_N{r['N']}_BE{r['BE_kbps']}_r{r['rep']}", k)
        rows.append({**r, **x, 'barrido': b, 'k': k})
        EV += [{**e, 'barrido': b, 'k': k, 'C_kbps': r['C_kbps'], 'N': r['N'], 'BE_kbps': r['BE_kbps']} for e in ev]
df, ev = pd.DataFrame(rows), pd.DataFrame(EV)
df['m'] = (df.BE_kbps / df.C_kbps).round(1)                       # carga del publico en multiplos de C
df['orden'] = df.groupby('barrido').date.rank().astype(int)
df['cumple'] = (df.p99_ms <= PDB) & (df.loss_pct <= LOSS_MAX)
df['limpia'] = df.n_interrup == 0
assert df.flows_ok.eq(df.N).all(), 'hay llamadas que no abrieron sesion'
assert (df[df.k >= 1].htb_mc_drop == 0).all(), 'la cola critica descarto con k >= 1'
df.to_csv(f'{OUT}/por_corrida.csv', index=False); ev.to_csv(f'{OUT}/eventos.csv', index=False)


# ---------- resumen ----------
def cota(n):            # Clopper-Pearson unilateral 95 % con 0 fallas en n corridas: 1 - 0,05^(1/n)
    return 1 - 0.05 ** (1 / n)

f = open(f'{OUT}/resumen.txt', 'w')
p = lambda *a: print(*a, file=f)
r1 = df[df.k >= 1]
for b, g in df.groupby('barrido'):
    g1 = g[g.k >= 1]
    p(f'{b}: {len(g)} corridas; con k >= 1: {len(g1)}, con interrupcion {(~g1.limpia).sum()} '
      f'({(~g1.limpia).mean():.0%}); perdida en interrupciones / perdida total (k >= 1): {g1.loss_interrup_pct.sum() / g1.loss_pct.sum():.0%}')
p('Descartes de la cola critica con k >= 1: 0 (verificado)')

p('\nCumplimiento por k (ambos barridos). "limpias" = sin interrupciones; cota = prob. maxima de incumplir con 95 % de confianza:')
t = []
for k, g in df.groupby('k'):
    c = g[g.limpia] if k >= 1 else g.iloc[:0]
    t.append(dict(k=k, corridas=len(g), no_cumplen=int((~g.cumple).sum()), limpias=len(c),
                  limpias_no_cumplen=int((~c.cumple).sum()) if len(c) else np.nan,
                  cota95=round(cota(len(c)), 3) if len(c) and c.cumple.all() else np.nan))
tabla = pd.DataFrame(t); tabla.to_csv(f'{OUT}/cumplimiento_por_k.csv', index=False); p(tabla.to_string(index=False))
c1 = r1[r1.limpia]
p(f'Todas las limpias con k >= 1: {len(c1)} corridas, no cumplen {(~c1.cumple).sum()}, cota {cota(len(c1)):.1%}')
p(f'Limpias con k >= 1: P99 mediana {c1.p99_ms.median():.2f} ms, maximo {c1.p99_ms.max():.1f} ms; perdida maxima {c1.loss_pct.max():.2f} %')

sd = df[df.k == 0].groupby(['C_kbps', 'm'])
p(f'\nSin reserva: P99 mediana por (C, B) de {sd.p99_ms.median().min():.0f} a {sd.p99_ms.median().max():.0f} ms; '
  f'perdida mediana de {sd.loss_pct.median().min():.1f} a {sd.loss_pct.median().max():.1f} %')

# modelo de la cola con k = 0,9 (R < D): crece a (1-k)N*lambda desde t = 0 hasta llenarse (QLEN); ventana t = 3..33 s
v = []
for (C, N), g in df[df.k == 0.9].groupby(['C_kbps', 'N']):
    lam = N * PPS; t_ll = QLEN / (0.1 * lam)
    v.append(dict(C_kbps=C, N=N, t_llenado_s=round(t_ll, 1),
                  p99_modelo_ms=round(1000 * min(QLEN, 0.1 * lam * 33) / (0.9 * lam)), p99_medido_ms=round(g.p99_ms.median()),
                  perdida_modelo_pct=round(100 * 0.1 * max(0, 33 - max(t_ll, 3)) / 30, 2), perdida_medida_pct=round(g.loss_pct.median(), 2)))
v = pd.DataFrame(v); v.to_csv(f'{OUT}/modelo_k09.csv', index=False)
p('\nModelo de cola con k = 0,9 (mediana de 15 corridas):'); p(v.to_string(index=False))

# aislamiento: en corridas limpias con k >= 1, ¿cambia P99 con la carga del publico? (Kruskal-Wallis por barrido, C, N, k)
kw = [stats.kruskal(*[g[g.m == m].p99_ms for m in (1.0, 1.5, 2.0)])[1]
      for _, g in c1.groupby(['barrido', 'C_kbps', 'N', 'k']) if all((g.m == m).sum() >= 2 for m in (1.0, 1.5, 2.0))]
p(f'\nAislamiento: {sum(x < 0.05 for x in kw)} de {len(kw)} grupos con p < 0,05 (Kruskal-Wallis, P99 vs carga del publico)')

# de que dependen las interrupciones (barrido principal, k >= 1): chi-cuadrado de independencia
pr = r1[r1.barrido == 'barrido']
if len(pr):
    p('\nCorridas con interrupcion, barrido principal (k >= 1), y p-valor chi-cuadrado:')
    for c in ('m', 'N', 'C_kbps', 'k'):
        x = (~pr.limpia).groupby(pr[c])
        p(f'  por {c}: ' + ', '.join(f'{i:g}: {s}/{n}' for i, s, n in zip(x.sum().index, x.sum(), x.count()))
          + f'   p = {stats.chi2_contingency(pd.crosstab(pr[c], pr.limpia))[1]:.2g}')

# recuperacion tras una retencion (interrupcion sin perdida, h >= 0,3 s)
e = ev[(ev.k >= 1) & (ev.perdida < 0.1) & (ev.h_s >= 0.3)]
if len(e):
    p(f'\nRetenciones sin perdida (h >= 0,3 s): {len(e)}')
    e1 = e[e.k == 1]
    p(f'  k = 1: {(e1.T_rec_s >= e1.disponible_s - 0.5).sum()} de {len(e1)} no se recuperan antes del fin (el modelo dice: nunca)')
    ek = e[(e.k > 1) & (e.T_mod_s < e.disponible_s)]
    if len(ek):
        p(f'  k > 1: T_rec medido / modelo, mediana {(ek.T_rec_s / ek.T_mod_s).median():.2f}, rango {(ek.T_rec_s / ek.T_mod_s).min():.2f} a {(ek.T_rec_s / ek.T_mod_s).max():.2f}')
    p(e[['barrido', 'dir', 'k', 'h_s', 'T_rec_s', 'T_mod_s', 'disponible_s']].sort_values(['k', 'h_s']).to_string(index=False))

p('\nGoodput del publico / C, media por k (barrido principal): ' + ', '.join(
  f'{k:g}: {x:.3f}' for k, x in (df.be_goodput_mbps * 1000 / df.C_kbps)[df.barrido == 'barrido'].groupby(df.k).mean().items()))
p(f'CPU media {df.cpu_pct.mean():.1f} %, maxima {df.cpu_pct.max():.1f} %')
f.close()
print(open(f'{OUT}/resumen.txt').read())
