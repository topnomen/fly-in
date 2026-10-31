"""Contrat de visualisation.

Le visualiseur reçoit une photo de la simulation et les mouvements du tour.
Il ne modifie jamais la simulation.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from flyin.models import RenderState, TurnRecord

if TYPE_CHECKING:
    from flyin.simulation import SimulationResult


class Visualizer(ABC):
    """Interface d'un visualiseur."""

    @abstractmethod
    def on_start(self, state: RenderState) -> None:
        """Appelé avant le premier tour."""

    @abstractmethod
    def on_turn(self, state: RenderState, record: TurnRecord) -> None:
        """Appelé après chaque tour."""

    @abstractmethod
    def on_end(self, result: SimulationResult) -> None:
        """Appelé à la fin."""

    @abstractmethod
    def close(self) -> None:
        """Libère les ressources."""

    def should_stop(self) -> bool:
        """Vrai si l'utilisateur ferme la fenêtre."""
        return False


class NullVisualizer(Visualizer):
    """Visualiseur silencieux pour les tests et les benchmarks."""

    def on_start(self, state: RenderState) -> None:
        """Ignore le démarrage."""
        return None

    def on_turn(self, state: RenderState, record: TurnRecord) -> None:
        """Ignore le tour."""
        return None

    def on_end(self, result: SimulationResult) -> None:
        """Ignore la fin."""
        return None

    def close(self) -> None:
        """Rien à faire."""
        return None
