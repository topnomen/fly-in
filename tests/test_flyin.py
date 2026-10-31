"""Tests de Fly-in.

Ils utilisent seulement ``unittest``. Les cartes invalides sont écrites dans
un dossier temporaire pour ne pas encombrer ``data/maps``.
"""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from flyin.errors import ParseError  # noqa: E402
from flyin.models import Drone, Route  # noqa: E402
from flyin.output import Output  # noqa: E402
from flyin.main import parse_args  # noqa: E402
from flyin.parser import Parser  # noqa: E402
from flyin.pathfinding import Pathfinder, RouteAllocator  # noqa: E402
from flyin.simulation import (  # noqa: E402
    Scheduler,
    Simulation,
    SimulationConfig,
)
from flyin.visualization import NullVisualizer, Visualizer  # noqa: E402


def build(
    map_path: Path,
    *,
    visualizer: Visualizer | None = None,
    link_occupancy: int = 1,
) -> tuple[Simulation, io.StringIO]:
    """Construit une simulation et un tampon de sortie."""
    parsed = Parser(map_path).parse()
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
        max_turns=200,
        stall_limit=30,
        link_occupancy_turns=link_occupancy,
    )
    buffer = io.StringIO()
    simulation = Simulation(
        graph,
        drones,
        Scheduler(graph, config),
        visualizer or NullVisualizer(),
        Output(stream=buffer),
        config,
        map_path.name,
    )
    return simulation, buffer


class ParserTests(unittest.TestCase):
    """Vérifie la lecture des cartes."""

    def test_easy_fork(self) -> None:
        """La fourche a les bonnes capacités."""
        parsed = Parser(ROOT / "data/maps/easy/02_simple_fork.txt").parse()
        self.assertEqual(parsed.drone_count, 4)
        junction = parsed.graph.zone("junction")
        self.assertEqual(junction.capacity, 2)
        link = parsed.graph.link_between(parsed.graph.start, junction)
        self.assertIsNotNone(link)
        assert link is not None
        self.assertEqual(link.max_link_capacity, 2)

    def test_priority_and_restricted(self) -> None:
        """Les types priority et restricted sont reconnus."""
        parsed = Parser(
            ROOT / "data/maps/medium/03_priority_puzzle.txt"
        ).parse()
        self.assertTrue(parsed.graph.zone("fast_junction").is_priority)
        self.assertTrue(parsed.graph.zone("slow_path1").is_restricted)

    def test_challenger_is_valid(self) -> None:
        """La carte challenger se parse et contient 25 drones."""
        parsed = Parser(
            ROOT
            / "data/maps/challenger/01_the_impossible_dream.txt"
        ).parse()
        self.assertEqual(parsed.drone_count, 25)
        self.assertGreater(len(parsed.graph.zones()), 40)
        self.assertGreater(len(parsed.graph.connections()), 40)

    def test_errors(self) -> None:
        """Les erreurs principales sont signalées avec leur ligne."""
        cases = [
            (
                "nb_drones: 1\n"
                "start_hub: s 0 0\n"
                "end_hub: e 2 0\n"
                "hub: a 1 0 [zone=fast]\n"
                "connection: s-a\n",
                "type de zone inconnu",
            ),
            (
                "nb_drones: 1\n"
                "start_hub: s 0 0\n"
                "end_hub: e 2 0\n"
                "hub: a 1 0\n"
                "connection: s-a\n"
                "connection: a-s\n",
                "connexion en double",
            ),
            (
                "nb_drones: 1\n"
                "end_hub: e 1 0\n"
                "hub: a 0 0\n"
                "connection: a-e\n",
                "start_hub",
            ),
            (
                "nb_drones: 1\n"
                "start_hub: s 0 0\n"
                "end_hub: e 1 0\n"
                "hub: a x 0\n"
                "connection: s-a\n",
                "coordonnée invalide",
            ),
        ]
        for text, expected in cases:
            with self.subTest(expected=expected):
                with tempfile.TemporaryDirectory() as directory:
                    path = Path(directory) / "map.txt"
                    path.write_text(text, encoding="utf-8")
                    with self.assertRaises(ParseError) as context:
                        Parser(path).parse()
                self.assertIn(expected, str(context.exception))


class CliTests(unittest.TestCase):
    """Vérifie les deux seuls arguments acceptés."""

    def test_default_gui(self) -> None:
        """Une carte suffit : pygame est le défaut."""
        options = parse_args(["data/maps/easy/01_linear_path.txt"])
        self.assertEqual(options.gui, "pygame")

    def test_gui_choice(self) -> None:
        """On peut choisir raylib."""
        options = parse_args(
            ["data/maps/easy/01_linear_path.txt", "--gui", "raylib"]
        )
        self.assertEqual(options.gui, "raylib")

    def test_extra_option_is_refused(self) -> None:
        """Toute autre option est refusée."""
        with self.assertRaises(SystemExit):
            parse_args(
                ["data/maps/easy/01_linear_path.txt", "--speed", "2"]
            )


class PathfindingTests(unittest.TestCase):
    """Vérifie Dijkstra et les routes alternatives."""

    def test_linear_route(self) -> None:
        """Le chemin linéaire coûte 3 tours."""
        parsed = Parser(ROOT / "data/maps/easy/01_linear_path.txt").parse()
        route = Pathfinder(parsed.graph).shortest(
            parsed.graph.start, parsed.graph.end
        )
        self.assertIsNotNone(route)
        assert route is not None
        self.assertEqual(route.cost, 3)
        self.assertEqual(
            [zone.name for zone in route.zones],
            ["start", "waypoint1", "waypoint2", "goal"],
        )

    def test_priority_is_preferred(self) -> None:
        """Le chemin rapide est choisi."""
        parsed = Parser(
            ROOT / "data/maps/medium/03_priority_puzzle.txt"
        ).parse()
        route = Pathfinder(parsed.graph).shortest(
            parsed.graph.start, parsed.graph.end
        )
        self.assertIsNotNone(route)
        assert route is not None
        self.assertEqual(route.cost, 4)
        self.assertIn("fast_path", [zone.name for zone in route.zones])

    def test_challenger_has_alternatives(self) -> None:
        """La carte challenger a plusieurs routes proches."""
        parsed = Parser(
            ROOT
            / "data/maps/challenger/01_the_impossible_dream.txt"
        ).parse()
        routes = Pathfinder(parsed.graph).routes(
            parsed.graph.start, parsed.graph.end
        )
        self.assertGreaterEqual(len(routes), 4)
        self.assertLessEqual(routes[0].cost, 19)
        self.assertLessEqual(routes[-1].cost, routes[0].cost + 1)


class SimulationTests(unittest.TestCase):
    """Vérifie les tours, le format et les performances."""

    def test_linear_exact_output(self) -> None:
        """Deux drones sur une ligne : 4 tours."""
        simulation, buffer = build(
            ROOT / "data/maps/easy/01_linear_path.txt"
        )
        result = simulation.run()
        self.assertTrue(result.success)
        self.assertEqual(result.turns, 4)
        self.assertEqual(
            buffer.getvalue().splitlines(),
            [
                "D1-waypoint1",
                "D1-waypoint2 D2-waypoint1",
                "D1-goal D2-waypoint2",
                "D2-goal",
            ],
        )

    def test_fork(self) -> None:
        """Quatre drones sur deux voies : 4 tours."""
        simulation, _ = build(
            ROOT / "data/maps/easy/02_simple_fork.txt"
        )
        result = simulation.run()
        self.assertTrue(result.success)
        self.assertEqual(result.turns, 4)

    def test_priority(self) -> None:
        """La carte priority reste sous 10 tours."""
        simulation, _ = build(
            ROOT / "data/maps/medium/03_priority_puzzle.txt"
        )
        result = simulation.run()
        self.assertTrue(result.success)
        self.assertLessEqual(result.turns, 10)

    def test_hard_maze(self) -> None:
        """La maze reste sous 30 tours."""
        simulation, _ = build(
            ROOT / "data/maps/hard/01_maze_nightmare.txt"
        )
        result = simulation.run()
        self.assertTrue(result.success)
        self.assertLessEqual(result.turns, 30)

    def test_challenger(self) -> None:
        """La carte challenger est valide et bat 45 tours."""
        simulation, _ = build(
            ROOT
            / "data/maps/challenger/01_the_impossible_dream.txt"
        )
        result = simulation.run()
        self.assertTrue(result.success)
        self.assertEqual(result.delivered, 25)
        self.assertLessEqual(result.turns, 45)

    def test_link_occupancy_two(self) -> None:
        """Le mode 2 tours reste valide."""
        simulation, _ = build(
            ROOT / "data/maps/medium/02_circular_loop.txt",
            link_occupancy=2,
        )
        result = simulation.run()
        self.assertTrue(result.success)


class StoppingVisualizer(Visualizer):
    """Visualiseur qui demande l'arrêt au premier tour."""

    def __init__(self) -> None:
        self.stopped = False
        self.ended = False

    def on_start(self, state: object) -> None:
        """Rien au démarrage."""
        return None

    def on_turn(self, state: object, record: object) -> None:
        """Demande l'arrêt."""
        self.stopped = True

    def on_end(self, result: object) -> None:
        """Note la fin."""
        self.ended = True

    def close(self) -> None:
        """Rien à fermer."""
        return None

    def should_stop(self) -> bool:
        """Retourne l'état d'arrêt."""
        return self.stopped


class StopTests(unittest.TestCase):
    """Vérifie l'arrêt propre de la fenêtre."""

    def test_stop(self) -> None:
        """Fermer la fenêtre arrête la simulation."""
        visualizer = StoppingVisualizer()
        simulation, _ = build(
            ROOT / "data/maps/easy/01_linear_path.txt",
            visualizer=visualizer,
        )
        result = simulation.run()
        self.assertFalse(result.success)
        self.assertEqual(result.reason, "visualisation fermée")
        self.assertTrue(visualizer.ended)


if __name__ == "__main__":
    unittest.main()
