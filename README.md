*This project has been created as part of the 42 curriculum by topnomen.*

# Fly-in

## Description

Fly-in is a drone routing simulator written in Python. The goal is to route a fleet of
drones from a `start_hub` to an `end_hub` through a network of connected zones
while respecting capacity constraints, zone types, and movement costs — all in the
fewest possible simulation turns.

**Key features:**
- Custom graph implementation (no graph libraries like networkx/graphlib)
- Full type safety with pydantic validation and mypy --strict
- Object-oriented design with clear class separation
- Multiple pathfinding strategies: Dijkstra with priority-aware edge costs,
  alternative route generation via edge penalisation, and round-robin allocation
- Turn-based simulation with simultaneous drone movement, capacity-aware
  scheduling, and deadlock prevention
- Three visualisation backends: Pygame (default), Raylib, and coloured terminal
- Optional `--capacity-info` flag for live capacity debugging (evaluation bonus)

**Zone types and movement costs:**
- `normal` (default): 1 turn
- `restricted`: 2 turns (drone occupies connection during transit, must arrive next turn)
- `priority`: 1 turn (preferred in pathfinding via heap key `(cost, -priority)`)
- `blocked`: inaccessible

**Capacity constraints:**
- Zone capacity via `max_drones` metadata (default 1; ignored on start/end hubs)
- Connection capacity via `max_link_capacity` metadata (default 1)

## Instructions

### Requirements
- Python 3.10+
- [uv](https://docs.astral.sh/uv/) (recommended) or pip

### Installation

```bash
make install
# or directly:
uv sync --extra gui --extra dev
```

This installs:
- `pydantic>=2.6` (core dependency)
- `pygame>=2.5` and `raylib>=5.0` (graphical backends, via `gui` extra)
- `flake8`, `mypy`, `pytest` (development tools, via `dev` extra)

### Usage

The program accepts exactly two arguments as specified in the subject:

```bash
python3 main.py <map_file> [--gui pygame|raylib|none] [--capacity-info]
```

- `<map_file>`: path to a map file (required)
- `--gui pygame|raylib|none`: visualisation backend (optional, defaults to pygame)
- `--capacity-info`: show live capacity usage per zone/connection each turn (bonus)

### Makefile targets (mandatory per subject)

| Target | Description |
|--------|-------------|
| `make install` | Install dependencies via uv |
| `make run` | Run simulation (defaults to Pygame, MAP=..., ARGS=...) |
| `make debug` | Run with pdb debugger (terminal mode) |
| `make clean` | Remove `__pycache__`, `.mypy_cache`, `.pytest_cache`, `*.pyc` |
| `make lint` | Run `flake8 .` and `mypy . --strict` |

**Examples:**
```bash
# Default run (Pygame, easy map)
make run

# Specific map with Raylib
make run MAP=data/maps/medium/03_priority_puzzle.txt ARGS="--gui raylib"

# Terminal only (no graphical window)
make run MAP=data/maps/easy/01_linear_path.txt ARGS="--gui none"

# Challenger map
make run MAP=data/maps/challenger/01_the_impossible_dream.txt

# Live capacity info (evaluation bonus)
make run ARGS="--capacity-info"
```

Direct uv commands:
```bash
uv run python3 main.py data/maps/easy/01_linear_path.txt
uv run python3 main.py data/maps/challenger/01_the_impossible_dream.txt --gui raylib
uv run python3 main.py data/maps/easy/01_linear_path.txt --capacity-info
```

If uv uses a read-only cache, the Makefile sets `UV_CACHE_DIR=.uv-cache` and
`UV_PROJECT_ENVIRONMENT=.venv` automatically.

### Controls (graphical backends)
- `ESC` — quit
- `SPACE` — pause/resume

### Map format

```
nb_drones: 5
start_hub: hub 0 0 [color=green]
end_hub: goal 10 10 [color=yellow]
hub: roof1 3 4 [zone=restricted color=red]
hub: corridorA 4 3 [zone=priority color=green max_drones=2]
hub: obstacleX 5 5 [zone=blocked color=gray]
connection: hub-roof1
connection: hub-corridorA
connection: roof1-roof2
connection: corridorA-tunnelB [max_link_capacity=2]
```

- Zone metadata: `zone=` (normal|restricted|priority|blocked), `color=`, `max_drones=`
- Connection metadata: `max_link_capacity=`
- Comments starting with `#` are ignored

## Algorithm

### Pathfinding — Dijkstra with priority-aware costs

Each edge weight equals the entry cost of its destination zone:
- normal/priority = 1, restricted = 2, blocked = forbidden (excluded from graph)

The priority queue uses key `(total_cost, -priority_count)` where
`priority_count` is the number of `priority` zones on the path. This minimises
turns first, then maximises priority-zone usage as a tie-breaker.

Complexity: `O((V + E) log V)` per shortest-path query.

### Alternative routes & distribution

1. Compute the single shortest path.
2. Generate up to 5 additional routes by iteratively penalising edges used in
   previously found routes (additive penalty +1 per use).
3. Keep only routes whose cost ≤ best_cost + 1 (i.e. at most one turn longer).
4. Assign routes to drones in round-robin order: D1→route1, D2→route2, …,
   Dk→route1, etc. This spreads drones across parallel paths naturally.

### Turn-based simulation (scheduler)

Each turn executes atomically:
1. **Arrivals**: drones completing multi-turn moves (restricted) arrive at destination.
2. **Sorting**: active drones sorted by remaining estimated cost to goal (closest first — "drain" policy).
3. **Movement attempts**: each drone tries to advance one step, checking:
   - Zone capacity at destination (after departures free space)
   - Connection capacity on the traversed edge
   - For restricted destinations: reservation of a slot in the destination zone for next turn
4. **Simultaneous commit**: all accepted moves applied together.
5. **Delivery**: drones reaching `end_hub` are removed from simulation.

Deadlock prevention: if no drone moves for 30 consecutive turns, simulation aborts.
Hard limit: 500 turns maximum.

### Performance results (all maps under reference targets)

| Map | Drones | Turns | Target |
|-----|--------|-------|--------|
| easy/01_linear_path | 2 | 4 | ≤ 6 |
| easy/02_simple_fork | 4 | 4 | ≤ 8 |
| easy/03_basic_capacity | 4 | 4 | ≤ 6 |
| medium/01_dead_end_trap | 5 | 8 | ≤ 12 |
| medium/02_circular_loop | 6 | 15 | ≤ 15 |
| medium/03_priority_puzzle | 5 | 7 | ≤ 12 |
| hard/01_maze_nightmare | 8 | 13 | ≤ 30 |
| hard/02_capacity_hell | 12 | 16 | ≤ 35 |
| hard/03_ultimate_challenge | 15 | 27 | ≤ 45 |
| challenger/01_the_impossible_dream | 25 | **44** | < 45 (record) |

Run benchmark: `.venv/bin/python -u benchmark.py`

## Visual Representation

The simulator provides three visualisation backends, selectable via `--gui`:

### 1. Pygame (default)
- 1800×950 window, 60 FPS, smooth drone interpolation between zones
- Colour-coded zones by type: green=normal, red=restricted, gold=priority, gray=blocked
- Zone capacity shown as `current/max` (∞ for start/end)
- Connection capacity shown as `used/max`
- Drones rendered as images (from `assets/drones/`) or coloured circles
- Restricted moves: drone moves to middle of connection, pauses, then continues to destination
- Real-time stats: turn, delivered, in-flight, waiting, elapsed time
- Wide maps use independent X/Y scaling; long zone names abbreviated (e.g. `maze_loop1` → `ml1`)

### 2. Raylib
- Same features as Pygame, hardware-accelerated via OpenGL
- May print OpenGL diagnostics to stderr (stdout stays clean for mandatory output)

### 3. Terminal (fallback / `--gui none`)
- Full Unicode dashboard with coloured output (ANSI)
- Complete zone names (no abbreviation)
- Legend explaining all symbols
- Same real-time stats as graphical backends

**Drone assets (optional):**
Place PNG images in `assets/drones/`:
```
assets/drones/default.png      # shared image
assets/drones/drone_1.png      # D1 specific
assets/drones/drone_2.png      # D2 specific
```
Or configure via `assets/drones/assets.json`:
```json
{ "default": "default.png", "drones": { "1": "red.png", "2": "blue.png" } }
```
Missing images fall back to coloured circles. Details in `assets/drones/README.md`.

## Example

**Input** (`data/maps/easy/01_linear_path.txt`):
```
nb_drones: 2
start_hub: start 0 0
hub: waypoint1 1 0
hub: waypoint2 2 0
end_hub: goal 3 0
connection: start-waypoint1
connection: waypoint1-waypoint2
connection: waypoint2-goal
```

**Output** (stdout):
```
D1-waypoint1
D1-waypoint2 D2-waypoint1
D1-goal D2-waypoint2
D2-goal
```

Each line = one simulation turn. Format: `D<ID>-<zone>` (or `D<ID>-<connection>` for in-flight restricted moves).
Drones that don't move are omitted. Empty line = turn with no movements.
Simulation stops when all drones reach `end_hub`.

## Resources

- Python 3.11 documentation: https://docs.python.org/3/
- Dijkstra's algorithm: https://en.wikipedia.org/wiki/Dijkstra%27s_algorithm
- uv package manager: https://docs.astral.sh/uv/
- Pygame: https://www.pygame.org/docs/
- Raylib: https://www.raylib.com/
- pydantic v2: https://docs.pydantic.dev/
- mypy: https://mypy.readthedocs.io/
- flake8: https://flake8.pycqa.org/
- 42 Fly-in subject (version 1.6)

### AI Usage

AI was used to:
- Discuss architecture and class design
- Review parsing rules and movement constraints against the subject
- Simplify and refactor code for readability (beginner-friendly)
- Design the three visualisation backends (Pygame, Raylib, terminal)
- Propose test cases for edge cases (capacity, restricted zones, disconnected graphs)
- Draft this README structure

All AI-generated code was reviewed, tested, and understood before inclusion.
