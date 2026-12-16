"""Common utilities for Pygame and Raylib visualizers.

Both libraries draw with different APIs, but they need the same information:

- a projection of map coordinates to screen coordinates;
- a color per zone type;
- a stable color per drone;
- interpolation between start and end positions of a turn,
  so drones appear to "fly" from point to point.

This module depends on neither Pygame nor Raylib. It must never be
imported by the simulation core.
"""

from __future__ import annotations

import colorsys
import os
import sys
from dataclasses import dataclass

from errors import GuiUnavailable
from models import (
    ActionKind,
    Connection,
    DroneState,
    DroneSnapshot,
    Graph,
    RenderState,
    TurnRecord,
    Zone,
    ZoneType,
)

Point = tuple[float, float]
RGB = tuple[int, int, int]

# Small offsets to prevent delivered drones from overlapping on
# the end zone. Values are in pixels.
DELIVERED_OFFSETS: tuple[Point, ...] = (
    (0.0, -34.0),
    (34.0, 0.0),
    (0.0, 34.0),
    (-34.0, 0.0),
    (24.0, -24.0),
    (24.0, 24.0),
    (-24.0, 24.0),
    (-24.0, -24.0),
)

_NAMED_COLORS: dict[str, RGB] = {
    "red": (230, 70, 70),
    "green": (70, 210, 120),
    "blue": (70, 140, 240),
    "yellow": (240, 210, 70),
    "cyan": (70, 210, 220),
    "magenta": (225, 80, 190),
    "orange": (245, 160, 60),
    "gray": (130, 135, 145),
    "grey": (130, 135, 145),
    "white": (230, 235, 245),
    "black": (25, 27, 35),
}


def ensure_display() -> None:
    """Check that a display server seems available.

    On Linux, without ``DISPLAY`` or ``WAYLAND_DISPLAY``, opening a window
    fails. Raise a clear error before initializing the library,
    rather than letting an obscure message or crash occur.
    """
    if sys.platform.startswith("linux"):
        if not os.environ.get("DISPLAY") and not os.environ.get(
            "WAYLAND_DISPLAY"
        ):
            raise GuiUnavailable(
                "no display detected "
                "(DISPLAY and WAYLAND_DISPLAY are absent)"
            )


def lerp(start: Point, end: Point, ratio: float) -> Point:
    """Linearly interpolate between two points."""
    return (
        start[0] + (end[0] - start[0]) * ratio,
        start[1] + (end[1] - start[1]) * ratio,
    )


def smoothstep(ratio: float) -> float:
    """Smooth the start and end of the animation."""
    clamped = max(0.0, min(1.0, ratio))
    return clamped * clamped * (3.0 - 2.0 * clamped)


class GuiColors:
    """Common RGB colors for both graphical interfaces."""

    background: RGB = (18, 20, 28)
    panel: RGB = (28, 31, 42)
    panel_border: RGB = (60, 68, 88)
    text: RGB = (230, 235, 245)
    muted: RGB = (150, 160, 180)
    edge: RGB = (78, 88, 108)
    edge_active: RGB = (245, 205, 80)
    start: RGB = (65, 145, 245)
    end: RGB = (225, 80, 190)
    normal: RGB = (205, 210, 220)
    priority: RGB = (70, 210, 120)
    restricted: RGB = (245, 165, 60)
    blocked: RGB = (100, 105, 115)
    white: RGB = (245, 248, 255)
    red: RGB = (230, 70, 70)
    green: RGB = (70, 210, 120)

    @staticmethod
    def zone_fill(zone: Zone) -> RGB:
        """Return the fill color for a zone."""
        if zone.color:
            named = _NAMED_COLORS.get(zone.color.lower())
            if named is not None:
                return named
        if zone.role.value == "start":
            return GuiColors.start
        if zone.role.value == "end":
            return GuiColors.end
        if zone.zone_type is ZoneType.PRIORITY:
            return GuiColors.priority
        if zone.zone_type is ZoneType.RESTRICTED:
            return GuiColors.restricted
        if zone.zone_type is ZoneType.BLOCKED:
            return GuiColors.blocked
        return GuiColors.normal

    @staticmethod
    def drone(drone_id: int) -> RGB:
        """Return a stable, readable color for a drone."""
        hue = (drone_id * 0.618033988749895) % 1.0
        red, green, blue = colorsys.hsv_to_rgb(hue, 0.72, 1.0)
        return (
            int(red * 255),
            int(green * 255),
            int(blue * 255),
        )

    @staticmethod
    def with_alpha(color: RGB, alpha: int) -> tuple[int, int, int, int]:
        """Add an alpha channel to an RGB color."""
        return (color[0], color[1], color[2], alpha)


class ScreenLayout:
    """Project map coordinates into the window.

    File coordinates may be negative, very large, or all aligned.
    The projection preserves proportions and centers the network
    in a useful screen area.
    """

    def __init__(
        self,
        graph: Graph,
        width: int,
        height: int,
        *,
        margin: int = 80,
        top: int = 115,
        bottom: int = 80,
    ) -> None:
        """Initialize the screen layout.

        Args:
            graph: The map graph.
            width: Window width in pixels.
            height: Window height in pixels.
            margin: Horizontal margin in pixels.
            top: Top margin in pixels.
            bottom: Bottom margin in pixels.
        """
        self.graph = graph
        self.width = width
        self.height = height
        self.margin = margin
        zones = graph.zones()
        xs = [zone.x for zone in zones]
        ys = [zone.y for zone in zones]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        span_x = max(1, max_x - min_x)
        span_y = max(1, max_y - min_y)
        available_x = max(1, width - 2 * margin)
        available_y = max(1, height - top - bottom)

        # A very wide map (challenger) would be reduced to a thin
        # strip if we kept the same scale factor in x and y.
        # We stretch both axes separately for wide maps.
        if (
            span_x >= 10
            and len(zones) > 15
            and span_x / span_y > 2.5
        ):
            scale_x = available_x / span_x
            scale_y = available_y / span_y
        else:
            scale_x = min(available_x / span_x, available_y / span_y, 200.0)
            scale_y = scale_x

        center_x = (min_x + max_x) / 2.0
        center_y = (min_y + max_y) / 2.0
        self._center = (
            margin + available_x / 2.0,
            top + available_y / 2.0,
        )
        self._map_center = (center_x, center_y)
        self._scale_x: float = float(scale_x)
        self._scale_y: float = float(scale_y)
        self._radius: float = float(
            max(10.0, min(22.0, min(scale_x, scale_y) * 0.35))
        )

    def zone_point(self, zone: Zone) -> Point:
        """Return the screen position of a zone center."""
        return (
            self._center[0] + (zone.x - self._map_center[0]) * self._scale_x,
            self._center[1] - (zone.y - self._map_center[1]) * self._scale_y,
        )

    def connection_midpoint(self, connection: Connection) -> Point:
        """Return the screen position of a connection midpoint."""
        first = self.zone_point(connection.zone_a)
        second = self.zone_point(connection.zone_b)
        return ((first[0] + second[0]) / 2, (first[1] + second[1]) / 2)

    def connection_by_label(self, label: str) -> Connection | None:
        """Find a connection by its label."""
        for connection in self.graph.connections():
            if connection.label == label:
                return connection
        return None

    def zone_radius(self, zone: Zone) -> float:
        """Return the visual radius of a zone."""
        if zone.role.value in ("start", "end"):
            return self._radius + 4.0
        return self._radius

    def short_name(self, zone: Zone, limit: int = 10) -> str:
        """Return a short, readable name.

        For ``maze_trap_a1``, keep initials and number: ``mta1``.
        For ``start``, keep ``start``.
        """
        if zone.role.value == "start":
            return "start"
        if zone.role.value == "end":
            return "goal"
        parts = zone.name.split("_")
        if len(parts) > 1:
            letters = "".join(part[0] for part in parts if part)
            digits = "".join(
                char for char in parts[-1] if char.isdigit()
            )
            label = letters + digits
            if len(label) >= 2:
                return label
        return str(zone.name[:limit])

    def route_points(self, snapshot: DroneSnapshot) -> tuple[Point, ...]:
        """Return screen points for a drone's route."""
        return tuple(self.zone_point(zone) for zone in snapshot.route.zones)


def target_point(snapshot: DroneSnapshot, layout: ScreenLayout) -> Point:
    """Return the visual position of a drone after the turn.

    A drone in a zone is at the zone center. A drone in flight is at
    the connection midpoint. A delivered drone is at the end zone.
    """
    if snapshot.zone_name is not None:
        return layout.zone_point(layout.graph.zone(snapshot.zone_name))
    if snapshot.in_flight_on is not None:
        connection = layout.connection_by_label(snapshot.in_flight_on)
        if connection is not None:
            return layout.connection_midpoint(connection)
    return layout.zone_point(layout.graph.end)


@dataclass(frozen=True, slots=True)
class DroneTransition:
    """Visual movement of a drone during a turn."""

    drone_id: int
    start: Point
    end: Point
    color: RGB
    label: str
    state: DroneState
    remaining_cost: int
    route_points: tuple[Point, ...]

    def position(self, ratio: float) -> Point:
        """Return the interpolated position at a given instant."""
        return lerp(self.start, self.end, smoothstep(ratio))


def build_transitions(
    state: RenderState, record: TurnRecord, layout: ScreenLayout
) -> tuple[DroneTransition, ...]:
    """Build animations for a turn.

    For a normal move, the drone goes from its zone to the destination.
    For a restricted departure, it goes to the connection midpoint.
    For a restricted arrival, it starts from the connection midpoint
    and goes to the zone.
    """
    moves = {move.drone_id: move for move in record.moves}
    transitions: list[DroneTransition] = []
    for snapshot in state.drones:
        target = target_point(snapshot, layout)
        start = target
        move = moves.get(snapshot.drone_id)
        if move is not None:
            if move.kind is ActionKind.MOVE:
                start = layout.zone_point(move.from_zone)
            elif move.kind is ActionKind.TRANSIT:
                start = layout.zone_point(move.from_zone)
                if move.connection is not None:
                    target = layout.connection_midpoint(move.connection)
            elif move.kind is ActionKind.ARRIVE:
                if move.connection is not None:
                    start = layout.connection_midpoint(move.connection)
                if move.to_zone is not None:
                    target = layout.zone_point(move.to_zone)
        transitions.append(
            DroneTransition(
                drone_id=snapshot.drone_id,
                start=start,
                end=target,
                color=GuiColors.drone(snapshot.drone_id),
                label=f"D{snapshot.drone_id}",
                state=snapshot.state,
                remaining_cost=snapshot.remaining_cost,
                route_points=layout.route_points(snapshot),
            )
        )
    return tuple(transitions)


def drone_state_text(snapshot: DroneSnapshot) -> str:
    """Return a short text describing a drone's state."""
    if snapshot.state is DroneState.DELIVERED:
        return "delivered"
    if snapshot.state is DroneState.IN_FLIGHT:
        return "in flight"
    return "in zone"
