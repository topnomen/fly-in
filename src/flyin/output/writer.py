"""Écriture de la sortie obligatoire.

La sortie doit rester simple et parseable : une ligne par tour, contenant
uniquement les mouvements. Les couleurs et le tableau de bord sont gérés par
le visualiseur, pas ici.
"""

from __future__ import annotations

import sys
from abc import ABC, abstractmethod
from pathlib import Path
from typing import TextIO

from flyin.errors import OutputError
from flyin.models.values import TurnRecord


class OutputWriter(ABC):
    """Contrat d'un écrivain de mouvements."""

    @abstractmethod
    def write_turn(self, record: TurnRecord) -> None:
        """Écrit la ligne d'un tour."""

    @abstractmethod
    def close(self) -> None:
        """Ferme les ressources éventuelles."""


class StdoutWriter(OutputWriter):
    """Écrit les mouvements sur la sortie standard."""

    def __init__(self, stream: TextIO | None = None) -> None:
        self.stream = stream or sys.stdout

    def write_turn(self, record: TurnRecord) -> None:
        """Écrit la ligne, même vide, pour conserver le numéro de tour."""
        try:
            self.stream.write(record.render_line() + "\n")
            self.stream.flush()
        except OSError as exc:
            raise OutputError(f"écriture impossible : {exc}") from exc

    def close(self) -> None:
        """Rien à fermer pour la sortie standard."""
        return None


class FileWriter(OutputWriter):
    """Écrit les mouvements dans un fichier texte."""

    def __init__(self, path: Path) -> None:
        self.path = path
        try:
            self._handle = path.open("w", encoding="utf-8")
        except OSError as exc:
            raise OutputError(
                f"impossible d'ouvrir '{path}' en écriture : {exc}"
            ) from exc

    def write_turn(self, record: TurnRecord) -> None:
        """Écrit la ligne dans le fichier."""
        try:
            self._handle.write(record.render_line() + "\n")
            self._handle.flush()
        except OSError as exc:
            raise OutputError(
                f"écriture impossible dans '{self.path}' : {exc}"
            ) from exc

    def close(self) -> None:
        """Ferme le fichier."""
        self._handle.close()


class NullWriter(OutputWriter):
    """N'écrit rien : utile pour les tests et les benchmarks."""

    def write_turn(self, record: TurnRecord) -> None:
        """Ignore le tour."""
        return None

    def close(self) -> None:
        """Rien à fermer."""
        return None
