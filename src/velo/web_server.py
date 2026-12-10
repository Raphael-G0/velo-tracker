"""Carte locale V'Lille (``velo web``) : réutilise la configuration, le stockage et GBFS."""

from __future__ import annotations

import json
import logging
import math
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from velo.analysis import station_label
from velo.config import Config
from velo.errors import VeloError
from velo.gbfs import GbfsClient
from velo.storage import NetworkStore

logger = logging.getLogger(__name__)

ASSET_ROOT = Path(__file__).resolve().parent / "web"
ASSETS = {"/": "index.html", "/style.css": "style.css", "/app.js": "app.js"}
for _name in (
    "leaflet.js",
    "leaflet.css",
    "images/layers.png",
    "images/layers-2x.png",
    "images/marker-icon.png",
    "images/marker-icon-2x.png",
    "images/marker-shadow.png",
):
    ASSETS[f"/vendor/leaflet/{_name}"] = f"vendor/leaflet/{_name}"
# Types fixés à la main : la détection automatique dépend du système (registre Windows).
ASSET_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".png": "image/png",
}
JSON_TYPE = "application/json; charset=utf-8"
LABELS = {
    "hors service": "closed",
    "vide": "empty",
    "presque vide": "low",
    "pleine": "full",
    "presque pleine": "near-full",
    "": "available",
}
FAVORITES_PREFIX = "/api/favorites/"
LOCAL_HOSTS = ("127.0.0.1", "localhost")
CACHE_SECONDS = 30
RETRY_SECONDS = 10


class Network:
    """Dernier relevé mis en cache et favoris partagés avec le terminal."""

    def __init__(
        self,
        config: Config,
        store: NetworkStore | None = None,
        client: GbfsClient | None = None,
    ) -> None:
        self.config = config
        self.store = store or NetworkStore(config.data_folder, config.network_name)
        self.client = client or GbfsClient(config.gbfs_url)
        self._lock = threading.Lock()
        self._data: dict[str, Any] | None = None
        self._at = 0.0
        self._retry_at = 0.0

    def snapshot(self) -> dict[str, Any]:
        """État des stations (relevé de moins de 30 s, sinon nouveau téléchargement)."""
        with self._lock:
            now = time.monotonic()
            if self._data is not None and now - self._at < CACHE_SECONDS:
                return self._data
            if now < self._retry_at:
                if self._data is not None:
                    return {**self._data, "stale": True}
                raise RuntimeError("Réessayez dans quelques secondes.")
            try:
                self._data = self._download()
                self._at = time.monotonic()
                return self._data
            except (VeloError, OSError, RuntimeError) as exc:
                logger.warning("Mise à jour indisponible : %s", exc)
                self._retry_at = time.monotonic() + RETRY_SECONDS
                if self._data is not None:
                    return {**self._data, "stale": True}
                raise

    def _download(self) -> dict[str, Any]:
        stations = self.store.load_stations()
        snapshot = self.client.fetch_snapshot()
        rows = []
        for item in snapshot.statuses:
            station = stations.get(item.station_id)
            if station is None:
                continue
            lat, lon = station.lat, station.lon
            if (
                lat is None
                or lon is None
                or not (math.isfinite(lat) and math.isfinite(lon))
                or abs(lat) > 90
                or abs(lon) > 180
            ):
                lat = lon = None
            label = station_label(item, self.config.low_bikes, self.config.low_docks)
            rows.append(
                {
                    "id": item.station_id,
                    "name": station.name,
                    "lat": lat,
                    "lon": lon,
                    "bikes": item.bikes,
                    "docks": item.docks,
                    "inService": item.in_service,
                    "state": LABELS[label],
                    "capacity": station.capacity,
                }
            )
        if not rows:
            raise RuntimeError("Aucune station associée au flux.")
        return {
            "network": self.config.network_name,
            "updatedAt": snapshot.timestamp.isoformat(),
            "refreshSeconds": max(60, self.config.dashboard_refresh_seconds),
            "stale": False,
            "stations": sorted(rows, key=lambda row: row["name"].casefold()),
        }

    def favorites(self) -> list[str]:
        """Favoris de ``favorites.json`` (liste vide, avec avertissement, s'il est illisible)."""
        try:
            return self.store.load_favorites()
        except VeloError as exc:
            logger.warning("%s", exc)
            return []

    def set_favorite(self, station_id: str, wanted: bool) -> list[str]:
        """Ajoute ou retire un favori avec les mêmes règles que « velo favorites »."""
        with self._lock:
            if wanted:
                return self.store.add_favorite(station_id, self.store.load_stations())
            return self.store.remove_favorite(station_id)


def handler(network: Network, asset_root: Path = ASSET_ROOT) -> type[BaseHTTPRequestHandler]:
    """Classe de gestion des requêtes HTTP, liée à ``network`` et aux fichiers de la page."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            if path == "/api/stations":
                try:
                    data = {**network.snapshot(), "favorites": network.favorites()}
                except (VeloError, OSError, RuntimeError):
                    message = (
                        "Données indisponibles. Vérifie ta connexion et, si nécessaire, "
                        "lance velo refresh."
                    )
                    self.reply_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": message})
                    return
                self.reply_json(HTTPStatus.OK, data)
                return
            if path not in ASSETS:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            asset = asset_root / ASSETS[path]
            data = asset.read_bytes()
            # Une copie Windows peut contenir des fins de ligne CRLF, qui fausseraient
            # les empreintes d'intégrité vérifiées par le navigateur.
            if path in {"/vendor/leaflet/leaflet.js", "/vendor/leaflet/leaflet.css"}:
                data = data.replace(b"\r\n", b"\n")
            self.reply(HTTPStatus.OK, data, ASSET_TYPES[asset.suffix])

        def do_POST(self) -> None:
            self.change_favorite(wanted=True)

        def do_DELETE(self) -> None:
            self.change_favorite(wanted=False)

        def change_favorite(self, wanted: bool) -> None:
            path = urlsplit(self.path).path
            if not path.startswith(FAVORITES_PREFIX):
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            if not self.from_this_page():
                self.reply_json(HTTPStatus.FORBIDDEN, {"error": "Requête refusée."})
                return
            try:
                favorites = network.set_favorite(unquote(path[len(FAVORITES_PREFIX) :]), wanted)
            except VeloError as exc:
                self.reply_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self.reply_json(HTTPStatus.OK, {"favorites": favorites})

        def from_this_page(self) -> bool:
            """Bloque les modifications venues d'un autre site (CSRF, DNS rebinding)."""
            host = self.headers.get("Host", "")
            origin = self.headers.get("Origin")
            return host.rsplit(":", 1)[0] in LOCAL_HOSTS and origin in (None, f"http://{host}")

        def reply_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
            data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
            self.reply(status, data, JSON_TYPE)

        def reply(self, status: HTTPStatus, data: bytes, mime: str) -> None:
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

        def log_message(self, format: str, *args: Any) -> None:
            logger.debug("HTTP %s", format % args)

    return Handler


def serve(config: Config, port: int) -> None:
    """Lance la carte sur http://127.0.0.1:<port> jusqu'à Ctrl+C."""
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), handler(Network(config)))
    except OSError as exc:
        raise VeloError(
            f"Impossible de démarrer la carte sur le port {port} ({exc}) : "
            "essayez « velo web --port 8001 »."
        ) from exc
    with server:
        print(f"Carte {config.network_name} : http://127.0.0.1:{port}  (Ctrl+C pour quitter)")
        server.serve_forever()
