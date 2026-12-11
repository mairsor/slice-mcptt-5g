#!/bin/bash
# Uso: [RES=carpeta] run_case.sh <etiqueta> <C_kbps> <R_kbps> <N_llamadas> <BE_kbps> <dur_s> <rep>
# Una corrida: configura la cola, arranca N llamadas de voz (irtt) y la carga del publico (iperf3), mide T s y resume.
# Llamada = irtt emulando G.711 cada 20 ms (172 B = 160 voz + 12 RTP) desde uesimtun0 (10.60.0.1).
# Publico = iperf3 UDP de 1200 B desde uesimtun1 (10.61.0.1). Servidores en netns dn. Mismo host -> mismo reloj.
# Linea de tiempo: t=0 llamadas, t=1 carga, t=3..3+T ventana de medicion, t=T+5 fin.
set -uo pipefail
L=$1; C=$2; R=$3; N=$4; BE=$5; T=$6; REP=$7
D=$(cd "$(dirname "$0")" && pwd); OUT=$D/../${RES:-results}/raw/${L}_C${C}_R${R}_N${N}_BE${BE}_r${REP}
rm -rf "$OUT"; mkdir -p "$OUT"
sudo "$D/qos.sh" "$C" "$R" ${ARP_CRIT:+arp} > "$OUT/qos.txt"   # ARP_CRIT=1: regla ARP a la cola critica
{ sudo ovs-vsctl list queue; sudo ovs-ofctl dump-flows br-n6; } >> "$OUT/qos.txt"
# servidores: setsid -f los separa de este shell (no son procesos que haya que esperar)
pgrep -f "irtt server -b 10.200.0.2" >/dev/null || sudo ip netns exec dn setsid -f irtt server -b 10.200.0.2:2112 >/dev/null 2>&1 < /dev/null
sleep 1
# 1) las llamadas se abren ANTES de la congestion (si no, el handshake de irtt se pierde en la cola llena)
PIDS=()
for i in $(seq 1 "$N"); do
  if [ -n "${LIVE:-}" ] && [ "$i" -eq 1 ]; then   # LIVE=1: la llamada 1 escribe una línea por paquete (para panel.py); mismo tráfico
    irtt client -i 20ms -d $((T+5))s -l 172 --local=10.60.0.1 -o "$OUT/mc_$i.json" 10.200.0.2:2112 > "$OUT/mc_1.live" 2>&1 &
  else
    irtt client -i 20ms -d $((T+5))s -l 172 --local=10.60.0.1 -Q -o "$OUT/mc_$i.json" 10.200.0.2:2112 &
  fi
  PIDS+=($!)
done
sleep 1
# 2) carga del publico. El cliente lleva timeout porque su conexion de control TCP comparte la cola saturada.
BEPID=""
if [ "$BE" -gt 0 ]; then
  sudo ip netns exec dn timeout $((T+20)) iperf3 -s -1 -B 10.200.0.2 > /dev/null 2>&1 & SRVPID=$!; sleep 0.5
  timeout $((T+15)) iperf3 -c 10.200.0.2 -B 10.61.0.1 -u -b ${BE}k -l 1200 -t $((T+4)) > "$OUT/be_cli.txt" 2>&1 & BEPID=$!
fi
sleep 2   # la cola se llena antes de empezar a medir
# 3) ventana fija de T s: contadores del receptor (bytes por slice) y CPU al inicio y al final
cnt() { echo "$(date +%s.%N) $(sudo ip netns exec dn iptables -nvxL INPUT | awk '/10.6[01].0.0/ {printf "%s ", $2}')"; }
cnt > "$OUT/cnt_start.txt"; head -1 /proc/stat > "$OUT/cpu_start.txt"
sleep "$T"
cnt > "$OUT/cnt_end.txt"; head -1 /proc/stat > "$OUT/cpu_end.txt"
sudo tc -s class show dev n6-dn > "$OUT/htb_stats.txt"; sudo ovs-ofctl dump-flows br-n6 > "$OUT/flows_end.txt"  # paquetes por slice a la entrada de la cola
wait "${PIDS[@]}"
[ -n "$BEPID" ] && wait "$BEPID" "$SRVPID" 2>/dev/null
printf "label=%s C_kbps=%s R_kbps=%s N=%s BE_kbps=%s dur_s=%s rep=%s date=%s\n" "$L" "$C" "$R" "$N" "$BE" "$T" "$REP" "$(date -Is)" > "$OUT/config.txt"
python3 "$D/summarize.py" "$OUT"
