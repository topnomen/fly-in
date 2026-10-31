"""Benchmark des cartes de ``data/maps``."""

from __future__ import annotations

import sys
import time
from pathlib import Path

from flyin.errors import FlyInError
from flyin.models import Drone, Route
from flyin.output import NullOutput
from flyin.parser import Parser
from flyin.pathfinding import Pathfinder, RouteAllocator
from flyin.simulation import (
    Scheduler,
    Simulation,
    SimulationConfig,
)
from flyin.visualization import NullVisualizer


class BenchmarkRunner:
    """Exécute toutes les cartes et affiche un tableau."""

    def __init__(self, maps: list[Path]) -> None:
        self.maps = maps

    def run(self) -> int:
        """Lance le benchmark."""
        print(
            f"{'carte':<42} {'drones':>6} {'tours':>6} "
            f"{'livrés':>7} {'temps':>9}"
        )
        errors = 0
        for path in self.maps:
            try:
                drones, turns, delivered, elapsed = self._one(path)
            except FlyInError as exc:
                errors += 1
                print(f"{path.name:<42} ERREUR: {exc}")
                continue
            print(
                f"{path.name:<42} {drones:>6} {turns:>6} "
                f"{delivered:>7} {elapsed:>8.4f}s"
            )
        return 0 if errors == 0 else 1

    def _one(self, path: Path) -> tuple[int, int, int, float]:
        """Exécute une carte."""
        parsed = Parser(path).parse()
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
        config = SimulationConfig(max_turns=500)
        simulation = Simulation(
            graph,
            drones,
            Scheduler(graph, config),
            NullVisualizer(),
            NullOutput(),
            config,
            path.name,
        )
        started = time.perf_counter()
        result = simulation.run()
        return (
            parsed.drone_count,
            result.turns,
            result.delivered,
            time.perf_counter() - started,
        )


def main() -> int:
    """Point d'entrée."""
    root = Path(__file__).resolve().parents[1] / "data" / "maps"
    maps = sorted(root.glob("*/*.txt"))
    return BenchmarkRunner(maps).run()


if __name__ == "__main__":
    sys.exit(main())
