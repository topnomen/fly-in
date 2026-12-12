"""Tests des cas limites exigés par la fiche d'évaluation Fly-in.

Cette suite vérifie les points suivants :

- un seul drone ;
- les goulots et les capacités limitées ;
- les graphes déconnectés (gestion propre, pas de crash) ;
- les connexions invalides ;
- les capacités nulles ou très grandes ;
- le nombre de drones manquant ;
- le format invalide ;
- le ``start_hub`` / ``end_hub`` manquant ;
- les types de zone invalides ;
- les noms de zone et les connexions en double ;
- les capacités non positives.

Chaque erreur doit être signalée par un message clair qui indique la ligne.
"""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from errors import FlyInError, ParseError  # noqa: E402
from base import NullVisualizer  # noqa: E402
from models import Drone, Route  # noqa: E402
from output import Output  # noqa: E402
from parser import Parser  # noqa: E402
from pathfinding import Pathfinder, RouteAllocator  # noqa: E402
from simulation import (  # noqa: E402
    Scheduler,
    Simulation,
    SimulationConfig,
)


def write_map(text: str) -> Path:
    """Écrit une carte temporaire et retourne son chemin."""
    directory = tempfile.mkdtemp(prefix="flyin_test_")
    path = Path(directory) / "map.txt"
    path.write_text(text, encoding="utf-8")
    return path


def run_map(text: str) -> tuple[int, int, list[str]]:
    """Joue une carte et retourne (tours, livrés, lignes de sortie)."""
    path = write_map(text)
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
    config = SimulationConfig(max_turns=200)
    buffer = io.StringIO()
    simulation = Simulation(
        graph,
        drones,
        Scheduler(graph, config),
        NullVisualizer(),
        Output(stream=buffer),
        config,
        "test",
    )
    result = simulation.run()
    return result.turns, result.delivered, buffer.getvalue().splitlines()


class SingleDroneTests(unittest.TestCase):
    """Un seul drone doit atteindre l'arrivée."""

    def test_single_drone_linear(self) -> None:
        """Un drone, trois zones : trois tours."""
        turns, delivered, lines = run_map(
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "hub: a 1 0\n"
            "end_hub: e 2 0\n"
            "connection: s-a\n"
            "connection: a-e\n"
        )
        self.assertEqual(delivered, 1)
        self.assertEqual(turns, 2)
        self.assertEqual(lines, ["D1-a", "D1-e"])

    def test_single_drone_start_equals_end_is_refused(self) -> None:
        """Le départ et l'arrivée ne peuvent pas être la même zone."""
        with self.assertRaises(ParseError):
            Parser(
                write_map(
                    "nb_drones: 1\n"
                    "start_hub: s 0 0\n"
                    "end_hub: s 1 0\n"
                    "connection: s-s\n"
                )
            ).parse()


class BottleneckTests(unittest.TestCase):
    """Goulots et capacités limitées."""

    def test_capacity_one_is_respected(self) -> None:
        """Une zone de capacité 1 ne laisse passer qu'un drone par tour."""
        turns, delivered, _ = run_map(
            "nb_drones: 3\n"
            "start_hub: s 0 0\n"
            "hub: gate 1 0 [max_drones=1]\n"
            "end_hub: e 2 0\n"
            "connection: s-gate\n"
            "connection: gate-e\n"
        )
        self.assertEqual(delivered, 3)
        self.assertGreaterEqual(turns, 3)

    def test_high_capacity_drains_in_parallel(self) -> None:
        """Une zone très large laisse passer tous les drones ensemble."""
        turns, delivered, _ = run_map(
            "nb_drones: 10\n"
            "start_hub: s 0 0\n"
            "hub: hall 1 0 [max_drones=100]\n"
            "end_hub: e 2 0\n"
            "connection: s-hall [max_link_capacity=100]\n"
            "connection: hall-e [max_link_capacity=100]\n"
        )
        self.assertEqual(delivered, 10)
        self.assertEqual(turns, 2)

    def test_very_high_capacity(self) -> None:
        """Une capacité de 100000 est acceptée."""
        parsed = Parser(
            write_map(
                "nb_drones: 2\n"
                "start_hub: s 0 0\n"
                "hub: hall 1 0 [max_drones=100000]\n"
                "end_hub: e 2 0\n"
                "connection: s-hall\n"
                "connection: hall-e\n"
            )
        ).parse()
        self.assertEqual(parsed.graph.zone("hall").capacity, 100000)


class DisconnectedGraphTests(unittest.TestCase):
    """Un graphe sans chemin doit être refusé proprement."""

    def test_disconnected_graph_is_refused(self) -> None:
        """Aucune connexion entre le départ et l'arrivée."""
        with self.assertRaises(FlyInError) as context:
            Parser(
                write_map(
                    "nb_drones: 1\n"
                    "start_hub: s 0 0\n"
                    "hub: a 1 0\n"
                    "end_hub: e 2 0\n"
                    "connection: s-a\n"
                )
            ).parse()
        self.assertIn("chemin", str(context.exception).lower())

    def test_isolated_end_zone_is_refused(self) -> None:
        """La zone d'arrivée est isolée."""
        with self.assertRaises(FlyInError):
            Parser(
                write_map(
                    "nb_drones: 1\n"
                    "start_hub: s 0 0\n"
                    "hub: a 1 0\n"
                    "end_hub: e 2 0\n"
                    "connection: s-a\n"
                )
            ).parse()


class InvalidInputTests(unittest.TestCase):
    """Toutes les erreurs de format doivent être signalées clairement."""

    CASES = [
        (
            "nombre de drones manquant",
            "start_hub: s 0 0\n"
            "end_hub: e 1 0\n"
            "connection: s-e\n",
            "nb_drones",
        ),
        (
            "nombre de drones nul",
            "nb_drones: 0\n"
            "start_hub: s 0 0\n"
            "end_hub: e 1 0\n"
            "connection: s-e\n",
            "nb_drones",
        ),
        (
            "nombre de drones négatif",
            "nb_drones: -3\n"
            "start_hub: s 0 0\n"
            "end_hub: e 1 0\n"
            "connection: s-e\n",
            "nb_drones",
        ),
        (
            "format de ligne invalide",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "ligne sans deux-points\n"
            "end_hub: e 1 0\n"
            "connection: s-e\n",
            "invalide",
        ),
        (
            "start_hub manquant",
            "nb_drones: 1\n"
            "end_hub: e 1 0\n"
            "hub: a 0 0\n"
            "connection: a-e\n",
            "start_hub",
        ),
        (
            "end_hub manquant",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "hub: a 1 0\n"
            "connection: s-a\n",
            "end_hub",
        ),
        (
            "deux start_hub",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "start_hub: s2 1 1\n"
            "end_hub: e 2 0\n"
            "connection: s-e\n"
            "connection: s2-e\n",
            "start_hub",
        ),
        (
            "deux end_hub",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "end_hub: e 2 0\n"
            "end_hub: e2 3 0\n"
            "connection: s-e\n"
            "connection: s-e2\n",
            "end_hub",
        ),
        (
            "type de zone invalide",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "hub: a 1 0 [zone=fast]\n"
            "end_hub: e 2 0\n"
            "connection: s-a\n"
            "connection: a-e\n",
            "type de zone",
        ),
        (
            "capacité de zone nulle",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "hub: a 1 0 [max_drones=0]\n"
            "end_hub: e 2 0\n"
            "connection: s-a\n"
            "connection: a-e\n",
            "max_drones",
        ),
        (
            "capacité de zone négative",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "hub: a 1 0 [max_drones=-2]\n"
            "end_hub: e 2 0\n"
            "connection: s-a\n"
            "connection: a-e\n",
            "max_drones",
        ),
        (
            "capacité de lien nulle",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "end_hub: e 1 0\n"
            "connection: s-e [max_link_capacity=0]\n",
            "max_link_capacity",
        ),
        (
            "capacité de lien non numérique",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "end_hub: e 1 0\n"
            "connection: s-e [max_link_capacity=abc]\n",
            "max_link_capacity",
        ),
        (
            "coordonnée non entière",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "hub: a 1.5 0\n"
            "end_hub: e 2 0\n"
            "connection: s-a\n"
            "connection: a-e\n",
            "coordonnée",
        ),
        (
            "nom de zone en double",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "hub: a 1 0\n"
            "hub: a 2 0\n"
            "end_hub: e 3 0\n"
            "connection: s-a\n"
            "connection: a-e\n",
            "double",
        ),
        (
            "connexion en double",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "hub: a 1 0\n"
            "end_hub: e 2 0\n"
            "connection: s-a\n"
            "connection: a-s\n"
            "connection: a-e\n",
            "double",
        ),
        (
            "connexion vers une zone inconnue",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "end_hub: e 2 0\n"
            "connection: s-inconnue\n"
            "connection: s-e\n",
            "inconnue",
        ),
        (
            "auto-boucle",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "hub: a 1 0\n"
            "end_hub: e 2 0\n"
            "connection: s-a\n"
            "connection: a-a\n"
            "connection: a-e\n",
            "auto-boucle",
        ),
        (
            "connexion mal formée",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "end_hub: e 2 0\n"
            "connection: s-a-b\n"
            "connection: s-e\n",
            "connexion",
        ),
        (
            "nom de zone avec un tiret",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "hub: a-b 1 0\n"
            "end_hub: e 2 0\n"
            "connection: s-e\n",
            "nom",
        ),
        (
            "métadonnée inconnue",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "hub: a 1 0 [max_drone=2]\n"
            "end_hub: e 2 0\n"
            "connection: s-a\n"
            "connection: a-e\n",
            "clé",
        ),
        (
            "bloc de métadonnées vide",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "hub: a 1 0 []\n"
            "end_hub: e 2 0\n"
            "connection: s-a\n"
            "connection: a-e\n",
            "métadonnées",
        ),
        (
            "directive inconnue",
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "end_hub: e 1 0\n"
            "teleport: s-e\n"
            "connection: s-e\n",
            "directive",
        ),
        (
            "carte vide",
            "",
            "vide",
        ),
    ]

    def test_all_invalid_inputs_are_rejected(self) -> None:
        """Chaque cas invalide lève une erreur avec un message explicite."""
        for label, text, expected in self.CASES:
            with self.subTest(cas=label):
                path = write_map(text)
                with self.assertRaises(ParseError) as context:
                    Parser(path).parse()
                message = str(context.exception)
                self.assertIn(
                    expected,
                    message,
                    f"message inattendu pour '{label}': {message}",
                )

    def test_error_message_gives_the_line_number(self) -> None:
        """Le message indique le fichier et la ligne fautive."""
        path = write_map(
            "nb_drones: 1\n"
            "start_hub: s 0 0\n"
            "hub: a 1 0 [zone=fast]\n"
            "end_hub: e 2 0\n"
            "connection: s-a\n"
            "connection: a-e\n"
        )
        with self.assertRaises(ParseError) as context:
            Parser(path).parse()
        self.assertEqual(context.exception.line_no, 3)
        self.assertIn(":3:", str(context.exception))
        self.assertIn("zone=fast", context.exception.details())


class SubjectRuleTests(unittest.TestCase):
    """Vérifie les règles exactes du sujet."""

    def test_comments_are_ignored(self) -> None:
        """Les lignes commençant par # sont ignorées."""
        parsed = Parser(
            write_map(
                "# commentaire en tête\n"
                "nb_drones: 1  # nombre de drones\n"
                "# un autre commentaire\n"
                "start_hub: s 0 0\n"
                "end_hub: e 1 0\n"
                "connection: s-e  # lien\n"
            )
        ).parse()
        self.assertEqual(parsed.drone_count, 1)
        self.assertEqual(len(parsed.graph.zones()), 2)

    def test_start_and_end_capacity_is_ignored(self) -> None:
        """max_drones sur le départ et l'arrivée est ignoré."""
        parsed = Parser(
            write_map(
                "nb_drones: 5\n"
                "start_hub: s 0 0 [max_drones=1]\n"
                "end_hub: e 1 0 [max_drones=1]\n"
                "connection: s-e\n"
            )
        ).parse()
        self.assertIsNone(parsed.graph.start.capacity)
        self.assertIsNone(parsed.graph.end.capacity)
        self.assertEqual(parsed.graph.start.max_drones, 1)

    def test_blocked_zone_cannot_be_crossed(self) -> None:
        """Une zone bloquée n'apparaît dans aucun chemin."""
        parsed = Parser(
            write_map(
                "nb_drones: 1\n"
                "start_hub: s 0 0\n"
                "hub: mur 1 0 [zone=blocked]\n"
                "hub: detour 0 1\n"
                "end_hub: e 2 0\n"
                "connection: s-mur\n"
                "connection: mur-e\n"
                "connection: s-detour\n"
                "connection: detour-e\n"
            )
        ).parse()
        self.assertTrue(parsed.graph.zone("mur").is_blocked)
        self.assertIsNone(parsed.graph.zone("mur").entry_cost)
        # Le chemin choisi contourne la zone bloquée.
        route = Pathfinder(parsed.graph).shortest(
            parsed.graph.start, parsed.graph.end
        )
        assert route is not None
        names = [zone.name for zone in route.zones]
        self.assertNotIn("mur", names)
        self.assertIn("detour", names)

    def test_graph_with_only_a_blocked_path_is_refused(self) -> None:
        """Si la seule voie passe par une zone bloquée, c'est refusé."""
        with self.assertRaises(FlyInError):
            Parser(
                write_map(
                    "nb_drones: 1\n"
                    "start_hub: s 0 0\n"
                    "hub: mur 1 0 [zone=blocked]\n"
                    "end_hub: e 2 0\n"
                    "connection: s-mur\n"
                    "connection: mur-e\n"
                )
            ).parse()

    def test_restricted_costs_two_turns(self) -> None:
        """Une zone restricted coûte deux tours."""
        parsed = Parser(
            write_map(
                "nb_drones: 1\n"
                "start_hub: s 0 0\n"
                "hub: danger 1 0 [zone=restricted]\n"
                "end_hub: e 2 0\n"
                "connection: s-danger\n"
                "connection: danger-e\n"
            )
        ).parse()
        self.assertEqual(parsed.graph.zone("danger").entry_cost, 2)

    def test_priority_costs_one_turn(self) -> None:
        """Une zone priority coûte un tour."""
        parsed = Parser(
            write_map(
                "nb_drones: 1\n"
                "start_hub: s 0 0\n"
                "hub: rapide 1 0 [zone=priority]\n"
                "end_hub: e 2 0\n"
                "connection: s-rapide\n"
                "connection: rapide-e\n"
            )
        ).parse()
        self.assertEqual(parsed.graph.zone("rapide").entry_cost, 1)


class ManyDronesTests(unittest.TestCase):
    """Le programme doit gérer n'importe quel nombre de drones."""

    def test_many_drones(self) -> None:
        """50 drones passent dans une zone large."""
        turns, delivered, _ = run_map(
            "nb_drones: 50\n"
            "start_hub: s 0 0\n"
            "hub: hall 1 0 [max_drones=50]\n"
            "end_hub: e 2 0\n"
            "connection: s-hall [max_link_capacity=50]\n"
            "connection: hall-e [max_link_capacity=50]\n"
        )
        self.assertEqual(delivered, 50)
        self.assertEqual(turns, 2)

    def test_many_drones_through_a_bottleneck(self) -> None:
        """50 drones dans un couloir de capacité 1."""
        turns, delivered, _ = run_map(
            "nb_drones: 50\n"
            "start_hub: s 0 0\n"
            "hub: porte 1 0 [max_drones=1]\n"
            "end_hub: e 2 0\n"
            "connection: s-porte\n"
            "connection: porte-e\n"
        )
        self.assertEqual(delivered, 50)
        self.assertGreater(turns, 50)


if __name__ == "__main__":
    unittest.main()
