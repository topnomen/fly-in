"""Sortie obligatoire de Fly-in.

Une ligne par tour, uniquement les mouvements :
``D1-zone`` ou ``D1-connexion``. Les drones qui attendent ne sont pas
affichés. Un tour sans mouvement produit une ligne vide, ce qui conserve le
numéro du tour.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path
from typing import TextIO

from flyin.models import TurnRecord


class Output:
    """Écrit les mouvements sur stdout, dans un fichier ou dans un flux."""

    def __init__(
        self,
        path: Path | None = None,
        stream: TextIO | None = None,
    ) -> None:
        self._handle: TextIO | None = None
        self.stream: TextIO
        if path is not None:
            self._handle = path.open("w", encoding="utf-8")
            self.stream = self._handle
        else:
            self.stream = stream or sys.stdout

    def write(self, record: TurnRecord) -> None:
        """Écrit la ligne d'un tour."""
        self.stream.write(record.line() + "\n")
        self.stream.flush()

    def close(self) -> None:
        """Ferme le fichier si nécessaire."""
        if self._handle is not None:
            self._handle.close()


class NullOutput(Output):
    """Sortie silencieuse pour les tests et les benchmarks."""

    def __init__(self) -> None:
        super().__init__(stream=io.StringIO())

    def write(self, record: TurnRecord) -> None:
        """Ignore le tour."""
        return None

    def close(self) -> None:
        """Rien à fermer."""
        return None
