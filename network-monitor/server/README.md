# server/ : monitoring stack (runs on Ubuntu)

Prometheus + Alertmanager + Grafana in Docker Compose, host networking, all bound to 127.0.0.1.

```sh
sudo apt install docker.io docker-compose-v2 && sudo usermod -aG docker $USER   # log out/in once
sudo ./allow-pi-forwarding.sh            # keeps the Pi's internet working after Docker starts
docker compose up -d
```
Open http://127.0.0.1:3000 (Grafana, admin / the password in docker-compose.yml),
http://127.0.0.1:9090/targets (Prometheus), http://127.0.0.1:9093 (Alertmanager).

`python3 make_dashboards.py` regenerates the four dashboards. `sudo ./faults.sh internet|dns|latency|loss|clear` injects faults.
Validate configs with promtool/amtool via docker (see the PDF guide, part 2).
