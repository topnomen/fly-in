# Architecture de Fly-in

Ce document explique le code simplement. Les docstrings du code sont aussi en
français.

## Les fichiers, dans l'ordre de lecture

```text
src/flyin/
├── models.py        les objets : Zone, Connection, Graph, Route, Drone
├── parser.py        le texte -> un Graph
├── pathfinding.py   Dijkstra + répartition des drones
├── simulation.py    la boucle des tours et les capacités
├── output.py        la sortie obligatoire D1-zone
├── main.py          sys.argv + Application + choix de la GUI
└── visualization/
    ├── base.py      Visualizer, NullVisualizer, CompositeVisualizer
    ├── terminal.py  tableau de bord ANSI
    ├── gui_common.py projection, couleurs, animation
    ├── pygame_view.py fenêtre Pygame
    └── raylib_view.py fenêtre Raylib
```

## Le trajet d'une carte

```text
fichier texte
     │
     ▼
  Parser ──────────────▶ Graph
     │                     │
     │                     ▼
     │                 Pathfinder ──▶ routes
     │                     │
     │                     ▼
     │              RouteAllocator (tourniquet)
     │                     │
     ▼                     ▼
  Application ───────▶ Simulation ──▶ Scheduler
                                   ├──▶ Output
                                   └──▶ Visualizer
```

## Les classes importantes

| Classe | Rôle |
|---|---|
| `Zone` | nom, position, type, capacité, coût d'entrée |
| `Connection` | lien bidirectionnel et capacité |
| `Graph` | zones, liens, voisins, départ et arrivée |
| `Route` | suite de zones et coût |
| `Drone` | position, état, itinéraire |
| `Parser` | lit et valide la carte |
| `Pathfinder` | Dijkstra et routes alternatives |
| `RouteAllocator` | distribue les routes en tourniquet |
| `Scheduler` | choisit les mouvements d'un tour |
| `Simulation` | applique les mouvements et livre les drones |
| `Output` | écrit `D1-zone` ou `D1-connexion` |
| `TerminalVisualizer` | tableau de bord texte |
| `PygameVisualizer` | fenêtre Pygame animée |
| `RaylibVisualizer` | fenêtre Raylib animée |

## Un tour

1. Les drones en vol arrivent dans leur zone.
2. On compte les drones dans chaque zone.
3. Le scheduler trie les drones : les plus proches du but d'abord.
4. Chaque drone tente son mouvement.
   - Mouvement normal : coût 1.
   - `restricted` : départ sur le lien, arrivée au tour suivant.
   - Zone pleine ou lien plein : le drone attend.
5. Les mouvements acceptés sont appliqués ensemble.
6. Les drones dans la zone d'arrivée sont livrés.

## Règles de capacité

- Une zone accepte `max_drones` drones (1 par défaut).
- Le départ et l'arrivée sont infinis.
- Un lien accepte `max_link_capacity` traversées (1 par défaut).
- Deux sens opposés comptent pour deux.
- Les départs libèrent la place dans le même tour.
- Un transit `restricted` réserve une place pour son arrivée.

## Pourquoi un tourniquet pour les routes ?

Tous les drones ne doivent pas prendre le même chemin, sinon ils font la
queue. On calcule quelques routes courtes (au plus un tour de plus que la
meilleure), puis :

```text
D1 -> route 1
D2 -> route 2
D3 -> route 3
D4 -> route 1
...
```

C'est très simple, et cela donne 44 tours sur la carte challenger, sous le
record de 45.

## La carte challenger

La carte challenger est très large (x de 0 à 23, y de -2 à 2) et contient
beaucoup de zones. Pour qu'elle ne soit pas un simple ruban :

- la fenêtre par défaut est 1800x950 ;
- les axes x et y sont étirés séparément pour les cartes très larges ;
- les noms sont abrégés : `maze_loop1` devient `ml1` ;
- le tableau de bord terminal garde les noms complets.

## `sys.argv` au lieu d'argparse

`main.py` lit les arguments avec `sys.argv` :

```text
fly-in <carte> --gui pygame --turn-delay 0.3
```

Le parser accepte aussi `-` pour lire la carte sur `sys.stdin` :

```bash
cat map.txt | fly-in - --gui none
```

## Modifier le projet

- **Nouveau type de zone** : ajouter une valeur dans `ZoneType` et adapter
  `Zone.entry_cost`.
- **Nouvelle priorité** : ajouter une politique dans `Scheduler._priority`.
- **Nouveau visualiseur** : implémenter `Visualizer` et l'injecter dans
  `Application`.
- **Nouvel algorithme de chemin** : modifier `Pathfinder.shortest`.
