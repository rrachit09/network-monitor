# Setup guide

Two parts: **A)** build and flash the Pi image (embedded Linux), **B)** link it to Ubuntu and
deploy the agent. If your Pi already boots and you can SSH in, skip to Part B.

## Requirements

- Raspberry Pi Zero V1.3 (soldered header optional), micro-USB **data** cable, microSD card (8 GB+, erased by flashing)
- Ubuntu machine with an SD card reader, Python 3.11+, `nmcli` (NetworkManager), `rsync`, `ssh`
- ~10 GB disk and 30-90 min for the first Buildroot build; 4 GB+ RAM recommended

---

## Part A: Build and flash the image

### A1. Prepare

```sh
sudo apt update
sudo apt install build-essential libncurses-dev git wget cpio unzip rsync bc file libssl-dev python3
mkdir -p ~/embedded && cd ~/embedded
```

Download the latest Buildroot **LTS** from <https://buildroot.org/download.html>, unpack it, and cd in.
(The pinned Raspberry Pi kernel in `monitor_defconfig` was tested with the Buildroot version you built with. Use that one if the build complains.)

### A2. Project files the build expects

Your build project (the `pi-monitor` repo) provides, inside Buildroot's tree:

```
configs/monitor_defconfig
board/pi-zero/{config.txt,cmdline.txt,linux.fragment,post-build.sh}
board/raspberrypi0/post-image.sh
board/pi-monitor/overlay/          files copied into the root filesystem
```

Overlay contents that matter:

| File | Purpose |
|---|---|
| `etc/modprobe.d/g_ether.conf` | `options g_ether dev_addr=02:00:00:00:00:02 host_addr=02:00:00:00:00:01` (stable MACs) |
| `etc/modules-load.d/g_ether.conf` | load `g_ether` at boot |
| `etc/systemd/network/20-usb0.network` | static IP; **must include a gateway** (below) |
| `etc/default/dropbear` + `etc/dropbear-keys/` | fixed SSH host key (keep out of git) |
| `root/.ssh/authorized_keys` | your public key (Dropbear refuses password-less root) |
| `etc/systemd/system/multi-user.target.wants/*` | enable networkd, resolved, timesyncd, dropbear |

`20-usb0.network` should read:

```ini
[Match]
MACAddress=02:00:00:00:00:02

[Network]
Address=192.168.7.2/24
Gateway=192.168.7.1
DNS=192.168.7.1
LinkLocalAddressing=no
IPv6AcceptRA=no
```

`config.txt` must contain `dtoverlay=dwc2,dr_mode=peripheral`. Consider `gpu_mem_512=16`
(headless board; frees ~84 MB RAM). The kernel fragment must enable the USB gadget stack:
`CONFIG_USB_GADGET`, `CONFIG_USB_DWC2` (peripheral mode) and `CONFIG_USB_ETH` (`g_ether`).

### A3. Build

```sh
make monitor_defconfig            # or: make BR2_DEFCONFIG=... defconfig
make -j"$(nproc)" 2>&1 | tee build.log
```

If it fails, read the **first** error in `build.log`, not the last. Later rebuilds are fast.
After changing the config, run `make savedefconfig` and commit the result.

### A4. Flash

```sh
lsblk                                 # insert the card, find it (check the size!)
sudo dd if=output/images/sdcard.img of=/dev/sdX bs=4M conv=fsync status=progress
```

Triple-check `/dev/sdX`: `dd` destroys whatever disk you name. Back up a working card later with
`sudo dd if=/dev/sdX of=working.img bs=4M`.

---

## Part B: Link, connect, deploy

### B1. Plug in

Use the **middle micro-USB port, labelled USB** (the edge port is power only) and a data cable.
Allow ~2-3 minutes for the first boot.

### B2. Configure the Ubuntu side (NAT + DNS)

```sh
sudo deploy/host-setup.sh
```

This finds the interface by the Pi's fixed MAC (`02:00:00:00:00:01`) and creates a NetworkManager
connection `pi-usb` in `shared` mode on `192.168.7.1/24`: it enables IP forwarding, adds NAT, and
starts a DNS server. Verify: `sysctl net.ipv4.ip_forward` prints `1`. If `ufw` is active:
`sudo ufw route allow in on <iface>` and `sudo ufw route allow out on <iface>`.

### B2b. Manual equivalent

```sh
sudo nmcli con add type ethernet ifname <iface> con-name pi-usb \
  ipv4.method shared ipv4.addresses 192.168.7.1/24 ipv6.method ignore
sudo nmcli con up pi-usb
```

### B3. SSH in and check the network

```sh
ssh root@192.168.7.2
ping -c2 192.168.7.1; ping -c2 1.1.1.1; ping -c2 example.com
ip route; date
```

If `1.1.1.1` says "Network is unreachable", the image has no gateway: `ip route add default via 192.168.7.1`
now, and add `Gateway=192.168.7.1` to `/etc/systemd/network/20-usb0.network` (live) and to the overlay (for the next build).

### B4. Run the tests, deploy the agent

```sh
sudo apt install python3-pytest   # once
python3 -m pytest -q          # on your PC, 17 tests
./deploy/deploy.sh            # tar over SSH, installs the systemd unit, starts it
curl http://192.168.7.2:9100/metrics | head -50
```

Deploy to another address: `./deploy/deploy.sh <address>`. The agent lives in `/opt/network-monitor`.

### B5. Verify resilience

On the Pi:
```sh
pkill -9 -f app.main; sleep 5; systemctl status network-monitor    # restarted by systemd
reboot                                                             # metrics back in ~2 min
```
Unplug the USB cable: `curl` fails; replug: it recovers with no manual steps.
Check resources: `top -b -n1 | head -12`.

### B6. Day-to-day

| Task | How |
|---|---|
| Change targets/intervals | edit `config/targets.toml`, `./deploy/deploy.sh` |
| Change code | edit `app/`, run tests, `./deploy/deploy.sh` |
| Logs | `ssh root@192.168.7.2 journalctl -u network-monitor -f` |
| Make a live Pi change permanent | copy it into the overlay in your Buildroot project and commit |

Changes needing a rebuild and reflash: kernel/drivers, Buildroot packages, anything baked into the image
you want reproducible. Config and agent code do not.

---

## Part C: Prometheus and Grafana

Once `curl http://192.168.7.2:9100/metrics` works, follow [server/README.md](server/README.md).

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| No new interface on Ubuntu | Charge-only cable, or edge port used. Use a data cable on the middle port; check `dmesg | tail -30` for `cdc_ether`. |
| Interface exists but no `192.168.7.1` | Run `sudo deploy/host-setup.sh`; check `nmcli con show --active`. |
| `ssh` refused or hangs | Wait for boot (~2 min); `ping 192.168.7.2`; confirm your public key is in the overlay's `authorized_keys` and permissions are 700/600. |
| Pi pings gateway but not `1.1.1.1` ("Network is unreachable") | No default route. Add the gateway (B3). |
| Route exists, pings time out, DNS "bad address" | Ubuntu not forwarding/NATing: connection not `shared`, `ip_forward=0`, or `ufw` blocking. Use `sudo tcpdump -ni <iface> icmp` while pinging from the Pi. |
| Pi clock wrong (e.g. 2025) | No internet yet, timesyncd cannot sync. Fix routing; clock corrects within a couple of minutes. |
| `curl :9100` refused | `systemctl status network-monitor`; the agent can only bind once usb0 has its address (it retries via `Restart=always`). |
| `ip -br addr` errors on the Pi | BusyBox `ip`: use `ip addr` / `ip route`. |
| Interface name changes between boots on Ubuntu | The gadget MACs are not fixed; check the `modprobe.d` options are in the image. |
| Out of RAM | `gpu_mem_512=16` in `config.txt`; check `top`. |
| Build fails | First error in `build.log`; check disk space (`df -h`) and that the path has no spaces. |

## Security checklist

- Private SSH host key not committed (`.gitignore` `overlay/etc/dropbear-keys/`).
- Metrics bound to `192.168.7.2`, never `0.0.0.0`; remote access only through WireGuard.
- Rotate the host key if the repo or an archive containing it was ever shared.
