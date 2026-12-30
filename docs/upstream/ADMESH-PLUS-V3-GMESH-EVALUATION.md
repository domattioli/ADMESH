# ADMESH+ v3 and GMesh: lines inside the mesh are the technique to adopt next

Tracking issue: [#186](https://github.com/domattioli/ADMESH/issues/186). This note gives a per-technique verdict for two newer mesh generators: **adopt** (additive layer, new spec), **benchmark-only**, or **decline** (with reason). It changes no code.

**Update, 2026-12-30.** The maintainer asked for a look at the public ADMESH+ source (`OSU-CHIL/ADMESH`, commit `1d1f0f7`). It answers most questions that this note had left open; see [What the source shows](#what-the-source-shows). The verdicts below include it. The two articles could not be read in that session, and neither could the GMesh one, so T6 and T7 are unchanged.

The technique to adopt next is lines inside the mesh: edges along a channel, with nodes spaced by curvature (T2 and T3). ADMESH can already force edges into a triangulation, so this no longer waits for new machinery. T4 is available as an option. Channel extraction (T1) stays outside the package.

## Constitution Principle I binds every verdict

This repository is a faithful port of the 2012 ADMESH library (`01_ADMESH_Library`). The 13 locked stage modules under `src/admesh/_stages/` must stay numerically identical to the MATLAB reference. No verdict here touches them.

Every "adopt" verdict lands in the additive Pythonic layer (`api.py`, `size_field.py`, `loaders.py`, a new module, …). Each one gets its own spec. None lands inside `_stages/`.

## Summary of verdicts

| # | Technique | Source | Verdict | Where it would land |
|---|-----------|--------|---------|---------------------|
| T1 | 1D constraint identification from DEM or shoreline | ADMESH+ v3 | decline for the package; read lines that other tools extract | `Domain.constraints` input only |
| T2 | Grid-point distribution along constraints | ADMESH+ v3 | adopt, with T3, under one spec | additive 1D point-placement routine |
| T3 | Constraint → 2D size-function integration | ADMESH+ v3 | adopt as one more `min` term | `size_field.py` |
| T4 | Revised medial-axis computation | ADMESH+ v3 | available as an option (`medial_method="vdt"`, #200) | `medial_vdt.py`; the 2012 method stays the default |
| T5 | GUI (`ADMESH.mlapp`) | ADMESH+ v3 | decline (package); UI reference only | n/a, playground reference |
| T6 | Voronoi connectivity-preserving cells | GMesh | decline as core; I/O-bridge at most | speculative I/O bridge only |
| T7 | Variable local refinement controls | GMesh | benchmark-only | expressiveness comparison vs `h_*`/octree |

## Recommended next steps

1. Open one spec for lines inside the mesh: `Domain.constraints`, node placement along each line (T2), and a size term near it (T3). `docs/upstream/T1-T2-constraint-edge-data-model.md` has the data model.
2. Force the edges from the start. That note deferred this step because no code for it existed. `constrained_triangles` in `src/admesh/_cdt.py` now does it for the boundary rings.
3. Any PR that ports a Kang & Kubatko (2024) technique adds `Kang, Younghun` to `CITATION.cff` in the same commit (see [Author credit](#author-credit)).

## Sources

Two branches of ADMESH descend from Conroy, Kubatko & West (2012), "ADMESH: An advanced, automatic unstructured mesh generator for shallow water models" (*Ocean Dynamics* 62, 1503–1517). This repository ports that 2012 library.

The original group's current MATLAB line is **ADMESH+ v3**, latest release v3.1 (2026-03-03) (software archived by Younghun Kang; GPL-3.0; [OSU-CHIL/ADMESH](https://github.com/OSU-CHIL/ADMESH); Zenodo concept DOI [10.5281/zenodo.10009711](https://doi.org/10.5281/zenodo.10009711)). Its methods are published in:

- **ADMESH+ v3**: Kang, Y. & Kubatko, E.J. (2024). "An automatic mesh generator for coupled 1D–2D hydrodynamic models." *Geoscientific Model Development* 17, 1603–1625. [doi:10.5194/gmd-17-1603-2024](https://doi.org/10.5194/gmd-17-1603-2024). The article is open-access. A preprint is at [egusphere-2023-1434](https://egusphere.copernicus.org/preprints/2023/egusphere-2023-1434/).

The second source is a different codebase: a watershed-hydrology mesher. It serves here as an element-paradigm and refinement-controls comparison, not as a port candidate:

- **GMesh**: "GMesh: A Flexible Voronoi-Based Mesh Generator with Local Refinement for Watershed Hydrological Modeling." *Hydrology* 12(10), 255 (2025). [doi:10.3390/hydrology12100255](https://doi.org/10.3390/hydrology12100255). It is open-source Python, built inside the Watershed Modeling Framework (WMF) for the GHOST hydrological model.

## What the source shows

ADMESH+ is GPL-3.0 and ADMESH is not, so no code was copied. This section describes the method in our own words. Whoever implements one of these techniques should work from the article, not from the ADMESH+ code.

**Finding the lines (T1).** There are two separate tools.

- *Land.* The TopoToolbox library fills sinks in a GeoTIFF elevation model and computes flow direction and flow accumulation. Cells above a drainage area that the user chooses form the channels, and only the largest connected network is kept.
- *Water.* This tool starts from shoreline polygons, not from elevation. It computes the medial axis on a grid, prunes it, and estimates the local width as the distance to the shore plus the distance to the axis. Water narrower than a width that the user chooses becomes a line; wider water stays an area. Narrow strips of land between water become barrier lines in the same way. The user sets the grid spacing, smallest area, channel width, pruning limits and shortest line.

**Placing nodes on a line (T2).** The line gets a smoothing spline, which gives its curvature. The target spacing is `1 / (K * curvature)`, limited to `h_min` to `h_max`, with limited growth along the line. When a 2D size field exists, the spacing is read from it instead. Nodes then move along the line by the same force balance as in the 2D solver, with the line ends and shared points fixed. A cleanup step merges nodes closer than a fraction of `h_min`, removes very short edges, and drops lines that cross or almost touch the shore.

**Size field (T3).** Near a line, within `2 * h_min`, the target size is the length of the nearest edges on that line. It joins the other terms by taking the smallest value. This settles the question that this note had left open: `min` is the operator that ADMESH+ uses too, so our `size_field.py` can express it. Lines also count as boundary in the distance function.

**Edges in the mesh.** The lines are constraints of a constrained Delaunay triangulation in every solver round, and their nodes do not move. Late in the solve, free nodes too close to a line are removed.

**Order of work.** The size field is computed once without node positions on the lines, the nodes are placed with it, and the size field is computed again with the line spacing.

## Author credit

The operator noted on #186: *"If we include content from Kang's paper we should consider adding him as a codebase author."*

This rule applies to any **adopt** verdict that ports a Kang & Kubatko (2024) technique into this codebase. The implementing PR must add `Kang, Younghun` to `CITATION.cff` `authors` and to the appropriate `references` entry. It does so in the same commit that lands the technique.

The rule does not apply to benchmark-only or decline verdicts, because no adopted content means no new author.

---

## Source 1: ADMESH+ v3 (Kang & Kubatko 2024)

The paper contributes a pipeline for **1D internal constraints**. These are the channel networks and flood-control topographic features that a coupled 1D–2D shallow-water model needs as mesh-internal edges, not just as a size field.

The paper states four novelties:

1. Identify 1D constraints from a DEM plus land/water delineation.
2. Distribute grid points along those constraints by feature curvature and a user-set minimum spacing.
3. Fold the constraints into the 2D mesh size function.
4. Compute the **medial axis of a polygon** with a new method.

### T1: 1D constraint identification from DEM + land/water delineation

**Verdict: decline for the package. Accept the lines as input.**

Land channels come from TopoToolbox, a separate library, and open Python libraries do the same job. Users can extract the lines there and pass them in. The water tool depends on several settings that a person tunes on screen. It could become a separate project; it is not a mesh generator feature.

The ADMESH+ example meshes stay useful as comparison targets. They are the Middle Bosque River Watershed (183,610 elements) and two Tidal Neches River Watershed variants. Meshes come through Valence, with attribution.

### T2: Grid-point distribution along constraints (curvature + minimum spacing)

**Verdict: adopt, together with T3, under its own spec.**

ADMESH already spaces nodes on the boundary rings by a 1D force balance that follows the size field (`boundary_relax.py`). The same routine can work on an open line with fixed ends. The new parts are lines that share a point, and the cleanup of nodes that end up too close.

### T3: Internal-constraint integration into the 2D mesh size function

**Verdict: adopt as one more `min` term.**

Our size field takes the smallest of its curvature, medial-axis, bathymetry and tide terms (`size_field.py`, `compose_size_field`). ADMESH+ does the same with its line term. The spec should test the width of the zone around a line, because `2 * h_min` is a choice in the ADMESH+ code and not a derived value.

### T4: Revised medial-axis computation

**Verdict: available as an option, not the default.**

`triangulate(..., medial_method="vdt")` uses the method of Kang & Kubatko (2024), written from the article (`src/admesh/medial_vdt.py`). The benchmark in `docs/upstream/T4-medial-axis-benchmark.md` and #200 compares it with the 2012 grid method and the octree method. The locked `_stages/medial_axis.py` is unchanged and stays the default.

### T5: GUI (`ADMESH.mlapp`, MATLAB App Designer)

**Verdict: decline for the package; note as UI reference only.**

A desktop MATLAB GUI is out of scope for a Python library. Keep it as a UI reference for the browser playground work on domattioli.com (spec-023 GitHub-Pages interactive demo), nothing more.

---

## Source 2: GMesh (2025)

GMesh is a watershed-hydrology mesher built in Python inside the Watershed Modeling Framework. It produces **Voronoi polygons** that preserve river-segment and hillslope connectivity for surface–subsurface interaction. It offers variable local refinement targeting named watershed features. It was demonstrated on Iowa's Bear Creek watershed at 10,000–30,000 elements.

### T6: Voronoi polygons preserving river/hillslope connectivity

**Verdict: decline as a core change; benchmark-only / I/O-bridge at most.**

GMesh uses a different element paradigm from ours. This repository generates *triangular* meshes for the shallow-water equations. GMesh generates *Voronoi* control volumes for a finite-volume hydrological model (GHOST).

A Voronoi mesh is the dual of a Delaunay triangulation, so the two are related. Adopting Voronoi-cell output would still be a new output type, not an improvement to the triangulator.

The realistic ceiling is an *I/O bridge or benchmark comparison*, for example emitting the Voronoi dual of an ADMESH triangulation for a hydrological consumer. Even that is speculative demand, not a requested feature.

Decline as a core change. Revisit only if a concrete downstream consumer asks for Voronoi output.

### T7: Variable local refinement targeting named features

**Verdict: benchmark-only, expressiveness comparison against our existing knobs.**

GMesh's local-refinement controls target specific watershed sub-regions to spend resolution where it matters. We already express spatially-variable resolution through `h_min`/`h_max`/`g` and the octree adaptive background grid (`background="octree"`).

The useful exercise is a *comparison of expressiveness*. Can our existing knobs target a named sub-region the way GMesh's refinement controls do? If not, is the gap worth an additive convenience API?

This is a paper-reading and design-note task, not an implementation. Any gap it surfaces would be additive, never a locked-module change.
