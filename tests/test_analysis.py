"""Calculs temps réel : résumé, alertes, étiquettes, recherche."""

from __future__ import annotations

import pytest

from velo.analysis import compute_alerts, search_stations, station_label, summarize
from velo.errors import VeloError
from velo.models import Station, StationStatus


def status(sid: str, bikes: int, docks: int, in_service: bool = True) -> StationStatus:
    return StationStatus(sid, bikes, docks, True, in_service, in_service)


STATUSES = [
    status("1", 10, 10),
    status("2", 0, 20),  # vide
    status("3", 20, 0),  # pleine
    status("4", 1, 15),  # presque vide
    status("5", 0, 0, in_service=False),  # hors service : jamais vide ni pleine en plus
]


def test_summary():
    summary = summarize(STATUSES)
    assert (summary.total, summary.in_service, summary.out_of_service) == (5, 4, 1)
    assert (summary.empty, summary.full) == (1, 1)
    assert (summary.bikes, summary.docks) == (31, 45)
    assert summary.fill_rate == pytest.approx(31 / 76)


def test_summary_without_capacity():
    assert summarize([status("1", 0, 0, in_service=False)]).fill_rate is None


def test_alerts():
    alerts = compute_alerts(STATUSES, low_bikes=2, low_docks=2)
    assert [s.station_id for s in alerts.out_of_service] == ["5"]
    assert [s.station_id for s in alerts.empty] == ["2", "4"]  # les plus vides d'abord
    assert [s.station_id for s in alerts.full] == ["3"]


def test_labels():
    labels = [station_label(s, 2, 2) for s in STATUSES]
    assert labels == ["", "vide", "pleine", "presque vide", "hors service"]


STATIONS = [
    Station("1", "Solférino"),
    Station("2", "Gare Lille Flandres"),
    Station("3", "République Beaux Arts"),
    Station("4", "Lille Grand Palais"),
]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("solferino", ["1"]),  # sans accent
        ("RÉPUBLIQUE", ["3"]),  # casse et accent
        ("gare|palais", ["2", "4"]),  # expression régulière
        ("^lille", ["4"]),
        ("zzz", []),
    ],
)
def test_search(text, expected):
    assert [s.station_id for s in search_stations(STATIONS, text)] == expected


def test_search_invalid_regex():
    with pytest.raises(VeloError, match="Expression régulière invalide"):
        search_stations(STATIONS, "(")
