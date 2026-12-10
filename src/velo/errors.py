"""Erreurs prévues : ``main`` les affiche sans trace et rend un code non nul."""


class VeloError(Exception):
    """Erreur dont le message est destiné à l'utilisateur."""


class ConfigError(VeloError):
    """Configuration absente ou invalide."""


class NetworkError(VeloError):
    """Réseau (internet) indisponible ou réponse HTTP en erreur."""


class DataError(VeloError):
    """Données reçues ou stockées invalides ou absentes."""


class NoDataError(VeloError):
    """Aucune donnée pour la sélection demandée."""
