"""Exceptions du projet Fly-in.

Toutes les erreurs prévues par le programme héritent de ``FlyInError``.
L'intérêt est simple : l'application peut afficher un message propre au lieu
de laisser Python afficher une trace complète. Une erreur de fichier ou de
syntaxe ne doit jamais faire planter le programme.
"""

from __future__ import annotations

from pathlib import Path


class FlyInError(Exception):
    """Erreur de base, maîtrisée par l'application."""


class ParseError(FlyInError):
    """Erreur dans le fichier de carte.

    On garde le numéro de ligne et le texte de la ligne pour pouvoir afficher
    un message précis, par exemple :
    ``data/maps/bad.txt:4: type de zone inconnu 'fast'``.
    """

    def __init__(
        self,
        source: Path,
        line_no: int,
        line_text: str,
        cause: str,
    ) -> None:
        self.source = source
        self.line_no = line_no
        self.line_text = line_text
        self.cause = cause
        super().__init__(self._message())

    def _message(self) -> str:
        """Construit un message lisible avec la ligne fautive."""
        if self.line_no <= 0:
            return f"{self.source}: {self.cause}"
        return f"{self.source}:{self.line_no}: {self.cause}"

    def details(self) -> str:
        """Retourne la ligne fautive, utile pour l'affichage en console."""
        if self.line_no <= 0 or not self.line_text:
            return ""
        return f"  {self.line_no:>3} | {self.line_text}"


class ValidationError(ParseError):
    """Erreur sémantique : la syntaxe est bonne, mais la valeur est refusée."""


class GraphError(FlyInError):
    """Le graphe est incohérent (doublon, start/end manquant, etc.)."""


class NoPathError(GraphError):
    """Aucun chemin ne relie la zone de départ à la zone d'arrivée."""


class SimulationError(FlyInError):
    """Erreur pendant l'exécution de la simulation."""


class DeadlockError(SimulationError):
    """La simulation est bloquée et aucun progrès n'est possible."""


class OutputError(FlyInError):
    """Erreur pendant l'écriture de la sortie."""


class GuiUnavailable(FlyInError):
    """La bibliothèque graphique ou l'affichage n'est pas disponible."""
