"""Petit benchmark des cartes fournies.

Le script ne fait pas partie du cœur du projet : il sert à comparer les
tours et le temps d'exécution. Il utilise les mêmes classes que l'application,
avec une sortie nulle pour ne pas polluer les mesures.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from flyin.errors import FlyInError
from flyin.models import Drone, Route
from flyin.output import NullWriter
from flyin.parser import Parser
from flyin.pathfinding import Pathfinder, RouteAllocator
from flyin.simulation import (
    Scheduler,
    Simulation,
    SimulationConfig,
)
from flyin.visualization import NullVisualizer


class BenchmarkRunner:
    """Exécute plusieurs cartes et affiche un tableau de résultats."""

    def __init__(self, maps: list[Path]) -> None:
        self.maps = maps

    def run(self) -> int:
        """Lance les benchmarks et retourne 0 si tout va bien."""
        print(
            f"{'carte':<32} {'drones':>6} {'tours':>6} "
            f"{'livrés':>6} {'temps':>9}"
        )
        failures = 0
        for path in self.maps:
            try:
                count, turns, delivered, elapsed = self._run_one(path)
            except FlyInError as exc:
                failures += 1
                print(f"{path.name:<32} ERREUR: {exc}")
                continue
            print(
                f"{path.name:<32} {count:>6} {turns:>6} "
                f"{delivered:>6} {elapsed:>8.4f}s"
            )
        return 0 if failures == 0 else 1

    def _run_one(self, path: Path) -> tuple[int, int, int, float]:
        """Exécute une carte et retourne (drones, tours, livrés, durée)."""
        parsed = Parser(path).parse()
        graph = parsed.graph
        pathfinder = Pathfinder(graph)
        drones = [
            Drone(
                drone_id=index,
                route=Route((graph.start,), cost=0),
                current_zone=graph.start,
            )
            for index in range(1, parsed.drone_count + 1)
        ]
        RouteAllocator(pathfinder).allocate(
            drones, graph.start, graph.end
        )
        config = SimulationConfig(max_turns=500, stall_limit=30)
        simulation = Simulation(
            graph=graph,
            drones=drones,
            pathfinder=pathfinder,
            scheduler=Scheduler(graph, pathfinder, config),
            visualizer=NullVisualizer(),
            writer=NullWriter(),
            config=config,
            map_name=path.name,
        )
        started = time.perf_counter()
        result = simulation.run()
        elapsed = time.perf_counter() - started
        return (
            parsed.drone_count,
            result.turns,
            result.delivered,
            elapsed,
        )


def default_maps() -> list[Path]:
    """Liste les cartes valides, dans un ordre lisible."""
    root = Path(__file__).resolve().parents[1] / "data" / "maps"
    maps: list[Path] = []
    for level in ("easy", "medium", "hard"):
        maps.extend(sorted((root / level).glob("*.txt")))
    return maps


def main() -> int:
    """Point d'entrée du benchmark."""
    runner = BenchmarkRunner(default_maps())
    return runner.run()


if __name__ == "__main__":
    sys.exit(main())
