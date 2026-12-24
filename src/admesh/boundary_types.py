"""Public boundary-type enum for the v1 Pythonic API surface.

Defined in ``specs/001-pythonize-and-fort14-integration/data-model.md``
under FR-022. The enum values are the ADCIRC ``IBTYPE`` codes for the
v1-supported set; numeric round-trip preserves any other code via
``BoundarySegment.bc_type: BoundaryType | int``.

This module is **strictly additive** to the faithful-port surface. The
existing ``admesh.boundary.BoundaryType`` (``OPEN`` / ``WALL``) lives in
the faithful-port module and is untouched. The two enums share integer
values (``OPEN == 0``, ``WALL == 1``), so callers can compare across
them when they need to.
"""

from __future__ import annotations

from enum import IntEnum

__all__ = ["BoundaryType"]


class BoundaryType(IntEnum):
    """v1 ADCIRC boundary-condition codes recognized by ``admesh.fort14``.

    ``IntEnum`` so each member compares equal to its ADCIRC numeric
    code: ``BoundaryType.OPEN == 0`` is ``True``. The fort.14 writer can
    emit codes via ``int(bc)`` without a side table.

    Members
    -------
    OUTER_COAST
        ADCIRC code 0 — outer coast, no flow through the wall, free slip.
        Another name for ``OPEN``.
    ISLAND_FREE_SLIP
        ADCIRC code 1 — island, no flow through the wall, free slip. Another
        name for ``MAINLAND``.
    ISLAND_NO_SLIP
        ADCIRC code 11 — island, no flow through the wall, no slip. Another
        name for ``ISLAND``.
    OUTER_COAST_NATURAL
        ADCIRC code 20 — outer coast as a natural boundary condition. Another
        name for ``MAINLAND_FLUX``.
    OPEN
        ADCIRC code 0. In the open boundary block of a fort.14 file
        (``BoundarySegment.is_open`` is true): open ocean. In the land
        block: the outer coast, no flow through the wall, free slip along it.
    MAINLAND
        ADCIRC code 1 — island, no flow through the wall, free slip. Despite
        the name it is not a coast: for that use ``OUTER_COAST``.
    ISLAND
        ADCIRC code 11 — island, no flow through the wall, no slip.
    MAINLAND_FLUX
        ADCIRC code 20 — outer coast, no flow through the wall, free slip,
        applied as a natural boundary condition. No flux is given.
    WALL
        Alias for ``MAINLAND`` (same int value). Retained because the
        faithful-port surface uses the name ``WALL`` for ADCIRC code 1.

    Notes
    -----
    Prefer the first four names, which say what ADCIRC does with the code. The
    others are older and stay for compatibility. Both names of a code are the
    same member, and ``repr`` and ``.name`` show the older one. :func:`admesh.triangulate` writes code 0 on the outer coast and
    code 1 on islands. Use ``BoundarySegment.is_open`` to find open ocean:
    comparing ``bc_type`` with ``OPEN`` also finds the coast.

    Codes outside this set are preserved on round-trip as plain
    ``int`` values in ``BoundarySegment.bc_type``. Use
    ``isinstance(bc, BoundaryType)`` to discriminate the named-vs-numeric
    case.
    """

    OPEN = 0
    MAINLAND = 1
    ISLAND = 11
    MAINLAND_FLUX = 20
    WALL = 1
    OUTER_COAST = 0
    ISLAND_FREE_SLIP = 1
    ISLAND_NO_SLIP = 11
    OUTER_COAST_NATURAL = 20
