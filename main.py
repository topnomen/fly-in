"""Lanceur racine pour ``python3 main.py``.

Le paquet réel se trouve dans ``src/flyin``. Ce fichier ajoute ``src`` au
chemin d'import pour permettre de lancer le projet sans installation.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from flyin.main import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
