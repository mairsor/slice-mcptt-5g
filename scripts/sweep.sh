#!/bin/bash
# Barrido completo. Uso: sweep.sh [lista|correr]
#   C = 5 y 10 Mb/s; N = 5, 10, 20 llamadas; carga del publico B = 1,0 / 1,5 / 2,0 x C;
#   k = 0,9 1,0 1,1 1,25 1,5 2,0 y sin diferenciacion (R = 0); 5 repeticiones de 30 s.
# El orden de las corridas se mezcla al azar (semilla fija = reproducible) para que una deriva de la VM
# en el tiempo no se confunda con el efecto de k, N, C o B. Si se corta, al relanzar salta lo ya hecho.
set -uo pipefail
D=$(cd "$(dirname "$0")" && pwd); export RES=${RES:-barrido}; T=30; RF=85.6   # r_f = 85,6 kb/s por llamada en N6
LIST=$D/../$RES/plan.txt; mkdir -p "$D/../$RES/raw"
if [ ! -f "$LIST" ]; then
  for C in 5000 10000; do for N in 5 10 20; do for m in 1.0 1.5 2.0; do
    BE=$(awk -v c=$C -v m=$m 'BEGIN{printf "%d", c*m}')
    for rep in 1 2 3 4 5; do
      echo "sin_dif $C 0 $N $BE $T $rep"
      for k in 0.9 1.0 1.1 1.25 1.5 2.0; do
        R=$(awk -v k=$k -v n=$N -v r=$RF 'BEGIN{printf "%.0f", k*n*r}')   # R = k*N*r_f redondeado a kb/s
        echo "k$k $C $R $N $BE $T $rep"
      done
    done
  done; done; done | shuf --random-source=<(yes 42) > "$LIST"
fi
[ "${1:-correr}" = lista ] && { wc -l < "$LIST"; exit 0; }
# los dos UE deben llegar a dn; si no (p. ej. "Radio link failure" de UERANSIM), se reinicia el testbed
vivo() { ping -c1 -W2 -I 10.60.0.1 10.200.0.2 >/dev/null 2>&1 && ping -c1 -W2 -I 10.61.0.1 10.200.0.2 >/dev/null 2>&1; }
n=$(wc -l < "$LIST")
for pass in 1 2; do   # la 2a pasada repite las corridas que fallaron en la 1a
i=0
while read -r L C R N BE T rep; do
  i=$((i+1)); dir=$D/../$RES/raw/${L}_C${C}_R${R}_N${N}_BE${BE}_r${rep}
  [ -f "$dir/config.txt" ] && grep -q "${L}_C${C}_R${R}_N${N}_BE${BE}_r${rep}" "$D/../$RES/hechos.txt" 2>/dev/null && continue
  if ! vivo; then
    echo "  testbed sin conectividad $(date '+%F %T'): reinicio con start_all.sh" | tee -a "$D/../$RES/reinicios.log"
    "$D/start_all.sh" >> "$D/../$RES/reinicios.log" 2>&1 < /dev/null
    vivo || { echo "  sigue sin conectividad tras reiniciar: barrido detenido $(date '+%F %T')" | tee -a "$D/../$RES/reinicios.log"; exit 1; }
    echo "  testbed recuperado $(date '+%F %T')" | tee -a "$D/../$RES/reinicios.log"
  fi
  echo "[p$pass $i/$n $(date +%H:%M)] $L C=$C R=$R N=$N BE=$BE rep=$rep"
  "$D/run_case.sh" "$L" "$C" "$R" "$N" "$BE" "$T" "$rep" < /dev/null > "$D/../$RES/ultimo.log" 2>&1 \
    && echo "${L}_C${C}_R${R}_N${N}_BE${BE}_r${rep}" >> "$D/../$RES/hechos.txt" \
    || echo "  FALLO (ver ultimo.log)"
  sleep 2
done < "$LIST"
done
echo "barrido terminado $(date)"
