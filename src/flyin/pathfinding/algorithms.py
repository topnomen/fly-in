"""Pathfinding et répartition des drones.

Le cœur est un Dijkstra avec des coûts portés par les zones :
normal = 1, priority = 1, restricted = 2, blocked = interdit.
Un critère secondaire favorise les zones priority à coût égal.

Le module contient aussi un allocateur qui répartit les drones sur plusieurs
routes candidates. C'est important : le plus court chemin pour un drone n'est
pas forcément le meilleur choix pour tout le monde.
"""

from __future__ import annotations

import heapq
from abc import ABC, abstractmethod
from typing import Mapping, Sequence

from flyin.errors import NoPathError
from flyin.models.core import Connection, Graph, Zone
from flyin.models.values import Drone, Route


class PathfindingStrategy(ABC):
    """Contrat d'un algorithme de plus court chemin."""

    @abstractmethod
    def find_route(
        self, graph: Graph, start: Zone, end: Zone
    ) -> Route | None:
        """Retourne la meilleure route, ou ``None`` si elle n'existe pas."""

    @abstractmethod
    def distance_map(self, graph: Graph, target: Zone) -> dict[str, int]:
        """Retourne le coût minimal de chaque zone vers ``target``."""


class DijkstraStrategy(PathfindingStrategy):
    """Dijkstra avec tas binaire et tri lexicographique.

    La clé de comparaison est ``(coût, -priorité, nombre_de_sauts)``. On
    minimise le coût, puis on maximise le nombre de zones priority, puis on
    minimise le nombre de zones traversées.
    """

    def find_route(
        self, graph: Graph, start: Zone, end: Zone
    ) -> Route | None:
        """Cherche la meilleure route de ``start`` vers ``end``."""
        if start.name == end.name:
            return Route((start,), cost=0)
        if not start.is_accessible or not end.is_accessible:
            return None

        previous: dict[str, str] = {}
        best: dict[str, tuple[int, int, int]] = {start.name: (0, 0, 0)}
        queue: list[tuple[int, int, int, str]] = [(0, 0, 0, start.name)]

        while queue:
            cost, negative_priority, hop_count, name = heapq.heappop(queue)
            key = (cost, negative_priority, hop_count)
            if best.get(name) != key:
                continue
            if name == end.name:
                return self._reconstruct(
                    graph, previous, start, end, cost, -negative_priority
                )
            current = graph.zone(name)
            for connection in graph.connections_from(current):
                neighbor = connection.other(current)
                entry = neighbor.entry_cost
                if entry is None:
                    continue
                candidate_cost = cost + entry
                candidate_priority = -negative_priority + (
                    1 if neighbor.is_priority else 0
                )
                candidate_hops = hop_count + 1
                candidate_key = (
                    candidate_cost,
                    -candidate_priority,
                    candidate_hops,
                )
                if candidate_key < best.get(
                    neighbor.name, (10**18, 0, 0)
                ):
                    best[neighbor.name] = candidate_key
                    previous[neighbor.name] = name
                    heapq.heappush(
                        queue,
                        (
                            candidate_cost,
                            -candidate_priority,
                            candidate_hops,
                            neighbor.name,
                        ),
                    )
        return None

    def distance_map(self, graph: Graph, target: Zone) -> dict[str, int]:
        """Calcule le coût minimal de chaque zone vers ``target``.

        On fait un Dijkstra « inversé » : depuis la cible, on remonte les
        arêtes. Pour passer de ``u`` à ``v`` dans le sens réel, il faut payer
        ``entry_cost(v)``. En remontant depuis ``v``, on ajoute donc le coût
        de ``v`` quand on relaxe son prédécesseur ``u``.
        """
        infinity = 10**18
        dist: dict[str, int] = {
            zone.name: infinity for zone in graph.zones()
        }
        dist[target.name] = 0
        queue: list[tuple[int, str]] = [(0, target.name)]
        while queue:
            cost, name = heapq.heappop(queue)
            if cost != dist[name]:
                continue
            current = graph.zone(name)
            if not current.is_accessible:
                continue
            for connection in graph.connections_from(current):
                neighbor = connection.other(current)
                if not neighbor.is_accessible:
                    continue
                candidate = cost + (current.entry_cost or 0)
                if candidate < dist[neighbor.name]:
                    dist[neighbor.name] = candidate
                    heapq.heappush(queue, (candidate, neighbor.name))
        return dist

    def _reconstruct(
        self,
        graph: Graph,
        previous: Mapping[str, str],
        start: Zone,
        end: Zone,
        cost: int,
        priority_count: int,
    ) -> Route:
        """Reconstruit la route à partir des prédécesseurs."""
        names = [end.name]
        current = end.name
        while current != start.name:
            parent = previous.get(current)
            if parent is None:
                raise NoPathError(
                    f"impossible de reconstruire la route vers '{end.name}'"
                )
            names.append(parent)
            current = parent
        names.reverse()
        zones = tuple(graph.zone(name) for name in names)
        restricted = sum(1 for zone in zones[1:] if zone.is_restricted)
        return Route(
            zones=zones,
            cost=cost,
            priority_count=priority_count,
            restricted_count=restricted,
        )


class Pathfinder:
    """Façade de pathfinding avec cache et routes alternatives."""

    def __init__(
        self, graph: Graph, strategy: PathfindingStrategy | None = None
    ) -> None:
        self.graph = graph
        self.strategy = strategy or DijkstraStrategy()
        self._distance_cache: dict[str, int] | None = None

    def route(self, start: Zone, end: Zone) -> Route:
        """Retourne une route ou lève ``NoPathError``."""
        route = self.strategy.find_route(self.graph, start, end)
        if route is None:
            raise NoPathError(
                f"aucun chemin entre '{start.name}' et '{end.name}'"
            )
        return route

    def route_or_none(self, start: Zone, end: Zone) -> Route | None:
        """Retourne une route ou ``None``."""
        return self.strategy.find_route(self.graph, start, end)

    def distance_to_end(self) -> dict[str, int]:
        """Cache la distance de chaque zone vers l'arrivée."""
        if self._distance_cache is None:
            self._distance_cache = self.strategy.distance_map(
                self.graph, self.graph.end
            )
        return dict(self._distance_cache)

    def k_routes(
        self, start: Zone, end: Zone, k: int = 3, max_extra_cost: int = 6
    ) -> list[Route]:
        """Retourne plusieurs routes candidates.

        On utilise une méthode simple : calculer la meilleure route, puis
        pénaliser ses arêtes et relancer Dijkstra. Ce n'est pas Yen, mais cela
        donne rapidement des itinéraires différents, ce qui suffit pour
        répartir les drones.
        """
        first = self.route_or_none(start, end)
        if first is None:
            return []
        routes: list[Route] = [first]
        base_cost = first.cost
        current = first
        seen = {tuple(zone.name for zone in first.zones)}
        penalties: dict[tuple[str, str], int] = {}

        for _ in range(max(0, k - 1) * 2):
            for connection in self._route_connections(current):
                key = connection.canonical_key
                penalties[key] = penalties.get(key, 0) + 5
            candidate = self._penalized_route(start, end, penalties)
            if candidate is None:
                break
            names = tuple(zone.name for zone in candidate.zones)
            if names in seen:
                current = candidate
                continue
            if candidate.cost <= base_cost + max_extra_cost:
                routes.append(candidate)
                seen.add(names)
            current = candidate
            if len(routes) >= k:
                break

        routes.sort(key=lambda item: (item.cost, -item.priority_count))
        return routes[:k]

    def replan(self, drone: Drone) -> Route:
        """Recalcule la route d'un drone depuis sa position actuelle."""
        if drone.is_in_flight:
            return drone.route
        if drone.current_zone is None:
            raise NoPathError(
                f"{drone.name} n'a pas de position pour être replanifié"
            )
        return self.route(drone.current_zone, self.graph.end)

    def _route_connections(self, route: Route) -> list[Connection]:
        """Liste les connexions empruntées par une route."""
        result: list[Connection] = []
        for first, second in zip(route.zones, route.zones[1:]):
            connection = self.graph.connection_between(first, second)
            if connection is not None:
                result.append(connection)
        return result

    def _penalized_route(
        self,
        start: Zone,
        end: Zone,
        penalties: Mapping[tuple[str, str], int],
    ) -> Route | None:
        """Dijkstra avec un surcoût sur certaines arêtes."""
        if start.name == end.name:
            return Route((start,), cost=0)
        previous: dict[str, str] = {}
        best: dict[str, tuple[int, int, int]] = {start.name: (0, 0, 0)}
        queue: list[tuple[int, int, int, str]] = [(0, 0, 0, start.name)]

        while queue:
            cost, negative_priority, hop_count, name = heapq.heappop(queue)
            key = (cost, negative_priority, hop_count)
            if best.get(name) != key:
                continue
            if name == end.name:
                route = self._reconstruct_penalized(
                    previous, start, end, cost, -negative_priority
                )
                return route
            current = self.graph.zone(name)
            for connection in self.graph.connections_from(current):
                neighbor = connection.other(current)
                entry = neighbor.entry_cost
                if entry is None:
                    continue
                extra = penalties.get(connection.canonical_key, 0)
                candidate_cost = cost + entry + extra
                candidate_priority = -negative_priority + (
                    1 if neighbor.is_priority else 0
                )
                candidate_hops = hop_count + 1
                candidate_key = (
                    candidate_cost,
                    -candidate_priority,
                    candidate_hops,
                )
                if candidate_key < best.get(
                    neighbor.name, (10**18, 0, 0)
                ):
                    best[neighbor.name] = candidate_key
                    previous[neighbor.name] = name
                    heapq.heappush(
                        queue,
                        (
                            candidate_cost,
                            -candidate_priority,
                            candidate_hops,
                            neighbor.name,
                        ),
                    )
        return None

    def _reconstruct_penalized(
        self,
        previous: Mapping[str, str],
        start: Zone,
        end: Zone,
        _penalized_cost: int,
        _priority_count: int,
    ) -> Route:
        """Reconstruit une route et recalcule son coût réel."""
        names = [end.name]
        current = end.name
        while current != start.name:
            parent = previous.get(current)
            if parent is None:
                raise NoPathError("route alternative introuvable")
            names.append(parent)
            current = parent
        names.reverse()
        zones = tuple(self.graph.zone(name) for name in names)
        real_cost = 0
        priority_count = 0
        restricted_count = 0
        for zone in zones[1:]:
            cost = zone.entry_cost
            if cost is not None:
                real_cost += cost
            if zone.is_priority:
                priority_count += 1
            if zone.is_restricted:
                restricted_count += 1
        return Route(
            zones=zones,
            cost=real_cost,
            priority_count=priority_count,
            restricted_count=restricted_count,
        )


class RouteAllocator:
    """Répartit les drones sur plusieurs routes.

    On estime le makespan d'une route par ``coût + nombre_de_drones`` : c'est
    le temps de pipeline d'une voie de capacité 1. On choisit à chaque fois la
    route qui minimise le maximum courant, puis on ajoute le drone.
    """

    def __init__(self, pathfinder: Pathfinder, max_routes: int = 3) -> None:
        self.pathfinder = pathfinder
        self.max_routes = max_routes

    def allocate(
        self, drones: Sequence[Drone], start: Zone, end: Zone
    ) -> dict[int, Route]:
        """Assigne une route à chaque drone et retourne le résultat."""
        routes = self.pathfinder.k_routes(
            start, end, k=self.max_routes
        )
        if not routes:
            raise NoPathError(
                f"aucune route entre '{start.name}' et '{end.name}'"
            )
        loads = [0 for _ in routes]
        makespan = 0
        assignment: dict[int, Route] = {}
        for drone in drones:
            best_index = 0
            best_key: tuple[int, int, int, int, int] | None = None
            for index, route in enumerate(routes):
                completion = route.cost + loads[index]
                candidate = max(makespan, completion)
                key = (
                    candidate,
                    loads[index],
                    route.cost,
                    -route.priority_count,
                    index,
                )
                if best_key is None or key < best_key:
                    best_key = key
                    best_index = index
            route = routes[best_index]
            drone.assign_route(route)
            assignment[drone.drone_id] = route
            loads[best_index] += 1
            makespan = max(makespan, route.cost + loads[best_index] - 1)
        return assignment
