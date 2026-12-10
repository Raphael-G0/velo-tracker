"""Historique CSV, favoris, périodes et collecte."""

from __future__ import annotations

import csv
from datetime import datetime, timedelta

from conftest import load_feed

from velo.collector import collect
from velo.config import DEFAULT_GBFS_URL
from velo.gbfs import GbfsClient, parse_snapshot
from velo.periods import detect_periods, find_period, max_gap
from velo.storage import CSV_COLUMNS, NetworkStore, slugify


def test_slugify():
    assert slugify("V'Lille") == "vlille"
    assert slugify("Vélib' Métropole") == "velibmetropole"


def test_append_and_read_back(tmp_path):
    store = NetworkStore(tmp_path, "V'Lille")
    snapshot = parse_snapshot(load_feed("station_status"))
    path = store.append_snapshot(snapshot)

    assert path.parent == tmp_path / "vlille" / "history"
    assert path.name == f"{snapshot.timestamp.date().isoformat()}.csv"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert tuple(rows[0]) == CSV_COLUMNS
    assert len(rows) == 6
    assert rows[1][0] == snapshot.timestamp.isoformat(timespec="seconds")  # ISO 8601 + décalage

    readings = list(store.iter_readings())
    assert [r.status for r in readings] == list(snapshot.statuses)
    assert store.last_timestamp() == snapshot.timestamp


def test_invalid_lines_are_skipped(history_folder, caplog):
    path = history_folder / "vlille" / "history" / "2026-11-07.csv"
    with path.open("a", encoding="utf-8", newline="") as handle:
        handle.write("2026-11-07T14:04:00+01:00,10,-1,5,true,true,true,\n")
        handle.write("pas une date,10,1,5,true,true,true,\n")
    store = NetworkStore(history_folder, "V'Lille")
    assert len(list(store.iter_readings())) == 15
    assert "2 ligne(s) invalide(s)" in caplog.text


def test_favorites_roundtrip(tmp_path):
    store = NetworkStore(tmp_path, "V'Lille")
    assert store.load_favorites() == []
    store.save_favorites(["10", "19"])
    assert store.load_favorites() == ["10", "19"]


def test_periods_from_history(history_folder):
    stamps = NetworkStore(history_folder, "V'Lille").read_timestamps()
    periods = detect_periods(stamps, max_gap(120))  # écart toléré : 6 minutes
    assert [(p.number, p.snapshots) for p in periods] == [(1, 3), (2, 2), (3, 2)]
    assert periods[0].duration == timedelta(minutes=4)
    assert find_period(periods, stamps[3]).number == 2
    assert find_period(periods, stamps[0] - timedelta(hours=1)) is None


def test_periods_gap_depends_on_interval(history_folder):
    stamps = NetworkStore(history_folder, "V'Lille").read_timestamps()
    # avec un intervalle d'une heure, l'écart de 58 minutes ne coupe plus la période
    assert len(detect_periods(stamps, max_gap(3600))) == 2


def test_collect_skips_unchanged_snapshot(tmp_path, api):
    store = NetworkStore(tmp_path, "V'Lille")
    client = GbfsClient(DEFAULT_GBFS_URL)
    assert collect(store, client, 60, once=True).recorded == 1
    assert collect(store, client, 60, once=True).recorded == 0  # même last_updated

    feed = api.feeds["https://exemple.test/gbfs/station_status.json"]
    feed["last_updated"] += 60
    assert collect(store, client, 60, once=True).recorded == 1
    assert len(store.read_timestamps()) == 2


def test_collect_loop_stops_at_deadline(tmp_path, api):
    store = NetworkStore(tmp_path, "V'Lille")
    clock = [datetime(2026, 11, 30, 10, 0).astimezone()]
    feed = api.feeds["https://exemple.test/gbfs/station_status.json"]

    def fake_sleep(seconds: float) -> None:
        clock[0] += timedelta(seconds=seconds)
        feed["last_updated"] += int(seconds)

    result = collect(
        store,
        GbfsClient(DEFAULT_GBFS_URL),
        60,
        deadline=clock[0] + timedelta(minutes=3),
        sleep=fake_sleep,
        now=lambda: clock[0],
    )
    assert result.recorded == 4  # 10:00, 10:01, 10:02, 10:03


def test_collect_survives_network_error(tmp_path, api):
    store = NetworkStore(tmp_path, "V'Lille")
    clock = [datetime(2026, 11, 30, 10, 0).astimezone()]
    calls = {"n": 0}

    def fake_sleep(seconds: float) -> None:
        clock[0] += timedelta(seconds=seconds)
        calls["n"] += 1
        api.offline = calls["n"] == 1  # coupure pendant le 2e relevé seulement

    result = collect(
        store,
        GbfsClient(DEFAULT_GBFS_URL),
        60,
        deadline=clock[0] + timedelta(minutes=2),
        sleep=fake_sleep,
        now=lambda: clock[0],
    )
    assert result.recorded == 1  # le 3e relevé a le même last_updated que le 1er
