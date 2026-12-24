# Which boundary code should ADMESH write for the outer coast?

Status: research note, 2026-12-24. No code is changed by this note. Base: `origin/development` at `676dcb2`.

Question: `triangulate()` labels every boundary ring with code 1. ADCIRC documents 1 as an internal (island) boundary. The proposal is to write 0 on the outer coast and 1 on islands. This note checks what the other ADMESH copies write, who reads the files, and what a change would break.

Every claim is marked with its kind of evidence:

- **[source]**: read in source code. Links point to a fixed commit. For repositories outside this one, line numbers are given only where they could be checked.
- **[doc]**: read in a paper or in official documentation.
- **[run]**: measured here, on this branch.
- **[inferred]**: a conclusion from the above, not read anywhere.
- **[second hand]**: reported by someone else and not reproduced.

Terms: a *code* is ADCIRC's `IBTYPE`, the second number on the header line of each land segment. A *ring* is a closed loop of boundary edges. The *outer coast* is the ring around the whole mesh. *Closed* means that the segment lists its first node again as its last node.

## (a) What each copy of ADMESH writes

| Copy | Outer ring | Islands | Open ocean | First node repeated? |
|---|---|---|---|---|
| MATLAB library of 2014 (`src/matlab/`) | **0** | **1** | internal number -1, separate block | yes (see below) |
| Kubatko group, ADMESH+ v3 (2024 and later) | **0** | **1** | internal number -1, separate block | yes (see below) |
| This port, `triangulate()` | **1** | **1** | never written | **no** |
| This port, `description.py` | **1** | **11** | never written | **no** |

The port is the only copy that puts an island code on the coast.

### The original MATLAB ADMESH

- **[source]** `src/matlab/admesh_library/10_Distmesh_2d/createMeshStruct.m` (author Dustin West, last revision 25 April 2014) assigns the codes after meshing:
  - no boundary given by the user: the ring with the largest area gets `MESH.BC(j).num = 0` and `'External Boundary'` (lines 278-284); every other ring gets `MESH.BC(j).num = 1` and `'Internal Boundary'` (lines 298-301);
  - boundaries given by the user: a segment nearest to the outer polygon gets 0 (lines 184-190), a closed segment nearest to another polygon gets 1 (lines 209-217), open ocean strings carry -1 (lines 51-62).
  - It closes the external ring on purpose: "If boundary is original closed, add end point" (lines 197-198). Islands are closed in the same way (line 220). In the branch without user boundaries the ring is taken as the polygon list gives it; whether that list is closed was not checked.
- **[source]** `ADmeshRoutine.m` groups the codes as `[0 2 10 12 20 22 30]` for external and `[1 11 21]` for internal (lines 369 and 379).
- **[source]** This function was not ported. `src/admesh/_stages/distmesh.py:9` lists it among the parts that are left out. The code 1 on every ring is therefore a choice of the Python layer (`src/admesh/api.py:445` and `:544`), not something inherited from MATLAB.
- **[source]** `src/matlab/` holds no function that writes a fort.14 file. The writer is in the graphical program, which is not in this repository.
- The repository of the first author, [coltonjconroy/ADMESH](https://github.com/coltonjconroy/ADMESH), has four files. `libraries.zip` holds `createMeshStruct.p` and `save mesh file/SaveMesh14File.p` (dated 9 September 2014). These are compiled MATLAB files, so their text could not be read. **[inferred]** They write the same codes: the source file of the same name in `src/matlab/` dates from April 2014, and ADMESH+ v3 still has the same logic.
- **[doc]** The 2012 paper (`docs/papers/Conroy-2012-ADMESH.pdf`) says nothing about boundary codes or fort.14. A text search finds "island" as geometry only, and no "fort.14", "ADCIRC" or "mainland".

### The current version of the Kubatko group: ADMESH+ v3

The authors are Younghun Kang and Ethan Kubatko (`docs/upstream/ADMESH-PLUS-V3-GMESH-EVALUATION.md`, issue 186). No source read here says who is a student. Source read at commit [`1d1f0f7`](https://github.com/OSU-CHIL/ADMESH/tree/1d1f0f7aff84a51918629b3b3f0e9444458babfe).

- **[source]** [`createMeshStruct.m`](https://github.com/OSU-CHIL/ADMESH/blob/1d1f0f7aff84a51918629b3b3f0e9444458babfe/libraries/admesh%20library/10_Distmesh_2d/createMeshStruct.m) has the same rule as in 2014. The field is now called `MESH.Constraints(...)`. External is `num = 0`, internal is `num = 1`, and the closed external ring keeps its repeated end point.
- **[source]** [`SaveMesh14File.m`](https://github.com/OSU-CHIL/ADMESH/blob/1d1f0f7aff84a51918629b3b3f0e9444458babfe/libraries/gui%20library/save%20mesh%20file/SaveMesh14File.m) writes that number unchanged. The branch `if ibtype == 0 % external boundary` writes "Number of nodes for land boundary". The branch `elseif ibtype == 1` writes "Number of nodes for island boundary". Segments with -1 go into the open boundary block.
- **[source]** [`Read14File.m`](https://github.com/OSU-CHIL/ADMESH/blob/1d1f0f7aff84a51918629b3b3f0e9444458babfe/libraries/gui%20library/open%20file/Read14File.m) reads `case {0, 2, 10, 12, 20, 22, 30} % External` as the outline and `case {1, 11, 21 } % Internal` as holes. Section (b) shows what this does to a file from this port.

### This Python port

**[run]** A 10 by 10 square with one square island, meshed with `h_max=1`, written and read back on this branch:

| Path | Codes written (outer, island) | Closed? | Where |
|---|---|---|---|
| `triangulate()` from a JSON polygon | 1, 1 | no | `api.py:1521`, `api.py:544` |
| `triangulate()` from a fort.14 file | 1, 1 | no | same; the codes of the source file are not used |
| `Domain.from_mesh()` then `triangulate()` | 1, 1 | no | `api.py:317` derives new segments, so codes 0 and 21 in the source mesh are lost |
| Registry name then `triangulate()` | 1, 1 **[source]** | no | `registry.py:51` calls `Domain.from_mesh` |
| `description.mesh_from_description()` | 1, 11 **[source]** | no | `description.py:532-537`, asserted in `tests/test_description.py:97` and `:113` |
| `read_msh()` then `to_fort14()` | whatever the labels say: `mainland` 1, `island` 11, `mainland_flux` 20, `bc0` 0, `bc21` 21 | as in the file | `gmsh.py:56-67`, `gmsh.py:122-136` |
| `read_fort14()` then `to_fort14()` | unchanged | unchanged | `fort14.py:302`, `fort14.py:442` |
| Browser app | 1, 1 **[source]** | no | `web/worker.js:92-94` calls `triangulate` and `to_fort14`; `docs/DOMAIN_IO.md:34` documents "every boundary has code 1 ... islands included" |
| Segments declared by the caller in `Domain.bc_segments` | as declared | as declared | `api.py:1493-1509` |

No path writes an open boundary unless the caller declares one.

Two facts on this page matter later:

1. **[run]** The port does not repeat the first node at the end of a ring. The 40-node outer ring is written as 40 lines, and the last edge is only implied.
2. **[source]** The port calls code 1 `MAINLAND` and gives code 0 the name `OPEN` (`src/admesh/boundary_types.py:31-35` and `:51-54`). ADCIRC's documentation says the opposite for land segments: 0 is the mainland and 1 is an island.
