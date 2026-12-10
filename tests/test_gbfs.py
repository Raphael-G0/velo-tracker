"""Lecture des flux GBFS (extrait réel V'Lille et variantes du standard)."""

from __future__ import annotations

import copy
from datetime import UTC, datetime

import pytest
from conftest import FEED_BASE, load_feed

from velo.config import DEFAULT_GBFS_URL
from velo.errors import DataError, NetworkError
from velo.gbfs import GbfsClient, parse_feed_index, parse_snapshot, parse_stations


def test_feed_index_v2_real():
    urls = parse_feed_index(load_feed("gbfs"))
    assert urls["station_status"] == f"{FEED_BASE}station_status.json"
    assert set(urls) == {
        "station_information",
        "system_information",
        "station_status",
        "vehicle_types",
    }


def test_feed_index_v3():
    index = {"data": {"feeds": [{"name": "station_status", "url": "https://x.test/s.json"}]}}
    assert parse_feed_index(index) == {"station_status": "https://x.test/s.json"}


def test_feed_index_invalid():
    with pytest.raises(DataError):
        parse_feed_index({"data": {"fr": {}}})


def test_stations_real():
    stations = {s.station_id: s for s in parse_stations(load_feed("station_information"))}
    assert len(stations) == 5
    assert stations["10"].name == "Rihour"
    assert stations["10"].capacity == 32


def test_stations_v3_localized_name():
    raw = {
        "data": {
            "stations": [
                {
                    "station_id": "1",
                    "name": [{"text": "Gare", "language": "fr"}],
                    "lat": 1,
                    "lon": 2,
                },
            ]
        }
    }
    assert parse_stations(raw)[0].name == "Gare"


def test_snapshot_real():
    snapshot = parse_snapshot(load_feed("station_status"))
    assert snapshot.timestamp == datetime.fromtimestamp(1796057104, tz=UTC)
    statuses = {s.station_id: s for s in snapshot.statuses}
    assert len(statuses) == 5
    assert (statuses["10"].bikes, statuses["10"].docks) == (32, 0)
    assert statuses["19"].bikes == 0
    assert not statuses["72"].in_service  # is_renting et is_returning faux
    assert statuses["2"].in_service


def test_snapshot_skips_invalid_rows(caplog):
    raw = copy.deepcopy(load_feed("station_status"))
    raw["data"]["stations"][0]["num_bikes_available"] = -3
    del raw["data"]["stations"][1]["station_id"]
    snapshot = parse_snapshot(raw)
    assert len(snapshot.statuses) == 3
    assert "2 station(s) invalide(s)" in caplog.text


def test_snapshot_v3_fields():
    raw = {
        "last_updated": "2026-11-30T17:45:00+01:00",
        "data": {
            "stations": [
                {
                    "station_id": "a",
                    "num_vehicles_available": 4,
                    "num_docks_available": 6,
                    "is_installed": True,
                    "is_renting": True,
                    "is_returning": True,
                    "last_reported": "2026-11-30T17:44:00+01:00",
                }
            ]
        },
    }
    status = parse_snapshot(raw).statuses[0]
    assert (status.bikes, status.docks) == (4, 6)


def test_snapshot_without_last_updated():
    raw = copy.deepcopy(load_feed("station_status"))
    del raw["last_updated"]
    with pytest.raises(DataError):
        parse_snapshot(raw)


def test_client_follows_discovered_urls(api):
    client = GbfsClient(DEFAULT_GBFS_URL)
    snapshot = client.fetch_snapshot()
    assert len(snapshot.statuses) == 5
    assert api.calls == [DEFAULT_GBFS_URL, f"{FEED_BASE}station_status.json"]


def test_client_network_error(api):
    api.offline = True
    with pytest.raises(NetworkError):
        GbfsClient(DEFAULT_GBFS_URL).fetch_snapshot()


def test_client_invalid_json(api):
    api.feeds[f"{FEED_BASE}station_status.json"] = ValueError("pas du JSON")
    with pytest.raises(DataError):
        GbfsClient(DEFAULT_GBFS_URL).fetch_snapshot()


def test_client_missing_required_feed(api):
    index = copy.deepcopy(load_feed("gbfs"))
    index["data"]["en"]["feeds"] = [
        f for f in index["data"]["en"]["feeds"] if f["name"] != "station_information"
    ]
    api.feeds[DEFAULT_GBFS_URL] = index
    with pytest.raises(DataError, match="station_information"):
        GbfsClient(DEFAULT_GBFS_URL).download_static()
