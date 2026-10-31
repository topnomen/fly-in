"""Valeurs dynamiques et petits objets de transport.

Ce module contient les objets qui décrivent une partie en cours : itinéraire,
drone, mouvement, tour, occupation et photographie pour l'affichage.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

from flyin.errors import SimulationError
from flyin.models.core import (
    ActionKind,
    Connection,
    DroneState,
    Graph,
    Zone,
)


@dataclass(frozen=True, slots=True)
class Route:
    """Un itinéraire immuable, de l'origine jusqu'à l'arrivée.

    ``cost`` est la somme des coûts d'entrée des zones situées après
    l'origine. Par exemple, pour ``S -> A -> C`` avec ``A`` normal et ``C``
    restricted, le coût vaut ``1 + 2 = 3``.
    """

    zones: tuple[Zone, ...]
    cost: int
    priority_count: int = 0
    restricted_count: int = 0

    def __post_init__(self) -> None:
        """Vérifie qu'une route n'est pas vide."""
        if not self.zones:
            raise ValueError("une route doit contenir au moins une zone")

    @property
    def origin(self) -> Zone:
        """Première zone de la route."""
        return self.zones[0]

    @property
    def destination(self) -> Zone:
        """Dernière zone de la route."""
        return self.zones[-1]

    def index_of(self, zone: Zone) -> int:
        """Retourne l'indice d'une zone dans la route, ou -1."""
        for index, item in enumerate(self.zones):
            if item.name == zone.name:
                return index
        return -1

    def next_after(self, zone: Zone) -> Zone | None:
        """Retourne la zone suivante après ``zone``, ou ``None``."""
        index = self.index_of(zone)
        if index < 0 or index + 1 >= len(self.zones):
            return None
        return self.zones[index + 1]

    def remaining_cost(self, index: int) -> int:
        """Coût restant à partir de l'indice ``index``.

        La zone courante n'est pas payée : on additionne les coûts des zones
        suivantes. Cela sert à prioriser les drones déjà proches de l'arrivée.
        """
        total = 0
        for zone in self.zones[index + 1 :]:
            cost = zone.entry_cost
            if cost is not None:
                total += cost
        return total

    def __len__(self) -> int:
        """Nombre de zones de la route."""
        return len(self.zones)


@dataclass(slots=True)
class Drone:
    """Un drone vivant, avec sa position et son itinéraire.

    Le drone ne décide pas de son mouvement : c'est le scheduler. Il ne
    calcule pas son chemin : c'est le pathfinder. Il conserve simplement un
    état cohérent entre deux tours.
    """

    drone_id: int
    route: Route
    route_index: int = 0
    current_zone: Zone | None = None
    in_flight_on: Connection | None = None
    arrival_turn: int | None = None
    state: DroneState = DroneState.IN_ZONE
    last_action: ActionKind | None = None
    waited_turns: int = 0
    total_wait: int = 0

    @property
    def name(self) -> str:
        """Identifiant affiché, par exemple ``D1``."""
        return f"D{self.drone_id}"

    @property
    def next_zone(self) -> Zone | None:
        """Zone suivante prévue par l'itinéraire."""
        if self.route_index + 1 >= len(self.route.zones):
            return None
        return self.route.zones[self.route_index + 1]

    @property
    def is_active(self) -> bool:
        """Vrai si le drone est dans une zone et peut agir."""
        return self.state is DroneState.IN_ZONE

    @property
    def is_in_flight(self) -> bool:
        """Vrai si le drone est sur une connexion."""
        return self.state is DroneState.IN_FLIGHT

    @property
    def remaining_cost(self) -> int:
        """Coût restant estimé pour atteindre l'arrivée."""
        return self.route.remaining_cost(self.route_index)

    def assign_route(self, route: Route) -> None:
        """Remplace l'itinéraire, sauf pendant un vol."""
        if self.state is DroneState.IN_FLIGHT:
            raise SimulationError(
                f"{self.name} ne peut pas changer de route en vol"
            )
        self.route = route
        self.route_index = 0

    def advance_to(self, zone: Zone) -> None:
        """Déplace le drone dans une zone voisine."""
        if self.current_zone is None:
            raise SimulationError(
                f"{self.name} n'a pas de zone courante pour avancer"
            )
        self.current_zone = zone
        self.route_index += 1
        self.state = DroneState.IN_ZONE
        self.in_flight_on = None
        self.arrival_turn = None
        self.last_action = ActionKind.MOVE
        self.waited_turns = 0

    def start_transit(self, connection: Connection, arrival_turn: int) -> None:
        """Démarre un transit vers une zone restricted."""
        if self.current_zone is None:
            raise SimulationError(
                f"{self.name} n'a pas de zone de départ pour le transit"
            )
        self.current_zone = None
        self.in_flight_on = connection
        self.arrival_turn = arrival_turn
        self.state = DroneState.IN_FLIGHT
        self.last_action = ActionKind.TRANSIT
        self.waited_turns = 0

    def arrive(self, zone: Zone) -> None:
        """Termine un transit et place le drone dans la zone d'arrivée."""
        self.current_zone = zone
        self.route_index += 1
        self.in_flight_on = None
        self.arrival_turn = None
        self.state = DroneState.IN_ZONE
        self.last_action = ActionKind.ARRIVE
        self.waited_turns = 0

    def mark_delivered(self) -> None:
        """Marque le drone comme livré et le retire du réseau."""
        self.state = DroneState.DELIVERED
        self.current_zone = None
        self.in_flight_on = None
        self.arrival_turn = None
        self.last_action = None

    def record_wait(self) -> None:
        """Comptabilise un tour d'attente."""
        self.last_action = ActionKind.WAIT
        self.waited_turns += 1
        self.total_wait += 1


@dataclass(frozen=True, slots=True)
class Move:
    """Un mouvement affichable pendant un tour.

    Le rendu est centralisé ici : c'est la seule fonction qui connaît le
    format ``D<ID>-<zone>`` et ``D<ID>-<connexion>``.
    """

    drone_id: int
    kind: ActionKind
    from_zone: Zone
    to_zone: Zone | None
    connection: Connection | None
    turn: int

    def render(self) -> str:
        """Retourne la représentation textuelle obligatoire."""
        if self.kind is ActionKind.TRANSIT:
            if self.connection is None:
                raise SimulationError(
                    f"D{self.drone_id} : transit sans connexion"
                )
            return f"D{self.drone_id}-{self.connection.label}"
        if self.to_zone is None:
            raise SimulationError(
                f"D{self.drone_id} : mouvement sans destination"
            )
        return f"D{self.drone_id}-{self.to_zone.name}"


@dataclass(frozen=True, slots=True)
class TurnRecord:
    """Tout ce qui s'est passé pendant un tour."""

    turn: int
    moves: tuple[Move, ...] = ()
    waits: tuple[int, ...] = ()
    delivered: tuple[int, ...] = ()
    in_flight: tuple[int, ...] = ()

    @property
    def is_empty(self) -> bool:
        """Vrai si aucun drone n'a bougé."""
        return not self.moves

    def render_line(self) -> str:
        """Retourne la ligne de sortie, triée par identifiant de drone."""
        ordered = sorted(self.moves, key=lambda move: move.drone_id)
        return " ".join(move.render() for move in ordered)


@dataclass(frozen=True, slots=True)
class Occupancy:
    """Photographie de l'occupation au début d'un tour.

    ``zone_counts`` compte les drones présents dans les zones.
    ``link_usage`` compte les drones qui occupent déjà une connexion.
    ``reserved_arrivals`` contient les places réservées pour les transits
    restricted qui arriveront dans les tours futurs.
    """

    zone_counts: Mapping[str, int]
    link_usage: Mapping[str, int] = field(default_factory=dict)
    reserved_arrivals: Mapping[int, Mapping[str, int]] = field(
        default_factory=dict
    )

    def zone_count(self, zone: Zone) -> int:
        """Nombre de drones dans la zone."""
        return self.zone_counts.get(zone.name, 0)

    def link_count(self, connection: Connection) -> int:
        """Nombre de drones déjà sur la connexion."""
        return self.link_usage.get(connection.label, 0)

    def reserved(self, zone: Zone, turn: int) -> int:
        """Nombre de places réservées dans la zone à un tour futur."""
        return self.reserved_arrivals.get(turn, {}).get(zone.name, 0)


@dataclass(frozen=True, slots=True)
class DroneSnapshot:
    """Vue figée d'un drone pour l'affichage."""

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
    """Tout ce qu'un visualiseur a besoin de connaître pour un tour."""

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
