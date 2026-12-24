"""ADCIRC v55 fort.14 reader and writer (T023).

Defined by ``specs/001-pythonize-and-fort14-integration/`` —
``contracts/python-api.md`` (signatures) and ``data-model.md`` (entity
shapes). Conversion conventions live strictly inside this module:

- 1-based fort.14 node IDs ↔ 0-based ``Mesh`` indices
- depth (positive-down) on disk ↔ elevation (positive-up) in ``Mesh``

Both conversions happen at this I/O boundary; nothing else in the
package needs to know.

The reader is a single-pass, line-oriented parser that raises
:class:`Fort14ParseError` on the first malformed token. The writer is
deterministic — given the same ``Mesh``, emits byte-identical output.
"""

from __future__ import annotations

import io
import math
import os
import re
import warnings
from typing import TYPE_CHECKING, Iterator

import numpy as np

from admesh.api import (
    _LAND_COLUMNS,
    BoundarySegment,
    Mesh,
    _check_node_ids,
    _LandColumns,
    _warn_caller,
    _warn_missing_depth,
    mesh_boundaries,
)
from admesh.boundary_types import BoundaryType
from admesh.share_hint import maybe_log_share_hint

if TYPE_CHECKING:
    from typing import BinaryIO, TextIO

__all__ = ["Fort14ParseError", "read_fort14", "write_fort14"]

# Land-boundary types whose paired nodes NVEL counts too. It does not count
# those of a periodic boundary (94).
_PAIRS_IN_NVEL = frozenset({4, 5, 24, 25, 64})


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class Fort14ParseError(ValueError):
    """Raised by :func:`read_fort14` on malformed input.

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
            f"fort.14 parse error at line {line_no}: expected {expected}; "
            f"got {self.actual!r}"
        )


# ---------------------------------------------------------------------------
# Reader
# ---------------------------------------------------------------------------


class _Cursor:
    """Line-by-line iterator that tracks 1-based line number for errors."""

    __slots__ = ("_lines", "_iter", "line_no")

    def __init__(self, source: "Iterator[str]") -> None:
        # Materialize so we can give meaningful EOF errors.
        self._lines = list(source)
        self._iter = iter(self._lines)
        self.line_no = 0

    def next_line(self, expected: str, *, keep_blank: bool = False) -> str:
        """Next line that is not blank, as Fortran's ``READ(14,*)`` takes it."""
        try:
            self.line_no += 1
            line = next(self._iter)
            while not (keep_blank or line.strip()):
                self.line_no += 1
                line = next(self._iter)
            return line
        except StopIteration:
            raise Fort14ParseError(self.line_no, expected, "<EOF>") from None

    def at_end(self) -> bool:
        """True if only blank lines follow."""
        return not any(line.strip() for line in self._lines[self.line_no :])

    def fail(self, expected: str, actual: str) -> "Fort14ParseError":
        return Fort14ParseError(self.line_no, expected, actual)


def _parse_int(token: str, cursor: _Cursor, expected: str) -> int:
    try:
        return int(token)
    except (TypeError, ValueError):
        # Some programs write ids as 12.000000. That is the number 12; 2.5 is an error.
        if re.fullmatch(r"[+-]?[0-9]{1,18}\.0*", token or ""):
            return int(token.partition(".")[0])
        raise cursor.fail(expected, token) from None


def _parse_count(token: str, cursor: _Cursor, expected: str) -> int:
    count = _parse_int(token, cursor, expected)
    if count < 0:
        raise cursor.fail(f"non-negative {expected}", token)
    return count


def _room(shape: tuple[int, ...], dtype: type, cursor: _Cursor, what: str) -> np.ndarray:
    """Return an empty array, or fail if a damaged count asks for more than the memory."""
    try:
        return np.empty(shape, dtype=dtype)
    except (MemoryError, OverflowError, ValueError):
        raise cursor.fail(f"a number of {what} that fits in memory", str(shape[0])) from None


def _parse_float(token: str, cursor: _Cursor, expected: str) -> float:
    try:
        return float(token)
    except (TypeError, ValueError):
        pass
    try:
        # Fortran double precision: 1.5D+01.
        return float(token.upper().replace("D", "E"))
    except (AttributeError, ValueError):
        raise cursor.fail(expected, token) from None


def _open_text(
    path: "str | os.PathLike[str] | TextIO | BinaryIO",
) -> tuple["Iterator[str]", io.StringIO]:
    """Return a line iterator and the internal buffer to close.

    Only the numbers in a mesh file are ASCII by definition; titles and
    comments are free text. Bytes that are not UTF-8 are read as Latin-1,
    which accepts every byte. Only line ends separate lines, unlike
    ``str.splitlines``, which also breaks on form feeds and on 0x85.
    """
    data: str | bytes
    if hasattr(path, "read"):
        data = path.read()
    else:
        with open(os.fspath(path), "rb") as fh:
            data = fh.read()
    if isinstance(data, bytes):
        raw = data
        try:
            data = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            data = raw.decode("latin-1")
    buffer = io.StringIO(data, newline=None)
    return (line.rstrip("\n") for line in buffer), buffer


def read_fort14(path: "str | os.PathLike[str] | TextIO | BinaryIO") -> Mesh:
    """Parse an ADCIRC v55 fort.14 file into a :class:`Mesh`.

    Applies 1-based → 0-based index conversion and depth → elevation sign
    flip. Unmapped IBTYPE codes are preserved as plain ``int`` values in
    :attr:`BoundarySegment.bc_type`.

    After the title, blank lines are skipped and ``D`` is accepted as an
    exponent letter, as in the Fortran list-directed reads of ADCIRC.

    The columns behind the node id of weirs (IBTYPE 3, 13, 23, 4, 24, 64),
    pipes (5, 25) and periodic boundaries (94) become the ``back_nodes``,
    ``heights`` and ``coeffs`` of the :class:`BoundarySegment`. Anything
    behind them is a comment.

    Some programs leave out the boundary section. The file then ends after its
    elements, and the boundaries are taken from the edges of the mesh, as
    :func:`admesh.mesh_boundaries` gives them. The same holds for a file that
    ends after a count of zero open boundaries, before its land boundaries. A
    file that counts zero of both is read without any. The element ids may be any integers: a
    :class:`Mesh` numbers its elements in the order of the file. Node ids must
    be 1, 2, 3 and so on.

    Warns
    -----
    UserWarning
        If a row of such a segment lacks a column or has one that cannot be
        read. The segment then keeps its node ids only.
    UserWarning
        If the file ends after its elements or before its land boundaries, or
        if the element ids are not 1, 2, 3 and so on.

    Raises
    ------
    Fort14ParseError
        On malformed input. The exception carries ``line_no``,
        ``expected``, and ``actual``.
    """
    lines, handle = _open_text(path)
    try:
        cursor = _Cursor(lines)
        title = cursor.next_line("AGRID title line", keep_blank=True).strip()

        header = cursor.next_line("'NE NN' counts line").split()
        if len(header) < 2:
            raise cursor.fail("two integers (NE NN)", " ".join(header))
        n_elements = _parse_int(header[0], cursor, "integer NE")
        n_nodes = _parse_int(header[1], cursor, "integer NN")
        if n_elements < 0 or n_nodes < 0:
            raise cursor.fail(
                "non-negative element/node counts", " ".join(header)
            )

        # Node block: NN lines of "id x y depth"
        nodes = _room((n_nodes, 2), np.float64, cursor, "nodes")
        bathymetry = _room((n_nodes,), np.float64, cursor, "nodes")
        for i in range(n_nodes):
            line = cursor.next_line(f"node {i + 1} of {n_nodes}")
            tokens = line.split()
            if len(tokens) < 4:
                raise cursor.fail(
                    "node line 'id x y depth' (4 tokens)", line
                )
            node_id = _parse_int(tokens[0], cursor, "integer node id")
            if node_id != i + 1:
                raise cursor.fail(
                    f"monotonic 1-based node id {i + 1}", tokens[0]
                )
            for j, name in enumerate("xy"):
                nodes[i, j] = _parse_float(tokens[1 + j], cursor, f"float {name}")
                if not math.isfinite(nodes[i, j]):
                    raise cursor.fail(f"finite {name}", tokens[1 + j])
            # ADCIRC stores depth (positive-down); convert to elevation.
            bathymetry[i] = -_parse_float(tokens[3], cursor, "float depth")

        # Element block: NE lines of "id 3 n1 n2 n3" — 1-based.
        elements = _room((n_elements, 3), np.int64, cursor, "elements")
        element_ids: list[int] = []
        renumbered: tuple[int, int] | None = None  # line and id of the first unusual element id
        for i in range(n_elements):
            line = cursor.next_line(f"element {i + 1} of {n_elements}")
            tokens = line.split()
            if len(tokens) < 5:
                raise cursor.fail(
                    "element line 'id 3 n1 n2 n3' (5 tokens)", line
                )
            elem_id = _parse_int(tokens[0], cursor, "integer element id")
            element_ids.append(elem_id)
            if elem_id != i + 1 and renumbered is None:
                renumbered = cursor.line_no, elem_id
            nodes_per_elem = _parse_int(
                tokens[1], cursor, "integer node-count = 3"
            )
            if nodes_per_elem != 3:
                raise cursor.fail(
                    "node-count = 3 (triangle)", tokens[1]
                )
            corners = [0, 0, 0]
            for j in range(3):
                one_based = _parse_int(
                    tokens[2 + j], cursor, f"integer vertex {j + 1}"
                )
                if not (1 <= one_based <= n_nodes):
                    raise cursor.fail(
                        f"vertex id in [1, {n_nodes}]", tokens[2 + j]
                    )
                corners[j] = one_based - 1  # → 0-based
            n0, n1, n2 = corners
            if n0 == n1 or n1 == n2 or n2 == n0:
                raise cursor.fail("three different vertex ids", " ".join(tokens[2:5]))
            elements[i] = corners

        # Open boundary block. The file may end here, or after a count of zero.
        n_open_segs = 0
        ends_after_elements = cursor.at_end()
        if not ends_after_elements:
            n_open_segs_line = cursor.next_line("'NOPE' open-segment count")
            if re.match(r"\s*[+-]?\d+(\.0*)?\s+3(\.0*)?(\s+\d+(\.0*)?){3}(\s|$)", n_open_segs_line):
                # One more element. With the id 0, a count of zero would hide the rest of them.
                raise cursor.fail(f"'NOPE' open-segment count after {n_elements} elements", n_open_segs_line)
            n_open_segs = _parse_count(n_open_segs_line.split()[0], cursor, "integer NOPE")
            if n_open_segs or not cursor.at_end():
                # Total open boundary nodes (informational; we don't validate).
                cursor.next_line("'NETA' total open-boundary node count")

        boundaries: list[BoundarySegment] = []
        for _ in range(n_open_segs):
            seg_line = cursor.next_line("open-segment 'NVDLL [IBTYPE]' line")
            seg_tokens = seg_line.split()
            if not seg_tokens:
                raise cursor.fail(
                    "open-segment node-count line", seg_line
                )
            n_seg_nodes = _parse_count(
                seg_tokens[0], cursor, "integer open-segment node count"
            )
            # IBTYPE optional in open-segment header — defaults to 0 (OPEN).
            # Some fixtures annotate the header with an inline "= Number of …"
            # comment; treat the second token as IBTYPE only if it parses as int.
            bc_code = 0
            if len(seg_tokens) >= 2:
                try:
                    bc_code = _parse_int(seg_tokens[1], cursor, "integer IBTYPE")
                except Fort14ParseError:
                    bc_code = 0
            ids = _room((n_seg_nodes,), np.int64, cursor, "boundary nodes")
            for j in range(n_seg_nodes):
                tok = cursor.next_line(
                    f"open-segment node {j + 1} of {n_seg_nodes}"
                ).split()
                if not tok:
                    raise cursor.fail("open-segment node id", "")
                one_based = _parse_int(
                    tok[0], cursor, "integer node id"
                )
                if not (1 <= one_based <= n_nodes):
                    raise cursor.fail(
                        f"node id in [1, {n_nodes}]", tok[0]
                    )
                ids[j] = one_based - 1
            boundaries.append(
                BoundarySegment(
                    node_ids=ids,
                    bc_type=_coerce_bc(bc_code),
                    is_open=True,
                )
            )

        # Land boundary block.
        no_section = n_open_segs == 0 and cursor.at_end()
        n_land_segs = 0
        if not no_section:
            n_land_segs_line = cursor.next_line("'NBOU' land-segment count")
            n_land_segs = _parse_count(n_land_segs_line.split()[0], cursor, "integer NBOU")
            if n_land_segs or not cursor.at_end():
                cursor.next_line("'NVEL' total land-boundary node count")
        # (IBTYPE, line number) of rows whose extra columns cannot be read.
        unreadable: list[tuple[int, int]] = []

        for _ in range(n_land_segs):
            seg_line = cursor.next_line("land-segment 'NVELL IBTYPE' line")
            seg_tokens = seg_line.split()
            if len(seg_tokens) < 2:
                raise cursor.fail(
                    "land-segment 'NVELL IBTYPE' (2 ints)", seg_line
                )
            n_seg_nodes = _parse_count(
                seg_tokens[0], cursor, "integer land-segment node count"
            )
            bc_code = _parse_int(seg_tokens[1], cursor, "integer IBTYPE")
            ids = _room((n_seg_nodes,), np.int64, cursor, "boundary nodes")
            columns = _LAND_COLUMNS.get(bc_code)
            extra: list[list[float]] = []
            for j in range(n_seg_nodes):
                tok = cursor.next_line(
                    f"land-segment node {j + 1} of {n_seg_nodes}"
                ).split()
                if not tok:
                    raise cursor.fail("land-segment node id", "")
                one_based = _parse_int(
                    tok[0], cursor, "integer node id"
                )
                if not (1 <= one_based <= n_nodes):
                    raise cursor.fail(
                        f"node id in [1, {n_nodes}]", tok[0]
                    )
                ids[j] = one_based - 1
                if columns is not None:
                    values = _parse_land_columns(tok[1:], columns, n_nodes, cursor)
                    if values is None:
                        unreadable.append((bc_code, cursor.line_no))
                    else:
                        extra.append(values)
            fields: dict[str, np.ndarray] = {}
            if columns is not None and 0 < n_seg_nodes == len(extra):
                fields = _land_fields(extra, columns)
            boundaries.append(
                BoundarySegment(
                    node_ids=ids,
                    bc_type=_coerce_bc(bc_code),
                    is_open=False,
                    **fields,
                )
            )

        if unreadable:
            codes = ", ".join(str(code) for code in sorted({code for code, _ in unreadable}))
            rows = "1 row" if len(unreadable) == 1 else f"{len(unreadable)} rows"
            warnings.warn(
                f"read_fort14 found {rows} of weir, pipe or periodic boundaries (IBTYPE {codes}) "
                f"with missing or unreadable columns, the first at line {unreadable[0][1]}. The "
                "segments concerned keep their node ids only, without paired nodes, heights and "
                "coefficients, and a file written from this mesh does not contain them.",
                UserWarning,
                stacklevel=2,
            )

        if renumbered is not None:
            repeated = " Some ids occur more than once." if len(set(element_ids)) < n_elements else ""
            _warn_caller(
                f"read_fort14: the element ids are not 1 to {n_elements} (line {renumbered[0]} has the id "
                f"{renumbered[1]}).{repeated} The mesh numbers its elements in the order of the file."
            )
        if no_section:
            end = "without a boundary section" if ends_after_elements else "before its land boundaries"
            boundaries = _boundaries_from_edges(nodes, elements, end, handle.getvalue()[-1:].isspace())

        # Bathymetry: only return when at least one node carries non-zero
        # depth — pure-zero columns are common in synthetic test meshes
        # and we don't want to round-trip a meaningless column.
        bathy_out = bathymetry if np.any(bathymetry != 0.0) else None

        return Mesh(
            nodes=nodes,
            elements=elements,
            boundaries=tuple(boundaries),
            bathymetry=bathy_out,
            quality=None,
            title=title,
        )
    finally:
        handle.close()


def _boundaries_from_edges(
    nodes: np.ndarray, elements: np.ndarray, end: str, complete: bool
) -> list[BoundarySegment]:
    """The boundaries of a mesh whose file ends too early, and a warning that says so."""
    segments: tuple[BoundarySegment, ...] = ()
    found = "The mesh has no boundaries."
    try:
        segments = mesh_boundaries(nodes, elements)
    except ValueError as err:
        found = f"The mesh has no boundaries, because its edges do not give any: {err}."
    if segments:
        islands = sum(seg.bc_type == BoundaryType.ISLAND_FREE_SLIP for seg in segments)
        found = (
            f"The boundaries come from the edges of the mesh: {len(segments) - islands} outer coast(s) "
            f"and {islands} island(s). Set the open boundary yourself if the model needs one."
        )
    cut = "" if complete else " Its last line has no line end: if the file was cut off, the last number may be wrong."
    _warn_caller(f"read_fort14: the file ends {end}. {found}{cut}")
    return list(segments)


def _parse_land_columns(
    tokens: list[str], columns: _LandColumns, n_nodes: int, cursor: _Cursor
) -> list[float] | None:
    """The numbers behind the node id of a land row, ``None`` if one is missing or unreadable.

    A paired node comes first and is returned 0-based.
    """
    n_values = 0 if columns.n_coeffs is None else 1 + columns.n_coeffs
    if len(tokens) < columns.paired + n_values:
        return None
    values: list[float] = []
    try:
        if columns.paired:
            # Whole numbers only: if the paired node is missing, a height such as 2.0 stands here.
            back_node = int(tokens[0])
            if not 1 <= back_node <= n_nodes:
                return None
            values.append(back_node - 1)
        for token in tokens[columns.paired : columns.paired + n_values]:
            values.append(_parse_float(token, cursor, "height or coefficient"))
    except ValueError:
        return None
    return values if np.isfinite(values).all() else None


def _land_fields(rows: list[list[float]], columns: _LandColumns) -> dict[str, np.ndarray]:
    """The :class:`BoundarySegment` fields for the rows of one segment."""
    table = np.array(rows, dtype=np.float64)
    fields: dict[str, np.ndarray] = {}
    if columns.paired:
        fields["back_nodes"] = table[:, 0].astype(np.int64)
        table = table[:, 1:]
    if columns.n_coeffs is not None:
        fields["heights"] = table[:, 0].copy()
        fields["coeffs"] = table[:, 1:].copy()
    return fields


def _land_rows(seg: BoundarySegment) -> Iterator[str]:
    """The fort.14 rows of a land segment, one per node."""
    for j, nid in enumerate(seg.node_ids):
        row = [str(int(nid) + 1)]
        if seg.back_nodes is not None:
            row.append(str(int(seg.back_nodes[j]) + 1))
        if seg.heights is not None and seg.coeffs is not None:
            # repr gives the shortest text that reads back as the same number.
            row += [repr(float(v)) for v in (seg.heights[j], *seg.coeffs[j])]
        yield " ".join(row)


def _coerce_bc(code: int) -> "BoundaryType | int":
    """Return :class:`BoundaryType` if mapped, else the raw int."""
    try:
        return BoundaryType(code)
    except ValueError:
        return int(code)


# ---------------------------------------------------------------------------
# Writer
# ---------------------------------------------------------------------------


def write_fort14(
    mesh: Mesh,
    path: "str | os.PathLike[str] | TextIO",
    *,
    precision: int = 10,
) -> None:
    """Serialize ``mesh`` to ADCIRC v55 fort.14 format.

    Applies 0-based → 1-based index conversion and elevation → depth sign
    flip. Coordinates are emitted with ``precision`` decimal places.

    Weirs, pipes and periodic boundaries are written with their paired nodes,
    heights and coefficients, at full precision. NVEL counts the paired nodes
    of weirs and pipes as well, but not those of periodic boundaries (IBTYPE
    94). A segment that has such a code but no such data is written with its
    node ids only, and NVEL counts those; ADCIRC expects the missing columns.

    Parameters
    ----------
    mesh : Mesh
        Triangulation to serialize. Node coordinates, element connectivity,
        optional bathymetry, and boundary segments are all written.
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
        If ``mesh.bathymetry`` is not set. The file then has depth 0 at every
        node, which a tide model accepts as it is. Also if a depth is NaN or
        infinite; it is written as it is.
    """
    if precision < 1:
        raise ValueError(f"precision must be ≥ 1, got {precision}")

    _check_node_ids(mesh, "write_fort14")
    if mesh.bathymetry is None:
        _warn_caller(
            "write_fort14: Mesh.bathymetry is not set, so the file has depth 0 at every node. "
            "Set it (elevation, positive up) before a model run."
        )
    _warn_missing_depth(mesh.bathymetry, "write_fort14")
    open_segs = [s for s in mesh.boundaries if s.is_open]
    land_segs = [s for s in mesh.boundaries if not s.is_open]
    bathy = (
        mesh.bathymetry
        if mesh.bathymetry is not None
        else np.zeros(mesh.n_nodes, dtype=np.float64)
    )

    coord_fmt = f"{{:d}} {{:.{precision}f}} {{:.{precision}f}} {{:.{precision}f}}"
    # Open-mode writer
    if hasattr(path, "write"):
        out = path
        close = False
    else:
        out = open(os.fspath(path), "w", encoding="utf-8")
        close = True

    try:
        # The title is one record; a line break in it would shift every line.
        out.write(" ".join(mesh.title.splitlines()) + "\n")
        out.write(f"{mesh.n_elements} {mesh.n_nodes}\n")
        for i in range(mesh.n_nodes):
            out.write(
                coord_fmt.format(
                    i + 1,
                    float(mesh.nodes[i, 0]),
                    float(mesh.nodes[i, 1]),
                    -float(bathy[i]),  # elevation → depth
                )
                + "\n"
            )
        for i in range(mesh.n_elements):
            n0, n1, n2 = mesh.elements[i]
            out.write(
                f"{i + 1} 3 {int(n0) + 1} {int(n1) + 1} {int(n2) + 1}\n"
            )

        n_open_nodes = sum(int(s.node_ids.size) for s in open_segs)
        out.write(f"{len(open_segs)}\n")
        out.write(f"{n_open_nodes}\n")
        for seg in open_segs:
            bc_code = int(seg.bc_type)
            out.write(f"{seg.node_ids.size} {bc_code}\n")
            for nid in seg.node_ids:
                out.write(f"{int(nid) + 1}\n")

        n_land_nodes = sum(int(s.node_ids.size) for s in land_segs)
        n_land_nodes += sum(
            int(s.back_nodes.size)
            for s in land_segs
            if s.back_nodes is not None and int(s.bc_type) in _PAIRS_IN_NVEL
        )
        out.write(f"{len(land_segs)}\n")
        out.write(f"{n_land_nodes}\n")
        for seg in land_segs:
            bc_code = int(seg.bc_type)
            out.write(f"{seg.node_ids.size} {bc_code}\n")
            out.write("".join(f"{row}\n" for row in _land_rows(seg)))
    finally:
        if close:
            out.close()
    maybe_log_share_hint()
