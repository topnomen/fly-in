"""Fly-in mandatory output.

One line per turn, movements only:
``D1-zone`` or ``D1-connection``. Waiting drones are not
displayed. A turn with no movement produces an empty line.
"""

from __future__ import annotations

import io
import sys
from typing import TextIO

from .models import TurnRecord


class Output:
    """Write movements to stdout or a test stream."""

    def __init__(self, stream: TextIO | None = None) -> None:
        """Initialize the output writer.

        Args:
            stream: Output stream. Defaults to stdout.
        """
        self.stream: TextIO = stream or sys.stdout

    def write(self, record: TurnRecord) -> None:
        """Write a turn line."""
        self.stream.write(record.line() + "\n")
        self.stream.flush()

    def close(self) -> None:
        """Nothing to close: stdout stays open."""
        return None


class NullOutput(Output):
    """Silent output for tests and benchmarks."""

    def __init__(self) -> None:
        """Initialize with an in-memory buffer."""
        super().__init__(io.StringIO())

    def write(self, record: TurnRecord) -> None:
        """Ignore the turn."""
        return None
