*This project has been created as part of the 42 curriculum by <login>.*

# Fly-in

Fly-in is a drone routing simulator written in Python. A fleet of drones
starts on a `start_hub` and must reach an `end_hub` through a network of
connected zones. Drones move simultaneously, zone and link capacities must be
respected, and the goal is to finish in as few turns as possible.

The code is intentionally simple:

- no graph library;
- no `argparse` — command-line arguments are read with `sys.argv`;
- one small module per job (models, parser, pathfinding, simulation);
- French docstrings in the code, English README.

## What the program does

- parses the map format of the subject;
- validates zones, connections, capacities and metadata;
- finds short paths with Dijkstra;
- distributes drones over a few short routes;
- simulates every turn with zone capacity, link capacity and `restricted`
  transit rules;
- writes the mandatory output (`D1-zone`, `D1-connection`);
- displays the simulation with **Pygame**, **Raylib** or a terminal dashboard.

## Rules used

- `normal`: entry costs 1 turn.
- `priority`: entry costs 1 turn and is preferred when two paths have the
  same cost.
- `restricted`: entry costs 2 turns. The drone spends one turn on the
  connection, then arrives in the zone on the next turn. The arrival turn is
  consumed.
- `blocked`: impossible to enter.
- `start_hub` and `end_hub` have unlimited capacity.
- A zone has capacity `max_drones` (default 1).
- A connection has capacity `max_link_capacity` (default 1).
- Two opposite movements on the same link count as two uses.
- Drones leaving a zone free its place in the same turn.

The connection occupancy of a `restricted` transit is configurable:

```text
--link-occupancy 1   # default: connection used on the launch turn
--link-occupancy 2   # conservative: also used on the arrival turn
```

## Install with uv

Requirements: Python 3.10+ and [uv](https://docs.astral.sh/uv/).

```bash
# Pygame + Raylib + flake8 + mypy
make install

# or directly
uv sync --extra gui --extra dev
```

Only one graphical backend is required:

```bash
uv sync --extra pygame --extra dev
uv sync --extra raylib --extra dev
```

The core simulator has no third-party dependency. It can also run with the
system Python:

```bash
PYTHONPATH=src python3 -m flyin data/maps/easy/01_linear_path.txt --gui none
```

## Run

```bash
# Opens a graphical window automatically (Pygame first, then Raylib)
make run

# Other maps
make run MAP=data/maps/medium/03_priority_puzzle.txt
make run MAP=data/maps/challenger/01_the_impossible_dream.txt

# Shortcut for the challenger
make run-challenger

# Force one backend
make run-pygame MAP=data/maps/challenger/01_the_impossible_dream.txt
make run-raylib MAP=data/maps/hard/03_ultimate_challenge.txt

# Terminal dashboard, no GUI
make run-terminal MAP=data/maps/medium/02_circular_loop.txt

# Mandatory output only
make run-plain MAP=data/maps/easy/02_simple_fork.txt
```

Direct `uv` commands:

```bash
uv run --extra gui fly-in data/maps/medium/03_priority_puzzle.txt --gui pygame
uv run --extra gui fly-in data/maps/medium/03_priority_puzzle.txt --gui raylib
uv run --extra gui fly-in data/maps/challenger/01_the_impossible_dream.txt
```

If your shell exports `UV_CACHE_DIR` or `UV_PROJECT_ENVIRONMENT` to a
read-only path, prefix with the project-local paths:

```bash
UV_CACHE_DIR=.uv-cache UV_PROJECT_ENVIRONMENT=.venv \
    uv run --extra gui fly-in data/maps/easy/01_linear_path.txt
```

The Makefile does that automatically.

The map can be read from stdin with `-`:

```bash
cat data/maps/easy/01_linear_path.txt | \
    uv run --extra gui fly-in - --gui none
```

## Possible options

| Option | Effect |
|---|---|
| `--gui auto\|pygame\|raylib\|none` | choose the graphical backend |
| `--turn-delay SECONDS` | duration of one animated turn (default 0.55) |
| `--width N`, `--height N` | window size (default 1800x950) |
| `--visual` | terminal dashboard on `stderr` |
| `--no-color` | disable terminal colours |
| `--animate` | animate the terminal dashboard |
| `--delay SECONDS` | delay between terminal frames |
| `--output FILE` | write movements to a file |
| `--max-turns N` | safety limit |
| `--stall-limit N` | idle turns before a deadlock error |
| `--link-occupancy 1\|2` | restricted connection occupancy |
| `--policy drain\|critical\|fifo` | scheduler priority |
| `--debug` | print a Python traceback on unexpected errors |
| `-h`, `--help` | show help |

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
├── main.py                  # root shim: python3 main.py ...
├── src/flyin/
│   ├── main.py              # sys.argv, Application, GUI selection
│   ├── models.py            # Zone, Connection, Graph, Route, Drone, Move
│   ├── parser.py            # map parser (file or sys.stdin)
│   ├── pathfinding.py       # Dijkstra and route allocation
│   ├── simulation.py        # Scheduler, Simulation, Stats
│   ├── output.py            # mandatory output
│   ├── errors.py            # exceptions
│   └── visualization/
│       ├── base.py          # Visualizer, Null, Composite
│       ├── terminal.py      # terminal dashboard
│       ├── gui_common.py    # screen layout, colours, animation
│       ├── pygame_view.py   # Pygame window
│       └── raylib_view.py   # Raylib window
├── data/maps/
│   ├── easy/
│   ├── medium/
│   ├── hard/
│   └── challenger/
├── tests/
│   └── test_flyin.py
├── tools/
│   └── benchmark.py
└── docs/
    ├── ARCHITECTURE.md
    ├── pygame_preview.png
    ├── raylib_preview.png
    └── challenger_pygame_preview.png
```

## Reading order for a beginner

1. `models.py` — what a zone, a connection, a graph and a drone are.
2. `parser.py` — how a text file becomes a graph.
3. `pathfinding.py` — Dijkstra and the simple route distribution.
4. `simulation.py` — the turn loop and the capacity checks.
5. `main.py` — `sys.argv`, the application, GUI selection.
6. `visualization/` — only if you want to change the display.

## Algorithm

### 1. Parse and validate

The parser reads a file (or `sys.stdin`), removes comments, checks the first
line `nb_drones`, then reads zones and connections. It validates names,
integer coordinates, zone types, positive capacities, duplicate connections
and the existence of a path from start to end.

### 2. Dijkstra

Each edge costs the entry cost of its destination zone:

```text
normal = 1, priority = 1, restricted = 2, blocked = forbidden
```

The heap key is `(cost, -priority)`: minimum cost first, then the path with
more `priority` zones. Complexity: `O((V + E) log V)`.

### 3. A few routes, then round-robin

One shortest path would put every drone in the same queue. The pathfinder
computes up to six routes, penalising edges already used, and keeps only
routes at most one turn longer than the best one. The allocator assigns them
in turn:

```text
D1 -> route 1
D2 -> route 2
D3 -> route 3
D4 -> route 1
...
```

This is simple and works well on the provided maps. For the challenger map it
gives **44 turns**, below the reference record of 45.

### 4. Turn scheduling

At each turn:

1. drones in flight arrive;
2. active drones are sorted by remaining cost (closest to the goal first);
3. each drone tries to move, checking link capacity, zone capacity and
   future `restricted` reservations;
4. accepted moves are applied simultaneously;
5. drones on the end zone are delivered.

A `restricted` move reserves a place in the destination for the next turn.
A drone that starts a transit is committed: it cannot wait on the connection.

## Graphical visualisation

`make run` opens a window automatically. Pygame is tried first, then Raylib.
If neither can open a window, the terminal dashboard is used.

Both backends show:

- the graph with coloured zones and links;
- drones moving from point to point at every turn;
- `restricted` drones going first to the middle of the connection, then to
  the destination on the next turn;
- capacities, occupancy, turn number, delivered count and in-flight count;
- `SPACE` to pause, `ESC` to quit.

The default window is **1800x950**, which keeps the challenger map readable.
For a very wide map, the x and y axes are stretched separately so it does not
become a thin horizontal strip. Zone labels are shortened automatically:

```text
maze_loop1 -> ml1
gate_hell1 -> gh1
conv_restricted1 -> cr1
```

The terminal dashboard keeps the full names.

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

A turn without movement produces an empty line, which keeps the turn count
visible. Waiting drones are not listed.

## Performance

Results with the provided maps (`--link-occupancy 1`):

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

The scheduler is a greedy heuristic. It is fast and valid on all provided
maps, but it does not search the full schedule space.

## Tests and lint

```bash
make test       # 15 unittest tests
make lint       # flake8 + mypy
make lint-strict
```

The tests cover parsing errors, stdin parsing, Dijkstra, route alternatives,
the exact linear output, the hard maze, the challenger map and the clean stop
when the graphical window is closed.

## Resources

- Python: <https://docs.python.org/3/>
- Dijkstra: <https://en.wikipedia.org/wiki/Dijkstra%27s_algorithm>
- uv: <https://docs.astral.sh/uv/>
- Pygame: <https://www.pygame.org/docs/>
- Raylib: <https://www.raylib.com/>
- mypy: <https://mypy.readthedocs.io/>
- flake8: <https://flake8.pycqa.org/>
- 42 Fly-in subject (version 1.6)

## AI usage

AI was used to discuss the architecture, review the rules, simplify the code,
design the Pygame/Raylib views, and propose tests. The code was run, tested
and explained as part of the project; the student remains responsible for
understanding and modifying it during peer review.

## Limitations

- The scheduler is greedy, not optimal.
- Graphical views need a display server; use `--gui none` on a headless
  machine.
- Raylib may print OpenGL/Mesa diagnostics on `stderr`; the mandatory
  `stdout` stays clean.
- The optional challenger record is reached (44 < 45) with the provided map,
  but other adversarial maps may need a stronger planner.
