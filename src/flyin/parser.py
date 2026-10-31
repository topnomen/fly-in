"""Lecture d'une carte Fly-in.

Le parser lit un fichier (ou ``sys.stdin`` si la source vaut ``-``), vérifie
la syntaxe et construit un ``Graph``. En cas d'erreur, il lève ``ParseError``
avec le numéro de ligne : le programme affiche un message clair.

Format attendu ::

    nb_drones: 3
    start_hub: start 0 0
    end_hub: goal 5 0
    hub: a 1 0 [zone=priority max_drones=2]
    connection: start-a [max_link_capacity=2]
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

from flyin.errors import GraphError, ParseError, ValidationError
from flyin.models import (
    Connection,
    Graph,
    Zone,
    ZoneRole,
    ZoneType,
)

_NAME = re.compile(r"^[^\s#\-\[\]]+$")
_INT = re.compile(r"^[+-]?\d+$")
_POSITIVE = re.compile(r"^\d+$")
_DIRECTIVE = re.compile(r"^([a-z_]+)\s*:\s*(.*)$")


@dataclass(frozen=True, slots=True)
class ParsedMap:
    """Résultat du parser."""

    graph: Graph
    drone_count: int
    source: str


class Parser:
    """Transforme un texte de carte en objets."""

    def __init__(self, source: str | Path) -> None:
        self.source = str(source)
        self.display = "<stdin>" if self.source == "-" else self.source

    def parse(self) -> ParsedMap:
        """Lit la carte et retourne un ``ParsedMap``."""
        text = (
            sys.stdin.read()
            if self.source == "-"
            else Path(self.source).read_text(encoding="utf-8-sig")
        )
        lines = self._clean_lines(text)
        if not lines:
            self._fail(0, "", "la carte est vide")

        first_no, first_text = lines[0]
        match = _DIRECTIVE.match(first_text)
        if match is None or match.group(1) != "nb_drones":
            self._fail(
                first_no,
                first_text,
                "la première ligne doit être 'nb_drones: <nombre>'",
            )
        drone_count = self._positive_int(
            first_no, first_text, match.group(2), "nb_drones"
        )

        zones: dict[str, Zone] = {}
        connections: list[Connection] = []
        links: set[tuple[str, str]] = set()
        starts = 0
        ends = 0

        for number, text_line in lines[1:]:
            directive = _DIRECTIVE.match(text_line)
            if directive is None:
                self._fail(number, text_line, "ligne invalide")
            name = directive.group(1)
            payload = directive.group(2)

            if name == "nb_drones":
                self._fail(
                    number, text_line, "'nb_drones' doit être unique"
                )

            if name in ("start_hub", "end_hub", "hub"):
                role = {
                    "start_hub": ZoneRole.START,
                    "end_hub": ZoneRole.END,
                    "hub": ZoneRole.HUB,
                }[name]
                zone = self._parse_zone(number, text_line, payload, role)
                if zone.name in zones:
                    self._fail(
                        number,
                        text_line,
                        f"nom de zone en double : '{zone.name}'",
                    )
                if role is ZoneRole.START:
                    starts += 1
                if role is ZoneRole.END:
                    ends += 1
                zones[zone.name] = zone
                continue

            if name == "connection":
                link = self._parse_connection(
                    number, text_line, payload, zones
                )
                if link.key in links:
                    self._fail(
                        number,
                        text_line,
                        f"connexion en double : '{link.label}'",
                    )
                links.add(link.key)
                connections.append(link)
                continue

            self._fail(
                number, text_line, f"directive inconnue : '{name}'"
            )

        if starts != 1:
            self._fail(
                0, "", f"il faut exactement un 'start_hub' (trouvé {starts})"
            )
        if ends != 1:
            self._fail(
                0, "", f"il faut exactement un 'end_hub' (trouvé {ends})"
            )

        try:
            graph = Graph(zones.values(), connections)
        except GraphError as exc:
            raise ValidationError(
                Path(self.display), 0, "", str(exc)
            ) from exc

        return ParsedMap(graph, drone_count, self.display)

    def _clean_lines(self, text: str) -> list[tuple[int, str]]:
        """Retire les commentaires et les lignes vides."""
        result: list[tuple[int, str]] = []
        for number, raw in enumerate(text.splitlines(), start=1):
            line = raw.split("#", 1)[0].strip()
            if line:
                result.append((number, line))
        return result

    def _parse_zone(
        self,
        number: int,
        text: str,
        payload: str,
        role: ZoneRole,
    ) -> Zone:
        """Parse une zone."""
        core, metadata = self._metadata(number, text, payload)
        parts = core.split()
        if len(parts) != 3:
            self._fail(
                number, text, "zone attendue : '<nom> <x> <y> [metadata]'"
            )
        name, raw_x, raw_y = parts
        self._check_name(number, text, name)
        x = self._int(number, text, raw_x, "coordonnée")
        y = self._int(number, text, raw_y, "coordonnée")

        for key in metadata:
            if key not in ("zone", "color", "max_drones"):
                self._fail(
                    number, text, f"clé inconnue pour une zone : '{key}'"
                )

        kind = metadata.get("zone", "normal")
        try:
            zone_type = ZoneType(kind)
        except ValueError:
            self._fail(number, text, f"type de zone inconnu : '{kind}'")

        max_drones = 1
        if "max_drones" in metadata:
            max_drones = self._positive_int(
                number, text, metadata["max_drones"], "max_drones"
            )

        if role in (ZoneRole.START, ZoneRole.END):
            if zone_type is ZoneType.BLOCKED:
                self._fail(
                    number,
                    text,
                    "le départ et l'arrivée ne peuvent pas être bloqués",
                )

        return Zone(
            name=name,
            x=x,
            y=y,
            zone_type=zone_type,
            role=role,
            color=metadata.get("color"),
            max_drones=max_drones,
        )

    def _parse_connection(
        self,
        number: int,
        text: str,
        payload: str,
        zones: dict[str, Zone],
    ) -> Connection:
        """Parse une connexion."""
        core, metadata = self._metadata(number, text, payload)
        parts = core.split()
        if len(parts) != 1 or parts[0].count("-") != 1:
            self._fail(number, text, "connexion attendue : '<a>-<b>'")
        first, second = parts[0].split("-", 1)
        self._check_name(number, text, first)
        self._check_name(number, text, second)
        if first == second:
            self._fail(number, text, "auto-boucle interdite")
        if first not in zones:
            self._fail(number, text, f"zone inconnue : '{first}'")
        if second not in zones:
            self._fail(number, text, f"zone inconnue : '{second}'")

        for key in metadata:
            if key != "max_link_capacity":
                self._fail(
                    number, text, f"clé inconnue pour un lien : '{key}'"
                )

        capacity = 1
        if "max_link_capacity" in metadata:
            capacity = self._positive_int(
                number,
                text,
                metadata["max_link_capacity"],
                "max_link_capacity",
            )

        return Connection(
            zone_a=zones[first],
            zone_b=zones[second],
            max_link_capacity=capacity,
            label=parts[0],
        )

    def _metadata(
        self, number: int, text: str, payload: str
    ) -> tuple[str, dict[str, str]]:
        """Sépare ``core`` et ``[clé=valeur ...]``."""
        text = payload.strip()
        if "[" not in text:
            return text, {}
        start = text.find("[")
        if not text.endswith("]"):
            self._fail(
                number, text, "le bloc [...] doit être à la fin de la ligne"
            )
        core = text[:start].strip()
        inside = text[start + 1:-1].strip()
        if not inside:
            self._fail(number, text, "bloc de métadonnées vide")
        values: dict[str, str] = {}
        for token in inside.split():
            if token.count("=") != 1:
                self._fail(number, text, f"métadonnée invalide : '{token}'")
            key, value = token.split("=", 1)
            if not key or not value:
                self._fail(number, text, f"métadonnée invalide : '{token}'")
            if key in values:
                self._fail(number, text, f"clé en double : '{key}'")
            values[key] = value

        return core, values

    def _check_name(self, number: int, text: str, name: str) -> None:
        """Vérifie un nom de zone."""
        if not _NAME.match(name):
            self._fail(
                number,
                text,
                f"nom invalide : '{name}' (pas d'espace ni de tiret)",
            )

    def _int(
        self, number: int, text: str, raw: str, label: str
    ) -> int:
        """Parse un entier signé."""
        if not _INT.match(raw):
            self._fail(number, text, f"{label} invalide : '{raw}'")
        return int(raw)

    def _positive_int(
        self, number: int, text: str, raw: str, label: str
    ) -> int:
        """Parse un entier strictement positif."""
        if not _POSITIVE.match(raw) or int(raw) <= 0:
            self._fail(
                number,
                text,
                f"{label} invalide : '{raw}' (entier positif attendu)",
            )
        return int(raw)

    def _fail(self, number: int, text: str, message: str) -> NoReturn:
        """Lève une erreur de parsing."""
        raise ParseError(Path(self.display), number, text, message)
