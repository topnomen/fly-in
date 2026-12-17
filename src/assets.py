"""Optional drone image loading.

Images are located in ``assets_data/drones`` at the project root.
The ``assets.json`` file can associate a drone identifier with an image:

    {
      "default": "default.png",
      "drones": {"1": "drone_1.png", "2": "drone_2.png"}
    }

If an image is missing, the visualizer draws a colored circle. The game
works without any assets.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError


class AssetConfig(BaseModel):
    """Content of ``assets_data/drones/assets.json``."""

    default: str | None = None
    drones: dict[int, str] = Field(default_factory=dict)


class DroneAssets:
    """Finds the image for a drone."""

    def __init__(self, root: Path | None = None) -> None:
        """Initialize the asset loader.

        Args:
            root: Root directory containing assets_data/drones. Defaults to
                current directory.
        """
        self.root = root or Path(".")
        self.config = self._load_config()

    def _load_config(self) -> AssetConfig:
        """Load the JSON config, or return an empty configuration."""
        # Look for assets.json in assets_data/ first, then fallback to root
        path = self.root / "assets_data" / "assets.json"
        if not path.is_file():
            path = self.root / "assets.json"
        if not path.is_file():
            return AssetConfig()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return AssetConfig.model_validate(data)
        except (OSError, json.JSONDecodeError, ValidationError):
            return AssetConfig()

    def path_for(self, drone_id: int) -> Path | None:
        """Return the image path for a drone, or ``None`` if not found."""
        name = self.config.drones.get(drone_id)
        if name is None:
            # Try assets_data/drones/ first, then root
            candidate = (
                self.root / "assets_data" / "drones" / f"drone_{drone_id}.png"
            )
            if candidate.is_file():
                return candidate
            candidate = self.root / f"drone_{drone_id}.png"
            if candidate.is_file():
                return candidate
            name = self.config.default
        if name is None:
            # Try assets_data/ first, then root
            candidate = self.root / "assets_data" / "default.png"
            if candidate.is_file():
                return candidate
            candidate = self.root / "default.png"
            return candidate if candidate.is_file() else None
        # Try assets_data/ first, then root
        candidate = self.root / "assets_data" / name
        if candidate.is_file():
            return candidate
        candidate = (self.root / name).resolve()
        root = self.root.resolve()
        if root not in candidate.parents and candidate != root:
            return None
        return candidate if candidate.is_file() else None
