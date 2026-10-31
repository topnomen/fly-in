*This project has been created as part of the 42 curriculum by <login>.*

# Fly-in

Fly-in is a small, fully object-oriented drone routing simulator. It reads a
map of connected zones, places a fleet of drones on the start hub, and moves
them to the end hub turn by turn while respecting zone capacities, link
capacities and restricted-zone transit rules. The objective is to minimise
the number of simulation turns.

The implementation uses only the Python standard library for the simulator
itself. `flake8` and `mypy` are used for linting and static type checking.
No graph library (`networkx`, `graphlib`, etc.) is used.

## Description

The program provides:

- a strict parser for the Fly-in map format;
- a graph model with `normal`, `blocked`, `restricted` and `priority` zones;
- a Dijkstra-based pathfinder with zone-entry costs and a priority tie-break;
- a multi-route allocator that distributes drones across candidate paths;
- a turn-by-turn scheduler that handles simultaneous moves, zone capacity,
  link capacity and restricted-zone reservations;
- a deadlock guard with clear diagnostics;
- the mandatory movement output;
- a coloured terminal dashboard showing zones, links, drones, reservations
  and routes;
- two animated graphical interfaces, **Pygame** and **Raylib**, where drones
  fly from point to point at every turn;
- unit tests using `unittest` (no external test dependency).

The code and its docstrings are written in French, as requested for the
learning version. The README is in English, as required by the subject.

## Game rules implemented

- A normal zone costs 1 turn to enter.
- A priority zone costs 1 turn and is preferred when two paths have the same
  total cost.
- A restricted zone costs 2 turns. The drone starts a transit on the
  connection, then arrives in the zone on the next turn. The arrival turn is
  consumed: the drone cannot move again in the same turn.
- A blocked zone cannot be entered or crossed.
- The start and end zones have unlimited capacity, even if a `max_drones`
  metadata is present.
- A zone with `max_drones=N` can host at most `N` drones.
- A link with `max_link_capacity=N` can be traversed by at most `N` drones
  simultaneously. Two opposite traversals count as two uses, so a swap on a
  capacity-1 link is refused.
- Drones leaving a zone free capacity for the same turn, which enables
  pipeline movements.
- The end zone absorbs any number of drones; delivered drones are removed
  from the simulation.

### Restricted-zone convention

The PDF says the drone “occupies the connection during transit”. The exact
number of turns during which the connection is occupied is ambiguous. This
implementation makes it configurable:

```text
--link-occupancy 1   # default: the connection is used on the launch turn
--link-occupancy 2   # conservative: the connection is also used on the
                     # arrival turn
```

The default is `1`, matching the summary “the drone occupies the connection
for one turn”. The destination zone is always reserved for the arrival turn.
If your evaluator requires the conservative reading, run with
`--link-occupancy 2`; the scheduler and the tests support it.

## Instructions

### Requirements

- Python 3.10 or later (tested with Python 3.13)
- [uv](https://docs.astral.sh/uv/) for dependency management and execution
- `pygame` and/or `raylib` for the graphical interfaces
- `flake8` and `mypy` for the lint targets

### Install

```bash
# all dependencies: Pygame, Raylib, flake8, mypy
uv sync --extra gui --extra dev

# or, through the Makefile
make install
```

Only one graphical backend is enough:

```bash
uv sync --extra pygame --extra dev
uv sync --extra raylib --extra dev
```

The core simulator has no third-party dependency. It can still be run with
the system Python through the root shim:

```bash
PYTHONPATH=src python3 -m flyin data/maps/easy/linear.txt --gui none
```

### Run

The default command opens a graphical window automatically:

```bash
make run
make run MAP=data/maps/medium/priority.txt
```

`make run` uses `--gui auto`: it tries Pygame first, then Raylib, and falls
back to the terminal dashboard if neither can open a window. To force a
backend:

```bash
make run-pygame
make run-pygame MAP=data/maps/hard/capacity.txt
make run-raylib MAP=data/maps/medium/priority.txt
```

Direct `uv` commands:

```bash
uv run --extra gui fly-in data/maps/medium/priority.txt --gui pygame
uv run --extra gui fly-in data/maps/medium/priority.txt --gui raylib
uv run --extra gui fly-in data/maps/medium/priority.txt --gui auto
uv run --extra gui fly-in data/maps/medium/priority.txt --gui none
```

If your shell already exports `UV_CACHE_DIR` or `UV_PROJECT_ENVIRONMENT`
to a read-only location, prefix the command with the project-local paths:

```bash
UV_CACHE_DIR=.uv-cache UV_PROJECT_ENVIRONMENT=.venv \
    uv run --extra gui fly-in data/maps/medium/priority.txt --gui auto
```

The Makefile does this automatically.

Other targets:

```bash
make run-terminal   # terminal dashboard, no GUI window
make run-plain      # mandatory output only, no visualization
make run MAP=... ARGS="--turn-delay 0.25 --width 1280 --height 800"
```

The mandatory movement output is written to `stdout`. The terminal dashboard
is written to `stderr`, so it never corrupts the required format. Closing the
graphical window stops the simulation cleanly.

Useful options:

| Option | Effect |
|---|---|
| `--gui {auto,pygame,raylib,none}` | choose the graphical backend |
| `--turn-delay SECONDS` | duration of one animated turn (default 0.55) |
| `--width N`, `--height N` | graphical window size |
| `--visual`, `-v` | show the terminal dashboard on `stderr` |
| `--no-color` | disable ANSI colours in the terminal |
| `--animate` | animate the terminal dashboard (TTY only) |
| `--delay` | delay between terminal dashboard frames |
| `--output FILE` | write movements to a file instead of stdout |
| `--max-turns N` | safety limit |
| `--stall-limit N` | number of idle turns before a deadlock error |
| `--link-occupancy {1,2}` | restricted-link occupancy convention |
| `--policy {drain,critical,fifo}` | scheduler priority policy |
| `--debug` | print a Python traceback for unexpected errors |

### Debug

```bash
make debug MAP=data/maps/easy/linear.txt
```

`make debug` opens `pdb` with the terminal visualizer, so it does not open a
graphical window.

### Test

```bash
make test
```

### Lint

```bash
make lint
make lint-strict
```

### Clean

```bash
make clean
```

`uv` uses `.uv-cache/` and `.venv/` inside the project when run through the
Makefile. These directories are ignored by Git.

## Project structure

```text
.
├── Makefile
├── README.md
├── pyproject.toml
├── uv.lock                     # versions verrouillées par uv
├── uv.toml                     # cache uv local au projet
├── .flake8
├── .gitignore
├── main.py                     # root shim: python3 main.py ...
├── src/flyin/
│   ├── main.py                 # main()
│   ├── cli.py                  # CLI + Application
│   ├── errors.py               # exception hierarchy
│   ├── models/
│   │   ├── core.py             # Zone, Connection, Graph, enums
│   │   └── values.py           # Route, Drone, Move, TurnRecord, ...
│   ├── parser/
│   │   └── parser.py           # strict map parser
│   ├── pathfinding/
│   │   └── algorithms.py       # Dijkstra, Pathfinder, RouteAllocator
│   ├── simulation/
│   │   └── engine.py           # scheduler, reservations, simulation
│   ├── visualization/
│   │   ├── base.py             # Visualizer ABC, Null/Composite
│   │   ├── terminal.py         # tableau de bord ANSI
│   │   ├── gui_common.py       # layout, couleurs, interpolation
│   │   ├── pygame_view.py      # fenêtre Pygame animée
│   │   └── raylib_view.py      # fenêtre Raylib animée
│   └── output/
│       └── writer.py           # mandatory output writers
├── data/maps/
│   ├── easy/
│   ├── medium/
│   ├── hard/
│   └── invalid/
├── tests/
│   └── test_flyin.py
├── tools/
│   └── benchmark.py
└── docs/
    ├── ARCHITECTURE.md
    ├── priority_dashboard.txt
    ├── priority_output.txt
    ├── pygame_preview.png
    └── raylib_preview.png
```

## Algorithm

### 1. Parsing and validation

The parser reads the file line by line, removes comments starting with `#`,
skips blank lines, and builds zones and connections. It enforces:

- `nb_drones` on the first logical line, positive integer;
- exactly one `start_hub` and one `end_hub`;
- unique zone names, no spaces or dashes in names;
- integer coordinates;
- connections only to previously defined zones;
- no self-loop and no duplicate `a-b` / `b-a`;
- valid zone types and positive capacities;
- valid metadata blocks;
- an existing path from start to end.

Errors are raised as typed exceptions with the source file and line number.
The program prints a clear message and exits with code 1; it never shows a
traceback unless `--debug` is used.

### 2. Dijkstra with zone-entry costs

Each edge is weighted by the cost of its **destination** zone:

```text
normal     -> 1
priority   -> 1
restricted -> 2
blocked    -> forbidden
```

The queue key is lexicographic:

```text
(cost, -priority_count, hops)
```

This minimises the number of turns first, then prefers paths with more
priority zones, then paths with fewer hops. Priority is not implemented as a
fractional cost, because that could select a longer path and increase the
makespan.

Complexity: `O((V + E) log V)` time and `O(V + E)` space.

### 3. Route allocation

A single shortest path is not enough: all drones would queue on the same
bottleneck. The `RouteAllocator` computes several candidate routes and
distributes the drones to balance the estimated pipeline time.

For a simple path of length `L` with capacity 1, the pipeline time for `N`
drones is:

```text
L + N - 1
```

The allocator greedily chooses the route that minimises the current maximum
estimated completion time. For independent paths, this is close to:

```text
minimise max_i (L_i + n_i - 1)
```

### 4. Turn scheduling

At each turn the scheduler:

1. completes restricted-zone arrivals;
2. builds the current occupancy;
3. sorts active drones by remaining cost (closest to the end first by
   default);
4. tries to move each drone, checking link capacity, destination capacity
   and future reservations;
5. applies accepted moves simultaneously;
6. delivers drones that reached the end.

Processing the drones closest to the end first drains the pipeline: a drone
leaves its zone, freeing capacity for the drone behind it in the same turn.

A restricted transit reserves a place in the destination zone for the next
turn. The scheduler refuses to start a transit if that place is not
available. This prevents the illegal case where a drone would have to wait on
the connection.

### 5. Deadlock handling

The simulation detects:

- a turn with no movement and no drone in flight: immediate deadlock;
- too many consecutive idle turns while drones are in flight: stalled
  simulation.

On failure, it raises `DeadlockError` with the current positions and
in-flight drones. The application prints the error instead of crashing.

## Visual representation

Three visual modes are available:

1. **Pygame** — the default graphical backend.
2. **Raylib** — an alternative graphical backend.
3. **Terminal** — the ANSI dashboard, used as a fallback.

### Pygame and Raylib animation

Both graphical backends draw the same scene:

- the network, with one circle per zone and one line per connection;
- the colour of each zone according to its type or its `color=` metadata;
- the drone identifiers and their planned routes;
- the number of drones present in each zone and the capacity;
- a header with the turn, delivered/total, moves, waits and in-flight count;
- the in-flight drones on their connection.

At each simulation turn, the visualizer receives the previous and the new
position of every drone. It interpolates the position during `--turn-delay`
seconds, so a drone is seen flying from its old zone to its new zone. A
restricted transit is shown in two steps:

1. the drone flies from the source zone to the middle of the connection;
2. on the next turn, it flies from the middle of the connection to the
   destination zone.

This makes the two-turn cost of a restricted zone visible.

Controls in both windows:

| Key | Action |
|---|---|
| `SPACE` | pause / resume |
| `ESC` | close the window and stop the simulation |

If the window is closed, the program stops cleanly and prints
`visualisation fermée` on `stderr`.

Pygame-specific notes:

- Pygame is the first backend tried by `--gui auto`.
- The Pygame support banner is disabled so `stdout` stays parseable.
- It works with a real display; for CI, `SDL_VIDEODRIVER=dummy` can be used
  for a headless smoke test.

Raylib-specific notes:

- Raylib is tried second by `--gui auto`.
- The Python package `raylib` provides the `pyray` module used here; a small
  adapter also supports the CamelCase API when only `raylib` is available.
- Raylib writes its OpenGL information to `stderr`, never to the mandatory
  output.

### Previews

Pygame (`docs/pygame_preview.png`):

![Pygame preview](docs/pygame_preview.png)

Raylib (`docs/raylib_preview.png`):

![Raylib preview](docs/raylib_preview.png)

Both screenshots show turn 6 of `data/maps/medium/priority.txt`: four drones
are delivered at `E`, and `D3` is in flight on the highlighted `A-C`
connection.

### Terminal dashboard

The terminal dashboard shows:

- turn number, delivered/total, move count, wait count, in-flight count and
  elapsed time;
- every zone: type symbol, capacity, occupancy, drones present and reserved
  places for the next turn;
- every link: capacity, current load and in-flight drones with their arrival
  turn;
- every drone: position, state (`zone`, `vol`, `livré`), next zone, remaining
  cost, waited turns and its route with `✓` for visited zones, `●` for the
  current zone and `·` for future zones;
- the mandatory movement line for the turn;
- a legend.

It is used when `--gui none --visual` is requested, or automatically when no
graphical backend can open a window.

Colours are ANSI 256-colour codes. They are disabled automatically when the
stream is not a TTY, and can be disabled explicitly with `--no-color`. The
dashboard never writes to `stdout`, so the mandatory output stays parseable.

Example frame (without colours, from `docs/priority_dashboard.txt`):

```text
FLY-IN  map=priority.txt  turn=06  status=RUNNING
livrés 4/5   mouvements 14   attentes 10   en vol 1   temps 0.001s
------------------------------------------------------------------------------------------------
ZONES
  S S                    cap=∞  occ=0  drones=—
  E E                    cap=∞  occ=4  drones=—
  • A                    cap=1  occ=0  drones=—
  ★ B                    cap=2  occ=0  drones=—
  ⚠ C                    cap=1  occ=0  drones=—  réservé=1
  • D                    cap=1  occ=0  drones=—
  ✖ X                    cap=—  occ=0  drones=—
------------------------------------------------------------------------------------------------
LIENS
  S-A              0/1
  S-B              0/1
  A-D              0/1
  B-D              0/1
  A-C              1/1  en vol: 3→T7
  B-C              0/1
  D-E              0/1
  C-E              0/1
  A-X              bloqué
------------------------------------------------------------------------------------------------
DRONES
  D1  —        livré ✓    next=—     reste=0  attente=0  ✓S>✓B>✓D>●E
  D2  —        livré ✓    next=—     reste=0  attente=0  ✓S>✓A>✓D>●E
  D3  A-C      vol (T7)   next=C     reste=3  attente=0  ✓S>●A>·C>·E
  D4  —        livré ✓    next=—     reste=0  attente=0  ✓S>✓B>✓D>●E
  D5  —        livré ✓    next=—     reste=0  attente=0  ✓S>✓A>✓D>●E
------------------------------------------------------------------------------------------------
T06  D3-A-C D5-E
================================================================================================
Légende : S départ, E arrivée, ★ priority, ⚠ restricted, ✖ blocked, ● position, ✓ visité, ⇢ en vol
```

`D3` is in flight on `A-C`; `C` is reserved for its arrival at turn 7. The end
zone shows the number of delivered drones (`occ=4`) even though delivered
drones are no longer tracked individually.

## Example input and output

Input `data/maps/easy/linear.txt`:

```text
nb_drones: 2
start_hub: S 0 0
end_hub: E 3 0
hub: A 1 0
hub: B 2 0
connection: S-A
connection: A-B
connection: B-E
```

Output:

```text
D1-A
D1-B D2-A
D1-E D2-B
D2-E
```

This is a pipeline: 3 edges + 2 drones - 1 = 4 turns.

A turn with no movement is written as an empty line. This keeps the turn
count visible and matches the rule “drones that do not move are omitted”.

## Performance

Benchmark results obtained with the provided maps (`--link-occupancy 1`):

| Map | Drones | Turns | Target |
|---|---:|---:|---:|
| `easy/linear.txt` | 2 | 4 | ≤ 6 |
| `easy/fork.txt` | 4 | 3 | ≤ 8 |
| `medium/priority.txt` | 5 | 8 | ≤ 12 |
| `medium/restricted.txt` | 2 | 6 | — |
| `hard/capacity.txt` | 8 | 9 | ≤ 30 |

Run:

```bash
make bench
```

The scheduler is a greedy heuristic, not an exact solver. It is fast and
handles the provided maps comfortably, but it does not guarantee the optimal
makespan on adversarial maps. The main improvement levers are:

- a two-turn lookahead for restricted arrivals;
- a time-expanded reservation planner;
- local search over route allocations and priority policies;
- a min-cost max-flow allocation for large fleets.

## Tests

The test suite covers:

- valid and invalid parsing;
- duplicate connections, missing start, bad coordinates, no path;
- priority tie-breaking in Dijkstra;
- alternative routes and distance maps;
- exact output for the linear map;
- fork distribution;
- restricted transit formatting and cost;
- link-occupancy mode 2;
- the hard map staying under the 60-turn target;
- internal capacity invariants.

Run with:

```bash
make test
```

The graphical backends were smoke-tested separately:

- Pygame with `SDL_VIDEODRIVER=dummy` on the linear and priority maps;
- Raylib with an X11 display on the linear map.

They are not part of the automated unit tests because they need a display
server and optional dependencies.

## Architecture document

A short French architecture guide is available in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). It explains the role of each
class and the turn lifecycle without duplicating the code.

## Resources

- Python documentation: <https://docs.python.org/3/>
- Dijkstra's algorithm: <https://en.wikipedia.org/wiki/Dijkstra%27s_algorithm>
- A* search: <https://en.wikipedia.org/wiki/A*_search_algorithm>
- PEP 8: <https://peps.python.org/pep-0008/>
- PEP 257: <https://peps.python.org/pep-0257/>
- `mypy`: <https://mypy.readthedocs.io/>
- `flake8`: <https://flake8.pycqa.org/>
- ANSI escape codes: <https://en.wikipedia.org/wiki/ANSI_escape_code>
- `uv`: <https://docs.astral.sh/uv/>
- Pygame: <https://www.pygame.org/docs/>
- Raylib: <https://www.raylib.com/>
- Raylib Python bindings: <https://github.com/electronstudio/raylib-python-cffi>
- 42 Fly-in subject (version 1.6)

## AI usage

AI was used as a learning assistant for:

- discussing the architecture and the separation between models, parser,
  pathfinding, scheduling and visualization;
- reviewing the rules and the ambiguous restricted-zone semantics;
- designing the Pygame and Raylib animated views;
- drafting and reviewing the documentation;
- suggesting test cases and edge cases.

The code was written, run, tested and explained as part of this project. The
student remains responsible for understanding every part of the
implementation and for being able to modify it during peer review.

## Limitations and possible improvements

- The scheduler is greedy and does not search the full schedule space.
- Restricted arrivals use a conservative reservation; a two-turn lookahead
  could improve some maps.
- The graphical views require a display server. On a headless machine, use
  `--gui none` or let `--gui auto` fall back to the terminal dashboard.
- Raylib prints OpenGL/Mesa diagnostics to `stderr` on some Linux machines;
  the mandatory `stdout` output remains clean.
- The benchmark target for the optional challenger map (25 drones, 45 turns)
  is not claimed.
