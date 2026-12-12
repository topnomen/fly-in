"""Visualiseur Pygame animé.

La fenêtre montre la carte, les zones, les connexions et les drones. À
chaque tour, chaque drone est interpolé entre sa position de départ et sa
position d'arrivée : on voit donc les drones voler d'un point à l'autre.

Commandes : ESPACE pour mettre en pause, ÉCHAP pour quitter.
"""

from __future__ import annotations

import importlib
import os
import time
from typing import TYPE_CHECKING, Any

from errors import GuiUnavailable
from models import DroneState, ZoneType
from models import RenderState, TurnRecord
from assets import DroneAssets
from base import Visualizer
from gui_common import (
    DELIVERED_OFFSETS,
    DroneTransition,
    GuiColors,
    ScreenLayout,
    build_transitions,
    ensure_display,
)

# Pygame affiche sinon un banner sur stdout, ce qui casserait la sortie
# obligatoire ``D1-A``. Il faut le désactiver avant l'import du module.
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

# Mesa (pilote graphique Linux) écrit des messages de diagnostic verbeux sur
# stderr ("Failed to query drm device", etc.). On impose le rendu logiciel
# pour les couper : la sortie reste propre pendant la défense.
os.environ.setdefault("MESA_DEBUG", "silent")
os.environ.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")

if TYPE_CHECKING:
    from simulation import SimulationResult


class PygameVisualizer(Visualizer):
    """Affiche la simulation dans une fenêtre Pygame."""

    def __init__(
        self,
        *,
        width: int = 1800,
        height: int = 950,
        turn_delay: float = 0.55,
        title: str = "Fly-in",
    ) -> None:
        ensure_display()
        try:
            self._pg: Any = importlib.import_module("pygame")
        except ImportError as exc:
            raise GuiUnavailable(
                "pygame n'est pas installé. Lance : "
                "uv sync --extra pygame"
            ) from exc

        self.width = width
        self.height = height
        self.turn_delay = max(0.0, turn_delay)
        self.window_title = title
        self._closed = False
        self._paused = False
        self._layout: ScreenLayout | None = None
        self._last_state: RenderState | None = None
        self._fonts: dict[int, Any] = {}
        self._assets = DroneAssets()
        self._textures: dict[int, Any] = {}

        try:
            self._pg.init()
            self._screen: Any = self._pg.display.set_mode((width, height))
            self._pg.display.set_caption(title)
        except Exception as exc:
            try:
                self._pg.quit()
            except Exception:
                pass
            raise GuiUnavailable(
                f"impossible d'ouvrir la fenêtre Pygame : {exc}"
            ) from exc

        self._clock: Any = self._pg.time.Clock()

    def on_start(self, state: RenderState) -> None:
        """Ouvre la fenêtre et dessine la position initiale."""
        self._layout = ScreenLayout(state.graph, self.width, self.height)
        transitions = self._static_transitions(state)
        self._draw(state, transitions, 0.0, None)
        self._pg.display.flip()
        self._pump_events()

    def on_turn(self, state: RenderState, record: TurnRecord) -> None:
        """Anime les déplacements du tour."""
        if self._closed:
            return
        if self._layout is None:
            self._layout = ScreenLayout(
                state.graph, self.width, self.height
            )
        transitions = build_transitions(state, record, self._layout)
        duration = self.turn_delay
        if duration <= 0:
            self._draw(state, transitions, 1.0, None)
            self._pg.display.flip()
            self._pump_events()
            return

        elapsed = 0.0
        while elapsed < duration:
            self._pump_events()
            if self._closed:
                return
            delta = self._clock.tick(60) / 1000.0
            if not self._paused:
                elapsed += delta
            ratio = min(1.0, elapsed / duration)
            self._draw(state, transitions, ratio, None)
            self._pg.display.flip()
        self._draw(state, transitions, 1.0, None)
        self._pg.display.flip()

    def on_end(self, result: SimulationResult) -> None:
        """Affiche le résultat final pendant un court instant."""
        if self._closed or self._layout is None:
            return
        state = self._last_state
        if state is None:
            return
        transitions = self._static_transitions(state)
        started = time.perf_counter()
        while time.perf_counter() - started < 10.8:
            self._pump_events()
            if self._closed:
                return
            self._clock.tick(60)
            self._draw(state, transitions, 1.0, result)
            self._pg.display.flip()

    def should_stop(self) -> bool:
        """Vrai si la fenêtre a été fermée."""
        return self._closed

    def close(self) -> None:
        """Ferme Pygame."""
        try:
            self._pg.quit()
        except Exception:
            pass

    def _static_transitions(
        self, state: RenderState
    ) -> tuple[DroneTransition, ...]:
        """Transitions immobiles, pour l'image initiale et finale."""
        if self._layout is None:
            return ()
        record = TurnRecord(turn=state.turn)
        transitions: tuple[DroneTransition, ...] = build_transitions(
            state, record, self._layout
        )
        return transitions

    def _pump_events(self) -> None:
        """Traite les événements clavier et fenêtre."""
        for event in self._pg.event.get():
            if event.type == self._pg.QUIT:
                self._closed = True
            elif event.type == self._pg.KEYDOWN:
                if event.key == self._pg.K_ESCAPE:
                    self._closed = True
                elif event.key == self._pg.K_SPACE:
                    self._paused = not self._paused

    def _draw(
        self,
        state: RenderState,
        transitions: tuple[DroneTransition, ...],
        ratio: float,
        result: SimulationResult | None,
    ) -> None:
        """Dessine une image complète."""
        self._last_state = state
        if self._layout is None:
            return
        screen = self._screen
        screen.fill(GuiColors.background)
        self._draw_header(state)
        self._draw_paths(state, transitions)
        self._draw_connections(state)
        self._draw_zones(state)
        self._draw_drones(transitions, ratio)
        self._draw_legend()
        if self._paused:
            self._text(
                "PAUSE",
                (self.width / 2, self.height / 2),
                54,
                GuiColors.edge_active,
                center=True,
            )
        if result is not None:
            self._draw_result(result)

    def _draw_header(self, state: RenderState) -> None:
        """Bandeau supérieur avec les compteurs."""
        self._rect(
            (0, 0, self.width, 100),
            GuiColors.panel,
        )
        self._line(
            (0, 100),
            (self.width, 100),
            GuiColors.panel_border,
            2,
        )
        self._text(
            f"FLY-IN - {state.map_name}",
            (28, 18),
            30,
            GuiColors.text,
        )
        self._text(
            f"Tour {state.turn:02d}   "
            f"Livrés {state.delivered}/{state.total_drones}   "
            f"Mouvements {state.moves}   Attentes {state.waits}   "
            f"En vol {state.in_flight}",
            (28, 58),
            21,
            GuiColors.muted,
        )
        self._text(
            "ESPACE : pause    ÉCHAP : quitter",
            (self.width - 28, 24),
            18,
            GuiColors.muted,
            right=True,
        )

    def _draw_paths(
        self,
        state: RenderState,
        transitions: tuple[DroneTransition, ...],
    ) -> None:
        """Dessine les itinéraires prévus en transparence."""
        if self._layout is None:
            return
        surface = self._pg.Surface(
            (self.width, self.height), self._pg.SRCALPHA
        )
        for transition in transitions:
            if len(transition.route_points) < 2:
                continue
            color = GuiColors.with_alpha(transition.color, 35)
            self._pg.draw.lines(
                surface,
                color,
                False,
                transition.route_points,
                2,
            )
        self._screen.blit(surface, (0, 0))

    def _draw_connections(self, state: RenderState) -> None:
        """Dessine les connexions du graphe."""
        if self._layout is None:
            return
        active = {
            drone.in_flight_on
            for drone in state.drones
            if drone.in_flight_on is not None
        }
        for connection in state.graph.connections():
            first = self._layout.zone_point(connection.zone_a)
            second = self._layout.zone_point(connection.zone_b)
            color = (
                GuiColors.edge_active
                if connection.label in active
                else GuiColors.edge
            )
            width = 4 if connection.label in active else 2
            self._line(first, second, color, width)
            if connection.max_link_capacity > 1:
                middle = self._layout.connection_midpoint(connection)
                self._text(
                    f"x{connection.max_link_capacity}",
                    (middle[0] + 6, middle[1] - 18),
                    15,
                    GuiColors.muted,
                )

    def _draw_zones(self, state: RenderState) -> None:
        """Dessine les zones, leurs noms et leurs capacités."""
        if self._layout is None:
            return
        for zone in state.graph.zones():
            point = self._layout.zone_point(zone)
            radius = self._layout.zone_radius(zone)
            fill = GuiColors.zone_fill(zone)
            self._circle(point, radius, fill)
            self._circle_outline(point, radius, GuiColors.white, 2)
            if zone.zone_type is ZoneType.BLOCKED:
                self._line(
                    (point[0] - radius * 0.5, point[1] - radius * 0.5),
                    (point[0] + radius * 0.5, point[1] + radius * 0.5),
                    GuiColors.red,
                    3,
                )
                self._line(
                    (point[0] + radius * 0.5, point[1] - radius * 0.5),
                    (point[0] - radius * 0.5, point[1] + radius * 0.5),
                    GuiColors.red,
                    3,
                )
            if zone.role.value == "end":
                occupancy = state.delivered
            else:
                occupancy = state.occupancy.zone_count(zone)
            capacity = "inf" if zone.capacity is None else str(zone.capacity)
            label = f"{occupancy}/{capacity}"
            if zone.zone_type is ZoneType.PRIORITY:
                label = f"P {label}"
            elif zone.zone_type is ZoneType.RESTRICTED:
                label = f"R {label}"
            elif zone.zone_type is ZoneType.BLOCKED:
                label = "X"

            # On alterne les étiquettes au-dessus et en dessous des zones :
            # sur la carte challenger, les zones sont très nombreuses.
            above = (zone.x + zone.y) % 2 == 0
            name_y = point[1] - radius - 8 if above else point[1] + radius + 8
            info_y = point[1] + radius + 8 if above else point[1] - radius - 18
            self._text(
                self._layout.short_name(zone),
                (point[0], name_y),
                12,
                GuiColors.text,
                center=True,
            )
            self._text(
                label,
                (point[0], info_y),
                11,
                GuiColors.muted,
                center=True,
            )

    def _draw_drones(
        self,
        transitions: tuple[DroneTransition, ...],
        ratio: float,
    ) -> None:
        """Dessine les drones à leur position interpolée."""
        for index, transition in enumerate(transitions):
            point = transition.position(ratio)
            if transition.state is DroneState.DELIVERED:
                offset = DELIVERED_OFFSETS[index % len(DELIVERED_OFFSETS)]
                point = (point[0] + offset[0], point[1] + offset[1])
                self._circle(point, 6, GuiColors.green)
                continue
            texture = self._texture(transition.drone_id)
            if texture is not None:
                self._circle_outline(point, 17, transition.color, 2)
                rect = texture.get_rect(
                    center=(int(point[0]), int(point[1]))
                )
                self._screen.blit(texture, rect)
            else:
                self._circle(point, 10, transition.color)
                self._circle_outline(point, 10, GuiColors.white, 2)
            self._text(
                transition.label,
                (point[0], point[1] - 30),
                16,
                GuiColors.white,
                center=True,
            )

    def _texture(self, drone_id: int) -> Any:
        """Charge l'image du drone, ou retourne ``None``."""
        if drone_id in self._textures:
            return self._textures[drone_id]
        path = self._assets.path_for(drone_id)
        texture: Any = None
        if path is not None:
            try:
                texture = self._pg.image.load(str(path)).convert_alpha()
                texture = self._pg.transform.smoothscale(texture, (40, 40))
            except Exception:
                texture = None
        self._textures[drone_id] = texture
        return texture

    def _draw_legend(self) -> None:
        """Affiche la légende en bas de la fenêtre."""
        y = self.height - 32
        items = [
            ("START", GuiColors.start),
            ("END", GuiColors.end),
            ("PRIORITY", GuiColors.priority),
            ("RESTRICTED", GuiColors.restricted),
            ("BLOCKED", GuiColors.blocked),
        ]
        x = 28
        for label, color in items:
            self._circle((x, y), 7, color)
            self._text(label, (x + 14, y - 9), 15, GuiColors.muted)
            x += 145

    def _draw_result(self, result: SimulationResult) -> None:
        """Affiche un panneau de fin par-dessus la carte."""
        overlay = self._pg.Surface(
            (self.width, self.height), self._pg.SRCALPHA
        )
        overlay.fill((0, 0, 0, 150))
        self._screen.blit(overlay, (0, 0))
        status = "TERMINÉ" if result.success else "ARRÊTÉ"
        self._text(
            status,
            (self.width / 2, self.height / 2 - 50),
            58,
            GuiColors.green if result.success else GuiColors.red,
            center=True,
        )
        self._text(
            f"{result.turns} tours - {result.delivered}/"
            f"{result.total_drones} drones livrés",
            (self.width / 2, self.height / 2 + 10),
            26,
            GuiColors.text,
            center=True,
        )
        self._text(
            result.stats.summary(),
            (self.width / 2, self.height / 2 + 50),
            20,
            GuiColors.muted,
            center=True,
        )

    def _text(
        self,
        text: str,
        position: tuple[float, float],
        size: int,
        color: tuple[int, int, int],
        *,
        center: bool = False,
        right: bool = False,
    ) -> None:
        """Dessine du texte avec une police mise en cache."""
        font = self._font(size)
        surface = font.render(text, True, color)
        rect = surface.get_rect()
        if center:
            rect.center = (int(position[0]), int(position[1]))
        elif right:
            rect.topright = (int(position[0]), int(position[1]))
        else:
            rect.topleft = (int(position[0]), int(position[1]))
        self._screen.blit(surface, rect)

    def _font(self, size: int) -> Any:
        """Retourne une police de la taille demandée."""
        if size not in self._fonts:
            self._fonts[size] = self._pg.font.Font(None, size)
        return self._fonts[size]

    def _circle(
        self,
        point: tuple[float, float],
        radius: float,
        color: tuple[int, int, int],
    ) -> None:
        """Dessine un cercle plein."""
        self._pg.draw.circle(
            self._screen,
            color,
            (int(point[0]), int(point[1])),
            int(radius),
        )

    def _circle_outline(
        self,
        point: tuple[float, float],
        radius: float,
        color: tuple[int, int, int],
        width: int,
    ) -> None:
        """Dessine le contour d'un cercle."""
        self._pg.draw.circle(
            self._screen,
            color,
            (int(point[0]), int(point[1])),
            int(radius),
            width,
        )

    def _line(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        color: tuple[int, ...],
        width: int,
    ) -> None:
        """Dessine une ligne."""
        self._pg.draw.line(
            self._screen,
            color,
            (int(start[0]), int(start[1])),
            (int(end[0]), int(end[1])),
            width,
        )

    def _rect(
        self,
        rect: tuple[int, int, int, int],
        color: tuple[int, int, int],
    ) -> None:
        """Dessine un rectangle plein."""
        self._pg.draw.rect(self._screen, color, rect)
