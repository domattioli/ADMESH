# Quality metrics

Per-element quality computations.

ADMESH uses its own measure, `mesh_quality`: twice the inradius over the
circumradius. VTK and ParaView give the inverse of it under the name "radius ratio".
`quality_measures` gives the skew quality and the scaled Jacobian, which other mesh tools report
too. All three are 1 for an equilateral triangle and differ for other triangles, so compare numbers
of the same measure only. Print the `QualityMeasures` it returns for a summary.

| Triangle | `mesh_quality` | Skew quality | Scaled Jacobian |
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
