"""Tests unitaires et d'intégration de Fly-in.

Les tests utilisent uniquement la bibliothèque standard (unittest), pour
qu'ils fonctionnent même sans pytest installé.
"""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from flyin.errors import NoPathError, ParseError  # noqa: E402
from flyin.models import Drone, Route  # noqa: E402
from flyin.output import StdoutWriter  # noqa: E402
from flyin.parser import Parser  # noqa: E402
from flyin.pathfinding import Pathfinder, RouteAllocator  # noqa: E402
from flyin.simulation import (  # noqa: E402
    Scheduler,
    Simulation,
    SimulationConfig,
)
from flyin.visualization import NullVisualizer, Visualizer  # noqa: E402


class StoppingVisualizer(Visualizer):
    """Visualiseur de test qui demande l'arrêt au premier tour."""

    def __init__(self) -> None:
        self.stopped = False
        self.finished = False

    def on_start(self, state: object) -> None:
        """Ne fait rien au démarrage."""
        return None

    def on_turn(self, state: object, record: object) -> None:
        """Demande l'arrêt dès le premier tour."""
        self.stopped = True

    def on_end(self, result: object) -> None:
        """Note que la fin a été signalée."""
        self.finished = True

    def close(self) -> None:
        """Rien à fermer."""
        return None

    def should_stop(self) -> bool:
        """Retourne l'état d'arrêt demandé."""
        return self.stopped


def build_simulation(
    map_path: Path,
    *,
    link_occupancy: int = 1,
    visualizer: Visualizer | None = None,
) -> tuple[Simulation, io.StringIO]:
    """Construit une simulation complète et un tampon de sortie."""
    parsed = Parser(map_path).parse()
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
    RouteAllocator(pathfinder).allocate(drones, graph.start, graph.end)
    config = SimulationConfig(
        max_turns=200,
        stall_limit=30,
        link_occupancy_turns=link_occupancy,
    )
    buffer = io.StringIO()
    simulation = Simulation(
        graph=graph,
        drones=drones,
        pathfinder=pathfinder,
        scheduler=Scheduler(graph, pathfinder, config),
        visualizer=visualizer or NullVisualizer(),
        writer=StdoutWriter(buffer),
        config=config,
        map_name=map_path.name,
    )
    return simulation, buffer


class ParserTests(unittest.TestCase):
    """Vérifie la lecture et les erreurs de parsing."""

    def test_valid_medium_map(self) -> None:
        """La carte priority contient les bons types et capacités."""
        parsed = Parser(ROOT / "data/maps/medium/priority.txt").parse()
        self.assertEqual(parsed.drone_count, 5)
        self.assertEqual(parsed.graph.start.name, "S")
        self.assertEqual(parsed.graph.end.name, "E")
        self.assertEqual(parsed.graph.zone("B").capacity, 2)
        self.assertTrue(parsed.graph.zone("B").is_priority)
        self.assertTrue(parsed.graph.zone("C").is_restricted)
        self.assertIsNone(parsed.graph.zone("X").entry_cost)
        connection = parsed.graph.connection_between(
            parsed.graph.zone("S"), parsed.graph.zone("B")
        )
        self.assertIsNotNone(connection)

    def test_start_capacity_is_infinite(self) -> None:
        """Un max_drones sur le départ est ignoré sémantiquement."""
        text = """\
nb_drones: 1
start_hub: S 0 0 [max_drones=99]
end_hub: E 2 0
hub: A 1 0
connection: S-A
connection: A-E
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "map.txt"
            path.write_text(text, encoding="utf-8")
            parsed = Parser(path).parse()
        self.assertIsNone(parsed.graph.start.capacity)
        self.assertEqual(
            parsed.graph.start.declared_max_drones, 99
        )

    def test_bad_zone_type(self) -> None:
        """Un type inconnu donne une erreur avec le bon numéro de ligne."""
        with self.assertRaises(ParseError) as context:
            Parser(ROOT / "data/maps/invalid/bad_type.txt").parse()
        self.assertEqual(context.exception.line_no, 4)
        self.assertIn("type de zone inconnu", str(context.exception))

    def test_duplicate_connection(self) -> None:
        """a-b puis b-a est un doublon."""
        with self.assertRaises(ParseError) as context:
            Parser(
                ROOT / "data/maps/invalid/duplicate_connection.txt"
            ).parse()
        self.assertIn("connexion en double", str(context.exception))

    def test_missing_start(self) -> None:
        """Une carte sans start_hub est refusée."""
        with self.assertRaises(ParseError) as context:
            Parser(ROOT / "data/maps/invalid/missing_start.txt").parse()
        self.assertIn("start_hub", str(context.exception))

    def test_bad_coordinate(self) -> None:
        """Une coordonnée flottante est refusée."""
        with self.assertRaises(ParseError) as context:
            Parser(
                ROOT / "data/maps/invalid/bad_coordinate.txt"
            ).parse()
        self.assertIn("coordonnée invalide", str(context.exception))

    def test_no_path(self) -> None:
        """Un graphe sans chemin start -> end est refusé."""
        with self.assertRaises(NoPathError):
            Parser(ROOT / "data/maps/invalid/no_path.txt").parse()


class PathfindingTests(unittest.TestCase):
    """Vérifie les coûts et le tri des routes."""

    def setUp(self) -> None:
        """Charge la carte priority."""
        self.parsed = Parser(
            ROOT / "data/maps/medium/priority.txt"
        ).parse()
        self.graph = self.parsed.graph
        self.pathfinder = Pathfinder(self.graph)

    def test_shortest_route_prefers_priority_on_tie(self) -> None:
        """S-B-D-E et S-A-D-E coûtent 3, mais B est priority."""
        route = self.pathfinder.route(self.graph.start, self.graph.end)
        self.assertEqual(
            [zone.name for zone in route.zones],
            ["S", "B", "D", "E"],
        )
        self.assertEqual(route.cost, 3)
        self.assertEqual(route.priority_count, 1)

    def test_distance_map(self) -> None:
        """La distance depuis S vaut le coût de la route."""
        distances = self.pathfinder.distance_to_end()
        self.assertEqual(distances["S"], 3)
        self.assertEqual(distances["E"], 0)
        self.assertEqual(distances["C"], 1)

    def test_k_routes_returns_alternatives(self) -> None:
        """L'allocateur doit pouvoir utiliser C pour éviter D."""
        routes = self.pathfinder.k_routes(
            self.graph.start, self.graph.end, k=4
        )
        names = {
            tuple(zone.name for zone in route.zones) for route in routes
        }
        self.assertIn(("S", "B", "D", "E"), names)
        self.assertIn(("S", "A", "C", "E"), names)
        self.assertGreaterEqual(len(routes), 2)


class SimulationTests(unittest.TestCase):
    """Vérifie le pipeline, les capacités et le format de sortie."""

    def test_linear_two_drones(self) -> None:
        """Deux drones sur une voie : 4 tours, sortie exacte."""
        simulation, buffer = build_simulation(
            ROOT / "data/maps/easy/linear.txt"
        )
        result = simulation.run()
        self.assertTrue(result.success)
        self.assertEqual(result.turns, 4)
        self.assertEqual(
            buffer.getvalue().splitlines(),
            [
                "D1-A",
                "D1-B D2-A",
                "D1-E D2-B",
                "D2-E",
            ],
        )

    def test_fork_four_drones(self) -> None:
        """Deux voies parallèles : 4 drones en 3 tours."""
        simulation, buffer = build_simulation(
            ROOT / "data/maps/easy/fork.txt"
        )
        result = simulation.run()
        self.assertTrue(result.success)
        self.assertEqual(result.turns, 3)
        self.assertEqual(len(buffer.getvalue().splitlines()), 3)

    def test_restricted_transit(self) -> None:
        """Un transit restricted coûte 2 tours et s'affiche correctement."""
        simulation, buffer = build_simulation(
            ROOT / "data/maps/medium/restricted.txt"
        )
        result = simulation.run()
        self.assertTrue(result.success)
        self.assertEqual(result.turns, 6)
        lines = buffer.getvalue().splitlines()
        self.assertTrue(any("D1-A-C" in line for line in lines))
        self.assertTrue(any(line.startswith("D1-C") for line in lines))
        self.assertEqual(lines[-1], "D2-E")

    def test_hard_map_finishes(self) -> None:
        """La carte difficile doit rester sous la cible de 60 tours."""
        simulation, _ = build_simulation(
            ROOT / "data/maps/hard/capacity.txt"
        )
        result = simulation.run()
        self.assertTrue(result.success)
        self.assertEqual(result.delivered, 8)
        self.assertLessEqual(result.turns, 60)

    def test_link_occupancy_two_is_supported(self) -> None:
        """Le mode conservateur 2 tours reste valide."""
        simulation, _ = build_simulation(
            ROOT / "data/maps/medium/restricted.txt",
            link_occupancy=2,
        )
        result = simulation.run()
        self.assertTrue(result.success)
        self.assertGreaterEqual(result.turns, 6)

    def test_stop_when_visualizer_closes(self) -> None:
        """Fermer la fenêtre arrête proprement la simulation."""
        visualizer = StoppingVisualizer()
        simulation, _ = build_simulation(
            ROOT / "data/maps/easy/linear.txt",
            visualizer=visualizer,
        )
        result = simulation.run()
        self.assertFalse(result.success)
        self.assertEqual(result.reason, "visualisation fermée")
        self.assertEqual(result.turns, 1)
        self.assertTrue(visualizer.finished)


class OutputTests(unittest.TestCase):
    """Vérifie le format des mouvements."""

    def test_move_render(self) -> None:
        """Un transit affiche la connexion, une arrivée affiche la zone."""
        parsed = Parser(
            ROOT / "data/maps/medium/restricted.txt"
        ).parse()
        graph = parsed.graph
        connection = graph.connection_between(
            graph.zone("A"), graph.zone("C")
        )
        self.assertIsNotNone(connection)
        from flyin.models import ActionKind, Move

        move = Move(
            drone_id=1,
            kind=ActionKind.TRANSIT,
            from_zone=graph.zone("A"),
            to_zone=graph.zone("C"),
            connection=connection,
            turn=2,
        )
        self.assertEqual(move.render(), "D1-A-C")
        arrive = Move(
            drone_id=1,
            kind=ActionKind.ARRIVE,
            from_zone=graph.zone("A"),
            to_zone=graph.zone("C"),
            connection=connection,
            turn=3,
        )
        self.assertEqual(arrive.render(), "D1-C")


if __name__ == "__main__":
    unittest.main()
