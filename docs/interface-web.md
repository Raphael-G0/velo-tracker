# Interface web V'Lille

## Lancement

Voir [Lancer la carte dans VS Code](../README.md#lancer-la-carte-dans-vs-code).
Le serveur écoute uniquement sur cet ordinateur.

- La page demande un relevé toutes les 60 secondes par défaut
  (`dashboard.refresh_seconds`). Après un clic sur ↻, le serveur peut réutiliser
  un relevé reçu dans les 30 dernières secondes.
- Port occupé : `uv run --no-editable velo web --port 8001` puis ouvrir [http://127.0.0.1:8001](http://127.0.0.1:8001).
- Si le fond OpenStreetMap ne charge pas, la liste et la recherche restent utilisables.
- Si le flux Ilévia est indisponible après un premier relevé, la page garde ce relevé et le signale.
- Les stations épinglées sont les favoris de `velo favorites` (10 au maximum). Les favoris
  enregistrés par une ancienne version dans le navigateur sont importés au premier chargement.

## Organisation

| Fichier ou dossier | Rôle |
|---|---|
| `src/velo/web_server.py` | serveur HTTP, routes `/api/stations` et `/api/favorites/<id>` |
| `src/velo/web/` | page, styles, interactions et copie locale de Leaflet (installés avec le paquet) |
| `tests/test_web.py` | tests du serveur avec un relevé simulé |

```bash
uv run pytest tests/test_web.py
```
