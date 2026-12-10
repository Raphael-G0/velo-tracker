"""Configuration du module ``logging`` : console et fichier de log."""

from __future__ import annotations

import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOGGER_NAME = "velo"
LOG_FILE_NAME = "velo.log"

_LABELS = {
    logging.DEBUG: "Debug",
    logging.WARNING: "Avertissement",
    logging.ERROR: "Erreur",
    logging.CRITICAL: "Erreur",
}

_console_handler: logging.Handler | None = None


class _ConsoleFormatter(logging.Formatter):
    """Messages lisibles : « Avertissement : ... », « Erreur : ... »."""

    def format(self, record: logging.LogRecord) -> str:
        """Préfixe le message par son niveau en français (sauf pour INFO)."""
        message = record.getMessage()
        label = _LABELS.get(record.levelno)
        return f"{label} : {message}" if label else message


def setup_logging(level: str = "INFO", log_file: Path | None = None) -> None:
    """(Re)configure le logger de l'outil : console (stderr) et fichier tournant."""
    global _console_handler
    logger = logging.getLogger(LOGGER_NAME)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    numeric_level = logging.getLevelName(level.upper())
    if not isinstance(numeric_level, int):
        numeric_level = logging.INFO

    console = logging.StreamHandler(sys.stderr)
    console.setLevel(numeric_level)
    console.setFormatter(_ConsoleFormatter())
    logger.addHandler(console)
    _console_handler = console

    if log_file is not None:
        try:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                log_file, maxBytes=1_000_000, backupCount=3, encoding="utf-8", delay=True
            )
        except OSError as exc:
            logger.warning("Fichier de log inutilisable (%s) : %s", log_file, exc)
        else:
            file_handler.setLevel(numeric_level)
            file_handler.setFormatter(
                logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
            )
            logger.addHandler(file_handler)


@contextmanager
def quiet_console() -> Iterator[None]:
    """Coupe temporairement la console (utile quand un affichage occupe l'écran)."""
    handler = _console_handler
    if handler is None:
        yield
        return
    previous = handler.level
    handler.setLevel(logging.CRITICAL + 1)
    try:
        yield
    finally:
        handler.setLevel(previous)
