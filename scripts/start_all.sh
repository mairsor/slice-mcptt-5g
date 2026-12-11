#!/bin/bash
# Arranque completo y reproducible del testbed: core -> N6/OVS -> gNB -> UE critico -> UE best-effort
set -euo pipefail
B=$(cd "$(dirname "$0")/.." && pwd); U=~/UERANSIM/build
sudo pkill -f nr-ue || true; pkill -f nr-gnb || true; sleep 2
cd ~/free5gc-compose && docker compose down >/dev/null 2>&1 && docker compose up -d >/dev/null 2>&1 && docker compose stop ueransim n3iwue >/dev/null 2>&1
sleep 10
sudo "$B/scripts/n6_setup.sh"
cd "$B"; mkdir -p logs
setsid nohup $U/nr-gnb -c config/gnb.yaml > logs/gnb.log 2>&1 < /dev/null & sleep 3
setsid nohup sudo $U/nr-ue -c config/ue-mc.yaml > logs/ue-mc.log 2>&1 < /dev/null & sleep 6
setsid nohup sudo $U/nr-ue -c config/ue-be.yaml > logs/ue-be.log 2>&1 < /dev/null & sleep 8
grep -h "TUN interface" logs/ue-mc.log logs/ue-be.log
