"""Moteur de simulation Fly-in.

Le moteur avance tour par tour. À chaque tour :

1. les drones en vol arrivent dans leur zone ;
2. on construit une photographie de l'occupation ;
3. le scheduler choisit les mouvements ;
4. on applique les mouvements ;
5. on livre les drones arrivés.

Le scheduler est volontairement glouton : il traite d'abord les drones les
plus proches de l'arrivée, ce qui libère les zones et permet les pipelines.
Ce n'est pas un solveur optimal, mais il respecte les capacités et produit
une sortie valide.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Mapping, Sequence

from flyin.errors import DeadlockError, SimulationError
from flyin.models.core import (
    ActionKind,
    Connection,
    DroneState,
    Graph,
    Zone,
)
from flyin.models.values import (
    Drone,
    DroneSnapshot,
    Move,
    Occupancy,
    RenderState,
    TurnRecord,
)
from flyin.pathfinding import Pathfinder
from flyin.output.writer import OutputWriter
from flyin.visualization.base import Visualizer


@dataclass(frozen=True, slots=True)
class SimulationConfig:
    """Paramètres de la simulation."""

    max_turns: int = 500
    stall_limit: int = 30
    link_occupancy_turns: int = 1
    priority_policy: str = "drain"

    def __post_init__(self) -> None:
        """Vérifie les valeurs les plus importantes."""
        if self.link_occupancy_turns not in (1, 2):
            raise ValueError("link_occupancy_turns doit valoir 1 ou 2")
        if self.priority_policy not in ("drain", "critical", "fifo"):
            raise ValueError(
                "priority_policy doit être 'drain', 'critical' ou 'fifo'"
            )
        if self.max_turns <= 0:
            raise ValueError("max_turns doit être positif")


@dataclass(frozen=True, slots=True)
class TurnPlan:
    """Mouvements acceptés pour un tour."""

    moves: tuple[Move, ...]
    waits: tuple[int, ...]


class ReservationTable:
    """Comptabilité des capacités pendant la préparation d'un tour.

    La table part de l'occupation réelle, puis elle est mise à jour au fur et
    à mesure que le scheduler accepte des mouvements. C'est elle qui garantit
    qu'on ne dépasse ni la capacité d'une zone, ni celle d'un lien.
    """

    def __init__(
        self,
        graph: Graph,
        occupancy: Occupancy,
        turn: int,
        config: SimulationConfig,
    ) -> None:
        self.graph = graph
        self.turn = turn
        self.config = config
        self.zone_counts: dict[str, int] = dict(occupancy.zone_counts)
        self.link_usage: dict[str, int] = dict(occupancy.link_usage)
        self.reserved: dict[int, dict[str, int]] = {
            future: dict(counts)
            for future, counts in occupancy.reserved_arrivals.items()
        }
        self.new_reserved: dict[str, int] = {}
        self.future_link: dict[str, int] = {}

    def zone_count(self, zone: Zone) -> int:
        """Nombre de drones actuellement prévus dans la zone."""
        return self.zone_counts.get(zone.name, 0)

    def reserved_count(self, zone: Zone, turn: int) -> int:
        """Places déjà réservées dans la zone pour un tour futur."""
        existing = self.reserved.get(turn, {}).get(zone.name, 0)
        if turn == self.turn + 1:
            existing += self.new_reserved.get(zone.name, 0)
        return existing

    def can_place(self, zone: Zone, extra: int = 1) -> bool:
        """Vérifie qu'une zone peut accueillir ``extra`` drone(s).

        On protège aussi la réservation du tour suivant : un drone qui entre
        maintenant peut encore être là au tour suivant. C'est conservateur,
        mais cela évite de voler la place d'un drone restricted.
        """
        capacity = zone.capacity
        if capacity is None:
            return True
        future = self.reserved_count(zone, self.turn + 1)
        return self.zone_count(zone) + extra + future <= capacity

    def place(self, zone: Zone) -> None:
        """Ajoute un drone dans la zone."""
        self.zone_counts[zone.name] = self.zone_count(zone) + 1

    def remove(self, zone: Zone) -> None:
        """Retire un drone de la zone."""
        self.zone_counts[zone.name] = max(0, self.zone_count(zone) - 1)

    def can_use_link(
        self, connection: Connection, *, future: bool = False
    ) -> bool:
        """Vérifie la capacité du lien pour ce tour.

        ``future=True`` est utilisé pour un transit restricted : le drone
        occupe aussi le lien au tour suivant. Un mouvement normal n'utilise
        que le tour courant.
        """
        if self.link_usage.get(connection.label, 0) + 1 > (
            connection.max_link_capacity
        ):
            return False
        if future and self.config.link_occupancy_turns == 2:
            if self.future_link.get(connection.label, 0) + 1 > (
                connection.max_link_capacity
            ):
                return False
        return True

    def use_link(
        self, connection: Connection, *, future: bool = False
    ) -> None:
        """Réserve une traversée du lien."""
        self.link_usage[connection.label] = (
            self.link_usage.get(connection.label, 0) + 1
        )
        if future and self.config.link_occupancy_turns == 2:
            self.future_link[connection.label] = (
                self.future_link.get(connection.label, 0) + 1
            )

    def reserve_arrival(self, zone: Zone, turn: int) -> None:
        """Réserve une place pour un transit restricted."""
        if turn == self.turn + 1:
            self.new_reserved[zone.name] = (
                self.new_reserved.get(zone.name, 0) + 1
            )


class Scheduler:
    """Choisit les mouvements d'un tour avec une règle gloutonne.

    Les drones sont triés par coût restant croissant : celui qui est le plus
    proche de l'arrivée est traité en premier. Il libère ainsi sa zone pour
    les drones situés derrière lui, ce qui crée un pipeline.
    """

    def __init__(
        self,
        graph: Graph,
        pathfinder: Pathfinder,
        config: SimulationConfig,
    ) -> None:
        self.graph = graph
        self.pathfinder = pathfinder
        self.config = config

    def plan_turn(
        self,
        turn: int,
        drones: Sequence[Drone],
        occupancy: Occupancy,
    ) -> TurnPlan:
        """Retourne les mouvements acceptés pour ce tour."""
        table = ReservationTable(
            self.graph, occupancy, turn, self.config
        )
        ordered = sorted(drones, key=self._priority_key)
        moves: list[Move] = []
        waits: list[int] = []

        for drone in ordered:
            current = drone.current_zone
            if current is None:
                continue
            next_zone = drone.next_zone
            if next_zone is None:
                if current.name == self.graph.end.name:
                    continue
                raise SimulationError(
                    f"{drone.name} n'a plus de zone suivante"
                )
            if not next_zone.is_accessible:
                raise SimulationError(
                    f"{drone.name} doit entrer dans la zone bloquée "
                    f"'{next_zone.name}'"
                )
            connection = self.graph.connection_between(current, next_zone)
            if connection is None:
                raise SimulationError(
                    f"{drone.name} : aucune connexion entre "
                    f"'{current.name}' et '{next_zone.name}'"
                )

            if next_zone.is_restricted:
                accepted = self._plan_transit(
                    table, drone, current, next_zone, connection, turn
                )
            else:
                accepted = self._plan_move(
                    table, drone, current, next_zone, connection, turn
                )

            if accepted:
                moves.append(accepted)
            else:
                waits.append(drone.drone_id)

        return TurnPlan(moves=tuple(moves), waits=tuple(waits))

    def _plan_move(
        self,
        table: ReservationTable,
        drone: Drone,
        current: Zone,
        target: Zone,
        connection: Connection,
        turn: int,
    ) -> Move | None:
        """Tente un mouvement normal d'une zone vers une autre."""
        if not table.can_use_link(connection):
            return None
        if not table.can_place(target):
            return None
        table.remove(current)
        table.use_link(connection, future=False)
        table.place(target)
        return Move(
            drone_id=drone.drone_id,
            kind=ActionKind.MOVE,
            from_zone=current,
            to_zone=target,
            connection=connection,
            turn=turn,
        )

    def _plan_transit(
        self,
        table: ReservationTable,
        drone: Drone,
        current: Zone,
        target: Zone,
        connection: Connection,
        turn: int,
    ) -> Move | None:
        """Tente un transit de deux tours vers une zone restricted."""
        if not table.can_use_link(connection, future=True):
            return None
        if not table.can_place(target):
            return None
        table.remove(current)
        table.use_link(connection, future=True)
        table.reserve_arrival(target, turn + 1)
        return Move(
            drone_id=drone.drone_id,
            kind=ActionKind.TRANSIT,
            from_zone=current,
            to_zone=target,
            connection=connection,
            turn=turn,
        )

    def _priority_key(self, drone: Drone) -> tuple[int, int, int]:
        """Construit la clé de tri des drones.

        ``drain`` traite d'abord les drones proches de l'arrivée.
        ``critical`` fait l'inverse. ``fifo`` privilégie l'attente.
        """
        wait_key = -drone.waited_turns
        if self.config.priority_policy == "critical":
            return (-drone.remaining_cost, wait_key, drone.drone_id)
        if self.config.priority_policy == "fifo":
            return (wait_key, drone.remaining_cost, drone.drone_id)
        return (drone.remaining_cost, wait_key, drone.drone_id)


@dataclass
class SimulationStats:
    """Compteurs et métriques d'une simulation."""

    turns: int = 0
    moves: int = 0
    waits: int = 0
    delivered: int = 0
    total_path_cost: int = 0
    delivery_turns: list[int] = field(default_factory=list)

    def record(
        self, record: TurnRecord, delivered_count: int
    ) -> None:
        """Met à jour les compteurs après un tour."""
        self.turns = max(self.turns, record.turn)
        self.moves += len(record.moves)
        self.waits += len(record.waits)
        self.delivered += delivered_count
        self.delivery_turns.extend([record.turn] * delivered_count)

    @property
    def average_turns_per_drone(self) -> float:
        """Temps moyen de livraison, en tours."""
        if not self.delivery_turns:
            return 0.0
        return sum(self.delivery_turns) / len(self.delivery_turns)

    @property
    def wait_rate(self) -> float:
        """Proportion d'actions qui sont des attentes."""
        total = self.moves + self.waits
        if total == 0:
            return 0.0
        return self.waits / total

    def summary(self) -> str:
        """Résumé court pour la console."""
        return (
            f"tours={self.turns} livrés={self.delivered} "
            f"mouvements={self.moves} attentes={self.waits} "
            f"tours_moy={self.average_turns_per_drone:.2f}"
        )


@dataclass(frozen=True, slots=True)
class SimulationResult:
    """Résultat final d'une simulation réussie."""

    success: bool
    turns: int
    delivered: int
    total_drones: int
    stats: SimulationStats
    reason: str | None = None


class Simulation:
    """Orchestre une partie complète."""

    def __init__(
        self,
        graph: Graph,
        drones: Sequence[Drone],
        pathfinder: Pathfinder,
        scheduler: Scheduler,
        visualizer: Visualizer,
        writer: OutputWriter,
        config: SimulationConfig,
        map_name: str = "map",
    ) -> None:
        self.graph = graph
        self.drones = list(drones)
        self.pathfinder = pathfinder
        self.scheduler = scheduler
        self.visualizer = visualizer
        self.writer = writer
        self.config = config
        self.map_name = map_name
        self.turn = 0
        self._reserved: dict[int, dict[str, int]] = {}
        self.stats = SimulationStats()
        self.stats.total_path_cost = sum(
            drone.route.cost for drone in self.drones
        )
        self._started_at = time.perf_counter()
        self._stall_turns = 0

    def run(self) -> SimulationResult:
        """Exécute la simulation jusqu'à la livraison de tous les drones."""
        self.visualizer.on_start(self._render_state())
        if self.visualizer.should_stop():
            return self._closed_result()
        while not self._all_delivered():
            if self.turn >= self.config.max_turns:
                raise SimulationError(
                    f"limite de {self.config.max_turns} tours atteinte"
                )
            record = self.step()
            self.writer.write_turn(record)
            self.visualizer.on_turn(self._render_state(), record)
            if self.visualizer.should_stop():
                return self._closed_result()
            if record.is_empty:
                if not self._in_flight():
                    raise DeadlockError(
                        f"aucun mouvement possible au tour {self.turn} "
                        f"({self._state_summary()})"
                    )
                self._stall_turns += 1
                if self._stall_turns > self.config.stall_limit:
                    raise DeadlockError(
                        "la simulation stagne depuis "
                        f"{self._stall_turns} tours ({self._state_summary()})"
                    )
            else:
                self._stall_turns = 0

        result = SimulationResult(
            success=True,
            turns=self.turn,
            delivered=sum(
                1 for drone in self.drones
                if drone.state is DroneState.DELIVERED
            ),
            total_drones=len(self.drones),
            stats=self.stats,
        )
        self.visualizer.on_end(result)
        return result

    def step(self) -> TurnRecord:
        """Exécute un seul tour et retourne son enregistrement."""
        self.turn += 1
        arrived_ids: set[int] = set()
        arrival_moves: list[Move] = []

        link_usage = self._current_link_usage()
        self._process_arrivals(arrived_ids, arrival_moves)
        delivered_ids: set[int] = set()

        for drone in self.drones:
            if (
                drone.state is DroneState.IN_ZONE
                and drone.current_zone is not None
                and drone.current_zone.name == self.graph.end.name
            ):
                drone.mark_delivered()
                delivered_ids.add(drone.drone_id)

        occupancy = self._build_occupancy(link_usage)
        active = [
            drone
            for drone in self.drones
            if drone.is_active and drone.drone_id not in arrived_ids
        ]
        plan = self.scheduler.plan_turn(self.turn, active, occupancy)

        for move in plan.moves:
            drone = self._find_drone(move.drone_id)
            if move.kind is ActionKind.MOVE:
                if move.to_zone is None:
                    raise SimulationError("mouvement sans destination")
                drone.advance_to(move.to_zone)
            elif move.kind is ActionKind.TRANSIT:
                if move.connection is None or move.to_zone is None:
                    raise SimulationError("transit incomplet")
                drone.start_transit(move.connection, self.turn + 1)
                reservations = self._reserved.setdefault(
                    self.turn + 1, {}
                )
                reservations[move.to_zone.name] = (
                    reservations.get(move.to_zone.name, 0) + 1
                )
            else:
                raise SimulationError(
                    f"action inattendue : {move.kind.value}"
                )

        for drone_id in plan.waits:
            self._find_drone(drone_id).record_wait()

        for drone in self.drones:
            if (
                drone.state is DroneState.IN_ZONE
                and drone.current_zone is not None
                and drone.current_zone.name == self.graph.end.name
                and drone.drone_id not in delivered_ids
            ):
                drone.mark_delivered()
                delivered_ids.add(drone.drone_id)

        moves = tuple(arrival_moves + list(plan.moves))
        record = TurnRecord(
            turn=self.turn,
            moves=moves,
            waits=plan.waits,
            delivered=tuple(sorted(delivered_ids)),
            in_flight=tuple(
                drone.drone_id
                for drone in self.drones
                if drone.state is DroneState.IN_FLIGHT
            ),
        )
        self.stats.record(record, len(delivered_ids))
        self._validate_state()
        return record

    def _process_arrivals(
        self,
        arrived_ids: set[int],
        moves: list[Move],
    ) -> None:
        """Fait arriver les drones dont le transit se termine ce tour."""
        for drone in self.drones:
            if (
                drone.state is not DroneState.IN_FLIGHT
                or drone.arrival_turn != self.turn
            ):
                continue
            connection = drone.in_flight_on
            if connection is None:
                raise SimulationError(
                    f"{drone.name} est en vol sans connexion"
                )
            source = drone.route.zones[drone.route_index]
            destination = drone.next_zone
            if destination is None:
                raise SimulationError(
                    f"{drone.name} n'a pas de destination de transit"
                )
            reserved = self._reserved.get(self.turn, {}).get(
                destination.name, 0
            )
            if reserved <= 0:
                raise SimulationError(
                    f"{drone.name} arrive en '{destination.name}' sans "
                    "réservation"
                )
            self._reserved[self.turn][destination.name] = reserved - 1
            drone.arrive(destination)
            arrived_ids.add(drone.drone_id)
            moves.append(
                Move(
                    drone_id=drone.drone_id,
                    kind=ActionKind.ARRIVE,
                    from_zone=source,
                    to_zone=destination,
                    connection=connection,
                    turn=self.turn,
                )
            )
        self._reserved.pop(self.turn, None)

    def _current_link_usage(self) -> dict[str, int]:
        """Compte les drones en vol qui occupent encore un lien ce tour."""
        usage: dict[str, int] = {}
        if self.config.link_occupancy_turns < 2:
            return usage
        for drone in self.drones:
            if (
                drone.state is DroneState.IN_FLIGHT
                and drone.arrival_turn == self.turn
                and drone.in_flight_on is not None
            ):
                label = drone.in_flight_on.label
                usage[label] = usage.get(label, 0) + 1
        return usage

    def _build_occupancy(
        self, link_usage: Mapping[str, int] | None = None
    ) -> Occupancy:
        """Construit l'occupation à partir des drones présents."""
        counts: dict[str, int] = {}
        for drone in self.drones:
            if drone.state is DroneState.IN_ZONE:
                if drone.current_zone is None:
                    continue
                name = drone.current_zone.name
                counts[name] = counts.get(name, 0) + 1
        reserved = {
            turn: dict(values)
            for turn, values in self._reserved.items()
            if turn > self.turn
        }
        return Occupancy(
            zone_counts=counts,
            link_usage=dict(link_usage or {}),
            reserved_arrivals=reserved,
        )

    def _render_state(self) -> RenderState:
        """Construit une photographie pour le visualiseur."""
        occupancy = self._build_occupancy(self._current_link_usage())
        snapshots = tuple(
            DroneSnapshot(
                drone_id=drone.drone_id,
                zone_name=(
                    drone.current_zone.name
                    if drone.current_zone is not None
                    else None
                ),
                state=drone.state,
                route=drone.route,
                route_index=drone.route_index,
                remaining_cost=drone.remaining_cost,
                in_flight_on=(
                    drone.in_flight_on.label
                    if drone.in_flight_on is not None
                    else None
                ),
                arrival_turn=drone.arrival_turn,
                waited_turns=drone.waited_turns,
            )
            for drone in self.drones
        )
        delivered = sum(
            1 for drone in self.drones
            if drone.state is DroneState.DELIVERED
        )
        return RenderState(
            turn=self.turn,
            map_name=self.map_name,
            graph=self.graph,
            drones=snapshots,
            occupancy=occupancy,
            delivered=delivered,
            total_drones=len(self.drones),
            moves=self.stats.moves,
            waits=self.stats.waits,
            in_flight=len(self._in_flight()),
            elapsed=time.perf_counter() - self._started_at,
        )

    def _find_drone(self, drone_id: int) -> Drone:
        """Retrouve un drone par son identifiant."""
        for drone in self.drones:
            if drone.drone_id == drone_id:
                return drone
        raise SimulationError(f"drone inconnu : D{drone_id}")

    def _all_delivered(self) -> bool:
        """Vrai si tous les drones sont livrés."""
        return all(
            drone.state is DroneState.DELIVERED for drone in self.drones
        )

    def _closed_result(self) -> SimulationResult:
        """Résultat renvoyé quand l'utilisateur ferme la fenêtre."""
        result = SimulationResult(
            success=False,
            turns=self.turn,
            delivered=sum(
                1 for drone in self.drones
                if drone.state is DroneState.DELIVERED
            ),
            total_drones=len(self.drones),
            stats=self.stats,
            reason="visualisation fermée",
        )
        self.visualizer.on_end(result)
        return result

    def _in_flight(self) -> list[Drone]:
        """Liste des drones en vol."""
        return [
            drone for drone in self.drones
            if drone.state is DroneState.IN_FLIGHT
        ]

    def _validate_state(self) -> None:
        """Vérifie les invariants de capacité après un tour.

        C'est un garde-fou : si le scheduler accepte un mouvement illégal,
        on préfère une erreur claire à une sortie silencieusement fausse.
        """
        counts: dict[str, int] = {}
        for drone in self.drones:
            if drone.state is DroneState.IN_ZONE:
                if drone.current_zone is None:
                    raise SimulationError(
                        f"{drone.name} est dans une zone inconnue"
                    )
                name = drone.current_zone.name
                counts[name] = counts.get(name, 0) + 1
        for name, count in counts.items():
            zone = self.graph.zone(name)
            if zone.capacity is not None and count > zone.capacity:
                raise SimulationError(
                    f"capacité dépassée dans '{name}' : "
                    f"{count} > {zone.capacity}"
                )
        in_flight: dict[str, int] = {}
        for drone in self.drones:
            if drone.state is DroneState.IN_FLIGHT:
                if drone.in_flight_on is None:
                    raise SimulationError(
                        f"{drone.name} est en vol sans connexion"
                    )
                label = drone.in_flight_on.label
                in_flight[label] = in_flight.get(label, 0) + 1
        for connection in self.graph.connections():
            count = in_flight.get(connection.label, 0)
            if count > connection.max_link_capacity:
                raise SimulationError(
                    f"capacité du lien '{connection.label}' dépassée : "
                    f"{count} > {connection.max_link_capacity}"
                )
        for turn, reserved in self._reserved.items():
            for name, count in reserved.items():
                zone = self.graph.zone(name)
                if zone.capacity is None:
                    continue
                current = counts.get(name, 0)
                if turn == self.turn + 1 and current + count > zone.capacity:
                    raise SimulationError(
                        f"réservations incompatibles dans '{name}' : "
                        f"{current} présents + {count} réservés > "
                        f"{zone.capacity}"
                    )
                if count > zone.capacity:
                    raise SimulationError(
                        f"réservations trop nombreuses dans '{name}' : "
                        f"{count} > {zone.capacity}"
                    )

    def _state_summary(self) -> str:
        """Résumé des positions, utile pour les erreurs de deadlock."""
        parts: list[str] = []
        for drone in self.drones:
            if drone.state is DroneState.DELIVERED:
                continue
            if drone.state is DroneState.IN_FLIGHT:
                connection = (
                    drone.in_flight_on.label
                    if drone.in_flight_on is not None
                    else "?"
                )
                parts.append(f"{drone.name}=vol({connection})")
            elif drone.current_zone is not None:
                parts.append(f"{drone.name}={drone.current_zone.name}")
        return ", ".join(parts) if parts else "aucun drone actif"
