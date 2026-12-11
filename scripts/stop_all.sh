#!/bin/bash
# Detiene todo el testbed (lo inverso de start_all.sh) y comprueba que quedó limpio.
# Uso (desde ~/slice-mc): ./scripts/stop_all.sh   -> después, ./scripts/start_all.sh arranca desde cero
set -u
echo "== Deteniendo"
sudo pkill -f '[i]rtt server'; sudo pkill -x iperf3                 # servidores en dn ([x] evita que pkill se encuentre a sí mismo)
sudo pkill -f '[n]r-ue'; pkill -f '[n]r-gnb'                        # UE y gNB (UERANSIM)
(cd ~/free5gc-compose && docker compose down >/dev/null 2>&1)       # core free5GC
sudo ovs-vsctl -- --if-exists clear port n6-dn qos -- --all destroy qos -- --all destroy queue 2>/dev/null
sudo ovs-vsctl --if-exists del-br br-n6                             # switch de N6
ip netns list | grep -qw dn && sudo ip netns del dn                  # red de datos
sleep 1

echo "== Comprobando"
F=0
chk() { if eval "$2" >/dev/null 2>&1; then echo "FALLA  $1"; F=1; else echo "OK     $1"; fi; }
chk "sin contenedores Docker (free5GC)" '[ -n "$(docker ps -q)" ]'
chk "sin gNB ni UE"                     'pgrep -f "[n]r-gnb|[n]r-ue"'
chk "sin servidores irtt ni iperf3"     'pgrep -f "[i]rtt server|[i]perf3"'
chk "sin uesimtun0 ni uesimtun1"        'ip -br a | grep -q uesim'
chk "sin switch br-n6"                  'sudo ovs-vsctl br-exists br-n6'
chk "sin colas QoS en OVS"              '[ -n "$(sudo ovs-vsctl --columns=_uuid list qos)" ]'
chk "sin namespace dn"                  'ip netns list | grep -qw dn'
if [ $F = 0 ]; then echo "Todo limpio. Para arrancar: ./scripts/start_all.sh"; else echo "Quedó algo arriba (ver FALLA)"; exit 1; fi
