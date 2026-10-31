*This project has been created as part of the 42 curriculum by <login>.*

# Fly-in

Fly-in is a drone routing simulator written in Python. Drones start on a
`start_hub`, travel through connected zones, and must all reach the `end_hub`
in as few turns as possible. Zone capacities, link capacities and
`restricted` transits are respected.

The code is written for beginners:

- no graph library;
- no `argparse` — arguments are read with `sys.argv`;
- only one small module per job;
- **pydantic** validates map fields and drone asset configuration;
- French docstrings in the code;
- a package `src` so `uv run python3 -m src ...` works.

## Only two arguments

The program accepts exactly what the subject needs:

```text
python3 -m src <carte> [--gui pygame|raylib]
```

- `<carte>`: the map file (required);
- `--gui pygame` or `--gui raylib`: graphics backend (optional, Pygame by
  default).

There is no option for speed, window size, output file, etc. These settings
are fixed in `src/flyin/main.py`.

## Install with uv

Requirements: Python 3.10+ and [uv](https://docs.astral.sh/uv/).

```bash
make install            # uv sync --extra gui --extra dev
```

Or directly:

```bash
uv sync --extra gui --extra dev
```

The core simulator uses pydantic for input validation. The graphical views
use Pygame or Raylib.

## Run

```bash
# Default: Pygame
make run
make run MAP=data/maps/medium/03_priority_puzzle.txt

# Choose the backend
make run-pygame MAP=data/maps/easy/01_linear_path.txt
make run-raylib MAP=data/maps/easy/01_linear_path.txt

# Challenger shortcut
make run-challenger
```

Direct commands with the `src` package:

```bash
uv run python3 -m src data/maps/easy/01_linear_path.txt
uv run python3 -m src data/maps/easy/01_linear_path.txt --gui pygame
uv run python3 -m src data/maps/challenger/01_the_impossible_dream.txt --gui raylib
```

If `uv` uses a read-only cache in your shell, use the project paths:

```bash
UV_CACHE_DIR=.uv-cache UV_PROJECT_ENVIRONMENT=.venv \
    uv run python3 -m src data/maps/easy/01_linear_path.txt
```

The Makefile does this automatically.

If no graphical window can be opened, the terminal dashboard is used. Close a
graphical window with `ESC`; `SPACE` pauses.

## Fixed settings

These values are constants in `src/flyin/main.py`, not command-line options:

| Setting | Value |
|---|---|
| window size | 1800 x 950 |
| animation duration per turn | 0.55 s |
| restricted link occupancy | 1 turn |
| scheduler policy | drain (closest to goal first) |
| maximum turns | 500 |
| deadlock stall limit | 30 turns |

## Project structure

```text
.
├── Makefile
├── README.md
├── pyproject.toml
├── uv.lock
├── uv.toml
├── .flake8
├── .gitignore
├── main.py                  # optional root shim
├── src/
│   ├── __init__.py          # makes "src" a package
│   ├── __main__.py          # python3 -m src
│   └── flyin/
│       ├── main.py          # sys.argv, Application, GUI choice
│       ├── models.py        # Zone, Connection, Graph, Route, Drone
│       ├── parser.py        # map parser
│       ├── pathfinding.py   # Dijkstra + route allocation
│       ├── simulation.py    # Scheduler, Simulation, Stats
│       ├── output.py        # D1-zone output
│       ├── errors.py        # exceptions
│       └── visualization/
│           ├── base.py
│           ├── terminal.py
│           ├── gui_common.py
│           ├── pygame_view.py
│           └── raylib_view.py
├── assets/drones/
│   ├── assets.json          # default image / per-drone images
│   ├── default.png
│   └── README.md
├── data/maps/
│   ├── easy/
│   ├── medium/
│   ├── hard/
│   └── challenger/
├── tests/test_flyin.py
├── tools/benchmark.py
└── docs/
    ├── ARCHITECTURE.md
    ├── GUIDE.md               # beginner guide + Python 0-9 notions
    ├── pygame_preview.png
    ├── raylib_preview.png
    └── challenger_pygame_preview.png
```

## Reading order for a beginner

1. `models.py` — what a zone, a connection, a graph and a drone are.
2. `parser.py` — how a text file becomes a graph.
3. `pathfinding.py` — Dijkstra and the route round-robin.
4. `simulation.py` — the turn loop and capacity checks.
5. `main.py` — `sys.argv`, the application, GUI choice.
6. `visualization/` — only if you want to change the display.

## Algorithm

### Dijkstra

Each edge costs the entry cost of its destination:

```text
normal = 1, priority = 1, restricted = 2, blocked = forbidden
```

The heap key is `(cost, -priority)`: minimum cost first, then the path with
more `priority` zones. Complexity: `O((V + E) log V)`.

### A few routes, then round-robin

The pathfinder computes up to six short routes, penalising edges already
used, and keeps only routes at most one turn longer than the best one. The
allocator assigns routes in turn:

```text
D1 -> route 1
D2 -> route 2
D3 -> route 3
D4 -> route 1
...
```

This gives **44 turns** on the challenger map, below the reference record of
45.

### One turn

1. drones in flight arrive;
2. active drones are sorted by remaining cost (closest to the goal first);
3. each drone tries to move, checking link capacity, zone capacity and
   future `restricted` reservations;
4. accepted moves are applied simultaneously;
5. drones on the end zone are delivered.

A `restricted` move reserves a place in the destination for the next turn.
The drone cannot wait on the connection.

## Graphical visualisation

`make run` opens Pygame by default. `--gui raylib` chooses Raylib. If the
chosen backend is unavailable, the program tries the other one and falls back
to the terminal dashboard.

Both graphical backends show:

- zones and connections with colours;
- drones moving point to point every turn;
- `restricted` drones going to the middle of the connection, then to the
  destination;
- capacities, occupancy, turn, delivered count, in-flight count;
- `SPACE` to pause, `ESC` to quit.

The 1800x950 window keeps the challenger map readable. Wide maps use separate
x/y scaling, and zone names are shortened:

```text
maze_loop1 -> ml1
gate_hell1 -> gh1
conv_restricted1 -> cr1
```

The terminal dashboard keeps full names.

### Drone assets

Images are optional. Put them in `assets/drones/`:

```text
assets/drones/default.png       # one image for all drones
assets/drones/drone_1.png       # image for D1
assets/drones/drone_2.png       # image for D2
```

Or edit `assets/drones/assets.json`:

```json
{
  "default": "default.png",
  "drones": {"1": "red.png", "2": "blue.png"}
}
```

PNG, transparent background, square image (64x64 or 128x128 recommended). If
an image is missing, the simulator draws a coloured circle. Full details are
in `assets/drones/README.md`.

### Pygame preview

![Pygame preview](docs/pygame_preview.png)

### Raylib preview

![Raylib preview](docs/raylib_preview.png)

### Challenger preview (25 drones, 44 turns)

![Challenger preview](docs/challenger_pygame_preview.png)

## Mandatory output example

Input `data/maps/easy/01_linear_path.txt`:

```text
nb_drones: 2
start_hub: start 0 0
hub: waypoint1 1 0
hub: waypoint2 2 0
end_hub: goal 3 0
connection: start-waypoint1
connection: waypoint1-waypoint2
connection: waypoint2-goal
```

Output:

```text
D1-waypoint1
D1-waypoint2 D2-waypoint1
D1-goal D2-waypoint2
D2-goal
```

A turn without movement writes an empty line. Waiting drones are not listed.

## Performance

| Map | Drones | Turns | Target |
|---|---:|---:|---:|
| `easy/01_linear_path.txt` | 2 | 4 | ≤ 6 |
| `easy/02_simple_fork.txt` | 4 | 4 | ≤ 8 |
| `easy/03_basic_capacity.txt` | 4 | 4 | ≤ 6 |
| `medium/01_dead_end_trap.txt` | 5 | 8 | ≤ 12 |
| `medium/02_circular_loop.txt` | 6 | 15 | ≤ 15 |
| `medium/03_priority_puzzle.txt` | 5 | 7 | ≤ 12 |
| `hard/01_maze_nightmare.txt` | 8 | 13 | ≤ 30 |
| `hard/02_capacity_hell.txt` | 12 | 16 | ≤ 35 |
| `hard/03_ultimate_challenge.txt` | 15 | 27 | ≤ 45 |
| `challenger/01_the_impossible_dream.txt` | 25 | **44** | < 45 |

```bash
make bench
```

## Tests and lint

```bash
make test       # 17 unittest tests
make lint       # flake8 + mypy
make lint-strict
```

## Beginner guide

A French guide explains the reading order, the Python 0-9 notions used, the
pydantic models and the drone assets:

[`docs/GUIDE.md`](docs/GUIDE.md)

## Resources

- Python: <https://docs.python.org/3/>
- Dijkstra: <https://en.wikipedia.org/wiki/Dijkstra%27s_algorithm>
- uv: <https://docs.astral.sh/uv/>
- Pygame: <https://www.pygame.org/docs/>
- Raylib: <https://www.raylib.com/>
- pydantic: <https://docs.pydantic.dev/>
- mypy: <https://mypy.readthedocs.io/>
- flake8: <https://flake8.pycqa.org/>
- 42 Fly-in subject (version 1.6)

## AI usage

AI was used to discuss the architecture, review the rules, simplify the code,
design the graphical views, and propose tests. The code was run and tested.

## Limitations

- The scheduler is greedy, not optimal.
- Graphical views need a display server; otherwise the terminal dashboard is
  used.
- Raylib may print OpenGL diagnostics on `stderr`; the mandatory `stdout`
  stays clean.
