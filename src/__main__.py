"""Lancement avec ``python3 -m src``.

Exemples ::

    uv run python3 -m src data/maps/easy/01_linear_path.txt
    uv run python3 -m src data/maps/easy/01_linear_path.txt --gui pygame
    uv run python3 -m src data/maps/challenger/01_the_impossible_dream.txt --gui raylib

Ce fichier ajoute ``src`` au chemin Python pour que le paquet ``flyin`` soit
importable, puis il appelle le vrai ``main``.
"""

from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from flyin.main import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
