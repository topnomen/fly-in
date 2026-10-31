"""Objets de base du domaine Fly-in.

Ce module contient les objets « statiques » du jeu : les types de zone, les
zones, les connexions et le graphe. Ces objets ne changent pas pendant la
simulation. L'état dynamique (position des drones, réservations) est stocké
ailleurs, ce qui évite de mélanger la carte et la partie en cours.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import Enum
from math import hypot
from typing import Iterable

from flyin.errors import GraphError, NoPathError


class ZoneType(str, Enum):
    """Les quatre types de zone prévus par le sujet."""

    NORMAL = "normal"
    BLOCKED = "blocked"
    RESTRICTED = "restricted"
    PRIORITY = "priority"


class ZoneRole(str, Enum):
    """Le rôle spécial d'une zone, indépendant de son type."""

    REGULAR = "regular"
    START = "start"
    END = "end"


class DroneState(str, Enum):
    """État durable d'un drone."""

    IN_ZONE = "in_zone"
    IN_FLIGHT = "in_flight"
    DELIVERED = "delivered"


class ActionKind(str, Enum):
    """Action réalisée par un drone pendant un tour."""

    MOVE = "move"
    TRANSIT = "transit"
    ARRIVE = "arrive"
    WAIT = "wait"


@dataclass(frozen=True, slots=True)
class Zone:
    """Une zone du réseau.

    Une zone est immuable : on ne modifie jamais son type ou sa capacité en
    cours de simulation. Les drones présents sont comptés par la simulation,
    pas stockés ici. Ainsi, le même graphe peut servir à plusieurs simulations.
    """

    name: str
    x: int
    y: int
    zone_type: ZoneType = ZoneType.NORMAL
    role: ZoneRole = ZoneRole.REGULAR
    color: str | None = None
    declared_max_drones: int = 1

    @property
    def capacity(self) -> int | None:
        """Capacité effective.

        ``None`` signifie « capacité infinie ». C'est le cas du départ et de
        l'arrivée, même si le fichier contient un ``max_drones``.
        """
        if self.role in (ZoneRole.START, ZoneRole.END):
            return None
        return self.declared_max_drones

    @property
    def entry_cost(self) -> int | None:
        """Coût pour entrer dans la zone.

        ``None`` signifie « inaccessible ». Le coût de la zone de départ n'est
        jamais payé : le pathfinder initialise la distance du départ à zéro.
        """
        if self.zone_type is ZoneType.BLOCKED:
            return None
        if self.zone_type is ZoneType.RESTRICTED:
            return 2
        return 1

    @property
    def is_accessible(self) -> bool:
        """Vrai si un drone peut entrer dans la zone."""
        return self.zone_type is not ZoneType.BLOCKED

    @property
    def is_priority(self) -> bool:
        """Vrai si la zone est de type ``priority``."""
        return self.zone_type is ZoneType.PRIORITY

    @property
    def is_restricted(self) -> bool:
        """Vrai si la zone est de type ``restricted``."""
        return self.zone_type is ZoneType.RESTRICTED

    def can_host(self, occupancy: int) -> bool:
        """Vérifie si ``occupancy`` drones tiennent dans la zone."""
        limit = self.capacity
        return limit is None or occupancy <= limit

    def distance_to(self, other: Zone) -> float:
        """Distance euclidienne, utile pour l'affichage et A*."""
        return hypot(self.x - other.x, self.y - other.y)

    def __str__(self) -> str:
        """Retourne le nom de la zone."""
        return self.name


@dataclass(frozen=True, slots=True)
class Connection:
    """Une connexion bidirectionnelle entre deux zones.

    Le libellé ``label`` est celui du fichier (par exemple ``hub-roof1``).
    Il sert à l'affichage obligatoire ``D1-hub-roof1``. La clé canonique
    (noms triés) sert à détecter les doublons ``a-b`` et ``b-a``.
    """

    zone_a: Zone
    zone_b: Zone
    max_link_capacity: int = 1
    label: str = ""

    def __post_init__(self) -> None:
        """Donne un libellé par défaut si le parser n'en fournit pas."""
        if not self.label:
            object.__setattr__(
                self, "label", f"{self.zone_a.name}-{self.zone_b.name}"
            )

    @property
    def canonical_key(self) -> tuple[str, str]:
        """Clé indépendante du sens de lecture de la connexion."""
        first, second = sorted((self.zone_a.name, self.zone_b.name))
        return (first, second)

    def other(self, zone: Zone) -> Zone:
        """Retourne l'autre extrémité de la connexion."""
        if zone.name == self.zone_a.name:
            return self.zone_b
        if zone.name == self.zone_b.name:
            return self.zone_a
        raise GraphError(
            f"la zone '{zone.name}' n'appartient pas à la connexion "
            f"'{self.label}'"
        )

    def connects(self, first: Zone, second: Zone) -> bool:
        """Vrai si la connexion relie exactement ces deux zones."""
        names = {self.zone_a.name, self.zone_b.name}
        return names == {first.name, second.name}

    def is_incident_to(self, zone: Zone) -> bool:
        """Vrai si la zone est l'une des deux extrémités."""
        return zone.name in (self.zone_a.name, self.zone_b.name)


class Graph:
    """Le réseau complet : zones, connexions et index d'adjacence.

    Le graphe est construit une seule fois par le parser. Il est ensuite
    partagé par le pathfinder, le scheduler et le visualiseur. Il ne contient
    aucune occupation de drones : c'est une photographie de la carte.
    """

    def __init__(
        self,
        zones: Iterable[Zone],
        connections: Iterable[Connection],
    ) -> None:
        zone_tuple = tuple(zones)
        connection_tuple = tuple(connections)

        by_name: dict[str, Zone] = {}
        for zone in zone_tuple:
            if zone.name in by_name:
                raise GraphError(f"nom de zone en double : '{zone.name}'")
            by_name[zone.name] = zone

        starts = [zone for zone in zone_tuple if zone.role is ZoneRole.START]
        ends = [zone for zone in zone_tuple if zone.role is ZoneRole.END]
        if len(starts) != 1:
            raise GraphError(
                f"le graphe doit avoir exactement un départ, trouvé {len(starts)}"
            )
        if len(ends) != 1:
            raise GraphError(
                f"le graphe doit avoir exactement une arrivée, trouvé {len(ends)}"
            )
        if starts[0].name == ends[0].name:
            raise GraphError("le départ et l'arrivée doivent être différents")

        index: dict[tuple[str, str], Connection] = {}
        for connection in connection_tuple:
            for zone in (connection.zone_a, connection.zone_b):
                if zone.name not in by_name:
                    raise GraphError(
                        f"connexion '{connection.label}' : zone inconnue "
                        f"'{zone.name}'"
                    )
            if connection.zone_a.name == connection.zone_b.name:
                raise GraphError(
                    f"connexion '{connection.label}' : une auto-boucle est "
                    "interdite"
                )
            if connection.canonical_key in index:
                raise GraphError(
                    f"connexion en double : '{connection.label}'"
                )
            index[connection.canonical_key] = connection

        adjacency: dict[str, list[Connection]] = {
            name: [] for name in by_name
        }
        for connection in connection_tuple:
            adjacency[connection.zone_a.name].append(connection)
            adjacency[connection.zone_b.name].append(connection)

        self._zones = by_name
        self._connections = connection_tuple
        self._connection_index = index
        self._adjacency: dict[str, tuple[Connection, ...]] = {
            name: tuple(
                sorted(items, key=lambda item: item.label)
            )
            for name, items in adjacency.items()
        }
        self._start = starts[0]
        self._end = ends[0]

        if not self.has_path(self._start, self._end):
            raise NoPathError(
                f"aucun chemin entre '{self._start.name}' et "
                f"'{self._end.name}'"
            )

    @property
    def start(self) -> Zone:
        """Zone de départ."""
        return self._start

    @property
    def end(self) -> Zone:
        """Zone d'arrivée."""
        return self._end

    def zone(self, name: str) -> Zone:
        """Retourne une zone par son nom, ou lève une erreur claire."""
        try:
            return self._zones[name]
        except KeyError as exc:
            raise GraphError(f"zone inconnue : '{name}'") from exc

    def zones(self) -> tuple[Zone, ...]:
        """Toutes les zones, dans l'ordre du fichier."""
        return tuple(self._zones.values())

    def connections(self) -> tuple[Connection, ...]:
        """Toutes les connexions, dans l'ordre du fichier."""
        return self._connections

    def connections_from(self, zone: Zone) -> tuple[Connection, ...]:
        """Connexions incidentes à une zone."""
        return self._adjacency.get(zone.name, ())

    def neighbors(self, zone: Zone) -> tuple[Zone, ...]:
        """Zones voisines accessibles depuis ``zone``."""
        return tuple(
            connection.other(zone)
            for connection in self.connections_from(zone)
        )

    def connection_between(
        self, first: Zone, second: Zone
    ) -> Connection | None:
        """Retourne la connexion entre deux zones, si elle existe."""
        if first.name < second.name:
            key = (first.name, second.name)
        else:
            key = (second.name, first.name)
        return self._connection_index.get(key)

    def has_path(self, start: Zone, end: Zone) -> bool:
        """Teste l'existence d'un chemin en ignorant les zones bloquées."""
        if not start.is_accessible or not end.is_accessible:
            return False
        seen = {start.name}
        queue: deque[Zone] = deque([start])
        while queue:
            current = queue.popleft()
            if current.name == end.name:
                return True
            for neighbor in self.neighbors(current):
                if not neighbor.is_accessible:
                    continue
                if neighbor.name in seen:
                    continue
                seen.add(neighbor.name)
                queue.append(neighbor)
        return False

    def __len__(self) -> int:
        """Nombre de zones."""
        return len(self._zones)
