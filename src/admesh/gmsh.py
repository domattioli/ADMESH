"""Gmsh ``.msh`` (ASCII v2.2) reader and writer.

Sibling format to :mod:`admesh.fort14` (issue #5). Gmsh and ADCIRC share
the same node + triangle-element model; Gmsh *physical groups* play the
role fort.14's IBTYPE codes play for boundary labelling.

Conventions, confined to this I/O boundary:

- 1-based Gmsh node IDs ↔ 0-based :class:`~admesh.api.Mesh` indices.
- Node ``z`` is the depth, positive down, as in ADCIRC's fort.14 and in the
  ``.msh`` files of CHILmesh. :class:`~admesh.api.Mesh` keeps elevation,
  positive up, so the sign changes on the way in and out. A mesh with no
  bathymetry writes ``z = 0`` and reads back ``bathymetry=None``.
- ADMESH 1.2.0 and earlier wrote elevation, the opposite sign. Files with depth
  say so in a ``$Comments`` section, which Gmsh and other readers skip.
  :func:`read_msh` warns about a file with ``z`` values and without that line.
- Each boundary segment becomes its own dim-1 physical group named
  ``<label>_<segindex>`` so order and per-segment identity round-trip.
  ``<label>`` maps to an ADCIRC code via :data:`LABEL_TO_BC`: ``land`` is
  the outer coast (0), ``island_slip`` an island with free slip (1),
  ``island`` an island without slip (11), ``mainland_flux`` is 20. Unmapped
  ADCIRC codes round-trip as a plain ``int`` via the ``bc<code>`` name,
  mirroring fort.14's unmapped-code handling. The label also carries the
  fort.14 block: ``open`` is code 0 in the open block, ``open_bc<code>``
  is any other code in the open block, and every other label is a land
  segment.
- Labels of older files are still read: ``mainland`` is code 1 and ``bc0``
  is code 0 in the land block. They are no longer written.
- The lines of one dim-1 group are joined into node paths, whatever their
  order and direction in the file. A group that holds several separate
  curves, or curves that branch, gives one segment per path.
- Triangles are emitted under a single dim-2 physical group ``domain``.

Only 3-node triangles and 2-node lines are read. The reader warns with a
count per type when it skips other cells, and raises
:class:`GmshParseError` when a file has surface cells but no 3-node
triangle. Single points (type 15) carry no mesh data and are skipped
silently.

Only ASCII format 2.2 is supported; the reader raises
:class:`GmshParseError` on a binary or v4 header rather than guessing.
The writer is deterministic — identical ``Mesh`` in, byte-identical
output.
"""

from __future__ import annotations

import dataclasses
import math
import os
import warnings
from collections import Counter
from typing import TYPE_CHECKING, Iterator

import numpy as np

from admesh.api import BoundarySegment, Mesh, _check_node_ids, _warn_land_data_lost, _warn_missing_depth
from admesh.boundary_types import BoundaryType
from admesh.fort14 import _open_text

if TYPE_CHECKING:
    from typing import BinaryIO, TextIO

__all__ = ["GmshParseError", "read_msh", "write_msh", "LABEL_TO_BC"]

# Gmsh element type codes (ASCII v2.2 spec, §9.1): 2-node line, 3-node triangle.
_GMSH_LINE = 1
_GMSH_TRI = 2
_GMSH_POINT = 15

# Cell types the reader cannot represent. Types without a name are reported by number.
_SKIPPED_SURFACE_CELLS: dict[int, str] = {
    3: "4-node quadrangle",
    9: "6-node triangle",
    10: "9-node quadrangle",
    16: "8-node quadrangle",
    20: "9-node triangle",
    21: "10-node triangle",
    22: "12-node triangle",
    23: "15-node triangle",
    24: "15-node triangle (incomplete)",
    25: "21-node triangle",
}
_SKIPPED_OTHER_CELLS: dict[int, str] = {
    4: "4-node tetrahedron",
    5: "8-node hexahedron",
    6: "6-node prism",
    7: "5-node pyramid",
    8: "3-node line",
}

# label → code. "open" implies the open block, the others the land block.
LABEL_TO_BC: dict[str, BoundaryType] = {
    "open": BoundaryType.OPEN,
    "land": BoundaryType(0),
    "island_slip": BoundaryType(1),
    "mainland": BoundaryType.MAINLAND,  # older files; written as "island_slip" today
    "island": BoundaryType.ISLAND,
    "mainland_flux": BoundaryType.MAINLAND_FLUX,
}
_BC_TO_LABEL: dict[int, str] = {  # land block
    0: "land",
    1: "island_slip",
    int(BoundaryType.ISLAND): "island",
    int(BoundaryType.MAINLAND_FLUX): "mainland_flux",
}


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class GmshParseError(ValueError):
    """Raised by :func:`read_msh` on malformed or unsupported input.

    Attributes
    ----------
    line_no : int
        1-based line number where the error was detected.
    expected : str
        Short human-readable description of what was expected.
    actual : str
        The offending line content (truncated to 120 chars).
    """

    def __init__(self, line_no: int, expected: str, actual: str) -> None:
        self.line_no = line_no
        self.expected = expected
        self.actual = (actual or "")[:120]
        super().__init__(
            f".msh parse error at line {line_no}: expected {expected}; "
            f"got {self.actual!r}"
        )


# ---------------------------------------------------------------------------
# Reader
# ---------------------------------------------------------------------------


class _Cursor:
    """Line iterator tracking a 1-based line number for error messages."""

    __slots__ = ("_iter", "line_no")

    def __init__(self, source: "Iterator[str]") -> None:
        self._iter = iter(list(source))
        self.line_no = 0

    def next_line(self, expected: str) -> str:
        try:
            self.line_no += 1
            return next(self._iter)
        except StopIteration:
            raise GmshParseError(self.line_no, expected, "<EOF>") from None

    def fail(self, expected: str, actual: str) -> "GmshParseError":
        return GmshParseError(self.line_no, expected, actual)


def _label_to_bc(label: str) -> tuple["BoundaryType | int", bool]:
    """Map a physical-group base label to (bc_type, is_open)."""
    if label in LABEL_TO_BC:
        return LABEL_TO_BC[label], label == "open"
    is_open = label.startswith("open_bc")
    code = label.removeprefix("open_")
    if code.startswith("bc"):
        try:
            return int(code[2:]), is_open
        except ValueError:
            pass
    raise ValueError(f"unrecognized boundary physical-group label: {label!r}")


#: Line that says which sign ``z`` has in a file.
_DEPTH_MARK = "ADMESH: node z is depth, positive down (ADCIRC sign)"


def read_msh(
    path: "str | os.PathLike[str] | TextIO | BinaryIO", *, z: str | None = None
) -> Mesh:
    """Read a Gmsh ASCII v2.2 ``.msh`` file into a :class:`Mesh`.

    Triangles become ``Mesh.elements`` (0-based); dim-1 physical groups
    become ordered :class:`BoundarySegment` records. Node ``z`` is read as depth,
    positive down, and becomes ``bathymetry`` (positive up) when any value is
    non-zero.

    Parameters
    ----------
    path : str | os.PathLike[str] | TextIO | BinaryIO
        Source ``.msh`` file path, or an already-open text or binary stream.
    z : {"depth", "elevation"}, optional
        What the third node coordinate holds in a file that does not say so:
        ``"depth"`` is positive down, ``"elevation"`` positive up. Files
        written by ADMESH 1.2.0 and earlier hold elevation. By default it is
        read as depth, with a ``UserWarning``.

    Returns
    -------
    Mesh
        Mesh with 0-based triangle connectivity, ordered boundary segments
        recovered from dim-1 physical groups, and bathymetry from node ``z``.

    Raises
    ------
    GmshParseError
        If the file is not ASCII Gmsh format 2.x or is otherwise malformed,
        or if it has surface cells but no 3-node triangle.

    Warns
    -----
    UserWarning
        If cells other than 3-node triangles, 2-node lines and points were
        skipped. The message gives the count per cell type.
        Also if node ``z`` is not zero everywhere, the file does not say which
        sign it has, and the argument ``z`` is not given.
    """
    if z not in (None, "depth", "elevation"):
        raise ValueError(f'read_msh: z must be "depth" or "elevation", got {z!r}')
    lines, handle = _open_text(path)
    cursor = _Cursor(lines)
    try:
        # Tags are unique per dimension only, so the dimension is in the key.
        names: dict[tuple[int, int], str] = {}
        coords: dict[int, tuple[float, float, float]] = {}
        tris: list[tuple[int, int, int]] = []
        # physical tag -> ordered list of (a, b) 0-based line endpoints
        lines_by_tag: dict[int, list[tuple[int, int]]] = {}
        skipped: Counter[int] = Counter()
        saw_nodes = marked = False

        while True:
            try:
                line = cursor.next_line("$EndElements")
            except GmshParseError:
                break
            line = line.strip()
            if not line:
                continue
            if line == "$Comments":
                while line != "$EndComments":
                    line = cursor.next_line("$EndComments").strip()
                    marked |= line == _DEPTH_MARK
            elif line == "$MeshFormat":
                hdr = cursor.next_line("version_number file_type data_size").split()
                if not hdr or not hdr[0].startswith("2"):
                    raise cursor.fail("ASCII format 2.x header", " ".join(hdr))
                if len(hdr) >= 2 and hdr[1] != "0":
                    raise cursor.fail("ASCII file_type 0 (binary unsupported)", hdr[1])
                _expect_end(cursor, "$EndMeshFormat")
            elif line == "$PhysicalNames":
                n = _parse_int(cursor.next_line("physical-name count"), cursor)
                for _ in range(n):
                    parts = cursor.next_line("dim tag \"name\"").split(maxsplit=2)
                    if len(parts) < 3:
                        raise cursor.fail("dim tag \"name\"", " ".join(parts))
                    dim_tag = (_parse_int(parts[0], cursor), _parse_int(parts[1], cursor))
                    names[dim_tag] = parts[2].strip().strip('"')
                _expect_end(cursor, "$EndPhysicalNames")
            elif line == "$Nodes":
                saw_nodes = True
                n = _parse_int(cursor.next_line("node count"), cursor)
                for _ in range(n):
                    p = cursor.next_line("id x y z").split()
                    if len(p) < 4:
                        raise cursor.fail("id x y z", " ".join(p))
                    nid = _parse_int(p[0], cursor)
                    coords[nid] = tuple(_parse_float(v, cursor) for v in p[1:4])
                    if not all(map(math.isfinite, coords[nid][:2])):
                        raise cursor.fail("finite x and y", " ".join(p))
                _expect_end(cursor, "$EndNodes")
            elif line == "$Elements":
                n = _parse_int(cursor.next_line("element count"), cursor)
                for _ in range(n):
                    p = cursor.next_line("id type n_tags ...").split()
                    if len(p) < 3:
                        raise cursor.fail("id type n_tags ...", " ".join(p))
                    etype = _parse_int(p[1], cursor)
                    n_tags = _parse_int(p[2], cursor)
                    tags = [_parse_int(t, cursor) for t in p[3 : 3 + n_tags]]
                    conn = [_parse_int(t, cursor) for t in p[3 + n_tags :]]
                    if etype == _GMSH_TRI:
                        if len(conn) != 3:
                            raise cursor.fail("3 triangle node ids", " ".join(p))
                        tris.append((conn[0], conn[1], conn[2]))
                    elif etype == _GMSH_LINE:
                        if len(conn) != 2:
                            raise cursor.fail("2 line node ids", " ".join(p))
                        phys = tags[0] if tags else 0
                        lines_by_tag.setdefault(phys, []).append((conn[0], conn[1]))
                    elif etype != _GMSH_POINT:
                        skipped[etype] += 1
                    if saw_nodes and etype in (_GMSH_TRI, _GMSH_LINE):
                        for nid in conn:
                            if nid not in coords:
                                raise cursor.fail("a node id listed in $Nodes", str(nid))
                _expect_end(cursor, "$EndElements")
            # Unknown sections are skipped silently (Gmsh forward-compat).

        if not saw_nodes:
            raise cursor.fail("a $Nodes section", "<none>")

        if skipped:
            cell_names = _SKIPPED_SURFACE_CELLS | _SKIPPED_OTHER_CELLS
            counts = ", ".join(
                f"{count} x {cell_names.get(etype, f'cell of Gmsh type {etype}')}"
                for etype, count in sorted(skipped.items())
            )
            if not tris and not skipped.keys().isdisjoint(_SKIPPED_SURFACE_CELLS):
                raise cursor.fail("at least one 3-node triangle", counts)
            warnings.warn(
                f"read_msh skipped {counts}. Only 3-node triangles and 2-node lines "
                "are read, so the mesh lacks the area or boundary of the skipped cells.",
                UserWarning,
                stacklevel=2,
            )

        mesh = _assemble_mesh(coords, tris, lines_by_tag, names, cursor)
        assert mesh.bathymetry is not None
        if not (marked or mesh.bathymetry.any()):
            return dataclasses.replace(mesh, bathymetry=None)
        if not marked and z is None:
            warnings.warn(
                "read_msh: this file does not say whether node z is depth or elevation; "
                "it is read as depth, positive down. Files written by ADMESH 1.2.0 and "
                "earlier hold elevation: read them with read_msh(path, z=\"elevation\"). "
                "Pass z=\"depth\" to silence this warning.",
                UserWarning,
                stacklevel=2,
            )
        sign = 1.0 if z == "elevation" and not marked else -1.0
        return dataclasses.replace(mesh, bathymetry=sign * mesh.bathymetry + 0.0)
    finally:
        handle.close()


def _join_lines(lines: list[tuple[int, int]]) -> list[list[int]]:
    """Join 2-node lines into node paths; every step of a path is an input line.

    Lines that already follow each other in the file stay together, so a
    segment written by :func:`write_msh` comes back unchanged. The remaining
    pieces are joined where exactly two piece ends meet, reversing a piece
    when needed. A path keeps the direction of its first piece in the file.
    """
    pieces: list[list[int]] = []
    for a, b in lines:
        if pieces and pieces[-1][-1] == a:
            pieces[-1].append(b)
        else:
            pieces.append([a, b])
    if len(pieces) == 1:
        return pieces

    at_node: dict[int, list[int]] = {}
    for k, piece in enumerate(pieces):
        at_node.setdefault(piece[0], []).append(k)
        at_node.setdefault(piece[-1], []).append(k)

    paths: list[list[int]] = []
    used = [False] * len(pieces)
    for k, piece in enumerate(pieces):
        if used[k]:
            continue
        used[k] = True
        path = list(piece)
        # Extend forward from the last node, then backward from the first.
        for _ in range(2):
            while path[0] != path[-1]:
                here = at_node[path[-1]]
                following = [j for j in here if not used[j]]
                if len(here) != 2 or len(following) != 1:
                    break
                j = following[0]
                used[j] = True
                nxt = pieces[j]
                path.extend(nxt[1:] if nxt[0] == path[-1] else nxt[-2::-1])
            path.reverse()
        paths.append(path)
    return paths


def _assemble_mesh(coords, tris, lines_by_tag, names, cursor) -> Mesh:
    # Remap 1-based (possibly sparse) Gmsh node ids to dense 0-based.
    ordered_ids = sorted(coords)
    remap = {gid: i for i, gid in enumerate(ordered_ids)}
    nodes = np.array([coords[g][:2] for g in ordered_ids], dtype=np.float64)
    z = np.array([coords[g][2] for g in ordered_ids], dtype=np.float64)

    elements = (
        np.array([[remap[a], remap[b], remap[c]] for a, b, c in tris], dtype=np.int64)
        if tris
        else np.empty((0, 3), dtype=np.int64)
    )

    boundaries: list[BoundarySegment] = []
    # Reconstruct each dim-1 group in physical-tag order; chain its lines.
    for tag in sorted(lines_by_tag):
        name = names.get((1, tag), f"bc{tag}")
        base = name.rsplit("_", 1)[0] if name.rsplit("_", 1)[-1].isdigit() else name
        try:
            bc_type, is_open = _label_to_bc(base)
        except ValueError:
            # Foreign / unrecognized label: preserve the physical tag as a
            # plain int code (mirrors fort.14's unmapped-IBTYPE handling).
            bc_type, is_open = tag, False
        for path in _join_lines(lines_by_tag[tag]):
            boundaries.append(
                BoundarySegment(
                    node_ids=np.array([remap[g] for g in path], dtype=np.int64),
                    bc_type=bc_type,
                    is_open=is_open,
                )
            )

    return Mesh(
        nodes=nodes,
        elements=elements,
        boundaries=tuple(boundaries),
        bathymetry=z,  # as in the file; read_msh gives it its sign
    )


def _expect_end(cursor: _Cursor, marker: str) -> None:
    got = cursor.next_line(marker).strip()
    if got != marker:
        raise cursor.fail(marker, got)


def _parse_int(token: str, cursor: _Cursor) -> int:
    try:
        return int(token.split()[0]) if token.strip() else int(token)
    except (TypeError, ValueError, IndexError):
        raise cursor.fail("an integer", token) from None


def _parse_float(token: str, cursor: _Cursor) -> float:
    try:
        return float(token)
    except (TypeError, ValueError):
        raise cursor.fail("a float", token) from None


# ---------------------------------------------------------------------------
# Writer
# ---------------------------------------------------------------------------


def _bc_to_label(code: int, is_open: bool) -> str:
    """Physical-group base label for an ADCIRC code in the given block."""
    if is_open:
        return "open" if code == int(BoundaryType.OPEN) else f"open_bc{code}"
    return _BC_TO_LABEL.get(code, f"bc{code}")


def write_msh(
    mesh: Mesh,
    path: "str | os.PathLike[str] | TextIO",
    *,
    precision: int = 10,
) -> None:
    """Serialize ``mesh`` to Gmsh ASCII v2.2.

    Emits a dim-2 ``domain`` physical group for the triangles and one
    dim-1 group per boundary segment (``<label>_<index>``). Node ``z``
    carries the depth, positive down (``0`` when unset).

    Parameters
    ----------
    mesh : Mesh
        Triangulation to serialize. Triangles, boundary segments, and optional
        bathymetry are written.
    path : str | os.PathLike[str] | TextIO
        Destination file path, or an already-open text stream (written to in
        place and left open by the caller).
    precision : int, optional
        Number of decimal places for emitted coordinates (default ``10``, which is
        about 0.01 mm in degrees).
        Must be ``>= 1``.

    Returns
    -------
    None
        The mesh is written to ``path`` for its side effect.

    Raises
    ------
    ValueError
        If ``precision < 1``, or if the mesh names a node it does not have.

    Warns
    -----
    UserWarning
        If the mesh has weir, pipe or periodic boundary data. A ``.msh`` file
        keeps the boundary code and the node ids of such a segment only.
    """
    if precision < 1:
        raise ValueError(f"precision must be ≥ 1, got {precision}")
    _check_node_ids(mesh, "write_msh")
    _warn_land_data_lost(mesh, "write_msh", "The .msh file")
    _warn_missing_depth(mesh.bathymetry, "write_msh")

    bathy = (
        mesh.bathymetry
        if mesh.bathymetry is not None
        else np.zeros(mesh.n_nodes, dtype=np.float64)
    )

    # Allocate physical tags: 1 = domain surface, 2.. = boundary segments.
    phys: list[tuple[int, int, str]] = [(2, 1, "domain")]  # (dim, tag, name)
    seg_tags: list[int] = []
    label_counts: dict[str, int] = {}
    for seg in mesh.boundaries:
        code = int(seg.bc_type)
        label = _bc_to_label(code, seg.is_open)
        idx = label_counts.get(label, 0)
        label_counts[label] = idx + 1
        tag = len(phys) + 1
        phys.append((1, tag, f"{label}_{idx}"))
        seg_tags.append(tag)

    coord_fmt = f"{{:d}} {{:.{precision}f}} {{:.{precision}f}} {{:.{precision}f}}"

    if hasattr(path, "write"):
        out, close = path, False
    else:
        out, close = open(os.fspath(path), "w", encoding="utf-8"), True

    try:
        out.write("$MeshFormat\n2.2 0 8\n$EndMeshFormat\n")
        if mesh.bathymetry is not None:
            out.write(f"$Comments\n{_DEPTH_MARK}\n$EndComments\n")

        out.write("$PhysicalNames\n")
        out.write(f"{len(phys)}\n")
        for dim, tag, name in phys:
            out.write(f'{dim} {tag} "{name}"\n')
        out.write("$EndPhysicalNames\n")

        out.write("$Nodes\n")
        out.write(f"{mesh.n_nodes}\n")
        for i in range(mesh.n_nodes):
            out.write(
                coord_fmt.format(
                    i + 1,
                    float(mesh.nodes[i, 0]),
                    float(mesh.nodes[i, 1]),
                    0.0 - float(bathy[i]),  # elevation → depth
                )
                + "\n"
            )
        out.write("$EndNodes\n")

        # Count elements: triangles + boundary line segments.
        n_line_elems = sum(max(int(s.node_ids.size) - 1, 0) for s in mesh.boundaries)
        out.write("$Elements\n")
        out.write(f"{mesh.n_elements + n_line_elems}\n")
        eid = 0
        for i in range(mesh.n_elements):
            eid += 1
            n0, n1, n2 = mesh.elements[i]
            out.write(
                f"{eid} {_GMSH_TRI} 2 1 1 "
                f"{int(n0) + 1} {int(n1) + 1} {int(n2) + 1}\n"
            )
        for seg, tag in zip(mesh.boundaries, seg_tags):
            ids = seg.node_ids
            for k in range(int(ids.size) - 1):
                eid += 1
                out.write(
                    f"{eid} {_GMSH_LINE} 2 {tag} {tag} "
                    f"{int(ids[k]) + 1} {int(ids[k + 1]) + 1}\n"
                )
        out.write("$EndElements\n")
    finally:
        if close:
            out.close()
