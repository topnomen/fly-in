"""Point d'entrée de Fly-in.

Les arguments sont lus avec ``sys.argv``, sans argparse. C'est volontaire :
le code reste court et facile à suivre pour un débutant.

Exemples ::

    fly-in data/maps/easy/01_linear_path.txt
    fly-in data/maps/medium/03_priority_puzzle.txt --gui pygame
    fly-in data/maps/challenger/01_the_impossible_dream.txt --gui raylib
    cat map.txt | fly-in - --gui none
"""

from __future__ import annotations

import sys
import traceback
from dataclasses import dataclass
from pathlib import Path

from flyin.errors import FlyInError, GuiUnavailable, ParseError
from flyin.models import Drone, Route
from flyin.output import Output
from flyin.parser import Parser
from flyin.pathfinding import Pathfinder, RouteAllocator
from flyin.simulation import (
    Scheduler,
    Simulation,
    SimulationConfig,
)
from flyin.visualization import (
    CompositeVisualizer,
    NullVisualizer,
    TerminalVisualizer,
    Visualizer,
)

USAGE = """\
Usage : fly-in <carte> [options]

Options :
  --gui auto|pygame|raylib|none  interface graphique (défaut : auto)
  --turn-delay SECONDES          durée d'un tour animé (défaut : 0.55)
  --width N --height N           taille de la fenêtre (défaut : 1800x950)
  --visual                       tableau de bord terminal
  --no-color                     pas de couleurs ANSI
  --animate                      anime le tableau de bord terminal
  --delay SECONDES               délai du tableau de bord terminal
  --output FICHIER               écrit les mouvements dans un fichier
  --max-turns N                  garde-fou (défaut : 500)
  --stall-limit N                tours sans mouvement avant erreur
  --link-occupancy 1|2           occupation d'un lien restricted
  --policy drain|critical|fifo   priorité du scheduler
  --debug                        affiche la trace Python
  -h, --help                     affiche cette aide

La carte peut valoir '-' pour lire stdin.
"""


@dataclass(frozen=True, slots=True)
class Options:
    """Options de la ligne de commande."""

    map_path: str
    gui: str = "auto"
    turn_delay: float = 0.55
    width: int = 1800
    height: int = 950
    visual: bool = False
    color: bool = True
    animate: bool = False
    delay: float = 0.1
    output: Path | None = None
    max_turns: int = 500
    stall_limit: int = 30
    link_occupancy: int = 1
    policy: str = "drain"
    debug: bool = False


def parse_args(argv: list[str]) -> Options:
    """Parse ``sys.argv`` à la main."""
    if not argv or argv[0] in ("-h", "--help"):
        print(USAGE)
        raise SystemExit(0)

    map_path = argv[0]
    values = {
        "gui": "auto",
        "turn-delay": "0.55",
        "width": "1800",
        "height": "950",
        "delay": "0.1",
        "max-turns": "500",
        "stall-limit": "30",
        "link-occupancy": "1",
        "policy": "drain",
    }
    flags = {
        "visual": False,
        "no-color": False,
        "animate": False,
        "debug": False,
    }
    output: Path | None = None

    index = 1
    while index < len(argv):
        arg = argv[index]
        if arg in ("-h", "--help"):
            print(USAGE)
            raise SystemExit(0)
        if arg == "--visual":
            flags["visual"] = True
        elif arg == "--no-color":
            flags["no-color"] = True
        elif arg == "--animate":
            flags["animate"] = True
        elif arg == "--debug":
            flags["debug"] = True
        elif arg == "--output":
            index += 1
            if index >= len(argv):
                raise SystemExit("fly-in: --output attend un fichier")
            output = Path(argv[index])
        elif arg.startswith("--"):
            key = arg[2:]
            if key not in values:
                raise SystemExit(f"fly-in: option inconnue : {arg}")
            index += 1
            if index >= len(argv):
                raise SystemExit(f"fly-in: {arg} attend une valeur")
            values[key] = argv[index]
        else:
            raise SystemExit(f"fly-in: argument inconnu : {arg}")
        index += 1

    gui = values["gui"]
    if gui not in ("auto", "pygame", "raylib", "none"):
        raise SystemExit(
            "fly-in: --gui doit valoir auto, pygame, raylib ou none"
        )
    if values["policy"] not in ("drain", "critical", "fifo"):
        raise SystemExit("fly-in: --policy invalide")

    try:
        options = Options(
            map_path=map_path,
            gui=gui,
            turn_delay=float(values["turn-delay"]),
            width=int(values["width"]),
            height=int(values["height"]),
            visual=flags["visual"],
            color=not flags["no-color"],
            animate=flags["animate"],
            delay=float(values["delay"]),
            output=output,
            max_turns=int(values["max-turns"]),
            stall_limit=int(values["stall-limit"]),
            link_occupancy=int(values["link-occupancy"]),
            policy=values["policy"],
            debug=flags["debug"],
        )
    except ValueError as exc:
        raise SystemExit(f"fly-in: valeur invalide ({exc})") from exc

    if options.turn_delay < 0 or options.delay < 0:
        raise SystemExit("fly-in: les délais doivent être positifs")
    if options.width < 320 or options.height < 320:
        raise SystemExit("fly-in: la fenêtre doit faire au moins 320x320")
    if options.max_turns <= 0 or options.stall_limit <= 0:
        raise SystemExit("fly-in: les limites doivent être positives")
    if options.link_occupancy not in (1, 2):
        raise SystemExit("fly-in: --link-occupancy doit valoir 1 ou 2")
    return options


class Application:
    """Assemble et lance la simulation."""

    def __init__(self, options: Options) -> None:
        self.options = options

    def run(self) -> int:
        """Exécute le programme et retourne un code de sortie."""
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
                max_turns=self.options.max_turns,
                stall_limit=self.options.stall_limit,
                link_occupancy_turns=self.options.link_occupancy,
                priority_policy=self.options.policy,
            )
            scheduler = Scheduler(graph, config)
            visualizer = self._visualizer()
            writer = Output(path=self.options.output)
            simulation = Simulation(
                graph,
                drones,
                scheduler,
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
            if not self.options.visual:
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
            if self.options.debug:
                traceback.print_exc()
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
        """Choisit la fenêtre graphique ou le tableau de bord."""
        gui = self._gui()
        requested = self.options.gui != "none"
        terminal: TerminalVisualizer | None = None
        if self.options.visual or (requested and gui is None):
            terminal = TerminalVisualizer(
                sys.stderr,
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

    def _gui(self) -> Visualizer | None:
        """Essaie Pygame puis Raylib."""
        if self.options.gui == "none":
            return None
        title = f"Fly-in - {Path(self.options.map_path).name}"
        if self.options.gui == "pygame":
            return self._pygame(title)
        if self.options.gui == "raylib":
            return self._raylib(title)

        errors: list[str] = []
        try:
            return self._pygame(title)
        except GuiUnavailable as exc:
            errors.append(f"pygame: {exc}")
        try:
            return self._raylib(title)
        except GuiUnavailable as exc:
            errors.append(f"raylib: {exc}")
        print(
            "fly-in: aucune GUI disponible ("
            + " | ".join(errors)
            + "), bascule terminal",
            file=sys.stderr,
        )
        return None

    def _pygame(self, title: str) -> Visualizer:
        """Construit le visualiseur Pygame."""
        from flyin.visualization.pygame_view import PygameVisualizer

        return PygameVisualizer(
            width=self.options.width,
            height=self.options.height,
            turn_delay=self.options.turn_delay,
            title=title,
        )

    def _raylib(self, title: str) -> Visualizer:
        """Construit le visualiseur Raylib."""
        from flyin.visualization.raylib_view import RaylibVisualizer

        return RaylibVisualizer(
            width=self.options.width,
            height=self.options.height,
            turn_delay=self.options.turn_delay,
            title=title,
        )


def main(argv: list[str] | None = None) -> int:
    """Point d'entrée."""
    args = sys.argv[1:] if argv is None else list(argv)
    try:
        options = parse_args(args)
    except SystemExit as exc:
        code = exc.code
        if isinstance(code, int):
            return code
        print(code, file=sys.stderr)
        return 2
    return Application(options).run()
