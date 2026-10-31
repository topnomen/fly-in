"""Point d'entrée de Fly-in."""

from __future__ import annotations

from typing import Sequence

from flyin.cli import Application, CliParser


def main(argv: Sequence[str] | None = None) -> int:
    """Lance l'application et retourne un code de sortie."""
    options = CliParser().parse(argv)
    return Application(options).run()
