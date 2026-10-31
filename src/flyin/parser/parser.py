"""Lecture et validation d'une carte Fly-in.

Le parser transforme un fichier texte en objets ``Zone``, ``Connection`` et
``Graph``. Il vérifie la syntaxe, les types, les capacités et les doublons.
En cas de problème, il lève une ``ParseError`` avec le numéro de ligne : le
programme affiche alors un message clair au lieu de planter.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from flyin.errors import (
    GraphError,
    NoPathError,
    ParseError,
    ValidationError,
)
from flyin.models.core import (
    Connection,
    Graph,
    Zone,
    ZoneRole,
    ZoneType,
)

_DIRECTIVE_RE = re.compile(r"^([a-z_]+)\s*:\s*(.*)$")
_NAME_RE = re.compile(r"^[^\s#\-\[\]]+$")
_INT_RE = re.compile(r"^[+-]?\d+$")
_POSITIVE_RE = re.compile(r"^\d+$")

_ZONE_KEYS = frozenset({"zone", "color", "max_drones"})
_LINK_KEYS = frozenset({"max_link_capacity"})


@dataclass(frozen=True, slots=True)
class SourceLine:
    """Une ligne logique du fichier, avec son numéro d'origine."""

    number: int
    text: str


@dataclass(frozen=True, slots=True)
class ParseResult:
    """Résultat complet d'un parsing réussi."""

    graph: Graph
    drone_count: int
    source: Path
    warnings: tuple[str, ...] = ()


class Parser:
    """Parse un fichier de carte et construit le graphe.

    Le parser ne simule rien et n'affiche rien : il lève des exceptions.
    C'est l'application qui choisit comment présenter l'erreur à l'utilisateur.
    """

    def __init__(self, path: Path, *, strict_metadata: bool = True) -> None:
        self.path = path
        self.strict_metadata = strict_metadata

    def parse(self) -> ParseResult:
        """Lit le fichier et retourne un ``ParseResult``.

        La première ligne logique doit être ``nb_drones``. Les suivantes
        définissent des zones puis des connexions. Les connexions ne peuvent
        référencer que des zones déjà définies.
        """
        lines = list(self._iter_logical_lines())
        if not lines:
            raise ParseError(self.path, 0, "", "la carte est vide")

        first = lines[0]
        match = _DIRECTIVE_RE.match(first.text)
        if match is None or match.group(1) != "nb_drones":
            raise ParseError(
                self.path,
                first.number,
                first.text,
                "la première ligne doit être 'nb_drones: <nombre>'",
            )

        drone_count = self._parse_count(first, match.group(2))
        zones: dict[str, Zone] = {}
        connections: list[Connection] = []
        seen_links: set[tuple[str, str]] = set()
        start_count = 0
        end_count = 0

        for line in lines[1:]:
            directive_match = _DIRECTIVE_RE.match(line.text)
            if directive_match is None:
                raise ParseError(
                    self.path,
                    line.number,
                    line.text,
                    "ligne invalide, format attendu 'directive: ...'",
                )
            directive = directive_match.group(1)
            payload = directive_match.group(2)

            if directive == "nb_drones":
                raise ParseError(
                    self.path,
                    line.number,
                    line.text,
                    "'nb_drones' ne doit apparaître qu'une seule fois",
                )

            if directive in ("start_hub", "end_hub", "hub"):
                role = {
                    "start_hub": ZoneRole.START,
                    "end_hub": ZoneRole.END,
                    "hub": ZoneRole.REGULAR,
                }[directive]
                zone = self._parse_zone(line, payload, role)
                if zone.name in zones:
                    raise ParseError(
                        self.path,
                        line.number,
                        line.text,
                        f"nom de zone en double : '{zone.name}'",
                    )
                if role is ZoneRole.START:
                    start_count += 1
                if role is ZoneRole.END:
                    end_count += 1
                if role in (ZoneRole.START, ZoneRole.END):
                    if zone.zone_type is ZoneType.BLOCKED:
                        raise ValidationError(
                            self.path,
                            line.number,
                            line.text,
                            "le départ et l'arrivée ne peuvent pas être bloqués",
                        )
                zones[zone.name] = zone
                continue

            if directive == "connection":
                connection = self._parse_connection(line, payload, zones)
                if connection.canonical_key in seen_links:
                    raise ParseError(
                        self.path,
                        line.number,
                        line.text,
                        f"connexion en double : '{connection.label}'",
                    )
                seen_links.add(connection.canonical_key)
                connections.append(connection)
                continue

            raise ParseError(
                self.path,
                line.number,
                line.text,
                f"directive inconnue : '{directive}'",
            )

        if start_count != 1:
            raise ValidationError(
                self.path,
                0,
                "",
                f"il faut exactement un 'start_hub' (trouvé {start_count})",
            )
        if end_count != 1:
            raise ValidationError(
                self.path,
                0,
                "",
                f"il faut exactement un 'end_hub' (trouvé {end_count})",
            )

        try:
            graph = Graph(zones.values(), connections)
        except NoPathError as exc:
            raise NoPathError(f"{self.path}: {exc}") from exc
        except GraphError as exc:
            raise GraphError(f"{self.path}: {exc}") from exc

        return ParseResult(
            graph=graph,
            drone_count=drone_count,
            source=self.path,
        )

    def _iter_logical_lines(self) -> Iterator[SourceLine]:
        """Lit le fichier, retire les commentaires et les lignes vides."""
        with self.path.open("r", encoding="utf-8-sig") as handle:
            for number, raw in enumerate(handle, start=1):
                text = raw.split("#", 1)[0].strip()
                if text:
                    yield SourceLine(number=number, text=text)

    def _parse_count(self, line: SourceLine, payload: str) -> int:
        """Parse le nombre de drones (entier strictement positif)."""
        value = payload.strip()
        if not _POSITIVE_RE.match(value) or int(value) <= 0:
            raise ParseError(
                self.path,
                line.number,
                line.text,
                f"nombre de drones invalide : '{value}' "
                "(entier positif attendu)",
            )
        return int(value)

    def _parse_zone(
        self,
        line: SourceLine,
        payload: str,
        role: ZoneRole,
    ) -> Zone:
        """Parse une ligne de zone et ses métadonnées."""
        core, metadata = self._split_metadata(line, payload)
        parts = core.split()
        if len(parts) != 3:
            raise ParseError(
                self.path,
                line.number,
                line.text,
                "une zone attend '<nom> <x> <y> [metadata]'",
            )
        name, raw_x, raw_y = parts
        self._validate_name(line, name)
        x = self._parse_coordinate(line, raw_x)
        y = self._parse_coordinate(line, raw_y)

        allowed = _ZONE_KEYS if self.strict_metadata else None
        values = self._parse_metadata(line, metadata, allowed)

        raw_type = values.get("zone", "normal")
        try:
            zone_type = ZoneType(raw_type)
        except ValueError as exc:
            raise ValidationError(
                self.path,
                line.number,
                line.text,
                f"type de zone inconnu : '{raw_type}'",
            ) from exc

        color = values.get("color")
        if color is not None and not color:
            raise ValidationError(
                self.path,
                line.number,
                line.text,
                "la couleur ne peut pas être vide",
            )

        raw_max = values.get("max_drones")
        max_drones = 1
        if raw_max is not None:
            max_drones = self._parse_positive_int(
                line, raw_max, "max_drones"
            )

        return Zone(
            name=name,
            x=x,
            y=y,
            zone_type=zone_type,
            role=role,
            color=color,
            declared_max_drones=max_drones,
        )

    def _parse_connection(
        self,
        line: SourceLine,
        payload: str,
        zones: dict[str, Zone],
    ) -> Connection:
        """Parse une ligne de connexion et ses métadonnées."""
        core, metadata = self._split_metadata(line, payload)
        parts = core.split()
        if len(parts) != 1 or parts[0].count("-") != 1:
            raise ParseError(
                self.path,
                line.number,
                line.text,
                "une connexion attend '<zone1>-<zone2>'",
            )
        raw = parts[0]
        first_name, second_name = raw.split("-", 1)
        self._validate_name(line, first_name)
        self._validate_name(line, second_name)
        if first_name == second_name:
            raise ValidationError(
                self.path,
                line.number,
                line.text,
                "une connexion ne peut pas relier une zone à elle-même",
            )
        if first_name not in zones:
            raise ParseError(
                self.path,
                line.number,
                line.text,
                f"zone inconnue : '{first_name}' "
                "(la zone doit être définie avant la connexion)",
            )
        if second_name not in zones:
            raise ParseError(
                self.path,
                line.number,
                line.text,
                f"zone inconnue : '{second_name}' "
                "(la zone doit être définie avant la connexion)",
            )

        allowed = _LINK_KEYS if self.strict_metadata else None
        values = self._parse_metadata(line, metadata, allowed)
        raw_capacity = values.get("max_link_capacity")
        capacity = 1
        if raw_capacity is not None:
            capacity = self._parse_positive_int(
                line, raw_capacity, "max_link_capacity"
            )

        return Connection(
            zone_a=zones[first_name],
            zone_b=zones[second_name],
            max_link_capacity=capacity,
            label=raw,
        )

    def _split_metadata(
        self, line: SourceLine, payload: str
    ) -> tuple[str, dict[str, str]]:
        """Sépare la partie principale du bloc ``[...]``."""
        text = payload.strip()
        if "[" not in text:
            if "]" in text:
                raise ParseError(
                    self.path,
                    line.number,
                    line.text,
                    "crochet fermant sans crochet ouvrant",
                )
            return text, {}

        open_index = text.find("[")
        if not text.endswith("]"):
            raise ParseError(
                self.path,
                line.number,
                line.text,
                "le bloc de métadonnées doit être à la fin de la ligne",
            )
        if "]" in text[:open_index] or "[" in text[open_index + 1 : -1]:
            raise ParseError(
                self.path,
                line.number,
                line.text,
                "bloc de métadonnées mal formé",
            )
        core = text[:open_index].strip()
        raw_metadata = text[open_index + 1 : -1].strip()
        if not raw_metadata:
            raise ParseError(
                self.path,
                line.number,
                line.text,
                "bloc de métadonnées vide",
            )
        return core, self._parse_metadata_pairs(line, raw_metadata)

    def _parse_metadata_pairs(
        self, line: SourceLine, raw: str
    ) -> dict[str, str]:
        """Transforme ``clé=valeur clé2=valeur2`` en dictionnaire."""
        values: dict[str, str] = {}
        for token in raw.split():
            if token.count("=") != 1:
                raise ParseError(
                    self.path,
                    line.number,
                    line.text,
                    f"métadonnée invalide : '{token}' (attendu clé=valeur)",
                )
            key, value = token.split("=", 1)
            if not key or not value:
                raise ParseError(
                    self.path,
                    line.number,
                    line.text,
                    f"métadonnée invalide : '{token}'",
                )
            if key in values:
                raise ParseError(
                    self.path,
                    line.number,
                    line.text,
                    f"métadonnée en double : '{key}'",
                )
            values[key] = value
        return values

    def _parse_metadata(
        self,
        line: SourceLine,
        metadata: dict[str, str],
        allowed: frozenset[str] | None,
    ) -> dict[str, str]:
        """Vérifie que les clés de métadonnées sont autorisées."""
        if allowed is not None:
            for key in metadata:
                if key not in allowed:
                    raise ParseError(
                        self.path,
                        line.number,
                        line.text,
                        f"clé de métadonnée inconnue : '{key}'",
                    )
        return metadata

    def _parse_positive_int(
        self, line: SourceLine, raw: str, key: str
    ) -> int:
        """Parse un entier strictement positif."""
        if not _POSITIVE_RE.match(raw) or int(raw) <= 0:
            raise ValidationError(
                self.path,
                line.number,
                line.text,
                f"valeur invalide pour '{key}' : '{raw}' "
                "(entier positif attendu)",
            )
        return int(raw)

    def _parse_coordinate(self, line: SourceLine, raw: str) -> int:
        """Parse une coordonnée entière, positive ou négative."""
        if not _INT_RE.match(raw):
            raise ValidationError(
                self.path,
                line.number,
                line.text,
                f"coordonnée invalide : '{raw}' (entier attendu)",
            )
        return int(raw)

    def _validate_name(self, line: SourceLine, name: str) -> None:
        """Vérifie qu'un nom de zone respecte le format."""
        if not name or not _NAME_RE.match(name):
            raise ParseError(
                self.path,
                line.number,
                line.text,
                f"nom de zone invalide : '{name}' "
                "(pas d'espace, de tiret, de #, de [ ou de ])",
            )
