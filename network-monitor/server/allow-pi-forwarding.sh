#!/bin/sh
# Docker sets the iptables FORWARD policy to DROP, which silently breaks the Pi's
# internet (NAT through this machine). DOCKER-USER is Docker's supported place for
# your own rules, evaluated before its own. Safe to run repeatedly.
# Usage: sudo ./allow-pi-forwarding.sh [interface]   (default enx020000000001)
set -e
IF=${1:-enx020000000001}
iptables -N DOCKER-USER 2>/dev/null || true
for dir in -i -o; do
  iptables -C DOCKER-USER $dir "$IF" -j ACCEPT 2>/dev/null || iptables -I DOCKER-USER $dir "$IF" -j ACCEPT
done
iptables -L DOCKER-USER -n -v --line-numbers
