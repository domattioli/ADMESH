# Quality metrics

Per-element quality computations.

ADMESH uses its own measure, `mesh_quality`: twice the inradius over the
circumradius. `print(mesh)` calls it "radius ratio". `quality_measures` gives the skew quality and
the scaled Jacobian, which other mesh tools report too. All of them are 1 for an equilateral
triangle, but they differ for other triangles, so compare numbers of the same name only. It returns a
`QualityMeasures`; print that for the summary.

| Triangle | Radius ratio | Skew quality | Scaled Jacobian |
|---|---|---|---|
| Equilateral | 1 | 1 | 1 |
| Right-angled with two equal sides | 0.828 | 0.75 | 0.816 |
| Sides 3, 4, 5 | 0.8 | 0.614 | 0.693 |

## mesh_quality

::: admesh.mesh_quality

## quality_measures

::: admesh.quality_measures

::: admesh.QualityMeasures

## right_iso_quality

::: admesh.right_iso_quality
