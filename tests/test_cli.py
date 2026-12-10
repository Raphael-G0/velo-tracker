"""Commandes complètes (``main``) avec l'API simulée : codes de sortie et messages."""

from __future__ import annotations

import shutil

import pytest
from conftest import HISTORY_DIR

from velo.config import ConfigError, load_config, parse_config
from velo.main import main


@pytest.fixture
def initialized(velo_dirs, api):
    assert main(["init"]) == 0
    return velo_dirs


def test_init_creates_config_and_static_files(velo_dirs, api, capsys):
    assert main(["init"]) == 0
    config = load_config()
    assert config.data_folder == velo_dirs["data"]
    folder = velo_dirs["data"] / "vlille"
    assert (folder / "station_information.json").exists()
    assert (folder / "system_information.json").exists()
    out = capsys.readouterr().out
    assert "OK (5 stations)" in out


def test_init_offline_still_creates_config(velo_dirs, api, capsys):
    api.offline = True
    assert main(["init"]) == 0
    assert (velo_dirs["config"] / "config.yaml").exists()
    assert "velo refresh" in capsys.readouterr().err


def test_without_config(velo_dirs, capsys):
    assert main(["status"]) == 1
    err = capsys.readouterr().err
    assert "velo init" in err
    assert "Traceback" not in err


def test_status(initialized, capsys):
    capsys.readouterr()
    assert main(["status"]) == 0
    out = capsys.readouterr().out
    assert "en service 4 / 5" in out
    assert "hors service 1" in out


def test_network_error_is_clean(initialized, api, capsys):
    api.offline = True
    assert main(["status"]) == 1
    err = capsys.readouterr().err
    assert "Réseau indisponible" in err
    assert "Traceback" not in err


def test_station_search(initialized, capsys):
    capsys.readouterr()
    assert main(["station", "search", "rihour|jardin"]) == 0
    out = capsys.readouterr().out
    assert "Rihour" in out and "Jardin Vauban" in out


def test_alerts(initialized, capsys):
    capsys.readouterr()
    assert main(["alerts"]) == 0
    out = capsys.readouterr().out
    assert "Hors service (1)" in out
    assert "Rue Royale" in out  # vide
    assert "Rihour" in out  # pleine


def test_favorites(initialized, capsys):
    assert main(["favorites", "add", "10"]) == 0
    assert main(["favorites", "add", "424242"]) == 1
    capsys.readouterr()
    assert main(["favorites"]) == 0
    assert "Rihour" in capsys.readouterr().out
    assert main(["favorites", "remove", "10"]) == 0


def test_collect_once_then_history(initialized, capsys):
    assert main(["collect", "--once"]) == 0
    assert main(["collect", "--once"]) == 0  # données inchangées : rien de plus
    capsys.readouterr()
    assert main(["history"]) == 0
    assert "1 période, 1 relevés" in capsys.readouterr().out


def test_history_rejects_reversed_dates(initialized, capsys):
    assert main(["history", "--from", "2026-11-07", "--to", "2026-11-02"]) == 1
    assert "--from doit précéder --to." in capsys.readouterr().err


def test_query_and_no_data(initialized, capsys):
    shutil.copytree(HISTORY_DIR, initialized["data"] / "vlille" / "history", dirs_exist_ok=True)
    capsys.readouterr()
    assert (
        main(
            [
                "query",
                "--metric",
                "avg_bikes",
                "empty_rate",
                "--date",
                "2026-11-02",
                "--hours",
                "7-9",
            ]
        )
        == 0
    )
    assert "1,7" in capsys.readouterr().out

    assert main(["query", "--metric", "avg_bikes", "--date", "2026-11-02"]) == 0
    assert "interruptions" in capsys.readouterr().out

    assert main(["query", "--metric", "avg_docks", "--station", "10"]) == 0
    assert "10 Rihour" in capsys.readouterr().out

    assert main(["query", "--metric", "avg_bikes", "--date", "2026-01-01"]) == 1
    captured = capsys.readouterr()
    assert "Aucune donnée" in captured.err
    assert "Périodes disponibles" in captured.out


def test_invalid_user_values(initialized, capsys):
    assert main(["query", "--metric", "avg_bikes", "--hours", "9-7"]) == 1
    assert main(["collect", "--duration", "abc"]) == 1
    assert main(["station", "search", "("]) == 1
    assert "Traceback" not in capsys.readouterr().err


def test_config_validation_names_setting():
    with pytest.raises(ConfigError, match="collect.interval_seconds"):
        parse_config({"collect": {"interval_seconds": 30}})
    with pytest.raises(ConfigError, match="logging.level"):
        parse_config({"logging": {"level": "BAVARD"}})
    with pytest.raises(ConfigError, match="network.gbfs_url"):
        parse_config({"network": {"gbfs_url": "ftp://x"}})
    assert parse_config(None).interval_seconds == 120


def test_broken_yaml(velo_dirs, capsys):
    velo_dirs["config"].mkdir(parents=True)
    (velo_dirs["config"] / "config.yaml").write_text("collect: [", encoding="utf-8")
    assert main(["status"]) == 1
    assert "YAML incorrect" in capsys.readouterr().err


def test_station_show(initialized, capsys):
    capsys.readouterr()
    assert main(["station", "show", "10"]) == 0
    out = capsys.readouterr().out
    assert "10 Rihour" in out and "pleine" in out and "Capacité" in out
    assert main(["station", "show", "424242"]) == 1
    assert "Identifiant inconnu" in capsys.readouterr().err


def test_threshold_options_override_config(initialized, capsys):
    """Ordre de priorité : option de la commande, sinon config.yaml, sinon défaut."""
    capsys.readouterr()
    assert main(["alerts"]) == 0
    assert "Jardin Vauban" not in capsys.readouterr().out  # 3 vélos > seuil 2
    assert main(["alerts", "--low-bikes", "3"]) == 0
    assert "Jardin Vauban (3)" in capsys.readouterr().out

    assert main(["favorites", "add", "3"]) == 0
    capsys.readouterr()
    assert main(["favorites", "--low-bikes", "3"]) == 0
    assert "presque vide" in capsys.readouterr().out
    assert main(["station", "show", "3", "--low-bikes", "3"]) == 0
    assert "presque vide" in capsys.readouterr().out


def test_favorites_errors(initialized, capsys):
    assert main(["favorites", "remove", "10"]) == 1  # pas dans les favoris
    assert main(["favorites", "add", "10"]) == 0
    assert main(["favorites", "add", "10"]) == 1  # déjà en favori
    assert "déjà dans les favoris" in capsys.readouterr().err


def test_favorites_full(initialized, capsys):
    from velo.storage import NetworkStore

    store = NetworkStore(initialized["data"], "V'Lille")
    store.save_favorites([str(n) for n in range(100, 110)])
    assert main(["favorites", "add", "10"]) == 1
    assert "retirez-en un" in capsys.readouterr().err


def test_no_favorites_explains(initialized, capsys):
    capsys.readouterr()
    assert main(["favorites"]) == 0
    assert "velo favorites add" in capsys.readouterr().out


def test_web_rejects_invalid_port(initialized, capsys):
    assert main(["web", "--port", "70000"]) == 1
    assert "port" in capsys.readouterr().err
