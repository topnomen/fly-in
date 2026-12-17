"""Fly-in core objects.

The project uses these objects:

- ``Zone``: a map zone;
- ``Connection``: a link between two zones;
- ``Graph``: the complete map;
- ``Route``: a path;
- ``Drone``: a living drone;
- ``Move`` and ``TurnRecord``: what happened during a turn.

``Zone``, ``Connection``, ``Graph``, and ``Route`` are immutable
during simulation. Drones change position each turn.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Mapping

from .errors import GraphError, NoPathError


class ZoneType(str, Enum):
    """The four zone types from the subject."""

    NORMAL = "normal"
    BLOCKED = "blocked"
    RESTRICTED = "restricted"
    PRIORITY = "priority"


class ZoneRole(str, Enum):
    """Special role of a zone."""

    START = "start"
    END = "end"
    HUB = "hub"


class DroneState(str, Enum):
    """Drone state."""

    IN_ZONE = "in_zone"
    IN_FLIGHT = "in_flight"
    DELIVERED = "delivered"


class ActionKind(str, Enum):
    """Action visible in a turn."""

    MOVE = "move"
    TRANSIT = "transit"
    ARRIVE = "arrive"


@dataclass(frozen=True, slots=True)
class Zone:
    """A map zone."""

    name: str
    x: int
    y: int
    zone_type: ZoneType = ZoneType.NORMAL
    role: ZoneRole = ZoneRole.HUB
    color: str | None = None
    max_drones: int = 1

    @property
    def capacity(self) -> int | None:
        """Zone capacity. ``None`` means infinite."""
        if self.role in (ZoneRole.START, ZoneRole.END):
            return None
        return self.max_drones

    @property
    def entry_cost(self) -> int | None:
        """Cost to enter the zone. ``None`` = blocked."""
        if self.zone_type is ZoneType.BLOCKED:
            return None
        if self.zone_type is ZoneType.RESTRICTED:
            return 2
        return 1

    @property
    def is_blocked(self) -> bool:
        """True if the zone is blocked."""
        return self.zone_type is ZoneType.BLOCKED

    @property
    def is_restricted(self) -> bool:
        """True if the zone is restricted."""
        return self.zone_type is ZoneType.RESTRICTED

    @property
    def is_priority(self) -> bool:
        """True if the zone is priority."""
        return self.zone_type is ZoneType.PRIORITY


@dataclass(frozen=True, slots=True)
class Connection:
    """A bidirectional link between two zones."""

    zone_a: Zone
    zone_b: Zone
    max_link_capacity: int = 1
    label: str = ""

    def __post_init__(self) -> None:
        """Set a default label if none provided."""
        if not self.label:
            object.__setattr__(
                self, "label", f"{self.zone_a.name}-{self.zone_b.name}"
            )

    @property
    def key(self) -> tuple[str, str]:
        """Return a direction-independent key for duplicate detection."""
        names = sorted((self.zone_a.name, self.zone_b.name))
        return (names[0], names[1])

    def other(self, zone: Zone) -> Zone:
        """Return the other end of the link."""
        if zone.name == self.zone_a.name:
            return self.zone_b
        if zone.name == self.zone_b.name:
            return self.zone_a
        raise GraphError(f"zone '{zone.name}' not in link '{self.label}'")


class Graph:
    """Complete map: zones, links, and neighbors."""

    def __init__(
        self,
        zones: Iterable[Zone],
        connections: Iterable[Connection],
    ) -> None:
        """Build the graph.

        Args:
            zones: All zones in the map.
            connections: All connections between zones.

        Raises:
            GraphError: If the graph is invalid (duplicates, missing
            start/end, etc.).
        """
        self._zones: dict[str, Zone] = {}
        for zone in zones:
            if zone.name in self._zones:
                raise GraphError(f"duplicate zone name: '{zone.name}'")
            self._zones[zone.name] = zone

        self._connections = tuple(connections)
        self.start = self._one_zone(ZoneRole.START, "start")
        self.end = self._one_zone(ZoneRole.END, "end")
        if self.start.name == self.end.name:
            raise GraphError("start and end must be different")

        self._links: dict[tuple[str, str], Connection] = {}
        self._neighbors: dict[str, list[Connection]] = {
            name: [] for name in self._zones
        }
        for link in self._connections:
            if link.zone_a.name not in self._zones:
                raise GraphError(f"unknown zone: '{link.zone_a.name}'")
            if link.zone_b.name not in self._zones:
                raise GraphError(f"unknown zone: '{link.zone_b.name}'")
            if link.zone_a.name == link.zone_b.name:
                raise GraphError(f"self-loop forbidden: '{link.label}'")
            if link.key in self._links:
                raise GraphError(f"duplicate link: '{link.label}'")
            self._links[link.key] = link
            self._neighbors[link.zone_a.name].append(link)
            self._neighbors[link.zone_b.name].append(link)

        if not self.has_path(self.start, self.end):
            raise NoPathError(
                f"no path between '{self.start.name}' and '{self.end.name}'"
            )

    def _one_zone(self, role: ZoneRole, label: str) -> Zone:
        """Return the unique zone with a given role."""
        found = [zone for zone in self._zones.values() if zone.role is role]
        if len(found) != 1:
            raise GraphError(
                f"exactly one {label} zone required "
                f"(found {len(found)})"
            )
        return found[0]

    def zone(self, name: str) -> Zone:
        """Return a zone by name."""
        if name not in self._zones:
            raise GraphError(f"unknown zone: '{name}'")
        return self._zones[name]

    def zones(self) -> tuple[Zone, ...]:
        """Return all zones."""
        return tuple(self._zones.values())

    def connections(self) -> tuple[Connection, ...]:
        """Return all connections."""
        return self._connections

    def links_from(self, zone: Zone) -> list[Connection]:
        """Return links touching a zone."""
        return list(self._neighbors[zone.name])

    def neighbors(self, zone: Zone) -> list[Zone]:
        """Return neighboring zones."""
        return [link.other(zone) for link in self.links_from(zone)]

    def link_between(self, first: Zone, second: Zone) -> Connection | None:
        """Return the link between two zones, or ``None``."""
        names = sorted((first.name, second.name))
        return self._links.get((names[0], names[1]))

    def has_path(self, start: Zone, end: Zone) -> bool:
        """Return True if a path exists ignoring blocked zones."""
        seen = {start.name}
        queue: deque[Zone] = deque([start])
        while queue:
            current = queue.popleft()
            if current.name == end.name:
                return True
            for neighbor in self.neighbors(current):
                if neighbor.is_blocked or neighbor.name in seen:
                    continue
                seen.add(neighbor.name)
                queue.append(neighbor)
        return False


@dataclass(frozen=True, slots=True)
class Route:
    """A path and its cost in turns."""

    zones: tuple[Zone, ...]
    cost: int

    def remaining_cost(self, index: int) -> int:
        """Return the cost remaining after the zone at ``index``."""
        total = 0
        for zone in self.zones[index + 1:]:
            if zone.entry_cost is not None:
                total += zone.entry_cost
        return total


@dataclass(slots=True)
class Drone:
    """A living drone."""

    drone_id: int
    route: Route
    route_index: int = 0
    current_zone: Zone | None = None
    in_flight_on: Connection | None = None
    arrival_turn: int | None = None
    state: DroneState = DroneState.IN_ZONE
    waited_turns: int = 0

    @property
    def name(self) -> str:
        """Display name, e.g. ``D1``."""
        return f"D{self.drone_id}"

    @property
    def next_zone(self) -> Zone | None:
        """Next zone in the route."""
        if self.route_index + 1 >= len(self.route.zones):
            return None
        return self.route.zones[self.route_index + 1]

    @property
    def remaining_cost(self) -> int:
        """Estimated remaining cost."""
        return self.route.remaining_cost(self.route_index)

    def move_to(self, zone: Zone) -> None:
        """Move the drone to a neighboring zone."""
        self.current_zone = zone
        self.route_index += 1
        self.state = DroneState.IN_ZONE
        self.in_flight_on = None
        self.arrival_turn = None
        self.waited_turns = 0

    def start_flight(self, link: Connection, arrival: int) -> None:
        """Start a restricted transit."""
        self.current_zone = None
        self.in_flight_on = link
        self.arrival_turn = arrival
        self.state = DroneState.IN_FLIGHT
        self.waited_turns = 0

    def arrive(self, zone: Zone) -> None:
        """Complete a transit."""
        self.current_zone = zone
        self.route_index += 1
        self.in_flight_on = None
        self.arrival_turn = None
        self.state = DroneState.IN_ZONE
        self.waited_turns = 0

    def deliver(self) -> None:
        """Mark the drone as delivered."""
        self.state = DroneState.DELIVERED
        self.current_zone = None
        self.in_flight_on = None
        self.arrival_turn = None

    def wait(self) -> None:
        """Count a wait turn."""
        self.waited_turns += 1


@dataclass(frozen=True, slots=True)
class Move:
    """A displayable movement."""

    drone_id: int
    kind: ActionKind
    from_zone: Zone
    to_zone: Zone | None
    connection: Connection | None
    turn: int

    def text(self) -> str:
        """Return ``D1-zone`` or ``D1-connection``."""
        if self.kind is ActionKind.TRANSIT and self.connection is not None:
            return f"D{self.drone_id}-{self.connection.label}"
        if self.to_zone is None:
            return f"D{self.drone_id}-?"
        return f"D{self.drone_id}-{self.to_zone.name}"


@dataclass(frozen=True, slots=True)
class TurnRecord:
    """Everything that happened during a turn."""

    turn: int
    moves: tuple[Move, ...] = ()
    waits: tuple[int, ...] = ()
    delivered: tuple[int, ...] = ()
    in_flight: tuple[int, ...] = ()

    def line(self) -> str:
        """Return the mandatory output line."""
        moves = sorted(self.moves, key=lambda move: move.drone_id)
        return " ".join(move.text() for move in moves)


@dataclass(frozen=True, slots=True)
class Occupancy:
    """Snapshot of occupancy at the start of a turn."""

    zone_counts: Mapping[str, int]
    link_usage: Mapping[str, int] = field(default_factory=dict)
    reserved_arrivals: Mapping[int, Mapping[str, int]] = field(
        default_factory=dict
    )

    def zone_count(self, zone: Zone) -> int:
        """Return the number of drones in a zone."""
        return self.zone_counts.get(zone.name, 0)

    def link_count(self, link: Connection) -> int:
        """Return the number of drones on a link."""
        return self.link_usage.get(link.label, 0)

    def reserved(self, zone: Zone, turn: int) -> int:
        """Return reserved places in a zone for a future turn."""
        return self.reserved_arrivals.get(turn, {}).get(zone.name, 0)


@dataclass(frozen=True, slots=True)
class DroneSnapshot:
    """Frozen version of a drone for display."""

    drone_id: int
    zone_name: str | None
    state: DroneState
    route: Route
    route_index: int
    remaining_cost: int
    in_flight_on: str | None
    arrival_turn: int | None
    waited_turns: int


@dataclass(frozen=True, slots=True)
class RenderState:
    """All information needed for display."""

    turn: int
    map_name: str
    graph: Graph
    drones: tuple[DroneSnapshot, ...]
    occupancy: Occupancy
    delivered: int
    total_drones: int
    moves: int
    waits: int
    in_flight: int
    elapsed: float
