"""Parse and validate a Fly-in map.

The parser reads a text file, checks syntax, and builds a ``Graph``.
It uses **pydantic** to validate fields (numbers, names, types,
capacities), then the dataclasses from ``models.py`` for simulation.

Expected format::

    nb_drones: 3
    start_hub: start 0 0
    end_hub: goal 5 0
    hub: a 1 0 [zone=priority max_drones=2]
    connection: start-a [max_link_capacity=2]

Example usage::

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
    """Parser result."""

    graph: Graph
    drone_count: int
    source: Path


class ZoneInput(BaseModel):
    """Zone fields, validated by pydantic."""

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
        """Reject spaces, dashes, and brackets in a name."""
        if not _NAME.fullmatch(value):
            raise ValueError(
                "invalid name (no spaces, dashes, or brackets)"
            )
        return value


class ConnectionInput(BaseModel):
    """Connection fields, validated by pydantic."""

    first: str
    second: str
    capacity: int = Field(default=1, ge=1)
    label: str

    @field_validator("first", "second")
    @classmethod
    def check_name(cls, value: str) -> str:
        """Reject invalid names."""
        if not _NAME.fullmatch(value):
            raise ValueError("invalid zone name")
        return value

    @model_validator(mode="after")
    def check_loop(self) -> ConnectionInput:
        """Reject a connection from a zone to itself."""
        if self.first == self.second:
            raise ValueError("a connection cannot be a self-loop")
        return self


class CountInput(BaseModel):
    """Drone count, validated by pydantic."""

    value: int = Field(gt=0)


class Parser:
    """Convert a map file into objects."""

    def __init__(self, source: str | Path) -> None:
        """Initialize the parser.

        Args:
            source: Path to the map file.
        """
        self.source = Path(source)

    def parse(self) -> ParsedMap:
        """Parse the map and return a ``ParsedMap``."""
        text = self.source.read_text(encoding="utf-8-sig")
        lines = self._clean_lines(text)
        if not lines:
            self._fail(0, "", "map is empty")

        first_no, first_text = lines[0]
        match = _DIRECTIVE.match(first_text)
        if match is None or match.group(1) != "nb_drones":
            self._fail(
                first_no,
                first_text,
                "first line must be 'nb_drones: <number>'",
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
                self._fail(number, text_line, "invalid line")
            name = directive.group(1)
            payload = directive.group(2)

            if name == "nb_drones":
                self._fail(number, text_line, "'nb_drones' must be unique")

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
                        f"duplicate zone name: '{zone.name}'",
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
                        f"duplicate connection: '{link.label}'",
                    )
                links.add(link.key)
                connections.append(link)
                continue

            self._fail(
                number, text_line, f"unknown directive: '{name}'"
            )

        if starts != 1:
            self._fail(
                0, "", f"exactly one 'start_hub' required (found {starts})"
            )
        if ends != 1:
            self._fail(
                0, "", f"exactly one 'end_hub' required (found {ends})"
            )

        try:
            graph = Graph(zones.values(), connections)
        except GraphError as exc:
            raise ValidationError(self.source, 0, "", str(exc)) from exc

        return ParsedMap(graph, drone_count, self.source)

    def _clean_lines(self, text: str) -> list[tuple[int, str]]:
        """Remove comments and empty lines."""
        result: list[tuple[int, str]] = []
        for number, raw in enumerate(text.splitlines(), start=1):
            line = raw.split("#", 1)[0].strip()
            if line:
                result.append((number, line))
        return result

    def _count(self, number: int, text: str, raw: str) -> int:
        """Validate drone count with pydantic."""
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
        """Parse and validate a zone."""
        core, metadata = self._metadata(number, text, payload)
        parts = core.split()
        if len(parts) != 3:
            self._fail(
                number, text, "zone expected: '<name> <x> <y> [metadata]'"
            )
        for key in metadata:
            if key not in ("zone", "color", "max_drones"):
                self._fail(
                    number, text, f"unknown key for zone: '{key}'"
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
                    "name": "zone name",
                    "x": "x coordinate",
                    "y": "y coordinate",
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
                    "start and end zones cannot be blocked",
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
        """Parse and validate a connection."""
        core, metadata = self._metadata(number, text, payload)
        parts = core.split()
        if len(parts) != 1 or parts[0].count("-") != 1:
            self._fail(number, text, "connection expected: '<a>-<b>'")
        first, second = parts[0].split("-", 1)
        for key in metadata:
            if key != "max_link_capacity":
                self._fail(
                    number, text, f"unknown key for link: '{key}'"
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
                    "first": "zone name",
                    "second": "zone name",
                    "capacity": "max_link_capacity",
                },
            )
            self._fail(number, text, self._pydantic_error(exc, label))

        if data.first not in zones:
            self._fail(number, text, f"unknown zone: '{data.first}'")
        if data.second not in zones:
            self._fail(number, text, f"unknown zone: '{data.second}'")

        return Connection(
            zone_a=zones[data.first],
            zone_b=zones[data.second],
            max_link_capacity=data.capacity,
            label=data.label,
        )

    def _metadata(
        self, number: int, text: str, payload: str
    ) -> tuple[str, dict[str, str]]:
        """Separate ``core`` and ``[key=value ...]``."""
        text = payload.strip()
        if "[" not in text:
            return text, {}
        start = text.find("[")
        if not text.endswith("]"):
            self._fail(
                number, text, "metadata block [...] must be at line end"
            )
        core = text[:start].strip()
        inside = text[start + 1:-1].strip()
        if not inside:
            self._fail(number, text, "empty metadata block")
        values: dict[str, str] = {}
        for token in inside.split():
            if token.count("=") != 1:
                self._fail(number, text, f"invalid metadata: '{token}'")
            key, value = token.split("=", 1)
            if not key or not value:
                self._fail(number, text, f"invalid metadata: '{token}'")
            if key in values:
                self._fail(number, text, f"duplicate key: '{key}'")
            values[key] = value
        return core, values

    def _pydantic_error(self, exc: PydanticError, label: str) -> str:
        """Convert a pydantic error into a clear message.

        ``label`` is the field name as it appears in the file
        (``nb_drones``, ``max_drones``, ``max_link_capacity``, ``x``,
        ``y``...). The final message always cites this name.
        """
        error = exc.errors()[0]
        kind = str(error["type"])
        if kind == "enum":
            return f"{label} invalid: unknown zone type"
        if kind in ("int_parsing", "int_type"):
            return f"{label} invalid: expected an integer"
        if kind in ("greater_than", "greater_than_equal"):
            return f"{label} invalid: expected a positive integer"
        detail = str(error["msg"])
        # Pydantic model validator messages start with
        # "Value error, ...": strip this prefix for readability.
        prefix = "Value error, "
        if detail.startswith(prefix):
            detail = detail[len(prefix):]
        return f"{label} invalid: {detail}"

    def _field_label(self, exc: PydanticError, labels: dict[str, str]) -> str:
        """Return the readable name of the failed field.

        Some pydantic validators (model validator) give no field path:
        in that case return the default label.
        """
        location = exc.errors()[0]["loc"]
        if not location:
            return "value"
        field = str(location[0])
        return labels.get(field, field)

    def _fail(self, number: int, text: str, message: str) -> NoReturn:
        """Raise a parsing error."""
        raise ParseError(self.source, number, text, message)
