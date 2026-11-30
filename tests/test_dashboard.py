"""Tableau de bord : rendu, troncature des alertes et coupure réseau."""

from __future__ import annotations

import io
from datetime import datetime, timedelta

from conftest import load_feed
from rich.console import Console

from velo.dashboard import DashboardState, run_dashboard
from velo.errors import NetworkError
from velo.gbfs import parse_snapshot, parse_stations
from velo.models import Snapshot, StationStatus


def make_state(fetch) -> DashboardState:
    stations = {s.station_id: s for s in parse_stations(load_feed("station_information"))}
    return DashboardState("V'Lille", stations, ["10"], 2, 2, fetch, 60)


def text_of(renderable) -> str:
    console = Console(width=120, record=True, file=io.StringIO())
    console.print(renderable)
    return console.export_text()


def test_render_and_network_error_keeps_last_data():
    snapshot = parse_snapshot(load_feed("station_status"))
    answers: list = [snapshot, NetworkError("Réseau indisponible (test)")]
    state = make_state(lambda: _answer(answers))
    now = datetime(2026, 11, 30, 17, 45).astimezone()

    state.refresh(now)
    screen = text_of(state.render(now))
    assert "Rihour" in screen and "Hors service (1)" in screen

    state.refresh(now + timedelta(seconds=60))
    screen = text_of(state.render(now + timedelta(seconds=60)))
    assert "Erreur réseau" in screen
    assert "Rihour" in screen  # anciennes données toujours affichées


def test_alerts_are_truncated():
    many = tuple(StationStatus(str(i), 0, 10, True, True, True) for i in range(30))
    snapshot = Snapshot(datetime(2026, 11, 30, 17, 45).astimezone(), many)
    state = make_state(lambda: snapshot)
    now = snapshot.timestamp
    state.refresh(now)
    screen = text_of(state.render(now))
    assert "Vide ou presque (30)" in screen
    assert "et 22 autres" in screen


def test_run_dashboard_ticks():
    snapshot = parse_snapshot(load_feed("station_status"))
    state = make_state(lambda: snapshot)
    clock = [datetime(2026, 11, 30, 17, 45).astimezone()]
    state.refresh(clock[0])

    def fake_sleep(seconds: float) -> None:
        clock[0] += timedelta(seconds=seconds)

    console = Console(width=120, file=io.StringIO())
    run_dashboard(state, console, sleep=fake_sleep, now=lambda: clock[0], max_ticks=3)


def _answer(answers: list):
    value = answers.pop(0)
    if isinstance(value, Exception):
        raise value
    return value
