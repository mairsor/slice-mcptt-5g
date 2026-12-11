#!/bin/bash
# Uso: qos.sh <C_kbps> <R_kbps> [arp]   (arp: el ARP de la UPF hacia dn va a la cola critica; R=0 -> escenario 1, sin diferenciacion: una sola cola de capacidad C)
# HTB en el puerto n6-dn (sentido uplink UPF->dn). Cola 1 = critica (min=max=R), cola 0 = best-effort (min=C-R, max=C).
set -euo pipefail
C=$1; R=$2
[ "$R" -lt "$C" ] || { echo "R debe ser menor que C"; exit 1; }
ovs-vsctl -- --if-exists clear port n6-dn qos -- --all destroy qos -- --all destroy queue
ovs-ofctl del-flows br-n6
ovs-ofctl add-flow br-n6 "priority=0,actions=normal"
if [ "$R" -eq 0 ]; then
  ovs-vsctl set port n6-dn qos=@q -- --id=@q create qos type=linux-htb other-config:max-rate=$((C*1000)) queues:0=@be \
    -- --id=@be create queue other-config:min-rate=$((C*1000)) other-config:max-rate=$((C*1000)) >/dev/null
else
  ovs-vsctl set port n6-dn qos=@q -- --id=@q create qos type=linux-htb other-config:max-rate=$((C*1000)) queues:0=@be queues:1=@mc \
    -- --id=@be create queue other-config:min-rate=$(((C-R)*1000)) other-config:max-rate=$((C*1000)) \
    -- --id=@mc create queue other-config:min-rate=$((R*1000)) other-config:max-rate=$((R*1000)) >/dev/null
  ovs-ofctl add-flow br-n6 "priority=100,ip,in_port=n6-upf,nw_src=10.60.0.0/16,actions=set_queue:1,normal"
  ovs-ofctl add-flow br-n6 "priority=100,ip,in_port=n6-upf,nw_src=10.61.0.0/16,actions=set_queue:0,normal"
  # sin esto el ARP no coincide con ninguna regla IP, cae en la cola 0 (llena) y la UPF pierde la MAC de dn: cortes de 1-2 s
  if [ "${3:-}" = arp ]; then ovs-ofctl add-flow br-n6 "priority=100,arp,in_port=n6-upf,actions=set_queue:1,normal"; fi
fi
echo "QoS: C=${C} kbps, R=${R} kbps"
