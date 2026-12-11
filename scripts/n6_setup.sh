#!/bin/bash
# N6 dedicado: UPF(n6 10.200.0.1) -- OVS br-n6 -- netns dn (10.200.0.2). Rehacer tras cada "docker compose up".
set -euo pipefail
PID=$(docker inspect -f '{{.State.Pid}}' upf)
ip netns list | grep -qw dn || ip netns add dn
ovs-vsctl --may-exist add-br br-n6 && ip link set br-n6 up
ip link del n6-upf 2>/dev/null || true
ip link del n6-dn 2>/dev/null || true
ip link add n6-upf type veth peer name upf-n6
ip link set upf-n6 netns "$PID"
nsenter -t "$PID" -n sh -c 'ip link set upf-n6 name n6 && ip addr add 10.200.0.1/24 dev n6 && ip link set n6 up && ethtool -K n6 tso off gso off gro off >/dev/null'
ip link add n6-dn type veth peer name dn-eth
ip link set dn-eth netns dn
ip netns exec dn sh -c 'ip addr add 10.200.0.2/24 dev dn-eth && ip link set dn-eth up && ip link set lo up && ip route add 10.60.0.0/15 via 10.200.0.1 && ethtool -K dn-eth tso off gso off gro off >/dev/null'
ip netns exec dn sh -c 'iptables -F INPUT; iptables -A INPUT -s 10.60.0.0/16; iptables -A INPUT -s 10.61.0.0/16'  # contadores de goodput por slice
for p in n6-upf n6-dn; do ip link set $p up; ethtool -K $p tso off gso off gro off >/dev/null; ovs-vsctl --may-exist add-port br-n6 $p; done
echo "N6 listo: UPF n6=10.200.0.1, dn=10.200.0.2, puertos OVS: $(ovs-vsctl list-ports br-n6 | xargs)"
