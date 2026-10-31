"""Contrat de visualisation.

Le visualiseur reçoit des photographies (``RenderState``) et des
enregistrements de tour. Il ne modifie jamais la simulation. Cela permet
d'avoir un visualiseur terminal, un visualiseur Pygame, un visualiseur
Raylib, ou un visualiseur nul pour les tests.

Le visualiseur peut demander l'arrêt de la simulation avec
``should_stop()`` : c'est utile quand l'utilisateur ferme la fenêtre.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import TYPE_CHECKING

from flyin.models.values import RenderState, TurnRecord

if TYPE_CHECKING:
    from flyin.simulation.engine import SimulationResult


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
        """Appelé à la fin de la simulation."""

    @abstractmethod
    def close(self) -> None:
        """Restaure le terminal et libère les ressources."""

    def should_stop(self) -> bool:
        """Vrai si l'utilisateur a demandé la fermeture de la vue."""
        return False


class NullVisualizer(Visualizer):
    """Visualiseur silencieux, utile pour les tests et les benchmarks."""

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


class CompositeVisualizer(Visualizer):
    """Envoie les événements à plusieurs visualiseurs.

    Cela permet, par exemple, d'afficher la fenêtre Pygame et le tableau de
    bord terminal en même temps.
    """

    def __init__(self, visualizers: Sequence[Visualizer]) -> None:
        self.visualizers = tuple(visualizers)

    def on_start(self, state: RenderState) -> None:
        """Démarre chaque visualiseur."""
        for visualizer in self.visualizers:
            visualizer.on_start(state)

    def on_turn(self, state: RenderState, record: TurnRecord) -> None:
        """Met à jour chaque visualiseur."""
        for visualizer in self.visualizers:
            visualizer.on_turn(state, record)

    def on_end(self, result: SimulationResult) -> None:
        """Termine chaque visualiseur."""
        for visualizer in self.visualizers:
            visualizer.on_end(result)

    def should_stop(self) -> bool:
        """Vrai si au moins un visualiseur demande l'arrêt."""
        return any(visualizer.should_stop() for visualizer in self.visualizers)

    def close(self) -> None:
        """Ferme tous les visualiseurs, même si l'un échoue."""
        for visualizer in self.visualizers:
            try:
                visualizer.close()
            except Exception:
                continue
