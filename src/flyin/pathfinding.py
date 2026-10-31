"""Recherche de chemins et répartition des drones.

Le chemin le plus court est calculé avec Dijkstra. Le coût d'une arête est
le coût de la zone d'arrivée :

- normal = 1 ;
- priority = 1 (et priorité en cas d'égalité) ;
- restricted = 2 ;
- blocked = interdit.

Pour éviter que tous les drones prennent exactement le même chemin, on
calcule quelques routes alternatives, puis on les distribue en tourniquet.
"""

from __future__ import annotations

import heapq
from itertools import cycle
from typing import Mapping, Sequence

from flyin.errors import NoPathError
from flyin.models import Connection, Drone, Graph, Route, Zone


class Pathfinder:
    """Calcule une ou plusieurs routes dans un graphe."""

    def __init__(self, graph: Graph) -> None:
        self.graph = graph

    def shortest(
        self,
        start: Zone,
        end: Zone,
        penalties: Mapping[tuple[str, str], int] | None = None,
    ) -> Route | None:
        """Retourne le meilleur chemin, ou ``None``."""
        if start.name == end.name:
            return Route((start,), 0)

        penalties = penalties or {}
        # La clé favorise le coût, puis les zones priority.
        best: dict[str, tuple[int, int]] = {start.name: (0, 0)}
        previous: dict[str, str] = {}
        queue: list[tuple[int, int, str]] = [(0, 0, start.name)]

        while queue:
            cost, negative_priority, name = heapq.heappop(queue)
            if best.get(name) != (cost, negative_priority):
                continue
            if name == end.name:
                return self._build_route(previous, start, end)

            current = self.graph.zone(name)
            for link in self.graph.links_from(current):
                neighbor = link.other(current)
                entry = neighbor.entry_cost
                if entry is None:
                    continue
                extra = penalties.get(link.key, 0)
                new_cost = cost + entry + extra
                new_priority = -negative_priority + (
                    1 if neighbor.is_priority else 0
                )
                key = (new_cost, -new_priority)
                if key < best.get(neighbor.name, (10**18, 0)):
                    best[neighbor.name] = key
                    previous[neighbor.name] = name
                    heapq.heappush(
                        queue, (new_cost, -new_priority, neighbor.name)
                    )
        return None

    def routes(
        self,
        start: Zone,
        end: Zone,
        *,
        limit: int = 6,
        max_extra: int = 1,
    ) -> list[Route]:
        """Retourne plusieurs routes, dont la meilleure.

        On pénalise les arêtes déjà utilisées pour obtenir des variantes.
        On garde seulement les routes à ``max_extra`` tours de la meilleure :
        cela évite d'envoyer des drones dans des détours inutiles.
        """
        first = self.shortest(start, end)
        if first is None:
            return []
        found = [first]
        base_cost = first.cost
        current = first
        seen = {tuple(zone.name for zone in first.zones)}
        penalties: dict[tuple[str, str], int] = {}

        for _ in range(limit * 2):
            for link in self._links_of(current):
                penalties[link.key] = penalties.get(link.key, 0) + 5
            candidate = self.shortest(start, end, penalties)
            if candidate is None:
                break
            names = tuple(zone.name for zone in candidate.zones)
            if names not in seen and candidate.cost <= base_cost + max_extra:
                found.append(candidate)
                seen.add(names)
            current = candidate
            if len(found) >= limit:
                break

        found.sort(key=lambda route: route.cost)
        return found

    def _links_of(self, route: Route) -> list[Connection]:
        """Liste les liens empruntés par une route."""
        result: list[Connection] = []
        for first, second in zip(route.zones, route.zones[1:]):
            link = self.graph.link_between(first, second)
            if link is not None:
                result.append(link)
        return result

    def _build_route(
        self,
        previous: Mapping[str, str],
        start: Zone,
        end: Zone,
    ) -> Route:
        """Reconstruit la route et calcule son vrai coût.

        Le coût du tas peut contenir des pénalités destinées à trouver une
        route alternative. Le coût affiché et utilisé pour la répartition
        doit rester le coût réel de la carte.
        """
        names = [end.name]
        current = end.name
        while current != start.name:
            parent = previous.get(current)
            if parent is None:
                raise NoPathError("route impossible à reconstruire")
            names.append(parent)
            current = parent
        names.reverse()
        zones = tuple(self.graph.zone(name) for name in names)
        real_cost = sum(
            zone.entry_cost or 0 for zone in zones[1:]
        )
        return Route(zones, real_cost)


class RouteAllocator:
    """Répartit les drones sur les routes candidates."""

    def __init__(
        self,
        pathfinder: Pathfinder,
        *,
        limit: int = 6,
        max_extra: int = 1,
    ) -> None:
        self.pathfinder = pathfinder
        self.limit = limit
        self.max_extra = max_extra

    def assign(
        self, drones: Sequence[Drone], start: Zone, end: Zone
    ) -> list[Route]:
        """Assigne les routes en tourniquet et retourne la liste."""
        routes = self.pathfinder.routes(
            start, end, limit=self.limit, max_extra=self.max_extra
        )
        if not routes:
            raise NoPathError(
                f"aucun chemin entre '{start.name}' et '{end.name}'"
            )
        for drone, route in zip(drones, cycle(routes)):
            drone.route = route
            drone.route_index = 0
        return routes
