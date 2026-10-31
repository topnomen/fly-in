"""Fly-in : simulation de routage de drones.

Le paquet est organisé en quatre couches :

- ``models`` : zones, connexions, graphe, drones, routes ;
- ``parser`` : lecture et validation des cartes ;
- ``pathfinding`` : Dijkstra et répartition des drones ;
- ``simulation`` : moteur, scheduler, réservations, statistiques.

La visualisation et l'écriture de la sortie sont séparées pour que le format
obligatoire reste parseable même quand un tableau de bord est affiché.
"""

__version__ = "0.1.0"
