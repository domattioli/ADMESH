"""Mesh files are ASCII numbers around free text in an unknown encoding.

Titles and comments often come from Windows or Fortran tools in Latin-1 or
cp1252. They must not stop a read, whichever way the file is handed over.
"""

from __future__ import annotations

import hashlib
import io

import numpy as np
import pytest

import admesh
from admesh import GmshParseError, Mesh, read_fort14, read_msh, write_fort14, write_msh


def _mesh(title: str = "") -> Mesh:
    return Mesh(
        nodes=np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]]),
        elements=np.array([[0, 1, 2]], dtype=np.int64),
        title=title,
    )


def _fort14_text(title: str) -> str:
    buf = io.StringIO()
    write_fort14(_mesh("TITLE"), buf)
    return buf.getvalue().replace("TITLE", title)


def _from_path(data: bytes, tmp_path):
    path = tmp_path / "mesh.14"
    path.write_bytes(data)
    return path


_SOURCES = {"path": _from_path, "binary stream": lambda data, _: io.BytesIO(data)}


@pytest.mark.parametrize("source", _SOURCES)
@pytest.mark.parametrize("encoding", ["utf-8", "latin-1"])
def test_fort14_title_encodings(tmp_path, source, encoding) -> None:
    data = _fort14_text("Île de Ré, 5 m²").encode(encoding)
    got = read_fort14(_SOURCES[source](data, tmp_path))
    assert got.title == "Île de Ré, 5 m²"
    assert _mesh().equals(got)


@pytest.mark.parametrize("source", _SOURCES)
@pytest.mark.parametrize("byte", [b"\x0b", b"\x0c", b"\x1c", b"\x85"])
def test_only_line_ends_split_lines(tmp_path, source, byte) -> None:
    """``str.splitlines`` also breaks on these; in cp1252, 0x85 is an ellipsis."""
    data = _fort14_text("a@b").encode().replace(b"@", byte)
    got = read_fort14(_SOURCES[source](data, tmp_path))
    assert got.title == "a" + byte.decode("latin-1") + "b"
    assert _mesh().equals(got)


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_text_stream_line_ends(newline) -> None:
    text = _fort14_text("t").replace("\n", newline)
    assert _mesh().equals(read_fort14(io.StringIO(text, newline="")))


def test_byte_order_mark_is_not_part_of_the_title(tmp_path) -> None:
    data = b"\xef\xbb\xbf" + _fort14_text("t").encode()
    assert read_fort14(_from_path(data, tmp_path)).title == "t"


def test_stream_given_by_the_caller_stays_open() -> None:
    stream = io.StringIO(_fort14_text("t"))
    read_fort14(stream)
    assert not stream.closed


def test_registry_mesh_with_latin1_title(monkeypatch) -> None:
    data = _fort14_text("Île").encode("latin-1")
    sha = hashlib.sha256(data).hexdigest()
    monkeypatch.setattr(
        "admesh._registry_client.fetch_mesh", lambda name: (data, {"sha256": sha})
    )
    domain = admesh.load_domain_from_registry("ile.14")
    assert domain.bbox == (0.0, 0.0, 1.0, 1.0)


@pytest.mark.parametrize("source", _SOURCES)
def test_gmsh_comment_in_latin1(tmp_path, source) -> None:
    buf = io.StringIO()
    write_msh(_mesh(), buf)
    data = "$Comments\nmaillage généré\n$EndComments\n".encode("latin-1") + buf.getvalue().encode()
    assert _mesh().equals(read_msh(_SOURCES[source](data, tmp_path)))


def test_binary_msh_file_is_named_as_binary(tmp_path) -> None:
    data = b"$MeshFormat\n2.2 1 8\n\x01\x00\x00\x00\n$EndMeshFormat\n$Nodes\n1\n\x01\xff\xfe\x80\n"
    with pytest.raises(GmshParseError, match="binary unsupported"):
        read_msh(_from_path(data, tmp_path))
