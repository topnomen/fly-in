"""Lecture et validation d'une carte Fly-in.

Le parser lit un fichier texte, vérifie la syntaxe et construit un ``Graph``.
Il utilise **pydantic** pour valider les champs (nombres, noms, types,
capacités), puis les dataclasses de ``models.py`` pour la simulation.

Format attendu ::

    nb_drones: 3
    start_hub: start 0 0
    end_hub: goal 5 0
    hub: a 1 0 [zone=priority max_drones=2]
    connection: start-a [max_link_capacity=2]

Exemple d'utilisation ::

    parsed = Parser("data/maps/easy/01_linear_path.txt").parse()
    graph = parsed.graph
    print(parsed.drone_count)
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

from pydantic import (
    BaseModel,
    Field,
    ValidationError as PydanticError,
    field_validator,
    model_validator,
)

from errors import GraphError, ParseError, ValidationError
from models import (
    Connection,
    Graph,
    Zone,
    ZoneRole,
    ZoneType,
)

_NAME = re.compile(r"^[^\s#\-\[\]]+$")
_DIRECTIVE = re.compile(r"^([a-z_]+)\s*:\s*(.*)$")


@dataclass(frozen=True, slots=True)
class ParsedMap:
    """Résultat du parser."""

    graph: Graph
    drone_count: int
    source: Path


class ZoneInput(BaseModel):
    """Champs d'une zone, validés par pydantic."""

    name: str
    x: int
    y: int
    kind: ZoneType = ZoneType.NORMAL
    role: ZoneRole = ZoneRole.HUB
    color: str | None = None
    max_drones: int = Field(default=1, ge=1)

    @field_validator("name")
    @classmethod
    def check_name(cls, value: str) -> str:
        """Refuse les espaces, tirets et crochets dans un nom."""
        if not _NAME.fullmatch(value):
            raise ValueError(
                "nom invalide (pas d'espace, de tiret ni de crochet)"
            )
        return value


class ConnectionInput(BaseModel):
    """Champs d'une connexion, validés par pydantic."""

    first: str
    second: str
    capacity: int = Field(default=1, ge=1)
    label: str

    @field_validator("first", "second")
    @classmethod
    def check_name(cls, value: str) -> str:
        """Refuse les noms invalides."""
        if not _NAME.fullmatch(value):
            raise ValueError("nom de zone invalide")
        return value

    @model_validator(mode="after")
    def check_loop(self) -> ConnectionInput:
        """Refuse une connexion d'une zone vers elle-même."""
        if self.first == self.second:
            raise ValueError("une connexion ne peut pas être une auto-boucle")
        return self


class CountInput(BaseModel):
    """Nombre de drones, validé par pydantic."""

    value: int = Field(gt=0)


class Parser:
    """Transforme une carte en objets."""

    def __init__(self, source: str | Path) -> None:
        self.source = Path(source)

    def parse(self) -> ParsedMap:
        """Lit la carte et retourne un ``ParsedMap``."""
        text = self.source.read_text(encoding="utf-8-sig")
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
        drone_count = self._count(first_no, first_text, match.group(2))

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
                self._fail(number, text_line, "'nb_drones' doit être unique")

            if name in ("start_hub", "end_hub", "hub"):
                role = {
                    "start_hub": ZoneRole.START,
                    "end_hub": ZoneRole.END,
                    "hub": ZoneRole.HUB,
                }[name]
                zone = self._zone(number, text_line, payload, role)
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
                link = self._connection(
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
            raise ValidationError(self.source, 0, "", str(exc)) from exc

        return ParsedMap(graph, drone_count, self.source)

    def _clean_lines(self, text: str) -> list[tuple[int, str]]:
        """Retire les commentaires et les lignes vides."""
        result: list[tuple[int, str]] = []
        for number, raw in enumerate(text.splitlines(), start=1):
            line = raw.split("#", 1)[0].strip()
            if line:
                result.append((number, line))
        return result

    def _count(self, number: int, text: str, raw: str) -> int:
        """Valide le nombre de drones avec pydantic."""
        try:
            return CountInput(value=raw.strip()).value
        except PydanticError as exc:
            self._fail(number, text, self._pydantic_error(exc, "nb_drones"))

    def _zone(
        self,
        number: int,
        text: str,
        payload: str,
        role: ZoneRole,
    ) -> Zone:
        """Parse et valide une zone."""
        core, metadata = self._metadata(number, text, payload)
        parts = core.split()
        if len(parts) != 3:
            self._fail(
                number, text, "zone attendue : '<nom> <x> <y> [metadata]'"
            )
        for key in metadata:
            if key not in ("zone", "color", "max_drones"):
                self._fail(
                    number, text, f"clé inconnue pour une zone : '{key}'"
                )

        try:
            data = ZoneInput(
                name=parts[0],
                x=parts[1],
                y=parts[2],
                kind=metadata.get("zone", "normal"),
                role=role,
                color=metadata.get("color"),
                max_drones=metadata.get("max_drones", "1"),
            )
        except PydanticError as exc:
            label = self._field_label(
                exc,
                {
                    "name": "nom de zone",
                    "x": "coordonnée x",
                    "y": "coordonnée y",
                    "kind": "zone",
                    "max_drones": "max_drones",
                },
            )
            self._fail(number, text, self._pydantic_error(exc, label))

        if role in (ZoneRole.START, ZoneRole.END):
            if data.kind is ZoneType.BLOCKED:
                self._fail(
                    number,
                    text,
                    "le départ et l'arrivée ne peuvent pas être bloqués",
                )

        return Zone(
            name=data.name,
            x=data.x,
            y=data.y,
            zone_type=data.kind,
            role=data.role,
            color=data.color,
            max_drones=data.max_drones,
        )

    def _connection(
        self,
        number: int,
        text: str,
        payload: str,
        zones: dict[str, Zone],
    ) -> Connection:
        """Parse et valide une connexion."""
        core, metadata = self._metadata(number, text, payload)
        parts = core.split()
        if len(parts) != 1 or parts[0].count("-") != 1:
            self._fail(number, text, "connexion attendue : '<a>-<b>'")
        first, second = parts[0].split("-", 1)
        for key in metadata:
            if key != "max_link_capacity":
                self._fail(
                    number, text, f"clé inconnue pour un lien : '{key}'"
                )

        try:
            data = ConnectionInput(
                first=first,
                second=second,
                capacity=metadata.get("max_link_capacity", "1"),
                label=parts[0],
            )
        except PydanticError as exc:
            label = self._field_label(
                exc,
                {
                    "first": "nom de zone",
                    "second": "nom de zone",
                    "capacity": "max_link_capacity",
                },
            )
            self._fail(number, text, self._pydantic_error(exc, label))

        if data.first not in zones:
            self._fail(number, text, f"zone inconnue : '{data.first}'")
        if data.second not in zones:
            self._fail(number, text, f"zone inconnue : '{data.second}'")

        return Connection(
            zone_a=zones[data.first],
            zone_b=zones[data.second],
            max_link_capacity=data.capacity,
            label=data.label,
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

    def _pydantic_error(self, exc: PydanticError, label: str) -> str:
        """Transforme une erreur pydantic en message clair.

        ``label`` est le nom du champ tel qu'il apparaît dans le fichier
        (``nb_drones``, ``max_drones``, ``max_link_capacity``, ``x``,
        ``y``...). Le message final cite toujours ce nom.
        """
        error = exc.errors()[0]
        kind = str(error["type"])
        if kind == "enum":
            return f"{label} invalide : type de zone inconnu"
        if kind in ("int_parsing", "int_type"):
            return f"{label} invalide : un entier est attendu"
        if kind in ("greater_than", "greater_than_equal"):
            return f"{label} invalide : un entier positif est attendu"
        detail = str(error["msg"])
        # Les messages pydantic des validateurs de modèle commencent par
        # "Value error, ..." : on retire ce préfixe pour rester lisible.
        prefix = "Value error, "
        if detail.startswith(prefix):
            detail = detail[len(prefix):]
        return f"{label} invalide : {detail}"

    def _field_label(self, exc: PydanticError, labels: dict[str, str]) -> str:
        """Retourne le nom lisible du champ qui a échoué.

        Certains validateurs pydantic (validateur de modèle) ne donnent aucun
        chemin de champ : dans ce cas on renvoie le libellé par défaut.
        """
        location = exc.errors()[0]["loc"]
        if not location:
            return "valeur"
        field = str(location[0])
        return labels.get(field, field)

    def _fail(self, number: int, text: str, message: str) -> NoReturn:
        """Lève une erreur de parsing."""
        raise ParseError(self.source, number, text, message)
