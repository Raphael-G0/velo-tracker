"""Interface locale V’Lille : réutilise la configuration, le stockage et GBFS."""
from __future__ import annotations

import json
import logging
import math
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from velo.analysis import station_label
from velo.config import config_path, load_config
from velo.errors import VeloError
from velo.gbfs import GbfsClient
from velo.storage import NetworkStore

ROOT = Path(__file__).resolve().parent / "web"
ASSETS = {"/": "index.html", "/style.css": "style.css", "/app.js": "app.js"}
for filename in (
    "leaflet.js", "leaflet.css", "images/layers.png", "images/layers-2x.png",
    "images/marker-icon.png", "images/marker-icon-2x.png", "images/marker-shadow.png",
):
    path = f"vendor/leaflet/{filename}"
    ASSETS[f"/{path}"] = path
# Avoid platform-dependent MIME guesses (notably the Windows registry).
ASSET_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".png": "image/png",
}
LABELS = {
    "hors service": "closed", "vide": "empty", "presque vide": "low",
    "pleine": "full", "presque pleine": "near-full", "": "available",
}


class Network:
    def __init__(self, config, store=None, client=None):
        self.config = config
        self.store = store if store is not None else NetworkStore(config.data_folder, config.network_name)
        self.client = client if client is not None else GbfsClient(config.gbfs_url)
        self._lock = threading.Lock()
        self._data = None
        self._at = 0.0
        self._retry_at = 0.0

    def snapshot(self):
        with self._lock:
            now = time.monotonic()
            if self._data is not None and now - self._at < 30:
                return self._data
            if now < self._retry_at:
                if self._data is not None:
                    return {**self._data, "stale": True}
                raise RuntimeError("Réessayez dans quelques secondes.")
            try:
                stations = self.store.load_stations()
                snapshot = self.client.fetch_snapshot()
                rows = []
                for item in snapshot.statuses:
                    station = stations.get(item.station_id)
                    if station is None:
                        continue
                    lat, lon = station.lat, station.lon
                    if (lat is None or lon is None or not math.isfinite(lat)
                            or not math.isfinite(lon) or abs(lat) > 90 or abs(lon) > 180):
                        lat = lon = None
                    label = station_label(item, self.config.low_bikes, self.config.low_docks)
                    rows.append({
                        "id": item.station_id, "name": station.name, "lat": lat, "lon": lon,
                        "bikes": item.bikes, "docks": item.docks, "inService": item.in_service,
                        "state": LABELS[label], "capacity": station.capacity,
                    })
                if not rows:
                    raise RuntimeError("Aucune station associée au flux.")
                self._data = {
                    "network": self.config.network_name,
                    "updatedAt": snapshot.timestamp.isoformat(),
                    "refreshSeconds": max(60, self.config.dashboard_refresh_seconds),
                    "stale": False, "stations": sorted(rows, key=lambda x: x["name"].casefold()),
                }
                self._at = time.monotonic()
                return self._data
            except (VeloError, OSError, RuntimeError) as exc:
                logging.warning("Mise à jour indisponible : %s", exc)
                self._retry_at = time.monotonic() + 10
                if self._data is not None:
                    return {**self._data, "stale": True}
                raise


def handler(network):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/api/stations":
                try:
                    self.reply(HTTPStatus.OK, json.dumps(network.snapshot(), ensure_ascii=False, allow_nan=False).encode(), "application/json; charset=utf-8")
                except (VeloError, OSError, RuntimeError):
                    self.reply(HTTPStatus.SERVICE_UNAVAILABLE, json.dumps({
                        "error": "Données indisponibles. Vérifie ta connexion et, si nécessaire, lance velo refresh."
                    }, ensure_ascii=False).encode(), "application/json; charset=utf-8")
                return
            if path not in ASSETS:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            asset = ROOT / ASSETS[path]
            data = asset.read_bytes()
            # Existing Windows checkouts may still have CRLF in the vendored
            # files, which would invalidate the browser's integrity hashes.
            if path in {"/vendor/leaflet/leaflet.js", "/vendor/leaflet/leaflet.css"}:
                data = data.replace(b"\r\n", b"\n")
            self.reply(HTTPStatus.OK, data, ASSET_TYPES[asset.suffix])

        def reply(self, status, data, mime):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

    return Handler


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Carte locale du réseau V’Lille")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Le port doit être compris entre 1 et 65535.")
    try:
        config = load_config(config_path())
        with ThreadingHTTPServer(("127.0.0.1", args.port), handler(Network(config))) as server:
            print(f"Carte V’Lille : http://127.0.0.1:{args.port}  (Ctrl+C pour quitter)", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except (VeloError, OSError) as exc:
        parser.exit(1, f"Impossible de démarrer la carte : {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
