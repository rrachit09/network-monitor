#!/bin/sh
# Fault injection on the Ubuntu side, to prove the alerts work. Always undo with: sudo ./faults.sh clear
# Usage: sudo ./faults.sh internet|dns|latency|loss|clear
IF=${IF:-enx020000000001}
PI=192.168.7.2
nft_setup() {
  nft add table inet faultlab 2>/dev/null
  nft add chain inet faultlab fwd '{ type filter hook forward priority -10 ; policy accept ; }' 2>/dev/null
}
case "$1" in
  internet) nft_setup; nft add rule inet faultlab fwd ip saddr $PI drop
            echo "Pi can reach the gateway but nothing beyond. Expect InternetDown in ~1-2 min." ;;
  dns)      nft_setup; nft add rule inet faultlab fwd ip saddr $PI udp dport 53 drop
            echo "DNS to 1.1.1.1 blocked (gateway DNS still works). Expect DNSResolutionFailing in ~2-3 min." ;;
  latency)  tc qdisc replace dev $IF root netem delay 250ms
            echo "+250 ms on traffic to the Pi. Expect HighLatency in ~3-4 min." ;;
  loss)     tc qdisc replace dev $IF root netem loss 40%
            echo "40% loss toward the Pi. Expect HighPacketLoss in ~3-4 min." ;;
  clear)    nft delete table inet faultlab 2>/dev/null; tc qdisc del dev $IF root 2>/dev/null; echo "faults cleared" ;;
  *) echo "usage: $0 internet|dns|latency|loss|clear" >&2; exit 1 ;;
esac
