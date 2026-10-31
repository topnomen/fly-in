"""Sortie obligatoire de Fly-in.

Une ligne par tour, uniquement les mouvements :
``D1-zone`` ou ``D1-connexion``. Les drones qui attendent ne sont pas
affichés. Un tour sans mouvement produit une ligne vide.
"""

from __future__ import annotations

import io
import sys
from typing import TextIO

from flyin.models import TurnRecord


class Output:
    """Écrit les mouvements sur stdout ou dans un flux de test."""

    def __init__(self, stream: TextIO | None = None) -> None:
        self.stream: TextIO = stream or sys.stdout

    def write(self, record: TurnRecord) -> None:
        """Écrit la ligne d'un tour."""
        self.stream.write(record.line() + "\n")
        self.stream.flush()

    def close(self) -> None:
        """Rien à fermer : stdout reste ouvert."""
        return None


class NullOutput(Output):
    """Sortie silencieuse pour les tests et les benchmarks."""

    def __init__(self) -> None:
        super().__init__(io.StringIO())

    def write(self, record: TurnRecord) -> None:
        """Ignore le tour."""
        return None
