#!/bin/sh
# Ubuntu side: give the Pi's USB-Ethernet gadget link 192.168.7.1/24 with NAT + DNS
# (NetworkManager "shared" mode). Finds the interface by the Pi's fixed gadget MAC.
# Usage: sudo deploy/host-setup.sh
set -e
HOST_MAC=02:00:00:00:00:01     # g_ether host_addr, set in the Pi image's modprobe.d
IFACE=""
for d in /sys/class/net/*; do
  [ "$(cat "$d/address" 2>/dev/null)" = "$HOST_MAC" ] && IFACE=$(basename "$d")
done
if [ -z "$IFACE" ]; then
  echo "No interface with MAC $HOST_MAC. Is the Pi plugged into its middle (USB) port and booted (~2 min)?" >&2
  echo "Check: dmesg | tail -20" >&2
  exit 1
fi
echo "Pi link is $IFACE"
if nmcli -t -f NAME con show | grep -qx pi-usb; then
  nmcli con mod pi-usb connection.interface-name "$IFACE" ipv4.method shared ipv4.addresses 192.168.7.1/24 ipv6.method ignore
else
  nmcli con add type ethernet ifname "$IFACE" con-name pi-usb ipv4.method shared ipv4.addresses 192.168.7.1/24 ipv6.method ignore
fi
nmcli con up pi-usb
echo "Forwarding: $(sysctl -n net.ipv4.ip_forward)  (expect 1)"
echo "Next: ssh root@192.168.7.2   then on the Pi: ping -c2 1.1.1.1"
