"""Visualiseur Raylib animé.

Même principe que la version Pygame : la carte est dessinée, puis chaque
drone est interpolé entre son point de départ et son point d'arrivée à chaque
tour. La fenêtre s'ouvre automatiquement au lancement.

Commandes : ESPACE pour mettre en pause, ÉCHAP pour quitter.
"""

from __future__ import annotations

import importlib
import time
from typing import TYPE_CHECKING, Any

from flyin.errors import GuiUnavailable
from flyin.models import DroneState, ZoneType
from flyin.models import RenderState, TurnRecord
from flyin.visualization.assets import DroneAssets
from flyin.visualization.base import Visualizer
from flyin.visualization.gui_common import (
    DELIVERED_OFFSETS,
    DroneTransition,
    GuiColors,
    ScreenLayout,
    build_transitions,
    ensure_display,
)

if TYPE_CHECKING:
    from flyin.simulation import SimulationResult


_FUNCTION_NAMES: dict[str, str] = {
    "init_window": "InitWindow",
    "is_window_ready": "IsWindowReady",
    "set_target_fps": "SetTargetFPS",
    "set_trace_log_level": "SetTraceLogLevel",
    "close_window": "CloseWindow",
    "window_should_close": "WindowShouldClose",
    "is_key_pressed": "IsKeyPressed",
    "begin_drawing": "BeginDrawing",
    "end_drawing": "EndDrawing",
    "clear_background": "ClearBackground",
    "draw_rectangle": "DrawRectangle",
    "draw_line_ex": "DrawLineEx",
    "draw_circle": "DrawCircle",
    "draw_circle_lines": "DrawCircleLines",
    "draw_text": "DrawText",
    "measure_text": "MeasureText",
    "load_texture": "LoadTexture",
    "draw_texture": "DrawTexture",
    "draw_texture_pro": "DrawTexturePro",
    "unload_texture": "UnloadTexture",
    "begin_blend_mode": "BeginBlendMode",
    "end_blend_mode": "EndBlendMode",
}


class _RaylibApi:
    """Adaptateur entre ``pyray`` (snake_case) et ``raylib`` (CamelCase).

    Le paquet PyPI ``raylib`` fournit généralement le module ``pyray`` avec
    des noms snake_case. Si seul le module ``raylib`` est disponible, on
    traduit les quelques fonctions utilisées vers leurs noms CamelCase.
    """

    def __init__(self, module: Any) -> None:
        self._module = module

    def __getattr__(self, name: str) -> Any:
        if hasattr(self._module, name):
            return getattr(self._module, name)
        mapped = _FUNCTION_NAMES.get(name)
        if mapped is not None and hasattr(self._module, mapped):
            return getattr(self._module, mapped)
        raise AttributeError(
            f"l'API Raylib ne fournit pas '{name}'"
        )


class RaylibVisualizer(Visualizer):
    """Affiche la simulation dans une fenêtre Raylib."""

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
            module: Any = importlib.import_module("pyray")
        except ImportError:
            try:
                module = importlib.import_module("raylib")
            except ImportError as exc:
                raise GuiUnavailable(
                    "raylib n'est pas installé. Lance : "
                    "uv sync --extra raylib"
                ) from exc
        self._rl: Any = _RaylibApi(module)
        try:
            self._rl.set_trace_log_level(self._rl.LOG_ERROR)
        except AttributeError:
            pass

        self.width = width
        self.height = height
        self.turn_delay = max(0.0, turn_delay)
        self.window_title = title
        self._closed = False
        self._paused = False
        self._layout: ScreenLayout | None = None
        self._last_state: RenderState | None = None
        self._assets = DroneAssets()
        self._textures: dict[int, Any] = {}

        try:
            self._rl.init_window(width, height, title)
            if not self._rl.is_window_ready():
                raise RuntimeError("fenêtre non initialisée")
            self._rl.set_target_fps(60)
        except Exception as exc:
            try:
                self._rl.close_window()
            except Exception:
                pass
            raise GuiUnavailable(
                f"impossible d'ouvrir la fenêtre Raylib : {exc}"
            ) from exc

    def on_start(self, state: RenderState) -> None:
        """Ouvre la fenêtre et dessine la position initiale."""
        self._layout = ScreenLayout(state.graph, self.width, self.height)
        transitions = self._static_transitions(state)
        self._draw(state, transitions, 0.0, None)
        self._pump_events()

    def on_turn(self, state: RenderState, record: TurnRecord) -> None:
        """Anime les déplacements du tour."""
        if self._closed:
            return
        self._last_state = state
        if self._layout is None:
            self._layout = ScreenLayout(
                state.graph, self.width, self.height
            )
        transitions = build_transitions(state, record, self._layout)
        duration = self.turn_delay
        if duration <= 0:
            self._draw(state, transitions, 1.0, None)
            self._pump_events()
            return

        started = time.perf_counter()
        while not self._rl.window_should_close():
            self._pump_events()
            if self._closed:
                return
            elapsed = time.perf_counter() - started
            if not self._paused:
                ratio = min(1.0, elapsed / duration)
            else:
                ratio = 0.0
                started = time.perf_counter()
            self._draw(state, transitions, ratio, None)
            if ratio >= 1.0 and not self._paused:
                break
        self._draw(state, transitions, 1.0, None)

    def on_end(self, result: SimulationResult) -> None:
        """Affiche le résultat final pendant un court instant."""
        if self._closed or self._last_state is None:
            return
        state = self._last_state
        transitions = self._static_transitions(state)
        started = time.perf_counter()
        while (
            not self._rl.window_should_close()
            and time.perf_counter() - started < 1.8
        ):
            self._pump_events()
            if self._closed:
                return
            self._draw(state, transitions, 1.0, result)

    def should_stop(self) -> bool:
        """Vrai si la fenêtre a été fermée."""
        return self._closed

    def close(self) -> None:
        """Ferme Raylib et libère les textures."""
        for texture in self._textures.values():
            if texture is not None:
                try:
                    self._rl.unload_texture(texture)
                except Exception:
                    pass
        try:
            self._rl.close_window()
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
        if self._rl.window_should_close():
            self._closed = True
        if self._rl.is_key_pressed(self._rl.KEY_ESCAPE):
            self._closed = True
        if self._rl.is_key_pressed(self._rl.KEY_SPACE):
            self._paused = not self._paused

    def _draw(
        self,
        state: RenderState,
        transitions: tuple[DroneTransition, ...],
        ratio: float,
        result: SimulationResult | None,
    ) -> None:
        """Dessine une image complète."""
        self._rl.begin_drawing()
        self._rl.clear_background(self._color(GuiColors.background))
        self._draw_header(state)
        self._draw_paths(transitions)
        self._draw_connections(state)
        self._draw_zones(state)
        self._draw_drones(transitions, ratio)
        self._draw_legend()
        if self._paused:
            self._text(
                "PAUSE",
                self.width / 2,
                self.height / 2,
                54,
                GuiColors.edge_active,
                center=True,
            )
        if result is not None:
            self._draw_result(result)
        self._rl.end_drawing()

    def _draw_header(self, state: RenderState) -> None:
        """Bandeau supérieur avec les compteurs."""
        self._rl.draw_rectangle(
            0, 0, self.width, 100, self._color(GuiColors.panel)
        )
        self._line(
            (0, 100),
            (self.width, 100),
            GuiColors.panel_border,
            2,
        )
        self._text(
            f"FLY-IN - {state.map_name}",
            28,
            18,
            30,
            GuiColors.text,
        )
        self._text(
            f"Tour {state.turn:02d}   "
            f"Livrés {state.delivered}/{state.total_drones}   "
            f"Mouvements {state.moves}   Attentes {state.waits}   "
            f"En vol {state.in_flight}",
            28,
            58,
            21,
            GuiColors.muted,
        )
        self._text(
            "ESPACE : pause    ECHAP : quitter",
            self.width - 28,
            24,
            18,
            GuiColors.muted,
            right=True,
        )

    def _draw_paths(
        self, transitions: tuple[DroneTransition, ...]
    ) -> None:
        """Dessine les itinéraires prévus en transparence."""
        self._rl.begin_blend_mode(self._rl.BLEND_ALPHA)
        for transition in transitions:
            points = transition.route_points
            if len(points) < 2:
                continue
            color = self._color(transition.color, 40)
            for first, second in zip(points, points[1:]):
                self._line(first, second, color, 2)
        self._rl.end_blend_mode()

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
            is_active = connection.label in active
            color = (
                GuiColors.edge_active if is_active else GuiColors.edge
            )
            self._line(first, second, color, 4 if is_active else 2)
            if connection.max_link_capacity > 1:
                middle = self._layout.connection_midpoint(connection)
                self._text(
                    f"x{connection.max_link_capacity}",
                    middle[0] + 6,
                    middle[1] - 18,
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

            above = (zone.x + zone.y) % 2 == 0
            name_y = point[1] - radius - 22 if above else point[1] + radius + 8
            info_y = point[1] + radius + 8 if above else point[1] - radius - 22
            self._text(
                self._layout.short_name(zone),
                point[0],
                name_y,
                13,
                GuiColors.text,
                center=True,
            )
            self._text(
                label,
                point[0],
                info_y,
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
                width = float(getattr(texture, "width", 64))
                height = float(getattr(texture, "height", 64))
                source = self._rl.Rectangle(0.0, 0.0, width, height)
                dest = self._rl.Rectangle(
                    point[0] - 20.0, point[1] - 20.0, 40.0, 40.0
                )
                origin = self._rl.Vector2(0.0, 0.0)
                self._rl.draw_texture_pro(
                    texture,
                    source,
                    dest,
                    origin,
                    0.0,
                    self._color(GuiColors.white),
                )
            else:
                self._circle(point, 10, transition.color)
                self._circle_outline(point, 10, GuiColors.white, 2)
            self._text(
                transition.label,
                point[0],
                point[1] - 35,
                16,
                GuiColors.white,
                center=True,
            )

    def _texture(self, drone_id: int) -> Any:
        """Charge la texture du drone, ou retourne ``None``."""
        if drone_id in self._textures:
            return self._textures[drone_id]
        path = self._assets.path_for(drone_id)
        texture: Any = None
        if path is not None:
            try:
                texture = self._rl.load_texture(str(path))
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
            self._text(label, x + 14, y - 9, 15, GuiColors.muted)
            x += 145

    def _draw_result(self, result: SimulationResult) -> None:
        """Affiche un panneau de fin par-dessus la carte."""
        self._rl.draw_rectangle(
            0,
            0,
            self.width,
            self.height,
            self._color((0, 0, 0), 160),
        )
        status = "TERMINE" if result.success else "ARRETE"
        self._text(
            status,
            self.width / 2,
            self.height / 2 - 70,
            58,
            GuiColors.green if result.success else GuiColors.red,
            center=True,
        )
        self._text(
            f"{result.turns} tours - {result.delivered}/"
            f"{result.total_drones} drones livres",
            self.width / 2,
            self.height / 2,
            26,
            GuiColors.text,
            center=True,
        )
        self._text(
            result.stats.summary(),
            self.width / 2,
            self.height / 2 + 40,
            20,
            GuiColors.muted,
            center=True,
        )

    def _text(
        self,
        text: str,
        x: float,
        y: float,
        size: int,
        color: tuple[int, int, int],
        *,
        center: bool = False,
        right: bool = False,
    ) -> None:
        """Dessine du texte, avec alignement optionnel."""
        text_color = self._color(color)
        width = self._rl.measure_text(text, size)
        draw_x = int(x)
        if center:
            draw_x -= width // 2
        elif right:
            draw_x -= width
        self._rl.draw_text(text, draw_x, int(y), size, text_color)

    def _circle(
        self,
        point: tuple[float, float],
        radius: float,
        color: tuple[int, int, int],
    ) -> None:
        """Dessine un cercle plein."""
        self._rl.draw_circle(
            int(point[0]),
            int(point[1]),
            radius,
            self._color(color),
        )

    def _circle_outline(
        self,
        point: tuple[float, float],
        radius: float,
        color: tuple[int, int, int],
        width: int,
    ) -> None:
        """Dessine le contour d'un cercle."""
        self._rl.draw_circle_lines(
            int(point[0]),
            int(point[1]),
            radius,
            self._color(color),
        )
        if width > 1:
            self._rl.draw_circle_lines(
                int(point[0]),
                int(point[1]),
                radius - 1,
                self._color(color),
            )

    def _line(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        color: Any,
        width: int,
    ) -> None:
        """Dessine une ligne épaisse."""
        start_vec = self._rl.Vector2(start[0], start[1])
        end_vec = self._rl.Vector2(end[0], end[1])
        render_color = (
            self._color(color) if isinstance(color, tuple) else color
        )
        self._rl.draw_line_ex(
            start_vec,
            end_vec,
            float(width),
            render_color,
        )

    def _color(
        self,
        color: tuple[int, ...],
        alpha: int = 255,
    ) -> Any:
        """Convertit un tuple RGB en couleur Raylib."""
        red = int(color[0])
        green = int(color[1])
        blue = int(color[2])
        if len(color) > 3:
            alpha = int(color[3])
        return self._rl.Color(red, green, blue, alpha)
