# Guide pour débutant

Ce document explique où lire le code, dans quel ordre, et où se trouvent les
notions des modules Python 0 à 9 de 42.

## 1. Lancer le projet

```bash
make install
make run
make run MAP=data/maps/medium/03_priority_puzzle.txt
make run-pygame MAP=data/maps/easy/01_linear_path.txt
make run-raylib MAP=data/maps/easy/01_linear_path.txt
make run-challenger
```

Avec `uv` et le paquet `src` :

```bash
uv run python3 -m src data/maps/easy/01_linear_path.txt
uv run python3 -m src data/maps/easy/01_linear_path.txt --gui raylib
```

Il n'y a que deux arguments :

```text
python3 -m src <carte> [--gui pygame|raylib]
```

## 2. Ordre de lecture

1. `src/flyin/models.py`
   - `Zone`, `Connection`, `Graph`, `Route`, `Drone`, `Move`.
2. `src/flyin/parser.py`
   - lit le fichier ;
   - valide avec **pydantic** (`ZoneInput`, `ConnectionInput`) ;
   - construit le `Graph`.
3. `src/flyin/pathfinding.py`
   - Dijkstra ;
   - routes alternatives ;
   - tourniquet avec `itertools.cycle`.
4. `src/flyin/simulation.py`
   - `Scheduler` ;
   - `Simulation` ;
   - `Stats`.
5. `src/flyin/main.py`
   - `sys.argv` ;
   - assemblage ;
   - choix Pygame/Raylib.
6. `src/flyin/visualization/`
   - `terminal.py` : tableau de bord ;
   - `gui_common.py` : projection et animation ;
   - `pygame_view.py` / `raylib_view.py` : fenêtres ;
   - `assets.py` : images de drones.

## 3. Notions des modules Python 0 à 9

| Notion | Où |
|---|---|
| `sys.argv`, entrée/sortie | `main.py`, `output.py` |
| variables, fonctions, boucles | tous les modules |
| classes et objets | `models.py`, `simulation.py` |
| `dataclasses` | `models.py`, `simulation.py` |
| héritage et `abc` | `visualization/base.py` |
| exceptions | `errors.py`, `parser.py` |
| fichiers et `pathlib` | `parser.py`, `assets.py` |
| `re` | `parser.py` |
| `collections.deque` | `models.py` (BFS) |
| `heapq` | `pathfinding.py` (Dijkstra) |
| `itertools.cycle` | `pathfinding.py` (tourniquet) |
| `json` | `visualization/assets.py` |
| `typing` | tous les modules |
| `unittest` | `tests/test_flyin.py` |
| `time` | `simulation.py`, visualiseurs |
| pydantic | `parser.py`, `visualization/assets.py` |

## 4. Pydantic

Pydantic sert à valider les données d'entrée :

- `ZoneInput` : nom, coordonnées, type, couleur, capacité ;
- `ConnectionInput` : noms, capacité, auto-boucle ;
- `CountInput` : nombre de drones positif ;
- `AssetConfig` : configuration JSON des images.

Le parser garde les numéros de ligne : si pydantic refuse une valeur, le
message devient une `ParseError` avec le fichier et la ligne.

## 5. Assets de drones

Dossier :

```text
assets/drones/
├── assets.json
├── default.png
└── README.md
```

### Méthode simple

Remplace `assets/drones/default.png` par ton image PNG transparente.

### Méthode par drone

Ajoute :

```text
assets/drones/drone_1.png
assets/drones/drone_2.png
...
```

`drone_1.png` est utilisé pour `D1`, etc.

### Méthode JSON

Modifie `assets.json` :

```json
{
  "default": "default.png",
  "drones": {
    "1": "rouge.png",
    "2": "bleu.png"
  }
}
```

Les chemins sont relatifs à `assets/drones`. Une image manquante ou invalide
fait revenir au cercle coloré.

Format conseillé : PNG carré 64x64 ou 128x128, fond transparent, drone centré.

## 6. Comment modifier

- **Nouveau type de zone** : `ZoneType` dans `models.py`, puis
  `Zone.entry_cost`.
- **Nouvelle priorité** : `Scheduler._priority` dans `simulation.py`.
- **Nouvel algo de chemin** : `Pathfinder.shortest` dans `pathfinding.py`.
- **Nouvelle image** : `assets/drones/` sans toucher au code.
- **Nouvelle GUI** : implémenter `Visualizer` et l'ajouter dans `main.py`.
