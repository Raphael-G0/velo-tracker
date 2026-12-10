"""Outils communs aux tests : dossiers temporaires et API GBFS simulée.

Aucun test n'accède à internet : ``requests.Session.get`` est remplacé par une fonction
qui sert les fichiers de ``tests/data/gbfs/``.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
import requests

from velo.config import DEFAULT_GBFS_URL

DATA = Path(__file__).parent / "data"
GBFS_DIR = DATA / "gbfs"
HISTORY_DIR = DATA / "history"
FEED_BASE = "https://exemple.test/gbfs/"  # URLs écrites dans tests/data/gbfs/gbfs.json


def load_feed(name: str) -> dict[str, Any]:
    return json.loads((GBFS_DIR / f"{name}.json").read_text(encoding="utf-8"))


class FakeResponse:
    def __init__(self, payload: Any, status: int = 200) -> None:
        self._payload = payload
        self.status_code = status

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Error")

    def json(self) -> Any:
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class FakeApi:
    """Serveur simulé : ``feeds`` associe une URL à la réponse (modifiable par les tests)."""

    def __init__(self) -> None:
        self.feeds: dict[str, Any] = {DEFAULT_GBFS_URL: load_feed("gbfs")}
        for name in (
            "system_information",
            "station_information",
            "station_status",
            "vehicle_types",
        ):
            self.feeds[f"{FEED_BASE}{name}.json"] = load_feed(name)
        self.calls: list[str] = []
        self.offline = False

    def get(self, url: str, **_kwargs: Any) -> FakeResponse:
        """Remplace ``requests.Session.get`` (méthode liée : la session n'est pas transmise)."""
        self.calls.append(url)
        if self.offline:
            raise requests.ConnectionError("réseau coupé (test)")
        if url not in self.feeds:
            return FakeResponse({}, status=404)
        return FakeResponse(self.feeds[url])


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> FakeApi:
    fake = FakeApi()
    monkeypatch.setattr(requests.Session, "get", fake.get)
    return fake


@pytest.fixture
def velo_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Dossiers de configuration et de données isolés pour un test."""
    dirs = {"config": tmp_path / "config", "data": tmp_path / "data"}
    monkeypatch.setenv("VELO_CONFIG_DIR", str(dirs["config"]))
    monkeypatch.setenv("VELO_DATA_DIR", str(dirs["data"]))
    monkeypatch.setenv("COLUMNS", "120")
    return dirs


@pytest.fixture
def history_folder(tmp_path: Path) -> Path:
    """Dossier de données contenant l'historique préparé à la main (réseau V'Lille)."""
    folder = tmp_path / "data"
    shutil.copytree(HISTORY_DIR, folder / "vlille" / "history")
    return folder
