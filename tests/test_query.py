"""Analyse de l'historique, sur les CSV préparés à la main dans tests/data/history/."""

from __future__ import annotations

from datetime import date

import pytest

from velo.errors import NoDataError, VeloError
from velo.parsing import parse_days, parse_duration, parse_hours
from velo.periods import detect_periods, max_gap
from velo.query import Selection, run_query
from velo.storage import NetworkStore

ALL = ("avg_bikes", "avg_docks", "empty_rate", "full_rate")


@pytest.fixture
def store(history_folder):
    return NetworkStore(history_folder, "V'Lille")


@pytest.fixture
def periods(store):
    return detect_periods(store.read_timestamps(), max_gap(120))


def single(result):
    assert len(result.rows) == 1
    return result.rows[0].values


def test_morning_rush_hours_semi_open(store, periods):
    """--hours 7-9 : 7h00 inclus, 9h00 exclu, donc seulement la période 1."""
    result = run_query(store, periods, Selection(day=date(2026, 11, 2), hours=(7, 9)), ALL)
    values = single(result)
    assert values["avg_bikes"] == pytest.approx(10 / 6)
    assert values["empty_rate"] == pytest.approx(3 / 6)
    assert values["full_rate"] == 0
    assert result.snapshots == 3
    assert result.periods_used == [1]
    assert not result.interrupted


def test_out_of_service_excluded_from_rates(store, periods):
    result = run_query(store, periods, Selection(periods=(2,)), ALL)
    values = single(result)
    # 5 lignes dont 1 hors service (station 72) : moyennes sur 5, taux sur 4
    assert values["avg_bikes"] == pytest.approx((32 + 4 + 30 + 6 + 0) / 5)
    assert values["full_rate"] == pytest.approx(1 / 4)
    assert values["empty_rate"] == 0


def test_whole_day_warns_about_interruption(store, periods):
    result = run_query(store, periods, Selection(day=date(2026, 11, 2)), ("avg_bikes",))
    assert result.periods_used == [1, 2]
    assert result.interrupted


def test_weekend(store, periods):
    result = run_query(store, periods, Selection(days=parse_days(["weekend"])), ALL)
    values = single(result)
    assert values["avg_bikes"] == pytest.approx(17.5)
    assert values["full_rate"] == pytest.approx(0.5)
    assert result.periods_used == [3]


def test_group_by_weekday_and_hour(store, periods):
    by_day = run_query(store, periods, Selection(), ("avg_bikes",), by="weekday")
    assert [row.key for row in by_day.rows] == [0, 5]  # lundi, samedi
    by_hour = run_query(store, periods, Selection(), ("avg_bikes",), by="hour")
    assert [row.key for row in by_hour.rows] == [7, 8, 9, 14]
    assert [row.snapshots for row in by_hour.rows] == [1, 2, 2, 2]


def test_group_by_station_sorted_and_top(store, periods):
    result = run_query(store, periods, Selection(), ("full_rate",), by="station", top=1)
    assert [row.key for row in result.rows] == ["19"]  # pleine 2 fois sur 7
    assert result.rows[0].values["full_rate"] == pytest.approx(2 / 7)


def test_single_station(store, periods):
    result = run_query(store, periods, Selection(station_id="72"), ALL)
    values = single(result)
    assert values["avg_bikes"] == 0
    assert values["empty_rate"] is None  # jamais en service : taux non défini
    assert result.station_id == "72"


def test_no_data(store, periods):
    with pytest.raises(NoDataError):
        run_query(store, periods, Selection(day=date(2026, 1, 1)), ALL)


def test_unknown_period(store, periods):
    with pytest.raises(VeloError, match="Période inconnue"):
        run_query(store, periods, Selection(periods=(9,)), ALL)


@pytest.mark.parametrize("text", ["9-7", "7", "25-26", "a-b"])
def test_invalid_hours(text):
    with pytest.raises(VeloError):
        parse_hours(text)


def test_days_and_duration():
    assert parse_days(["lun,mardi", "sat"]) == {0, 1, 5}
    assert parse_duration("1h30m").total_seconds() == 5400
    with pytest.raises(VeloError):
        parse_days(["blabla"])
    with pytest.raises(VeloError):
        parse_duration("0m")
