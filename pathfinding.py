"""Pathfinding and drone distribution.

The shortest path is computed with Dijkstra. Edge cost equals
the entry cost of the destination zone:

- normal = 1;
- priority = 1 (and priority tie-break);
- restricted = 2;
- blocked = forbidden.

To avoid all drones taking the exact same path, we compute a few
alternative routes, then distribute them round-robin.
"""

from __future__ import annotations

import heapq
from itertools import cycle
from typing import Mapping, Sequence

from errors import NoPathError
from models import Connection, Drone, Graph, Route, Zone


class Pathfinder:
    """Compute one or more routes in a graph."""

    def __init__(self, graph: Graph) -> None:
        """Initialize the pathfinder.

        Args:
            graph: The map graph.
        """
        self.graph = graph

    def shortest(
        self,
        start: Zone,
        end: Zone,
        penalties: Mapping[tuple[str, str], int] | None = None,
    ) -> Route | None:
        """Return the best path, or ``None``."""
        if start.name == end.name:
            return Route((start,), 0)

        penalties = penalties or {}
        # Key favors cost, then priority zones.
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
        drone_count: int = 6,
        max_extra: int = 1,
    ) -> list[Route]:
        """Return multiple routes, including the best.

        Penalize already used edges to get variants.
        Keep only routes within ``max_extra`` turns of the best:
        this avoids sending drones on useless detours.
        Search up to ``drone_count`` routes to use all available
        parallelism.
        """
        first = self.shortest(start, end)
        if first is None:
            return []
        found = [first]
        base_cost = first.cost
        current = first
        seen = {tuple(zone.name for zone in first.zones)}
        penalties: dict[tuple[str, str], int] = {}
        max_routes = max(drone_count, 6)

        for _ in range(max_routes * 2):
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
            if len(found) >= max_routes:
                break

        found.sort(key=lambda route: route.cost)
        return found

    def _links_of(self, route: Route) -> list[Connection]:
        """List links used by a route."""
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
        """Rebuild the route and compute its true cost.

        The heap cost may contain penalties meant to find an
        alternative route. The displayed cost used for distribution
        must remain the real map cost.
        """
        names = [end.name]
        current = end.name
        while current != start.name:
            parent = previous.get(current)
            if parent is None:
                raise NoPathError("impossible to rebuild route")
            names.append(parent)
            current = parent
        names.reverse()
        zones = tuple(self.graph.zone(name) for name in names)
        real_cost = sum(
            zone.entry_cost or 0 for zone in zones[1:]
        )
        return Route(zones, real_cost)


class RouteAllocator:
    """Distribute drones across candidate routes."""

    def __init__(
        self,
        pathfinder: Pathfinder,
        *,
        max_extra: int = 1,
    ) -> None:
        """Initialize the allocator.

        Args:
            pathfinder: The pathfinder to use.
            max_extra: Maximum extra turns allowed for alternative routes.
        """
        self.pathfinder = pathfinder
        self.max_extra = max_extra

    def assign(
        self, drones: Sequence[Drone], start: Zone, end: Zone
    ) -> list[Route]:
        """Assign routes round-robin and return the list."""
        drone_count = len(drones)
        routes = self.pathfinder.routes(
            start, end, drone_count=drone_count, max_extra=self.max_extra
        )
        if not routes:
            raise NoPathError(
                f"no path between '{start.name}' and '{end.name}'"
            )
        for drone, route in zip(drones, cycle(routes)):
            drone.route = route
            drone.route_index = 0
        return routes
