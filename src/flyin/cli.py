"""Ligne de commande et composition de l'application.

C'est le seul endroit qui assemble les objets. Les autres classes ne
connaissent que leurs dépendances directes, ce qui rend les tests simples.
"""

from __future__ import annotations

import argparse
import sys
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from flyin.errors import FlyInError, GuiUnavailable, ParseError
from flyin.models.values import Drone, Route
from flyin.output import FileWriter, OutputWriter, StdoutWriter
from flyin.parser import Parser
from flyin.pathfinding import Pathfinder, RouteAllocator
from flyin.simulation import (
    Scheduler,
    Simulation,
    SimulationConfig,
    SimulationResult,
)
from flyin.visualization import (
    CompositeVisualizer,
    NullVisualizer,
    TerminalVisualizer,
    Visualizer,
)


@dataclass(frozen=True, slots=True)
class CliOptions:
    """Options validées de la ligne de commande."""

    map_path: Path
    visual: bool = False
    color: bool = True
    animate: bool = False
    delay: float = 0.1
    gui: str = "auto"
    turn_delay: float = 0.55
    width: int = 1000
    height: int = 700
    output: Path | None = None
    max_turns: int = 500
    stall_limit: int = 30
    link_occupancy: int = 1
    policy: str = "drain"
    debug: bool = False


class CliParser:
    """Transforme les arguments en ``CliOptions``."""

    def parse(self, argv: Sequence[str] | None = None) -> CliOptions:
        """Parse les arguments et retourne une configuration."""
        parser = argparse.ArgumentParser(
            prog="fly-in",
            description=(
                "Simulation de routage de drones dans un réseau de zones."
            ),
        )
        parser.add_argument(
            "map",
            type=Path,
            help="fichier de carte à simuler",
        )
        parser.add_argument(
            "-v",
            "--visual",
            action="store_true",
            help="afficher le tableau de bord terminal sur stderr",
        )
        parser.add_argument(
            "--no-color",
            action="store_true",
            help="désactiver les couleurs ANSI",
        )
        parser.add_argument(
            "--animate",
            action="store_true",
            help="animer le tableau de bord (terminal interactif)",
        )
        parser.add_argument(
            "--delay",
            type=float,
            default=0.1,
            help="délai de l'animation du tableau de bord terminal",
        )
        parser.add_argument(
            "--gui",
            choices=("auto", "pygame", "raylib", "none"),
            default="auto",
            help=(
                "interface graphique : auto (Pygame puis Raylib), "
                "pygame, raylib ou none"
            ),
        )
        parser.add_argument(
            "--turn-delay",
            type=float,
            default=0.55,
            help="durée d'animation d'un tour dans la fenêtre graphique",
        )
        parser.add_argument(
            "--width",
            type=int,
            default=1000,
            help="largeur de la fenêtre graphique",
        )
        parser.add_argument(
            "--height",
            type=int,
            default=700,
            help="hauteur de la fenêtre graphique",
        )
        parser.add_argument(
            "--output",
            type=Path,
            default=None,
            help="écrire les mouvements dans un fichier",
        )
        parser.add_argument(
            "--max-turns",
            type=int,
            default=500,
            help="garde-fou sur le nombre de tours",
        )
        parser.add_argument(
            "--stall-limit",
            type=int,
            default=30,
            help="nombre de tours sans mouvement avant deadlock",
        )
        parser.add_argument(
            "--link-occupancy",
            type=int,
            choices=(1, 2),
            default=1,
            help=(
                "nombre de tours pendant lesquels un transit restricted "
                "occupe la connexion (1 ou 2)"
            ),
        )
        parser.add_argument(
            "--policy",
            choices=("drain", "critical", "fifo"),
            default="drain",
            help="politique de priorité du scheduler",
        )
        parser.add_argument(
            "--debug",
            action="store_true",
            help="afficher la trace Python en cas d'erreur inattendue",
        )
        namespace = parser.parse_args(argv)
        if int(namespace.max_turns) <= 0:
            parser.error("--max-turns doit être un entier positif")
        if int(namespace.stall_limit) <= 0:
            parser.error("--stall-limit doit être un entier positif")
        if float(namespace.delay) < 0:
            parser.error("--delay doit être positif ou nul")
        if float(namespace.turn_delay) < 0:
            parser.error("--turn-delay doit être positif ou nul")
        if int(namespace.width) < 320 or int(namespace.height) < 320:
            parser.error("--width et --height doivent valoir au moins 320")
        return CliOptions(
            map_path=namespace.map,
            visual=bool(namespace.visual),
            color=not bool(namespace.no_color),
            animate=bool(namespace.animate),
            delay=float(namespace.delay),
            gui=str(namespace.gui),
            turn_delay=float(namespace.turn_delay),
            width=int(namespace.width),
            height=int(namespace.height),
            output=namespace.output,
            max_turns=int(namespace.max_turns),
            stall_limit=int(namespace.stall_limit),
            link_occupancy=int(namespace.link_occupancy),
            policy=str(namespace.policy),
            debug=bool(namespace.debug),
        )


class Application:
    """Construit et exécute la simulation."""

    def __init__(self, options: CliOptions) -> None:
        self.options = options

    def run(self) -> int:
        """Exécute le programme et retourne un code de sortie."""
        writer: OutputWriter = StdoutWriter()
        visualizer: Visualizer = NullVisualizer()
        try:
            parsed = Parser(self.options.map_path).parse()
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
            config = SimulationConfig(
                max_turns=self.options.max_turns,
                stall_limit=self.options.stall_limit,
                link_occupancy_turns=self.options.link_occupancy,
                priority_policy=self.options.policy,
            )
            scheduler = Scheduler(graph, pathfinder, config)
            visualizer = self._build_visualizer()
            writer = self._build_writer()
            simulation = Simulation(
                graph=graph,
                drones=drones,
                pathfinder=pathfinder,
                scheduler=scheduler,
                visualizer=visualizer,
                writer=writer,
                config=config,
                map_name=self.options.map_path.name,
            )
            result = simulation.run()
            if not result.success:
                if result.reason:
                    print(f"fly-in: {result.reason}", file=sys.stderr)
                return 0
            if not self.options.visual:
                self._print_summary(result)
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
            print(
                f"fly-in: erreur d'encodage (UTF-8 attendu): {exc}",
                file=sys.stderr,
            )
            return 1
        except OSError as exc:
            print(f"fly-in: erreur fichier: {exc}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print("fly-in: interrompu", file=sys.stderr)
            return 130
        except Exception as exc:  # garde-fou : ne jamais crasher
            print(
                f"fly-in: erreur interne: {exc}",
                file=sys.stderr,
            )
            if self.options.debug:
                traceback.print_exc()
            return 1
        finally:
            # Le nettoyage ne doit jamais masquer le résultat de la partie.
            try:
                writer.close()
            except Exception:
                pass
            try:
                visualizer.close()
            except Exception:
                pass

    def _build_visualizer(self) -> Visualizer:
        """Crée le visualiseur demandé.

        Si ``--gui auto`` est utilisé et qu'aucune interface graphique n'est
        disponible, on bascule sur le tableau de bord terminal pour que
        l'utilisateur voie quand même la simulation.
        """
        gui = self._build_gui_visualizer()
        gui_requested = self.options.gui != "none"
        terminal: TerminalVisualizer | None = None
        if self.options.visual or (gui_requested and gui is None):
            terminal = TerminalVisualizer(
                stream=sys.stderr,
                color=self.options.color,
                animate=self.options.animate,
                delay=self.options.delay,
            )
        if gui is not None and terminal is not None:
            return CompositeVisualizer([gui, terminal])
        if gui is not None:
            return gui
        if terminal is not None:
            return terminal
        return NullVisualizer()

    def _build_gui_visualizer(self) -> Visualizer | None:
        """Essaie de construire Pygame ou Raylib."""
        if self.options.gui == "none":
            return None
        title = f"Fly-in - {self.options.map_path.name}"
        if self.options.gui == "pygame":
            return self._make_pygame(title)
        if self.options.gui == "raylib":
            return self._make_raylib(title)

        errors: list[str] = []
        try:
            return self._make_pygame(title)
        except GuiUnavailable as exc:
            errors.append(f"pygame: {exc}")
        try:
            return self._make_raylib(title)
        except GuiUnavailable as exc:
            errors.append(f"raylib: {exc}")
        print(
            "fly-in: aucune interface graphique disponible ("
            + " | ".join(errors)
            + "), bascule sur le tableau de bord terminal",
            file=sys.stderr,
        )
        return None

    def _make_pygame(self, title: str) -> Visualizer:
        """Importe et construit le visualiseur Pygame."""
        from flyin.visualization.pygame_view import PygameVisualizer

        return PygameVisualizer(
            width=self.options.width,
            height=self.options.height,
            turn_delay=self.options.turn_delay,
            title=title,
        )

    def _make_raylib(self, title: str) -> Visualizer:
        """Importe et construit le visualiseur Raylib."""
        from flyin.visualization.raylib_view import RaylibVisualizer

        return RaylibVisualizer(
            width=self.options.width,
            height=self.options.height,
            turn_delay=self.options.turn_delay,
            title=title,
        )

    def _build_writer(self) -> OutputWriter:
        """Crée le writer demandé."""
        if self.options.output is None:
            return StdoutWriter()
        return FileWriter(self.options.output)

    def _print_summary(self, result: SimulationResult) -> None:
        """Affiche un résumé sur stderr, sans polluer stdout."""
        print(
            f"fly-in: {result.stats.summary()}",
            file=sys.stderr,
        )
