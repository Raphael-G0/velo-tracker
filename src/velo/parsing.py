"""Lecture des valeurs saisies par l'utilisateur (dates, durées, jours, heures)."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

from velo.errors import VeloError

_DAY_ALIASES: dict[int, tuple[str, ...]] = {
    0: ("lun", "lundi", "mon", "monday"),
    1: ("mar", "mardi", "tue", "tuesday"),
    2: ("mer", "mercredi", "wed", "wednesday"),
    3: ("jeu", "jeudi", "thu", "thursday"),
    4: ("ven", "vendredi", "fri", "friday"),
    5: ("sam", "samedi", "sat", "saturday"),
    6: ("dim", "dimanche", "sun", "sunday"),
}
DAY_LOOKUP = {alias: day for day, aliases in _DAY_ALIASES.items() for alias in aliases}
WEEKDAYS = frozenset({0, 1, 2, 3, 4})
WEEKEND = frozenset({5, 6})
DAY_NAMES = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def parse_date(text: str) -> date:
    """Lit une date ``AAAA-MM-JJ``."""
    try:
        return datetime.strptime(text.strip(), "%Y-%m-%d").date()
    except ValueError:
        raise VeloError(f"Date invalide : {text!r} (format attendu : AAAA-MM-JJ).") from None


def parse_datetime(text: str, end_of_day: bool = False) -> datetime:
    """Lit ``AAAA-MM-JJ`` ou ``AAAA-MM-JJ HH:MM`` (heure locale).

    Sans heure, on obtient le début de la journée, ou sa fin avec ``end_of_day``.
    """
    text = text.strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(text, fmt).astimezone()
        except ValueError:
            continue
    try:
        day = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise VeloError(
            f"Date invalide : {text!r} (formats attendus : AAAA-MM-JJ ou « AAAA-MM-JJ HH:MM »)."
        ) from None
    moment = time.max if end_of_day else time.min
    return datetime.combine(day, moment).astimezone()


_DURATION = re.compile(r"^(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$", re.IGNORECASE)


def parse_duration(text: str) -> timedelta:
    """Lit une durée comme ``3h``, ``90m``, ``1h30m`` ou ``45s``."""
    match = _DURATION.match(text.strip())
    if not text.strip() or match is None or not any(match.groups()):
        raise VeloError(f"Durée invalide : {text!r} (exemples : 3h, 90m, 1h30m, 45s).")
    days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
    duration = timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)
    if duration <= timedelta(0):
        raise VeloError(f"Durée invalide : {text!r} (elle doit être strictement positive).")
    return duration


def parse_days(tokens: list[str]) -> frozenset[int]:
    """Lit ``weekdays``, ``weekend`` ou une liste de jours (lun, mardi, sat...)."""
    days: set[int] = set()
    for token in tokens:
        for word in re.split(r"[,\s]+", token.strip().lower()):
            if not word:
                continue
            if word == "weekdays":
                days |= WEEKDAYS
            elif word == "weekend":
                days |= WEEKEND
            elif word in DAY_LOOKUP:
                days.add(DAY_LOOKUP[word])
            else:
                raise VeloError(
                    f"Jour inconnu : {word!r} (utilisez weekdays, weekend ou des noms "
                    "de jours comme lun, mardi, sat)."
                )
    if not days:
        raise VeloError("Aucun jour indiqué pour --days.")
    return frozenset(days)


_HOURS = re.compile(r"^(\d{1,2})h?-(\d{1,2})h?$")


def parse_hours(text: str) -> tuple[int, int]:
    """Lit une plage horaire ``7-9`` : relevés de 7h00 inclus à 9h00 exclu."""
    match = _HOURS.match(text.strip().lower())
    if match is None:
        raise VeloError(f"Plage horaire invalide : {text!r} (exemple : 7-9).")
    start, end = int(match.group(1)), int(match.group(2))
    if not 0 <= start < end <= 24:
        raise VeloError(
            f"Plage horaire invalide : {text!r} (début < fin, entre 0 et 24)."
        )
    return start, end