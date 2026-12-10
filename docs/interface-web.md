# Interface web V'Lille

## Lancement

```bash
velo init              # uniquement si velo init n'a jamais été lancé
velo web               # ou « uv run velo web » depuis le dépôt
```

Ouvrir [http://127.0.0.1:8000](http://127.0.0.1:8000). Garder le terminal ouvert ;
Ctrl+C arrête le serveur.

- Port occupé : `velo web --port 8001` puis ouvrir [http://127.0.0.1:8001](http://127.0.0.1:8001).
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
