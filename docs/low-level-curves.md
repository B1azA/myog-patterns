# Low-level curves

`Piece` uses the curve primitives internally. They are exported as well and can
be used directly for custom geometry, analysis or tests. All curve classes share
the same interface:

- `points` - sampled polyline (`numpy` array, shape `(N, 2)`),
- `length` - curve length in mm,
- `kind` - string identifier,
- `info` - dict with type-specific geometry,
- `start_point`, `end_point` - properties returning the first/last sampled point,
- `start_tangent()`, `end_tangent()` - unit travel-direction tangents,
- `locate_by_length(s)` - `(point, unit_tangent)` at arc length `s` from the
  start (analytic for lines and circular arcs, interpolated for sampled curves).

## `Line`

```python
from myog_patterns import Line

line = Line((0, 0), (10, 0))
line.kind            # "line"
line.length          # 10.0
line.start_tangent() # array([1., 0.])
```

Raises `ValueError` when the endpoints coincide.

## `Parabola`

```python
from myog_patterns import Parabola

par = Parabola((0, 0), (100, 0), sag=10)
par.info["sag"]             # 10
par.points[:, 1].min()      # about -10 (positive sag = left of travel = up here)
par.unit_tangents()         # unit tangents at every sampled point
```

`Parabola(p0, p1, sag, tol=0.02)` samples the curve so that the chord error
stays below `tol` mm.

## `Catenary`

```python
from myog_patterns import Catenary

cat = Catenary((0, 0), (300, 0), sag=-12)
cat.info["sag"]   # -12
cat.info["a"]     # solved catenary parameter
cat.length        # slightly longer than 300 mm
```

The parameter `a` is solved numerically so that
`a * (cosh(chord / (2a)) - 1) == abs(sag)`. Same sign convention as
`Parabola`: positive sag bulges to the left of travel.

## `CircularArc`

```python
import math
from myog_patterns import CircularArc

arc = CircularArc(center=(0, 0), radius=10, start_angle=0, sweep=math.pi / 2)
arc.length                # 5 * pi
arc.info["radius"]        # 10.0
arc.info["sweep_deg"]     # 90.0
arc.info["center"]        # (0.0, 0.0)
```

Angles are measured in SVG coordinates: points are
`center + radius * (cos(a), sin(a))` for `a` from `start_angle` to
`start_angle + sweep`. A positive `sweep` increases the polar angle (visually
clockwise in y-down SVG coordinates). `kind` defaults to `"arc"` and can be
overridden with the keyword-only `kind=` and `info=` arguments.

## `TangentArc.fit`

```python
from myog_patterns import TangentArc

arc = TangentArc.fit((0, 0), (30, 30), start_tangent=(1, 0))
arc.kind            # "tangent_arc"
arc.radius          # 30.0
arc.center          # array([ 0., 30.])
arc.info["sweep_deg"]  # 90.0
arc.end_point       # array([30., 30.])
```

Builds the unique circular arc that starts at `p0` in direction `start_tangent`
and passes through `p1`. Raises `ValueError` if `p1` lies on the start tangent
line, if the points coincide, or if the sweep is zero.

## `Biarc.fit`

```python
from myog_patterns import Biarc

curve = Biarc.fit((0, 0), (40, 20), start_tangent=(1, 0), end_tangent=(1, 0), split=0.5)
curve.kind           # "biarc"
curve.components     # [first arc, second arc]
curve.info["radii"]  # (radius1, radius2)
curve.info["sweeps_deg"]  # (sweep1, sweep2)
curve.info["split"]  # 0.5
```

Builds two tangent-continuous arcs from `p0` to `p1` with the given start and
end tangents. The start tangent is matched exactly at `p0`, the end tangent at
`p1`, and the two arcs are tangent to each other at the joint. `split` in
(0, 1) shifts the joint (0.5 = equal chord lengths).

Special cases:

- Equal tangents parallel to the chord: returns a `Line` (degenerate biarc).
- Target behind the start point on the tangent line: raises `ValueError`.
- Endpoints coincide, invalid `split`: raises `ValueError`.

## `SampledCurve` and `trim_curve`

Curves trimmed by rounded corners keep their original shape. Trimmed parabolas
and catenaries become `SampledCurve` objects (`kind` and `info["sag"]` are
preserved, `info["trimmed"] = True`) with stored per-point tangents and the
same `unit_tangents()` / `locate_by_length()` interface. `trim_curve(curve,
start_trim, end_trim, tol=0.02)` in `myog_patterns.curves` trims any curve and
returns `None` when it is completely consumed.

```python
from myog_patterns.curves import trim_curve

par = Parabola((0, 0), (100, 0), sag=10)
trimmed = trim_curve(par, 5, 5)     # SampledCurve, kind="parabola"
trimmed.start_point                 # point 5 mm along the parabola
```

## `as_point` and `edge_letter`

```python
from myog_patterns import as_point, edge_letter

as_point((1, 2))       # array([1., 2.]) - validates shape and finiteness
edge_letter(0)         # "A"
edge_letter(26)        # "AA"
```

## Geometry helpers

`myog_patterns.geometry` contains the vector helpers used by the curve and
offset code (`dot`, `cross`, `norm`, `unit`, `left_normal`, `rotate`,
`wrap_angle`, `signed_angle`, `signed_area`, `polyline_length`,
`line_intersection`, `sample_arc`, `has_self_intersection`, `point_in_polygon`,
`polylines_intersect`).

`myog_patterns.fillets.fit_curve_fillet(curve_in, curve_out, radius, tol=0.02)`
is the numerical fillet solver used for line-curve and curve-curve corners; it
returns `(arc, trim_in, trim_out)` or raises `ValueError` when the radius does
not fit.
