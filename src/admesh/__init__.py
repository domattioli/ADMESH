"""ADMESH — Python port of QuADMesh-MATLAB/01_ADMESH_Library.

Source commit pin: 19b2eb9f078a648daec3fd40d5d4c6e072f467ac
"""

from admesh._numba_cache import ensure_numba_cache as _ensure_numba_cache

_ensure_numba_cache()  # before any module that compiles with Numba

from admesh import domains as domains  # noqa: F401  (registers admesh.domains)
from admesh.api import (
    BoundarySegment,
    Domain,
    Mesh,
    mesh_boundaries,
    triangulate,
)
from admesh.batch import triangulate_batch
from admesh.boundary_types import BoundaryType
from admesh.fort14 import Fort14ParseError, read_fort14, write_fort14
from admesh.gmsh import GmshParseError, read_msh, write_msh
from admesh.loaders import (
    load_domain_from_fort14,
    load_domain_from_json,
    load_domain_from_toml,
)
from admesh._quality_measures import QualityMeasures, quality_measures
from admesh._stages.quality import mesh_quality, right_iso_quality
from admesh.registry import (
    list_available_domains,
    load_domain_from_registry,
    load_domain_with_metadata,
)
from admesh.size_field import SizeFieldFn, compose_size_field
from admesh.valence import (
    BalanceConfig,
    BalanceResult,
    ValenceStats,
    balance_valence_triangles,
    compute_valence,
    get_valence_report,
)

__version__ = "1.3.0"

# Public, semver-guarded API surface for ADMESH 1.x.
#
# Faithful-port stage modules (curvature, medial_axis, distance, distmesh,
# routine, etc.) are NOT listed here -- they are internal by convention. Direct
# imports such as `from admesh._stages.curvature import apply_curvature` continue to
# work but carry no semver guarantee on the inner signature.
__all__ = [
    # --- Mesh + domain primitives ---
    "BoundarySegment",
    "BoundaryType",
    "Domain",
    "Mesh",
    "mesh_boundaries",
    # --- Top-level triangulation entry point ---
    "triangulate",
    "triangulate_batch",
    # --- I/O ---
    "Fort14ParseError",
    "read_fort14",
    "write_fort14",
    "GmshParseError",
    "read_msh",
    "write_msh",
    # --- Size-field composition ---
    "SizeFieldFn",
    "compose_size_field",
    # --- Quality metrics ---
    "QualityMeasures",
    "mesh_quality",
    "quality_measures",
    "right_iso_quality",
    # --- Domain loaders (file + registry) ---
    "load_domain_from_fort14",
    "load_domain_from_json",
    "load_domain_from_toml",
    "load_domain_from_registry",
    "load_domain_with_metadata",
    "list_available_domains",
    # --- Valence balancing (issue #27) ---
    "BalanceConfig",
    "BalanceResult",
    "ValenceStats",
    "balance_valence_triangles",
    "compute_valence",
    "get_valence_report",
]
