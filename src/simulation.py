"""Fly-in simulation engine.

The principle is simple:

1. in-flight drones arrive at their zone;
2. the scheduler picks the turn's movements;
3. apply the movements;
4. drones reaching the goal are delivered.

The scheduler is greedy: it processes drones closest to the goal first,
since they free their zone for drones behind them.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Sequence

from .errors import DeadlockError, SimulationError
from .models import (
    ActionKind,
    Connection,
    Drone,
    DroneSnapshot,
    DroneState,
    Graph,
    Move,
    Occupancy,
    RenderState,
    TurnRecord,
    Zone,
)
from .output import Output
from .base import Visualizer


@dataclass(frozen=True, slots=True)
class SimulationConfig:
    """Simulation settings."""

    max_turns: int = 500
    stall_limit: int = 30
    link_occupancy_turns: int = 1
    priority_policy: str = "drain"


@dataclass(frozen=True, slots=True)
class Plan:
    """Accepted movements for a turn."""

    moves: tuple[Move, ...]
    waits: tuple[int, ...]


class Scheduler:
    """Decide who moves during a turn."""

    def __init__(self, graph: Graph, config: SimulationConfig) -> None:
        """Initialize the scheduler.

        Args:
            graph: The map graph.
            config: Simulation configuration.
        """
        self.graph = graph
        self.config = config

    def plan(
        self, turn: int, drones: Sequence[Drone], occupancy: Occupancy
    ) -> Plan:
        """Build the turn plan."""
        zone_counts = dict(occupancy.zone_counts)
        link_counts = dict(occupancy.link_usage)
        reserved = dict(occupancy.reserved_arrivals.get(turn + 1, {}))
        future_link: dict[str, int] = {}
        moves: list[Move] = []
        waits: list[int] = []

        ordered = sorted(drones, key=self._priority)

        for drone in ordered:
            current = drone.current_zone
            target = drone.next_zone
            if current is None or target is None:
                continue
            if target.is_blocked:
                raise SimulationError(
                    f"{drone.name} must enter a blocked zone"
                )
            link = self.graph.link_between(current, target)
            if link is None:
                raise SimulationError(
                    f"no link between '{current.name}' and '{target.name}'"
                )

            if target.is_restricted:
                if not self._link_ok(link, link_counts, future_link, True):
                    waits.append(drone.drone_id)
                    continue
                if not self._zone_ok(target, zone_counts, reserved):
                    waits.append(drone.drone_id)
                    continue
                zone_counts[current.name] -= 1
                self._use_link(link, link_counts, future_link, True)
                reserved[target.name] = reserved.get(target.name, 0) + 1
                moves.append(
                    Move(
                        drone.drone_id,
                        ActionKind.TRANSIT,
                        current,
                        target,
                        link,
                        turn,
                    )
                )
                continue

            if not self._link_ok(link, link_counts, future_link, False):
                waits.append(drone.drone_id)
                continue
            if not self._zone_ok(target, zone_counts, reserved):
                waits.append(drone.drone_id)
                continue
            zone_counts[current.name] -= 1
            zone_counts[target.name] = zone_counts.get(target.name, 0) + 1
            self._use_link(link, link_counts, future_link, False)
            moves.append(
                Move(
                    drone.drone_id,
                    ActionKind.MOVE,
                    current,
                    target,
                    link,
                    turn,
                )
            )

        return Plan(tuple(moves), tuple(waits))

    def _priority(self, drone: Drone) -> tuple[int, int, int]:
        """Sort key: closest to goal first, then wait time, then id."""
        if self.config.priority_policy == "critical":
            return (-drone.remaining_cost, -drone.waited_turns, drone.drone_id)
        if self.config.priority_policy == "fifo":
            return (-drone.waited_turns, drone.remaining_cost, drone.drone_id)
        return (drone.remaining_cost, -drone.waited_turns, drone.drone_id)

    def _zone_ok(
        self,
        zone: Zone,
        counts: dict[str, int],
        reserved: dict[str, int],
    ) -> bool:
        """Check zone capacity, including reservations."""
        if zone.capacity is None:
            return True
        return bool(
            counts.get(zone.name, 0)
            + 1
            + reserved.get(zone.name, 0)
            <= zone.capacity
        )

    def _link_ok(
        self,
        link: Connection,
        counts: dict[str, int],
        future: dict[str, int],
        transit: bool,
    ) -> bool:
        """Check link capacity."""
        if counts.get(link.label, 0) + 1 > link.max_link_capacity:
            return False
        if (
            transit
            and self.config.link_occupancy_turns == 2
            and future.get(link.label, 0) + 1 > link.max_link_capacity
        ):
            return False
        return True

    def _use_link(
        self,
        link: Connection,
        counts: dict[str, int],
        future: dict[str, int],
        transit: bool,
    ) -> None:
        """Reserve a link crossing."""
        counts[link.label] = counts.get(link.label, 0) + 1
        if transit and self.config.link_occupancy_turns == 2:
            future[link.label] = future.get(link.label, 0) + 1


@dataclass
class Stats:
    """Simulation counters."""

    turns: int = 0
    moves: int = 0
    waits: int = 0
    delivered: int = 0
    delivery_turns: list[int] = field(default_factory=list)

    def add(self, record: TurnRecord, delivered_now: int) -> None:
        """Add a turn to statistics."""
        self.turns = record.turn
        self.moves += len(record.moves)
        self.waits += len(record.waits)
        self.delivered += delivered_now
        self.delivery_turns.extend([record.turn] * delivered_now)

    @property
    def average_turn(self) -> float:
        """Average delivery turn."""
        if not self.delivery_turns:
            return 0.0
        return sum(self.delivery_turns) / len(self.delivery_turns)

    def summary(self) -> str:
        """Readable summary."""
        return (
            f"turns={self.turns} delivered={self.delivered} "
            f"moves={self.moves} waits={self.waits} "
            f"avg_turn={self.average_turn:.2f}"
        )


@dataclass(frozen=True, slots=True)
class SimulationResult:
    """Final result."""

    success: bool
    turns: int
    delivered: int
    total_drones: int
    stats: Stats
    reason: str | None = None


class Simulation:
    """Run the simulation turn by turn."""

    def __init__(
        self,
        graph: Graph,
        drones: Sequence[Drone],
        scheduler: Scheduler,
        visualizer: Visualizer,
        writer: Output,
        config: SimulationConfig,
        map_name: str,
    ) -> None:
        """Initialize the simulation.

        Args:
            graph: The map graph.
            drones: List of drones.
            scheduler: The turn scheduler.
            visualizer: The visualizer.
            writer: The output writer.
            config: Simulation configuration.
            map_name: Name of the map file.
        """
        self.graph = graph
        self.drones = list(drones)
        self.scheduler = scheduler
        self.visualizer = visualizer
        self.writer = writer
        self.config = config
        self.map_name = map_name
        self.turn = 0
        self.reserved: dict[int, dict[str, int]] = {}
        self.stats = Stats()
        self.started = time.perf_counter()
        self.stall = 0

    def run(self) -> SimulationResult:
        """Run the full simulation."""
        self.visualizer.on_start(self._render_state())
        if self.visualizer.should_stop():
            return self._stopped()

        while not self._finished():
            if self.turn >= self.config.max_turns:
                raise SimulationError(
                    f"turn limit of {self.config.max_turns} reached"
                )
            record = self.step()
            self.writer.write(record)
            self.visualizer.on_turn(self._render_state(), record)
            if self.visualizer.should_stop():
                return self._stopped()
            if record.moves:
                self.stall = 0
            else:
                self.stall += 1
                if not self._flying() or self.stall > self.config.stall_limit:
                    raise DeadlockError(
                        f"deadlock at turn {self.turn} "
                        f"({self._positions()})"
                    )

        result = SimulationResult(
            True,
            self.turn,
            self._delivered_count(),
            len(self.drones),
            self.stats,
        )
        self.visualizer.on_end(result)
        return result

    def step(self) -> TurnRecord:
        """Play a single turn."""
        self.turn += 1
        arrived: set[int] = set()
        arrival_moves = self._arrivals(arrived)
        delivered: set[int] = set()

        for drone in self.drones:
            if self._at_end(drone):
                drone.deliver()
                delivered.add(drone.drone_id)

        occupancy = self._occupancy()
        active = [
            drone
            for drone in self.drones
            if drone.state is DroneState.IN_ZONE
            and drone.drone_id not in arrived
        ]
        plan = self.scheduler.plan(self.turn, active, occupancy)

        for move in plan.moves:
            drone = self._drone(move.drone_id)
            if move.kind is ActionKind.MOVE:
                if move.to_zone is None:
                    raise SimulationError("move without destination")
                drone.move_to(move.to_zone)
            elif move.kind is ActionKind.TRANSIT:
                if move.connection is None or move.to_zone is None:
                    raise SimulationError("incomplete transit")
                drone.start_flight(move.connection, self.turn + 1)
                future = self.reserved.setdefault(self.turn + 1, {})
                future[move.to_zone.name] = (
                    future.get(move.to_zone.name, 0) + 1
                )

        for drone_id in plan.waits:
            self._drone(drone_id).wait()

        for drone in self.drones:
            if self._at_end(drone):
                drone.deliver()
                delivered.add(drone.drone_id)

        record = TurnRecord(
            self.turn,
            tuple(arrival_moves) + plan.moves,
            plan.waits,
            tuple(sorted(delivered)),
            tuple(
                drone.drone_id
                for drone in self.drones
                if drone.state is DroneState.IN_FLIGHT
            ),
        )
        self.stats.add(record, len(delivered))
        self._check_capacity()
        return record

    def _arrivals(self, arrived: set[int]) -> list[Move]:
        """Process in-flight drone arrivals."""
        moves: list[Move] = []
        for drone in self.drones:
            if (
                drone.state is not DroneState.IN_FLIGHT
                or drone.arrival_turn != self.turn
            ):
                continue
            link = drone.in_flight_on
            if link is None:
                raise SimulationError(f"{drone.name} flying without link")
            source = drone.route.zones[drone.route_index]
            target = drone.next_zone
            if target is None:
                raise SimulationError(f"{drone.name} has no destination")
            places = self.reserved.get(self.turn, {}).get(target.name, 0)
            if places <= 0:
                raise SimulationError(
                    f"{drone.name} arriving without reservation"
                )
            self.reserved[self.turn][target.name] = places - 1
            drone.arrive(target)
            arrived.add(drone.drone_id)
            moves.append(
                Move(
                    drone.drone_id,
                    ActionKind.ARRIVE,
                    source,
                    target,
                    link,
                    self.turn,
                )
            )
        self.reserved.pop(self.turn, None)
        return moves

    def _occupancy(self) -> Occupancy:
        """Count drones in zones and on links."""
        counts: dict[str, int] = {}
        for drone in self.drones:
            if drone.state is DroneState.IN_ZONE and drone.current_zone:
                counts[drone.current_zone.name] = (
                    counts.get(drone.current_zone.name, 0) + 1
                )
        usage: dict[str, int] = {}
        if self.config.link_occupancy_turns == 2:
            for drone in self.drones:
                if (
                    drone.state is DroneState.IN_FLIGHT
                    and drone.arrival_turn == self.turn
                    and drone.in_flight_on
                ):
                    label = drone.in_flight_on.label
                    usage[label] = usage.get(label, 0) + 1
        reserved = {
            turn: dict(values)
            for turn, values in self.reserved.items()
            if turn > self.turn
        }
        return Occupancy(counts, usage, reserved)

    def _render_state(self) -> RenderState:
        """Prepare data for display."""
        snapshots = tuple(
            DroneSnapshot(
                drone.drone_id,
                drone.current_zone.name if drone.current_zone else None,
                drone.state,
                drone.route,
                drone.route_index,
                drone.remaining_cost,
                drone.in_flight_on.label if drone.in_flight_on else None,
                drone.arrival_turn,
                drone.waited_turns,
            )
            for drone in self.drones
        )
        return RenderState(
            self.turn,
            self.map_name,
            self.graph,
            snapshots,
            self._occupancy(),
            self._delivered_count(),
            len(self.drones),
            self.stats.moves,
            self.stats.waits,
            len(self._flying()),
            time.perf_counter() - self.started,
        )

    def _check_capacity(self) -> None:
        """Verify no capacity is exceeded."""
        counts: dict[str, int] = {}
        for drone in self.drones:
            if drone.state is DroneState.IN_ZONE and drone.current_zone:
                name = drone.current_zone.name
                counts[name] = counts.get(name, 0) + 1
        for name, count in counts.items():
            zone = self.graph.zone(name)
            if zone.capacity is not None and count > zone.capacity:
                raise SimulationError(
                    f"capacity exceeded in '{name}'"
                )

    def _at_end(self, drone: Drone) -> bool:
        """Return True if drone is in the end zone."""
        return (
            drone.state is DroneState.IN_ZONE
            and drone.current_zone is not None
            and drone.current_zone.name == self.graph.end.name
        )

    def _finished(self) -> bool:
        """Return True if all drones are delivered."""
        return all(
            drone.state is DroneState.DELIVERED for drone in self.drones
        )

    def _flying(self) -> list[Drone]:
        """Return list of in-flight drones."""
        return [
            drone
            for drone in self.drones
            if drone.state is DroneState.IN_FLIGHT
        ]

    def _delivered_count(self) -> int:
        """Return the number of delivered drones."""
        return sum(
            1 for drone in self.drones
            if drone.state is DroneState.DELIVERED
        )

    def _drone(self, drone_id: int) -> Drone:
        """Return a drone by its identifier."""
        for drone in self.drones:
            if drone.drone_id == drone_id:
                return drone
        raise SimulationError(f"unknown drone: D{drone_id}")

    def _positions(self) -> str:
        """Return a position summary for errors."""
        parts: list[str] = []
        for drone in self.drones:
            if drone.state is DroneState.DELIVERED:
                continue
            if drone.state is DroneState.IN_FLIGHT:
                parts.append(f"{drone.name}=flight")
            elif drone.current_zone:
                parts.append(f"{drone.name}={drone.current_zone.name}")
        return ", ".join(parts) or "no active drone"

    def _stopped(self) -> SimulationResult:
        """Return the result when user closes the window."""
        result = SimulationResult(
            False,
            self.turn,
            self._delivered_count(),
            len(self.drones),
            self.stats,
            "visualization closed",
        )
        self.visualizer.on_end(result)
        return result
