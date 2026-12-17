"""ANSI terminal dashboard.

The dashboard is written to a separate stream (usually ``stderr``) to
never break the mandatory output. It shows zones, links, drones,
reservations, and the turn line.
"""

from __future__ import annotations

import hashlib
import sys
import time
from typing import TextIO, TYPE_CHECKING

from .models import DroneState, Zone, ZoneType
from .models import DroneSnapshot, RenderState, TurnRecord
from .base import Visualizer

if TYPE_CHECKING:
    from .simulation import SimulationResult


_COLOR_CODES: dict[str, int] = {
    "red": 196,
    "green": 46,
    "blue": 33,
    "yellow": 226,
    "cyan": 51,
    "magenta": 201,
    "orange": 214,
    "gray": 240,
    "grey": 240,
    "white": 255,
    "black": 16,
}


class AnsiPalette:
    """Small ANSI palette, disabled for tests and pipes."""

    def __init__(self, enabled: bool = True) -> None:
        """Initialize the palette.

        Args:
            enabled: Whether to output ANSI codes.
        """
        self.enabled = enabled

    def colorize(self, text: str, code: int, *, bold: bool = False) -> str:
        """Wrap ``text`` in a 256-color code, if enabled."""
        if not self.enabled:
            return text
        prefix = "\x1b[1;" if bold else "\x1b["
        return f"{prefix}38;5;{code}m{text}\x1b[0m"

    def zone_code(self, zone: Zone) -> int:
        """Choose a zone's color.

        The file color takes priority. If unknown, hash it to a stable
        color to avoid random rendering.
        """
        if zone.color:
            named = _COLOR_CODES.get(zone.color.lower())
            if named is not None:
                return named
            digest = hashlib.sha256(zone.color.encode("utf-8")).digest()
            return 17 + digest[0] % 214
        if zone.role.value == "start":
            return 33
        if zone.role.value == "end":
            return 201
        if zone.zone_type is ZoneType.PRIORITY:
            return 46
        if zone.zone_type is ZoneType.RESTRICTED:
            return 214
        if zone.zone_type is ZoneType.BLOCKED:
            return 240
        return 252

    def reset(self) -> str:
        """Reset sequence."""
        return "\x1b[0m" if self.enabled else ""


class TerminalVisualizer(Visualizer):
    """Display a full dashboard each turn."""

    def __init__(
        self,
        stream: TextIO | None = None,
        *,
        color: bool = True,
        animate: bool = False,
        delay: float = 0.1,
        width: int = 96,
    ) -> None:
        """Initialize the terminal visualizer.

        Args:
            stream: Output stream. Defaults to stderr.
            color: Enable ANSI colors.
            animate: Clear screen between turns.
            delay: Delay between frames in seconds.
            width: Dashboard width in characters.
        """
        self.stream = stream or sys.stderr
        self.enabled = color and self.stream.isatty()
        self.palette = AnsiPalette(self.enabled)
        self.animate = animate and self.stream.isatty()
        self.delay = delay
        self.width = width
        self._started = time.perf_counter()

    def on_start(self, state: RenderState) -> None:
        """Prepare the terminal and show a title."""
        if self.animate:
            self.stream.write("\x1b[?25l")
        self._print(self._frame(state, None))

    def on_turn(self, state: RenderState, record: TurnRecord) -> None:
        """Display a new dashboard frame."""
        if self.animate:
            self.stream.write("\x1b[H\x1b[2J")
        self._print(self._frame(state, record))
        if self.animate and self.delay > 0:
            time.sleep(self.delay)

    def on_end(self, result: SimulationResult) -> None:
        """Display the final summary."""
        status = "SUCCESS" if result.success else "FAILURE"
        self._print(
            [
                "",
                f"=== {status} ===",
                result.stats.summary(),
                (
                    f"real time: {time.perf_counter() - self._started:.4f}s"
                ),
            ]
        )

    def close(self) -> None:
        """Restore cursor and colors."""
        if self.animate:
            self.stream.write("\x1b[?25h")
        self.stream.write(self.palette.reset() + "\n")
        self.stream.flush()

    def _print(self, lines: list[str]) -> None:
        """Write a block of lines to the stream."""
        self.stream.write("\n".join(lines) + "\n")
        self.stream.flush()

    def _frame(
        self, state: RenderState, record: TurnRecord | None
    ) -> list[str]:
        """Build a complete dashboard frame."""
        lines: list[str] = []
        title = (
            f"FLY-IN  map={state.map_name}  turn={state.turn:02d}  "
            f"status=RUNNING"
        )
        lines.append("=" * self.width)
        lines.append(title)
        lines.append(
            f"delivered {state.delivered}/{state.total_drones}   "
            f"moves {state.moves}   waits {state.waits}   "
            f"in flight {state.in_flight}   time {state.elapsed:.3f}s"
        )
        lines.append("-" * self.width)
        lines.extend(self._zones_lines(state))
        lines.append("-" * self.width)
        lines.extend(self._links_lines(state))
        lines.append("-" * self.width)
        lines.extend(self._drones_lines(state))
        lines.append("-" * self.width)
        if record is not None:
            line = record.line()
            lines.append(f"T{record.turn:02d}  {line or '(no movement)'}")
        else:
            lines.append("T00  (start)")
        lines.append("=" * self.width)
        lines.append(
            "Legend: S start, E end, ★ priority, ⚠ restricted, "
            "✖ blocked, ● position, ✓ visited, ⇢ in flight"
        )
        return lines

    def _zones_lines(self, state: RenderState) -> list[str]:
        """Zone table."""
        lines = ["ZONES"]
        by_zone: dict[str, list[DroneSnapshot]] = {}
        for drone in state.drones:
            if drone.zone_name is not None:
                by_zone.setdefault(drone.zone_name, []).append(drone)
        for zone in state.graph.zones():
            symbol = self._symbol(zone)
            name = self.palette.colorize(
                f"{symbol} {zone.name}", self.palette.zone_code(zone)
            )
            capacity = (
                "inf"
                if zone.capacity is None
                else ("—" if zone.is_blocked else str(zone.capacity))
            )
            if zone.role.value == "end":
                occupancy = state.delivered
            else:
                occupancy = state.occupancy.zone_count(zone)
            drones = " ".join(
                f"D{item.drone_id}" for item in by_zone.get(zone.name, [])
            )
            if not drones:
                drones = "—"
            reserved = state.occupancy.reserved(zone, state.turn + 1)
            reserve_text = (
                f"  reserved={reserved}" if reserved > 0 else ""
            )
            lines.append(
                f"  {name:<22} cap={capacity:<2} occ={occupancy:<2} "
                f"drones={drones}{reserve_text}"
            )
        return lines

    def _links_lines(self, state: RenderState) -> list[str]:
        """Link table."""
        lines = ["LINKS"]
        for connection in state.graph.connections():
            load = state.occupancy.link_count(connection)
            flying = [
                drone
                for drone in state.drones
                if drone.in_flight_on == connection.label
            ]
            shown = max(load, len(flying))
            suffix = ""
            if flying:
                names = " ".join(
                    f"{drone.drone_id}→T{drone.arrival_turn}"
                    for drone in flying
                )
                suffix = f"  in flight: {names}"
            if (
                not connection.zone_a.is_blocked
                and not connection.zone_b.is_blocked
            ):
                lines.append(
                    f"  {connection.label:<16} "
                    f"{shown}/{connection.max_link_capacity}{suffix}"
                )
            else:
                lines.append(f"  {connection.label:<16} blocked")
        return lines

    def _drones_lines(self, state: RenderState) -> list[str]:
        """Drone table."""
        lines = ["DRONES"]
        for drone in state.drones:
            position = drone.zone_name or (
                drone.in_flight_on or "—"
            )
            if drone.state is DroneState.DELIVERED:
                state_text = "delivered"
            elif drone.state is DroneState.IN_FLIGHT:
                state_text = f"flight (T{drone.arrival_turn})"
            else:
                state_text = "in zone"
            next_zone = (
                drone.route.zones[drone.route_index + 1].name
                if drone.route_index + 1 < len(drone.route.zones)
                else "—"
            )
            route = self._route_text(drone)
            lines.append(
                f"  D{drone.drone_id:<2} {position:<8} {state_text:<10} "
                f"next={next_zone:<5} rem={drone.remaining_cost:<2} "
                f"wait={drone.waited_turns:<2} {route}"
            )
        return lines

    def _route_text(self, drone: DroneSnapshot) -> str:
        """Draw the route with current position."""
        parts: list[str] = []
        for index, zone in enumerate(drone.route.zones):
            if index < drone.route_index:
                marker = "✓"
            elif index == drone.route_index:
                marker = "●"
            else:
                marker = "·"
            parts.append(f"{marker}{zone.name}")
        return ">".join(parts)

    def _symbol(self, zone: Zone) -> str:
        """Readable symbol for zone type."""
        if zone.role.value == "start":
            return "S"
        if zone.role.value == "end":
            return "E"
        if zone.zone_type is ZoneType.PRIORITY:
            return "★"
        if zone.zone_type is ZoneType.RESTRICTED:
            return "⚠"
        if zone.zone_type is ZoneType.BLOCKED:
            return "✖"
        return "•"
