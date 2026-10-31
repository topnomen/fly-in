"""Objets de base de Fly-in.

Tout le projet utilise ces objets :

- ``Zone`` : une zone de la carte ;
- ``Connection`` : un lien entre deux zones ;
- ``Graph`` : la carte complète ;
- ``Route`` : un chemin ;
- ``Drone`` : un drone vivant ;
- ``Move`` et ``TurnRecord`` : ce qui s'est passé pendant un tour.

Les objets ``Zone``, ``Connection``, ``Graph`` et ``Route`` ne changent pas
pendant la simulation. Les drones, eux, changent de position à chaque tour.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Mapping

from flyin.errors import GraphError, NoPathError


class ZoneType(str, Enum):
    """Les quatre types de zone du sujet."""

    NORMAL = "normal"
    BLOCKED = "blocked"
    RESTRICTED = "restricted"
    PRIORITY = "priority"


class ZoneRole(str, Enum):
    """Le rôle spécial d'une zone."""

    START = "start"
    END = "end"
    HUB = "hub"


class DroneState(str, Enum):
    """État d'un drone."""

    IN_ZONE = "in_zone"
    IN_FLIGHT = "in_flight"
    DELIVERED = "delivered"


class ActionKind(str, Enum):
    """Action visible dans un tour."""

    MOVE = "move"
    TRANSIT = "transit"
    ARRIVE = "arrive"


@dataclass(frozen=True, slots=True)
class Zone:
    """Une zone de la carte."""

    name: str
    x: int
    y: int
    zone_type: ZoneType = ZoneType.NORMAL
    role: ZoneRole = ZoneRole.HUB
    color: str | None = None
    max_drones: int = 1

    @property
    def capacity(self) -> int | None:
        """Capacité de la zone. ``None`` signifie « infinie »."""
        if self.role in (ZoneRole.START, ZoneRole.END):
            return None
        return self.max_drones

    @property
    def entry_cost(self) -> int | None:
        """Coût pour entrer dans la zone. ``None`` = bloquée."""
        if self.zone_type is ZoneType.BLOCKED:
            return None
        if self.zone_type is ZoneType.RESTRICTED:
            return 2
        return 1

    @property
    def is_blocked(self) -> bool:
        """Vrai si la zone est bloquée."""
        return self.zone_type is ZoneType.BLOCKED

    @property
    def is_restricted(self) -> bool:
        """Vrai si la zone est restricted."""
        return self.zone_type is ZoneType.RESTRICTED

    @property
    def is_priority(self) -> bool:
        """Vrai si la zone est priority."""
        return self.zone_type is ZoneType.PRIORITY


@dataclass(frozen=True, slots=True)
class Connection:
    """Un lien bidirectionnel entre deux zones."""

    zone_a: Zone
    zone_b: Zone
    max_link_capacity: int = 1
    label: str = ""

    def __post_init__(self) -> None:
        """Donne un libellé par défaut."""
        if not self.label:
            object.__setattr__(
                self, "label", f"{self.zone_a.name}-{self.zone_b.name}"
            )

    @property
    def key(self) -> tuple[str, str]:
        """Clé indépendante du sens (pour détecter les doublons)."""
        names = sorted((self.zone_a.name, self.zone_b.name))
        return (names[0], names[1])

    def other(self, zone: Zone) -> Zone:
        """Retourne l'autre extrémité du lien."""
        if zone.name == self.zone_a.name:
            return self.zone_b
        if zone.name == self.zone_b.name:
            return self.zone_a
        raise GraphError(f"zone '{zone.name}' absente du lien '{self.label}'")


class Graph:
    """La carte complète : zones, liens et voisins."""

    def __init__(
        self,
        zones: Iterable[Zone],
        connections: Iterable[Connection],
    ) -> None:
        self._zones: dict[str, Zone] = {}
        for zone in zones:
            if zone.name in self._zones:
                raise GraphError(f"nom de zone en double : '{zone.name}'")
            self._zones[zone.name] = zone

        self._connections = tuple(connections)
        self.start = self._one_zone(ZoneRole.START, "départ")
        self.end = self._one_zone(ZoneRole.END, "arrivée")
        if self.start.name == self.end.name:
            raise GraphError("le départ et l'arrivée doivent être différents")

        self._links: dict[tuple[str, str], Connection] = {}
        self._neighbors: dict[str, list[Connection]] = {
            name: [] for name in self._zones
        }
        for link in self._connections:
            if link.zone_a.name not in self._zones:
                raise GraphError(f"zone inconnue : '{link.zone_a.name}'")
            if link.zone_b.name not in self._zones:
                raise GraphError(f"zone inconnue : '{link.zone_b.name}'")
            if link.zone_a.name == link.zone_b.name:
                raise GraphError(f"auto-boucle interdite : '{link.label}'")
            if link.key in self._links:
                raise GraphError(f"lien en double : '{link.label}'")
            self._links[link.key] = link
            self._neighbors[link.zone_a.name].append(link)
            self._neighbors[link.zone_b.name].append(link)

        if not self.has_path(self.start, self.end):
            raise NoPathError(
                f"aucun chemin entre '{self.start.name}' et "
                f"'{self.end.name}'"
            )

    def _one_zone(self, role: ZoneRole, label: str) -> Zone:
        """Retourne l'unique zone d'un rôle donné."""
        found = [zone for zone in self._zones.values() if zone.role is role]
        if len(found) != 1:
            raise GraphError(
                f"il faut exactement une zone de {label} "
                f"(trouvé {len(found)})"
            )
        return found[0]

    def zone(self, name: str) -> Zone:
        """Retourne une zone par son nom."""
        if name not in self._zones:
            raise GraphError(f"zone inconnue : '{name}'")
        return self._zones[name]

    def zones(self) -> tuple[Zone, ...]:
        """Retourne toutes les zones."""
        return tuple(self._zones.values())

    def connections(self) -> tuple[Connection, ...]:
        """Retourne tous les liens."""
        return self._connections

    def links_from(self, zone: Zone) -> list[Connection]:
        """Retourne les liens qui touchent une zone."""
        return list(self._neighbors[zone.name])

    def neighbors(self, zone: Zone) -> list[Zone]:
        """Retourne les zones voisines."""
        return [link.other(zone) for link in self.links_from(zone)]

    def link_between(self, first: Zone, second: Zone) -> Connection | None:
        """Retourne le lien entre deux zones, ou ``None``."""
        names = sorted((first.name, second.name))
        return self._links.get((names[0], names[1]))

    def has_path(self, start: Zone, end: Zone) -> bool:
        """Vrai s'il existe un chemin en ignorant les zones bloquées."""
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
    """Un chemin et son coût en tours."""

    zones: tuple[Zone, ...]
    cost: int

    def next_after(self, zone: Zone) -> Zone | None:
        """Retourne la zone suivante après ``zone``."""
        for index, item in enumerate(self.zones):
            if item.name == zone.name and index + 1 < len(self.zones):
                return self.zones[index + 1]
        return None

    def remaining_cost(self, index: int) -> int:
        """Coût restant après la zone d'indice ``index``."""
        total = 0
        for zone in self.zones[index + 1:]:
            if zone.entry_cost is not None:
                total += zone.entry_cost
        return total


@dataclass(slots=True)
class Drone:
    """Un drone vivant."""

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
        """Nom affiché, par exemple ``D1``."""
        return f"D{self.drone_id}"

    @property
    def next_zone(self) -> Zone | None:
        """Zone suivante de l'itinéraire."""
        if self.route_index + 1 >= len(self.route.zones):
            return None
        return self.route.zones[self.route_index + 1]

    @property
    def remaining_cost(self) -> int:
        """Coût restant estimé."""
        return self.route.remaining_cost(self.route_index)

    def move_to(self, zone: Zone) -> None:
        """Déplace le drone dans une zone voisine."""
        self.current_zone = zone
        self.route_index += 1
        self.state = DroneState.IN_ZONE
        self.in_flight_on = None
        self.arrival_turn = None
        self.waited_turns = 0

    def start_flight(self, link: Connection, arrival: int) -> None:
        """Démarre un transit restricted."""
        self.current_zone = None
        self.in_flight_on = link
        self.arrival_turn = arrival
        self.state = DroneState.IN_FLIGHT
        self.waited_turns = 0

    def arrive(self, zone: Zone) -> None:
        """Termine un transit."""
        self.current_zone = zone
        self.route_index += 1
        self.in_flight_on = None
        self.arrival_turn = None
        self.state = DroneState.IN_ZONE
        self.waited_turns = 0

    def deliver(self) -> None:
        """Marque le drone comme livré."""
        self.state = DroneState.DELIVERED
        self.current_zone = None
        self.in_flight_on = None
        self.arrival_turn = None

    def wait(self) -> None:
        """Comptabilise une attente."""
        self.waited_turns += 1


@dataclass(frozen=True, slots=True)
class Move:
    """Un mouvement affichable."""

    drone_id: int
    kind: ActionKind
    from_zone: Zone
    to_zone: Zone | None
    connection: Connection | None
    turn: int

    def text(self) -> str:
        """Retourne ``D1-zone`` ou ``D1-connexion``."""
        if self.kind is ActionKind.TRANSIT and self.connection is not None:
            return f"D{self.drone_id}-{self.connection.label}"
        if self.to_zone is None:
            return f"D{self.drone_id}-?"
        return f"D{self.drone_id}-{self.to_zone.name}"


@dataclass(frozen=True, slots=True)
class TurnRecord:
    """Tout ce qui s'est passé pendant un tour."""

    turn: int
    moves: tuple[Move, ...] = ()
    waits: tuple[int, ...] = ()
    delivered: tuple[int, ...] = ()
    in_flight: tuple[int, ...] = ()

    def line(self) -> str:
        """Retourne la ligne de sortie obligatoire."""
        moves = sorted(self.moves, key=lambda move: move.drone_id)
        return " ".join(move.text() for move in moves)


@dataclass(frozen=True, slots=True)
class Occupancy:
    """Photo de l'occupation au début d'un tour."""

    zone_counts: Mapping[str, int]
    link_usage: Mapping[str, int] = field(default_factory=dict)
    reserved_arrivals: Mapping[int, Mapping[str, int]] = field(
        default_factory=dict
    )

    def zone_count(self, zone: Zone) -> int:
        """Nombre de drones dans la zone."""
        return self.zone_counts.get(zone.name, 0)

    def link_count(self, link: Connection) -> int:
        """Nombre de drones sur le lien."""
        return self.link_usage.get(link.label, 0)

    def reserved(self, zone: Zone, turn: int) -> int:
        """Places réservées dans la zone pour un tour futur."""
        return self.reserved_arrivals.get(turn, {}).get(zone.name, 0)


@dataclass(frozen=True, slots=True)
class DroneSnapshot:
    """Version figée d'un drone pour l'affichage."""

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
    """Toutes les informations nécessaires à l'affichage."""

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
