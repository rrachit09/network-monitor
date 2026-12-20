#!/bin/sh
# Usage: deploy/deploy.sh [pi-address]   (needs only tar on the Pi; Dropbear has no sftp)
set -e
PI=${1:-192.168.7.2}
cd "$(dirname "$0")/.."
tar cf - app config | ssh root@$PI 'mkdir -p /opt/network-monitor && cd /opt/network-monitor && tar xf -'
ssh root@$PI 'cat > /etc/systemd/system/network-monitor.service' < deploy/network-monitor.service
ssh root@$PI 'systemctl daemon-reload && systemctl enable network-monitor && systemctl restart network-monitor && sleep 2 && systemctl --no-pager status network-monitor | head -8'
echo "try: curl http://$PI:9100/metrics"
