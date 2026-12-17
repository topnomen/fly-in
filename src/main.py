"""Fly-in entry point.

The program takes the map to simulate (required) and one optional
argument:

``--gui pygame|none``: graphical interface (pygame by default).

Examples::

    python3 main.py data/maps/easy/01_linear_path.txt
    python3 main.py data/maps/easy/01_linear_path.txt --gui pygame
    python3 main.py data/maps/challenger/01_the_impossible_dream.txt --gui none

Other settings (window size, turn duration, speed, etc.) are fixed
constants below. The subject does not require options to change them.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from .errors import FlyInError, GuiUnavailable, ParseError
from .models import Drone, Route
from .output import Output
from .parser import Parser
from .pathfinding import Pathfinder, RouteAllocator
from .simulation import (
    Scheduler,
    Simulation,
    SimulationConfig,
)
from .base import Visualizer, NullVisualizer

WINDOW_WIDTH = 1800
WINDOW_HEIGHT = 950
TURN_DELAY = 0.55
LINK_OCCUPANCY = 1
MAX_TURNS = 500
STALL_LIMIT = 30
POLICY = "drain"

USAGE = (
    "Usage: python3 main.py <map> [--gui pygame|none]\n"
    "Example: python3 main.py data/maps/easy/01_linear_path.txt"
)


@dataclass(frozen=True, slots=True)
class Options:
    """Program options.

    - ``map_path``: the map to simulate (required);
    - ``gui``: ``pygame`` (default) or ``none`` (no display).
    """

    map_path: str
    gui: str = "pygame"


def parse_args(argv: list[str]) -> Options:
    """Parse ``sys.argv`` without argparse.

    Accepted forms:

    - ``map``
    - ``map --gui pygame`` (or ``none``)

    Option order does not matter. Unknown options are rejected
    with a help message.
    """
    if not argv:
        print(USAGE, file=sys.stderr)
        raise SystemExit(2)

    map_path = argv[0]
    gui = "pygame"
    index = 1

    while index < len(argv):
        argument = argv[index]
        if argument == "--gui":
            index += 1
            if index >= len(argv):
                print(USAGE, file=sys.stderr)
                raise SystemExit(2)
            gui = argv[index]
            if gui not in ("pygame", "none"):
                print(
                    "fly-in: --gui must be pygame or none",
                    file=sys.stderr,
                )
                raise SystemExit(2)
        else:
            print(f"fly-in: unknown option: {argument}", file=sys.stderr)
            print(USAGE, file=sys.stderr)
            raise SystemExit(2)
        index += 1

    return Options(map_path, gui)


class Application:
    """Assemble the parser, simulation, and visualization."""

    def __init__(self, options: Options) -> None:
        """Initialize the application.

        Args:
            options: Parsed command-line options.
        """
        self.options = options

    def run(self) -> int:
        """Run the program and return an exit code."""
        writer = Output()
        visualizer: Visualizer = NullVisualizer()
        try:
            parsed = Parser(self.options.map_path).parse()
            graph = parsed.graph
            pathfinder = Pathfinder(graph)
            drones = [
                Drone(
                    index,
                    Route((graph.start,), 0),
                    current_zone=graph.start,
                )
                for index in range(1, parsed.drone_count + 1)
            ]
            RouteAllocator(pathfinder).assign(drones, graph.start, graph.end)

            config = SimulationConfig(
                max_turns=MAX_TURNS,
                stall_limit=STALL_LIMIT,
                link_occupancy_turns=LINK_OCCUPANCY,
                priority_policy=POLICY,
            )
            visualizer = self._visualizer()
            writer = Output()
            simulation = Simulation(
                graph,
                drones,
                Scheduler(graph, config),
                visualizer,
                writer,
                config,
                Path(self.options.map_path).name,
            )
            result = simulation.run()
            if not result.success:
                if result.reason:
                    print(f"fly-in: {result.reason}", file=sys.stderr)
                return 0
            if not isinstance(visualizer, NullVisualizer):
                print(f"fly-in: {result.stats.summary()}", file=sys.stderr)
            return 0
        except ParseError as exc:
            print(f"fly-in: error: {exc}", file=sys.stderr)
            details = exc.details()
            if details:
                print(details, file=sys.stderr)
            return 1
        except FlyInError as exc:
            print(f"fly-in: error: {exc}", file=sys.stderr)
            return 1
        except UnicodeDecodeError as exc:
            print(f"fly-in: invalid UTF-8 encoding: {exc}", file=sys.stderr)
            return 1
        except OSError as exc:
            print(f"fly-in: file error: {exc}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print("fly-in: interrupted", file=sys.stderr)
            return 130
        except Exception as exc:
            print(f"fly-in: internal error: {exc}", file=sys.stderr)
            return 1
        finally:
            try:
                writer.close()
            except Exception:
                pass
            try:
                visualizer.close()
            except Exception:
                pass

    def _visualizer(self) -> Visualizer:
        """Open the chosen GUI, or NullVisualizer (silent)."""
        gui = self._gui()
        if gui is not None:
            return gui
        return NullVisualizer()

    def _gui(self) -> Visualizer | None:
        """Try the requested GUI (pygame only)."""
        selected = self.options.gui
        if selected == "none":
            return None
        try:
            return self._pygame()
        except GuiUnavailable as exc:
            print(f"fly-in: pygame unavailable ({exc})", file=sys.stderr)
            return None

    def _pygame(self) -> Visualizer:
        """Build the Pygame window."""
        from .pygame_view import PygameVisualizer

        # Assets are in the src/ directory
        assets_root = Path(__file__).parent

        return PygameVisualizer(
            width=WINDOW_WIDTH,
            height=WINDOW_HEIGHT,
            turn_delay=TURN_DELAY,
            title=f"Fly-in - {Path(self.options.map_path).name}",
            assets_root=assets_root,
        )


def main(argv: list[str] | None = None) -> int:
    """Program entry point."""
    args = sys.argv[1:] if argv is None else list(argv)
    try:
        options = parse_args(args)
    except SystemExit as exc:
        code = exc.code
        return int(code) if isinstance(code, int) else 2
    return Application(options).run()


if __name__ == "__main__":
    raise SystemExit(main())
