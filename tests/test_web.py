"""Tests du serveur web local."""
import base64
import hashlib
import json
import re
import threading
import unittest
from datetime import UTC, datetime
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen

from velo.errors import NetworkError
from velo.models import Snapshot, Station, StationStatus
from velo.web_server import Network, handler

ASSET_ROOT = Path(__file__).resolve().parents[1] / "web"


class WebTests(unittest.TestCase):
    def setUp(self):
        cfg = SimpleNamespace(network_name="V’Lille", low_bikes=2, low_docks=2, dashboard_refresh_seconds=60)
        stations = {"42": Station("42", "Place Philippe Lebon", 50.63, 3.06, 10),
                    "43": Station("43", "Gare", 50.64, 3.07, 15)}
        statuses = (StationStatus("42", 10, 0, True, True, True),
                    StationStatus("43", 0, 15, False, False, False))
        self.raw = Snapshot(datetime.now(UTC), statuses)
        self.store = SimpleNamespace(load_stations=lambda: stations)
        self.client = SimpleNamespace(fetch_snapshot=lambda: self.raw)
        self.net = Network(cfg, self.store, self.client)

    def test_api_classifies_and_joins(self):
        data = self.net.snapshot()
        self.assertEqual(len(data["stations"]), 2)
        by_id = {row["id"]: row for row in data["stations"]}
        self.assertEqual(by_id["42"]["state"], "full")
        self.assertEqual(by_id["43"]["state"], "closed")
        self.assertEqual(by_id["42"]["lat"], 50.63)
        self.assertEqual(by_id["42"]["name"], "Place Philippe Lebon")
        self.assertFalse(data["stale"])

    def test_failed_refresh_preserves_last_data(self):
        before = self.net.snapshot()
        self.net._at -= 31
        with patch.object(self.client, "fetch_snapshot", side_effect=NetworkError("coupure")):
            after = self.net.snapshot()
            self.assertTrue(after["stale"])
            self.assertEqual(before["stations"], after["stations"])

    def test_leaflet_is_served_with_correct_type_and_integrity(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), handler(self.net, ASSET_ROOT)) as server:
            t = threading.Thread(target=server.serve_forever)
            t.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(base + "/", timeout=4) as response:
                    html = response.read().decode()
                read_bytes = Path.read_bytes

                def windows_bytes(asset):
                    return read_bytes(asset).replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")

                for name, mime in (("leaflet.js", "text/javascript"), ("leaflet.css", "text/css")):
                    path = "/vendor/leaflet/" + name
                    match = re.search(re.escape(path) + r'"\s+integrity="sha256-([^"]+)"', html)
                    self.assertIsNotNone(match, path)
                    digest = match.group(1)
                    for crlf in (False, True):
                        with self.subTest(asset=name, crlf=crlf), patch.object(
                            Path, "read_bytes", windows_bytes if crlf else read_bytes
                        ), urlopen(base + path, timeout=4) as response:
                            self.assertEqual(response.headers.get_content_type(), mime)
                            self.assertEqual(base64.b64encode(hashlib.sha256(response.read()).digest()).decode(), digest)
            finally:
                server.shutdown()
                t.join()

    def test_http_and_file_allowlist(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), handler(self.net, ASSET_ROOT)) as server:
            t = threading.Thread(target=server.serve_forever)
            t.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                for path, target in [("/", "Trouve ton prochain vélo"), ("/app.js", "api/stations"), ("/style.css", "--ink")]:
                    with urlopen(base + path, timeout=4) as response:
                        self.assertIn(target, response.read().decode())
                with urlopen(base + "/api/stations", timeout=4) as response:
                    self.assertEqual(len(json.load(response)["stations"]), 2)
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
                with self.assertRaises(HTTPError) as e:
                    urlopen(base + "/pyproject.toml", timeout=4)
                self.assertEqual(e.exception.code, 404)
            finally:
                server.shutdown()
                t.join()
