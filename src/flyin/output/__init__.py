"""Sortie obligatoire Fly-in."""

from flyin.output.writer import (
    FileWriter,
    NullWriter,
    OutputWriter,
    StdoutWriter,
)

__all__ = ["FileWriter", "NullWriter", "OutputWriter", "StdoutWriter"]
