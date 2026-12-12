"""Point d'entrée de Fly-in.

Le programme prend la carte à simuler (obligatoire) et deux options
facultatives :

1. ``--gui pygame|raylib|none`` : interface graphique (pygame par défaut) ;
2. ``--capacity-info`` : affiche les capacités de chaque zone et connexion.

Exemples d'utilisation ::

    python3 main.py data/maps/easy/01_linear_path.txt
    python3 main.py data/maps/easy/01_linear_path.txt --gui pygame
    python3 main.py data/maps/challenger/01_the_impossible_dream.txt --gui raylib

Les autres réglages (taille de fenêtre, durée d'un tour, vitesse, etc.) sont
des constantes fixes plus bas. Le sujet ne demande pas d'options pour les
changer.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from errors import FlyInError, GuiUnavailable, ParseError
from models import Drone, Route
from output import Output
from parser import Parser
from pathfinding import Pathfinder, RouteAllocator
from simulation import (
    Scheduler,
    Simulation,
    SimulationConfig,
)
from base import Visualizer, NullVisualizer
from terminal import TerminalVisualizer

# Réglages fixes : le sujet ne demande pas de les exposer en options.
WINDOW_WIDTH = 1800
WINDOW_HEIGHT = 950
TURN_DELAY = 0.55
LINK_OCCUPANCY = 1
MAX_TURNS = 500
STALL_LIMIT = 30
POLICY = "drain"

USAGE = (
    "Usage : python3 main.py <carte> [--gui pygame|raylib|none] "
    "[--capacity-info]\n"
    "Exemple : python3 main.py data/maps/easy/01_linear_path.txt\n"
)


@dataclass(frozen=True, slots=True)
class Options:
    """Les options acceptées par le programme.

    - ``map_path`` : la carte à simuler (obligatoire) ;
    - ``gui`` : ``pygame`` (défaut), ``raylib`` ou ``none`` (terminal) ;
    - ``capacity_info`` : affiche les capacités à chaque tour.
    """

    map_path: str
    gui: str = "pygame"
    capacity_info: bool = False


def parse_args(argv: list[str]) -> Options:
    """Lit ``sys.argv`` sans argparse.

    Formes acceptées :

    - ``carte`` ;
    - ``carte --gui pygame`` (ou ``raylib``, ou ``none``) ;
    - ``carte --capacity-info`` ;
    - ``carte --gui pygame --capacity-info``.

    L'ordre des options n'a pas d'importance. Toute option inconnue est
    refusée avec un message d'aide.
    """
    if not argv:
        print(USAGE, file=sys.stderr)
        raise SystemExit(2)

    map_path = argv[0]
    gui = "pygame"
    capacity_info = False
    index = 1

    while index < len(argv):
        argument = argv[index]
        if argument == "--gui":
            index += 1
            if index >= len(argv):
                print(USAGE, file=sys.stderr)
                raise SystemExit(2)
            gui = argv[index]
            if gui not in ("pygame", "raylib", "none"):
                print(
                    "fly-in: --gui doit valoir pygame, raylib ou none",
                    file=sys.stderr,
                )
                raise SystemExit(2)
        elif argument == "--capacity-info":
            capacity_info = True
        else:
            print(f"fly-in: option inconnue : {argument}", file=sys.stderr)
            print(USAGE, file=sys.stderr)
            raise SystemExit(2)
        index += 1

    return Options(map_path, gui, capacity_info)


class Application:
    """Assemble le parser, la simulation et la visualisation."""

    def __init__(self, options: Options) -> None:
        self.options = options

    def run(self) -> int:
        """Lance le programme et retourne un code de sortie."""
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
            if not isinstance(visualizer, TerminalVisualizer):
                print(f"fly-in: {result.stats.summary()}", file=sys.stderr)
            return 0
        except ParseError as exc:
            print(f"fly-in: erreur: {exc}", file=sys.stderr)
            details = exc.details()
            if details:
                print(details, file=sys.stderr)
            return 1
        except FlyInError as exc:
            print(f"fly-in: erreur: {exc}", file=sys.stderr)
            return 1
        except UnicodeDecodeError as exc:
            print(f"fly-in: encodage UTF-8 invalide: {exc}", file=sys.stderr)
            return 1
        except OSError as exc:
            print(f"fly-in: erreur fichier: {exc}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print("fly-in: interrompu", file=sys.stderr)
            return 130
        except Exception as exc:  # garde-fou
            print(f"fly-in: erreur interne: {exc}", file=sys.stderr)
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
        """Ouvre la GUI choisie, sinon le tableau de bord terminal."""
        gui = self._gui()
        if gui is not None:
            return gui
        return TerminalVisualizer(
            sys.stderr,
            capacity_info=self.options.capacity_info,
        )

    def _gui(self) -> Visualizer | None:
        """Essaie la GUI demandée.

        Par défaut on essaie Pygame. Si Pygame échoue, on essaie Raylib pour
        que la visualisation fonctionne quand même. Si l'utilisateur a
        explicitement demandé Raylib, on ne tente pas Pygame.
        """
        selected = self.options.gui
        if selected == "none":
            return None
        if selected == "pygame":
            try:
                return self._pygame()
            except GuiUnavailable as exc:
                print(f"fly-in: pygame indisponible ({exc})", file=sys.stderr)
                try:
                    return self._raylib()
                except GuiUnavailable as other:
                    print(f"fly-in: raylib indisponible ({other})", file=sys.stderr)
                    return None
        try:
            return self._raylib()
        except GuiUnavailable as exc:
            print(f"fly-in: raylib indisponible ({exc})", file=sys.stderr)
            try:
                return self._pygame()
            except GuiUnavailable as other:
                print(f"fly-in: pygame indisponible ({other})", file=sys.stderr)
                return None

    def _pygame(self) -> Visualizer:
        """Construit la fenêtre Pygame."""
        from pygame_view import PygameVisualizer

        return PygameVisualizer(
            width=WINDOW_WIDTH,
            height=WINDOW_HEIGHT,
            turn_delay=TURN_DELAY,
            title=f"Fly-in - {Path(self.options.map_path).name}",
        )

    def _raylib(self) -> Visualizer:
        """Construit la fenêtre Raylib."""
        from raylib_view import RaylibVisualizer

        return RaylibVisualizer(
            width=WINDOW_WIDTH,
            height=WINDOW_HEIGHT,
            turn_delay=TURN_DELAY,
            title=f"Fly-in - {Path(self.options.map_path).name}",
        )


def main(argv: list[str] | None = None) -> int:
    """Point d'entrée du programme."""
    args = sys.argv[1:] if argv is None else list(argv)
    try:
        options = parse_args(args)
    except SystemExit as exc:
        code = exc.code
        return int(code) if isinstance(code, int) else 2
    return Application(options).run()


if __name__ == "__main__":
    raise SystemExit(main())
