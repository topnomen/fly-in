# Architecture de Fly-in

Ce document explique simplement comment le code est organisé. Les docstrings
du code sont en français et reprennent ces idées classe par classe.

## Vue d'ensemble

Le projet sépare quatre couches :

```text
fichier texte
     │
     ▼
  Parser ──────────────▶ Graph (zones + connexions)
     │                         │
     │                         ├──▶ Pathfinder (Dijkstra)
     │                         │        │
     │                         │        ▼
     │                         │    RouteAllocator (répartition)
     │                         │        │
     ▼                         ▼        ▼
  Application ───────────▶ Simulation ──▶ Scheduler
                                   │          │
                                   │          └── ReservationTable
                                   ├──▶ OutputWriter (sortie obligatoire)
                                   └──▶ Visualizer
                                          ├── TerminalVisualizer
                                          ├── PygameVisualizer
                                          └── RaylibVisualizer
```

- **Models** : objets stables (zone, connexion, graphe, route).
- **Parser** : transforme le texte en objets et refuse les cartes invalides.
- **Pathfinding** : choisit les chemins et répartit les drones.
- **Simulation** : avance tour par tour, applique les capacités.
- **Output** : écrit `D1-A`, `D1-B-C`, etc.
- **Visualization** : affiche soit une fenêtre Pygame/Raylib, soit un tableau
  de bord ANSI, sans polluer stdout.

## Rôle des classes

| Classe | Rôle simple |
|---|---|
| `Zone` | Une zone : nom, position, type, capacité. |
| `Connection` | Un lien bidirectionnel entre deux zones. |
| `Graph` | La carte complète et l'index des voisins. |
| `Route` | Une suite de zones et son coût. |
| `Drone` | Un drone : position, état, itinéraire, attente. |
| `Move` | Un mouvement affichable. |
| `TurnRecord` | Tous les mouvements d'un tour. |
| `Parser` | Lit et valide le fichier. |
| `DijkstraStrategy` | Calcule le meilleur chemin. |
| `Pathfinder` | Façade + cache + routes alternatives. |
| `RouteAllocator` | Répartit les drones sur plusieurs routes. |
| `Scheduler` | Décide qui bouge à chaque tour. |
| `ReservationTable` | Compte les places et les liens pendant un tour. |
| `Simulation` | Orchestre la boucle de tours. |
| `TerminalVisualizer` | Affiche le tableau de bord ANSI. |
| `PygameVisualizer` | Ouvre une fenêtre Pygame et anime les drones. |
| `RaylibVisualizer` | Ouvre une fenêtre Raylib et anime les drones. |
| `ScreenLayout` | Projette les coordonnées de la carte vers l'écran. |
| `DroneTransition` | Interpole la position d'un drone pendant un tour. |
| `OutputWriter` | Écrit la sortie obligatoire. |
| `Application` | Assemble tout et gère les erreurs. |

## Un tour, étape par étape

1. **Arrivées** : les drones en vol qui arrivent ce tour sont placés dans leur
   zone. Ils ne peuvent pas repartir dans le même tour.
2. **Occupation** : on compte les drones par zone et les drones en vol.
3. **Planification** : le scheduler trie les drones (les plus proches de
   l'arrivée d'abord) et tente les mouvements.
4. **Application** : les mouvements acceptés sont appliqués simultanément.
5. **Livraison** : les drones dans la zone d'arrivée sont marqués livrés.
6. **Sortie** : on écrit la ligne du tour, on met à jour les statistiques.

## Règles de capacité

- Une zone accepte `max_drones` drones (1 par défaut).
- Le départ et l'arrivée sont infinis.
- Un lien accepte `max_link_capacity` traversées simultanées (1 par défaut).
- Deux traversées opposées comptent pour deux.
- Les départs libèrent la place dans le même tour.
- Un transit `restricted` réserve une place dans la destination pour le tour
  suivant.

## Animation graphique

Les deux backends graphiques partagent `ScreenLayout`, `GuiColors` et
`DroneTransition` :

1. au début du tour, chaque drone a une position de départ ;
2. le `TurnRecord` indique son mouvement (`MOVE`, `TRANSIT` ou `ARRIVE`) ;
3. la position est interpolée pendant `--turn-delay` secondes ;
4. un transit `restricted` va d'abord au milieu de la connexion, puis à la
   zone d'arrivée au tour suivant.

Pygame et Raylib ne sont importés que si `--gui` les sélectionne. Si aucune
fenêtre ne peut s'ouvrir, `--gui auto` bascule sur le tableau de bord terminal.

## Lancer avec uv

```bash
uv sync --extra gui --extra dev
uv run --extra gui fly-in data/maps/medium/priority.txt --gui pygame
uv run --extra gui fly-in data/maps/medium/priority.txt --gui raylib
```

Le Makefile enveloppe ces commandes et force `.venv` et `.uv-cache` dans le
projet :

```bash
make run
make run-pygame
make run-raylib
make run-terminal
```

## Pourquoi un scheduler glouton ?

Trouver le planning optimal est un problème difficile (proche d'un flow
multi-agents). Le projet utilise une heuristique simple et rapide :

- traiter d'abord les drones proches de l'arrivée ;
- accepter un mouvement seulement si toutes les capacités sont respectées ;
- réserver les arrivées `restricted` ;
- détecter les blocages.

C'est suffisant pour les cartes fournies et facile à expliquer en review.
Les pistes d'amélioration sont dans le README.

## Modifier le projet

- **Nouveau type de zone** : ajouter une valeur dans `ZoneType`, puis adapter
  `Zone.entry_cost` et éventuellement le visualiseur.
- **Nouvelle politique de priorité** : ajouter une valeur dans
  `SimulationConfig.priority_policy` et une branche dans
  `Scheduler._priority_key`.
- **Nouveau visualiseur** : implémenter `Visualizer` (ou hériter de
  `PygameVisualizer`/`RaylibVisualizer`) et l'injecter dans `Application`.
- **Nouvel algorithme de pathfinding** : implémenter `PathfindingStrategy`
  et le passer à `Pathfinder`.
