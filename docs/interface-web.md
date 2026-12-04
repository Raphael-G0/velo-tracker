# Interface web V'Lille

## Lancement

Depuis le terminal, à la racine du dépôt :

```bash
uv run --no-editable velo init  # uniquement si velo init n'a jamais été lancé
uv run --no-editable interface_web.py
```

Ouvrir [http://127.0.0.1:8000](http://127.0.0.1:8000). Garder le terminal ouvert ;
Ctrl+C arrête le serveur. Pour relancer, seule la seconde commande est nécessaire.

- Port occupé : ajouter `--port 8001` et ouvrir [http://127.0.0.1:8001](http://127.0.0.1:8001).
- Si le fond OpenStreetMap ne charge pas, la liste et la recherche restent utilisables.
- Si le flux Ilévia est indisponible après un premier relevé, la page garde ce relevé et le signale.
- Les stations épinglées sont enregistrées dans le navigateur, séparément des favoris du terminal.

## Organisation

| Fichier ou dossier | Rôle |
|---|---|
| `interface_web.py` | point d'entrée de la carte locale |
| `src/velo/web_server.py` | serveur HTTP et route `/api/stations` |
| `web/` | page, styles, interactions et copie locale de Leaflet |
| `tests/test_web.py` | tests du serveur avec un relevé simulé |

```bash
uv run --no-editable pytest tests/test_web.py
```
