"""Visualization contract.

The visualizer receives a snapshot of the simulation and the turn's
movements. It never modifies the simulation.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from .models import RenderState, TurnRecord

if TYPE_CHECKING:
    from .simulation import SimulationResult


class Visualizer(ABC):
    """Visualizer interface."""

    @abstractmethod
    def on_start(self, state: RenderState) -> None:
        """Call before the first turn."""

    @abstractmethod
    def on_turn(self, state: RenderState, record: TurnRecord) -> None:
        """Call after each turn."""

    @abstractmethod
    def on_end(self, result: "SimulationResult") -> None:
        """Call at the end."""

    @abstractmethod
    def close(self) -> None:
        """Release resources."""

    def should_stop(self) -> bool:
        """Return True if the user closed the window."""
        return False

    def __init_subclass__(cls, **kwargs: object) -> None:
        """Ensure subclasses are properly typed."""
        super().__init_subclass__(**kwargs)

    # This helps mypy understand that this class can be subclassed
    __slots__ = ()


class NullVisualizer(Visualizer):
    """Silent visualizer for tests and benchmarks."""

    def on_start(self, state: RenderState) -> None:
        """Ignore start."""
        return None

    def on_turn(self, state: RenderState, record: TurnRecord) -> None:
        """Ignore turn."""
        return None

    def on_end(self, result: SimulationResult) -> None:
        """Ignore end."""
        return None

    def close(self) -> None:
        """Nothing to do."""
        return None
