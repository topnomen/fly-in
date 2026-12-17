"""Fly-in project exceptions.

All expected errors inherit from ``FlyInError``.
This allows the application to display clean messages instead of
letting Python print a full traceback. A file or syntax error should
never crash the program.
"""

from __future__ import annotations

from pathlib import Path


class FlyInError(Exception):
    """Base error, handled by the application."""


class ParseError(FlyInError):
    """Error in the map file.

    Stores the line number and line text to provide a precise message,
    for example:
    ``data/maps/bad.txt:4: unknown zone type 'fast'``.
    """

    def __init__(
        self,
        source: Path,
        line_no: int,
        line_text: str,
        cause: str,
    ) -> None:
        """Initialize the parse error.

        Args:
            source: Path to the map file.
            line_no: Line number where the error occurred.
            line_text: The content of the faulty line.
            cause: Human-readable description of the error.
        """
        self.source = source
        self.line_no = line_no
        self.line_text = line_text
        self.cause = cause
        super().__init__(self._message())

    def _message(self) -> str:
        """Build a readable message with the line number."""
        if self.line_no <= 0:
            return f"{self.source}: {self.cause}"
        return f"{self.source}:{self.line_no}: {self.cause}"

    def details(self) -> str:
        """Return the faulty line, useful for console display."""
        if self.line_no <= 0 or not self.line_text:
            return ""
        return f"  {self.line_no:>3} | {self.line_text}"


class ValidationError(ParseError):
    """Semantic error: syntax is valid but the value is rejected."""


class GraphError(FlyInError):
    """The graph is inconsistent (duplicate, missing start/end, etc.)."""


class NoPathError(GraphError):
    """No path connects the start zone to the end zone."""


class SimulationError(FlyInError):
    """Error during simulation execution."""


class DeadlockError(SimulationError):
    """The simulation is stuck and no progress is possible."""


class GuiUnavailable(FlyInError):
    """The graphical library or display is not available."""
