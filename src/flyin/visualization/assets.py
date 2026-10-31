"""Chargement optionnel des images de drones.

Les images se trouvent dans ``assets/drones`` à la racine du projet.
Le fichier ``assets.json`` peut associer un identifiant de drone à une image :

    {
      "default": "default.png",
      "drones": {"1": "drone_1.png", "2": "drone_2.png"}
    }

Si une image manque, le visualiseur dessine un cercle coloré. Le jeu
fonctionne donc sans aucun asset.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError


class AssetConfig(BaseModel):
    """Contenu de ``assets/drones/assets.json``."""

    default: str | None = None
    drones: dict[int, str] = Field(default_factory=dict)


class DroneAssets:
    """Retrouve l'image d'un drone."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or Path("assets/drones")
        self.config = self._load_config()

    def _load_config(self) -> AssetConfig:
        """Charge le JSON, ou retourne une configuration vide."""
        path = self.root / "assets.json"
        if not path.is_file():
            return AssetConfig()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return AssetConfig.model_validate(data)
        except (OSError, json.JSONDecodeError, ValidationError):
            return AssetConfig()

    def path_for(self, drone_id: int) -> Path | None:
        """Retourne le chemin de l'image, ou ``None``."""
        name = self.config.drones.get(drone_id)
        if name is None:
            candidate = self.root / f"drone_{drone_id}.png"
            if candidate.is_file():
                return candidate
            name = self.config.default
        if name is None:
            candidate = self.root / "default.png"
            return candidate if candidate.is_file() else None
        candidate = (self.root / name).resolve()
        root = self.root.resolve()
        if root not in candidate.parents and candidate != root:
            return None
        return candidate if candidate.is_file() else None
