#!/usr/bin/env python3
"""Figuras del paper (ancho de una columna IEEE = 3,5 in), PDF + PNG. Uso (desde ~/slice-mc): figuras.py analisis diag figs_paper
Lee analisis/por_corrida.csv y analisis/eventos.csv (analyze.py), diag/ (prueba de ARP) y <barrido>/raw/ (fig. 6)."""
import glob, gzip, json, os, sys
import numpy as np, pandas as pd
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

AN, DIAG, OUT = sys.argv[1:4]
os.makedirs(OUT, exist_ok=True)
df, ev = pd.read_csv(f'{AN}/por_corrida.csv'), pd.read_csv(f'{AN}/eventos.csv')
a, b = df[df.barrido == 'barrido'], df[df.barrido == 'barrido_arp']
plt.rcParams.update({'font.family': 'serif', 'font.size': 8, 'axes.labelsize': 8, 'legend.fontsize': 6.5,
                     'xtick.labelsize': 7, 'ytick.labelsize': 7, 'lines.linewidth': 1, 'lines.markersize': 3.5})
COL = {5: '#1f77b4', 10: '#ff7f0e', 20: '#2ca02c'}
KS = [0, 0.9, 1.0, 1.1, 1.25, 1.5, 2.0]                     # eje categorico
XL = ['sin\nres.', '0,9', '1,0', '1,1', '1,25', '1,5', '2,0']
pos = {k: i for i, k in enumerate(KS)}

def save(fig, name, top=1.0):
    fig.tight_layout(pad=0.3, rect=(0, 0, 1, top)); fig.savefig(f'{OUT}/{name}.pdf'); fig.savefig(f'{OUT}/{name}.png', dpi=300); plt.close(fig)

def axk(ax, C):
    ax.set_xticks(range(len(KS))); ax.set_xticklabels(XL); ax.set_xlabel('k = R/D'); ax.set_title(f'C = {C // 1000} Mb/s', fontsize=8)
    ax.axvspan(-0.5, 1.5, color='0.93', lw=0)               # zona R < D

# Fig. 2: P99 por k. Mediana de todas las corridas (linea) y maximo de las corridas limpias (sin interrupciones)
fig, axs = plt.subplots(1, 2, figsize=(3.5, 2.4), sharey=True)
for ax, C in zip(axs, (5000, 10000)):
    for N in (5, 10, 20):
        g = df[(df.C_kbps == C) & (df.N == N)]
        md = g.groupby('k').p99_ms.median()
        ax.plot([pos[k] for k in md.index], md, 'o-', color=COL[N])
        mx = g[g.limpia | (g.k < 1)].groupby('k').p99_ms.max()
        ax.plot([pos[k] for k in mx.index], mx, 'v:', color=COL[N], mfc='none')
    ax.axhline(75, color='k', ls='--', lw=0.7); ax.text(-0.4, 85, '75 ms', ha='left', fontsize=6.5)
    ax.set_yscale('log'); axk(ax, C)
axs[0].set_ylabel('P99 de latencia de ida (ms)')
h = [Line2D([], [], color=COL[n], marker='o', label=f'N = {n}') for n in (5, 10, 20)]
h += [Line2D([], [], color='0.3', marker='o', label='mediana'), Line2D([], [], color='0.3', ls=':', marker='v', mfc='none', label='máximo (limpias)')]
fig.legend(handles=[h[0], h[3], h[1], h[4], h[2]], loc='upper center', ncol=3, frameon=False, bbox_to_anchor=(0.5, 1.0))
save(fig, 'fig2_p99_vs_k', 0.84)

# Fig. 3: aislamiento: P99 frente a la carga del publico, sin reserva y con k = 1,25 (C = 10 Mb/s, corridas limpias)
fig, ax = plt.subplots(figsize=(3.5, 2.0))
for k, ls, nm in ((0, '--', 'sin reserva'), (1.25, '-', 'k = 1,25')):
    for N in (5, 20):
        g = df[(df.k == k) & (df.N == N) & (df.C_kbps == 10000) & (df.limpia | (k == 0))].groupby('m').p99_ms
        ax.errorbar(g.median().index, g.median(), yerr=[g.median() - g.min(), g.max() - g.median()], fmt='o' + ls,
                    color=COL[N], capsize=2, label=f'{nm}, N = {N}')
ax.axhline(75, color='k', ls='--', lw=0.7); ax.set_yscale('log'); ax.set_xticks([1.0, 1.5, 2.0]); ax.set_xticklabels(['1,0', '1,5', '2,0'])
ax.set_xlabel('Carga best-effort B / C'); ax.set_ylabel('P99 (ms)'); ax.legend(frameon=False, ncol=2, loc='center')
save(fig, 'fig3_aislamiento')

# Fig. 4: un corte por ARP (prueba de 60 s, C = 5 Mb/s, N = 10, k = 2, B = 2C, sin la regla ARP)
d = glob.glob(f'{DIAG}/raw/arpdiag*')[0]
t0 = float(open(f'{d}/cnt_start.txt').read().split()[0])
snd, lst = np.zeros(700), np.zeros(700)
for f in glob.glob(f'{d}/mc_*.json*'):
    for rt in json.load((gzip.open if f.endswith('.gz') else open)(f, 'rt'))['round_trips']:
        i = int((rt['timestamps']['client']['send']['wall'] / 1e9 - t0) * 10) + 30
        if 0 <= i < 700:
            snd[i] += 1; lst[i] += rt['lost'] in ('true', 'true_up')
req = [float(l.split()[0]) - t0 for l in open(f'{DIAG}/arp_upf.txt') if 'who-has 10.200.0.2' in l]
rep = [float(l.split()[0]) - t0 for l in open(f'{DIAG}/arp_dn.txt') if 'is-at ca:' in l]
x = np.arange(700) / 10 - 3
fig, axs = plt.subplots(1, 2, figsize=(3.5, 1.8), sharey=True)
for ax, (lo, hi) in zip(axs, ((0, 8), (51, 59))):
    m = (x >= lo) & (x < hi)
    ax.step(x[m], 100 * lst[m] / np.maximum(snd[m], 1), where='post', color='#d62728', lw=1)
    for r in req:
        if lo <= r < hi: ax.axvline(r, color='0.5', ls=':', lw=0.8)
    for r in rep:
        if lo <= r < hi: ax.axvline(r, color='k', lw=0.8)
    ax.set_xlim(lo, hi); ax.set_xlabel('Tiempo (s)')
axs[0].set_ylabel('Paquetes críticos\nperdidos (%)')
axs[0].plot([], [], color='0.5', ls=':', label='solicitud ARP de la UPF'); axs[0].plot([], [], 'k', label='respuesta ARP')
fig.legend(loc='upper center', ncol=2, frameon=False, bbox_to_anchor=(0.5, 1.0))
save(fig, 'fig4_corte_arp', 0.86)

# Fig. 5: perdida media por k: ARP en la cola del publico (barrido principal) frente a ARP en la cola critica (validacion)
fig, axs = plt.subplots(1, 2, figsize=(3.5, 2.4), sharey=True)
for ax, C in zip(axs, (5000, 10000)):
    for N in (5, 10, 20):
        for d_, st in ((a, 's:'), (b, 'o-')):
            g = d_[(d_.C_kbps == C) & (d_.N == N)].groupby('k').loss_pct.mean()
            ax.plot([pos[k] for k in g.index], g, st, color=COL[N], mfc='none' if st == 's:' else None)
    ax.axhline(1, color='k', ls='--', lw=0.7); ax.text(-0.4, 1.3, '1 %', ha='left', fontsize=6.5)
    ax.set_yscale('symlog', linthresh=0.1); ax.set_ylim(0, 100); axk(ax, C)
axs[0].set_ylabel('Pérdida media (%)')
h = [Line2D([], [], color=COL[n], marker='o', label=f'N = {n}') for n in (5, 10, 20)]
h += [Line2D([], [], color='0.3', ls=':', marker='s', mfc='none', label='ARP en cola best-effort'),
      Line2D([], [], color='0.3', ls='-', marker='o', label='ARP en cola crítica')]
fig.legend(handles=[h[0], h[3], h[1], h[4], h[2]], loc='upper center', ncol=3, frameon=False, bbox_to_anchor=(0.5, 1.0))
save(fig, 'fig5_perdida_vs_k', 0.84)

# Fig. 6: recuperacion tras una retencion de ~0,6 s sin perdida: retardo medido (mediana entre llamadas, bloques de 50 ms)
# y modelo fluido d(tau) = (h - (k-1)*tau)/k desde que se libera la retencion
fig, ax = plt.subplots(figsize=(3.5, 2.0))
CK = {1.0: '#d62728', 1.1: '#ff7f0e', 1.25: '#1f77b4'}
for k in (1.0, 1.1, 1.25):
    c = ev[(ev.k == k) & (ev.perdida < 0.05) & ev.h_s.between(0.45, 0.75) & (ev.disponible_s > 8)].sort_values('h_s')
    if not len(c): continue
    e = c.iloc[len(c) // 2]; d = f'{e.barrido}/raw/{e.dir}'
    w0 = float(open(f'{d}/cnt_start.txt').read().split()[0]); g1 = w0 + e.t_s + e.h_s
    pts = []
    for f in glob.glob(f'{d}/mc_*.json*'):
        for rt in json.load((gzip.open if f.endswith('.gz') else open)(f, 'rt'))['round_trips']:
            w = rt['timestamps']['server'].get('receive', {}).get('wall')
            if w: s = rt['timestamps']['client']['send']['wall'] / 1e9; pts.append((s - g1, (w / 1e9 - s) * 1e3))
    p_ = pd.DataFrame(pts, columns=['tau', 'up']); p_ = p_[p_.tau.between(-1, 8)]
    md = p_.groupby((p_.tau // 0.05) * 0.05).up.median()
    ax.plot(md.index, md, color=CK[k], lw=0.9, label=f'k = {k:g}'.replace('.', ',') + f' (h = {e.h_s:.2f} s)'.replace('.', ','))
    tau = np.linspace(0, 8, 200)
    ax.plot(tau, np.maximum(1000 * (e.h_s - (k - 1) * tau) / k, 1), color=CK[k], ls='--', lw=0.7)
ax.axhline(75, color='k', ls=':', lw=0.7)
ax.plot([], [], color='0.3', ls='--', lw=0.7, label='modelo fluido')
ax.set_xlabel('Tiempo desde el fin de la retención (s)'); ax.set_ylabel('Retardo de ida (ms)'); ax.set_xlim(-1, 8)
ax.legend(frameon=False, fontsize=6)
save(fig, 'fig6_recuperacion')
print('figuras en', OUT)
