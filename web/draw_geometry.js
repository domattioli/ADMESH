/* Geometry, validation and JSON output for the "Draw a domain" panel.
   No DOM use: the browser loads this file as a script, Node loads it with
   require() for the tests.

   A drawing is an immutable object {rings: [{points: [[x, y], ...], closed}]}.
   rings[0] is the outer boundary and always exists; the other rings are
   islands (holes). Points are stored in grid squares, with x to the right and
   y up, so the scale can change without touching the drawing. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.DrawGeometry = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const COLUMNS = 20;
  const ROWS = 12;
  /* Shapes closer than this fraction of the drawing's diagonal count as touching. */
  const TOUCH = 1e-6;

  /* ---- drawing model ---- */
  function newDrawing() {
    return { rings: [{ points: [], closed: false }] };
  }

  function replaceRing(drawing, index, ring) {
    return { rings: drawing.rings.map((r, i) => (i === index ? ring : r)) };
  }

  /* Index of the ring that takes the next point, or -1 when every ring is closed. */
  function openRing(drawing) {
    return drawing.rings.findIndex((r) => !r.closed);
  }

  function same(p, q) { return p[0] === q[0] && p[1] === q[1]; }

  /* Append to the open ring, or start an island when every ring is closed.
     Returns the drawing unchanged when the ring already has that point. */
  function addPoint(drawing, point) {
    const index = openRing(drawing);
    if (index === -1) return { rings: [...drawing.rings, { points: [point], closed: false }] };
    const ring = drawing.rings[index];
    if (ring.points.some((p) => same(p, point))) return drawing;
    return replaceRing(drawing, index, { points: [...ring.points, point], closed: false });
  }

  function canClose(drawing) {
    const index = openRing(drawing);
    return index !== -1 && drawing.rings[index].points.length >= 3;
  }

  function closeRing(drawing) {
    if (!canClose(drawing)) return drawing;
    const index = openRing(drawing);
    return replaceRing(drawing, index, { points: drawing.rings[index].points, closed: true });
  }

  function movePoint(drawing, ringIndex, pointIndex, point) {
    const ring = drawing.rings[ringIndex];
    const points = ring.points.map((p, i) => (i === pointIndex ? point : p));
    return replaceRing(drawing, ringIndex, { points, closed: ring.closed });
  }

  /* A closed ring that drops below 3 points opens again. An island with no
     points is removed; the outer boundary stays, empty. */
  function deletePoint(drawing, ringIndex, pointIndex) {
    const ring = drawing.rings[ringIndex];
    const points = ring.points.filter((_, i) => i !== pointIndex);
    if (points.length === 0 && ringIndex > 0) {
      return { rings: drawing.rings.filter((_, i) => i !== ringIndex) };
    }
    return replaceRing(drawing, ringIndex, { points, closed: ring.closed && points.length >= 3 });
  }

  /* Nearest point within radius (grid squares) as {ring, index}, or null. */
  function hitTest(drawing, at, radius) {
    let best = null, bestDistance = radius;
    drawing.rings.forEach((ring, r) => ring.points.forEach((p, i) => {
      const d = Math.hypot(p[0] - at[0], p[1] - at[1]);
      if (d <= bestDistance) { best = { ring: r, index: i }; bestDistance = d; }
    }));
    return best;
  }

  /* Keep a pointer position inside the drawing area, on the grid when asked. */
  function place(at, snap) {
    const fit = (v, max) => {
      const step = snap ? 1 : 0.01;
      return Number(Math.min(max, Math.max(0, Math.round(v / step) * step)).toFixed(2));
    };
    return [fit(at[0], COLUMNS), fit(at[1], ROWS)];
  }

  /* ---- geometry ---- */
  function cross(a, b, c) {
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
  }

  function pointToSide(p, side) {
    const [a, b] = side;
    const dx = b[0] - a[0], dy = b[1] - a[1];
    const length2 = dx * dx + dy * dy;
    const t = length2 === 0 ? 0 : Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2));
    return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
  }

  function sideDistance(s, t) {
    const crosses = cross(s[0], s[1], t[0]) * cross(s[0], s[1], t[1]) < 0 &&
      cross(t[0], t[1], s[0]) * cross(t[0], t[1], s[1]) < 0;
    if (crosses) return 0;
    return Math.min(pointToSide(s[0], t), pointToSide(s[1], t), pointToSide(t[0], s), pointToSide(t[1], s));
  }

  /* Sides of a ring; side i starts at point i. An open ring has no closing side. */
  function sidesOf(ring) {
    const n = ring.points.length;
    const count = ring.closed ? n : n - 1;
    return Array.from({ length: Math.max(0, count) }, (_, i) => [ring.points[i], ring.points[(i + 1) % n]]);
  }

  function signedArea(points) {
    return points.reduce((sum, p, i) => {
      const q = points[(i + 1) % points.length];
      return sum + p[0] * q[1] - q[0] * p[1];
    }, 0) / 2;
  }

  function insideRing(p, points) {
    let inside = false;
    points.forEach((a, i) => {
      const b = points[(i + 1) % points.length];
      if ((a[1] > p[1]) !== (b[1] > p[1]) &&
          p[0] < ((b[0] - a[0]) * (p[1] - a[1])) / (b[1] - a[1]) + a[0]) inside = !inside;
    });
    return inside;
  }

  /* ---- validation ---- */
  function ringName(index) { return index === 0 ? "the outer boundary" : "island " + index; }
  function capital(text) { return text[0].toUpperCase() + text.slice(1); }

  function selfProblem(ring, index, tolerance) {
    const sides = sidesOf(ring);
    const n = ring.points.length;
    const name = ringName(index);
    const side = (i) => (i + 1) + " to " + (((i + 1) % n) + 1);
    for (let i = 0; i < sides.length; i++) {
      const [a, b] = sides[i];
      if (Math.hypot(a[0] - b[0], a[1] - b[1]) <= tolerance) {
        return {
          message: "Points " + (i + 1) + " and " + (((i + 1) % n) + 1) + " of " + name +
            " are in the same place. Move or delete one of them.",
          sides: [[index, i]],
        };
      }
    }
    for (let i = 0; i < sides.length; i++) {
      for (let j = i + 1; j < sides.length; j++) {
        const follows = j === i + 1;
        const precedes = ring.closed && i === 0 && j === n - 1;
        let bad;
        if (follows || precedes) {
          /* Neighbouring sides share a point, so only a fold back counts. */
          const [first, second] = follows ? [sides[i], sides[j]] : [sides[j], sides[i]];
          bad = pointToSide(first[0], second) <= tolerance || pointToSide(second[1], first) <= tolerance;
        } else {
          bad = sideDistance(sides[i], sides[j]) <= tolerance;
        }
        if (bad) {
          return {
            message: capital(name) + " crosses or touches itself: the side from point " + side(i) +
              " and the side from point " + side(j) + ". Move or delete one of these points.",
            sides: [[index, i], [index, j]],
          };
        }
      }
    }
    return null;
  }

  function touchingSides(ringA, a, ringB, b, tolerance) {
    const sidesB = sidesOf(ringB);
    const found = [];
    sidesOf(ringA).forEach((s, i) => sidesB.forEach((t, j) => {
      if (sideDistance(s, t) <= tolerance) found.push([a, i], [b, j]);
    }));
    return found;
  }

  /* Problems in plain words as [{message, sides, unfinished}], empty when the
     drawing can be meshed. "sides" lists the [ring, side] pairs at fault and
     "unfinished" marks a shape that only needs more points or closing. */
  function validate(drawing) {
    const { rings } = drawing;
    const outer = rings[0];
    const problems = [];
    const all = rings.flatMap((r) => r.points);
    if (all.length === 0) {
      return [{ message: "Draw the outer boundary first.", sides: [], unfinished: true }];
    }
    const span = (axis) => {
      const values = all.map((p) => p[axis]);
      return Math.max(...values) - Math.min(...values);
    };
    const tolerance = TOUCH * Math.hypot(span(0), span(1));

    const sound = rings.map((ring, index) => {
      const problem = selfProblem(ring, index, tolerance);
      if (problem) problems.push({ ...problem, unfinished: false });
      return !problem;
    });
    const outerSound = sound[0] && outer.closed;
    rings.forEach((island, k) => {
      if (k === 0 || !outerSound || !sound[k]) return;
      const touching = touchingSides(outer, 0, island, k, tolerance);
      if (touching.length > 0) {
        problems.push({
          message: "Island " + k + " touches or crosses the outer boundary. Move it inside.",
          sides: touching, unfinished: false,
        });
      } else if (!insideRing(island.points[0], outer.points)) {
        problems.push({
          message: "Island " + k + " is outside the outer boundary. Move it inside or delete it.",
          sides: sidesOf(island).map((_, i) => [k, i]), unfinished: false,
        });
      }
      for (let m = 1; m < k; m++) {
        if (!sound[m]) continue;
        const other = rings[m];
        const shared = touchingSides(other, m, island, k, tolerance);
        const nested = shared.length === 0 && (
          (other.closed && insideRing(island.points[0], other.points)) ||
          (island.closed && insideRing(other.points[0], island.points)));
        if (shared.length > 0 || nested) {
          problems.push({
            message: "Islands " + m + " and " + k + (nested ? " are one inside the other" : " touch or overlap") +
              ". Move them apart or delete one.",
            sides: nested ? sidesOf(island).map((_, i) => [k, i]) : shared, unfinished: false,
          });
        }
      }
    });

    rings.forEach((ring, index) => {
      if (ring.closed) return;
      const n = ring.points.length;
      const message = n < 3
        ? capital(ringName(index)) + " needs at least 3 points. It has " + n + "."
        : capital(ringName(index)) + " is not closed. Select its first point or press Close shape.";
      problems.push({ message, sides: [], unfinished: true });
    });
    return problems;
  }

  /* ---- output ---- */
  /* Drop the rounding noise of the unit conversion, keep typed values exact. */
  function toUnits(value, unitsPerSquare) {
    return Number((value * unitsPerSquare).toPrecision(12));
  }

  /* Rings in real units: the outer boundary counter-clockwise, islands clockwise,
     so the direction a shape was drawn in does not change the mesh. */
  function toRings(drawing, unitsPerSquare) {
    return drawing.rings.map((ring, index) => {
      const points = ring.points.map((p) => p.map((v) => toUnits(v, unitsPerSquare)));
      return (signedArea(points) > 0) === (index === 0) ? points : points.reverse();
    });
  }

  /* The JSON polygon format that admesh.load_domain_from_json reads. The loader
     works out the bounding box, so a hand-edited file cannot carry a stale one. */
  function toDomainJson(drawing, unitsPerSquare, name) {
    const rings = toRings(drawing, unitsPerSquare).map((r) => "    " + JSON.stringify(r));
    return "{\n  \"name\": " + JSON.stringify(name) + ",\n  \"rings\": [\n" + rings.join(",\n") + "\n  ]\n}\n";
  }

  return {
    COLUMNS, ROWS, newDrawing, openRing, addPoint, canClose, closeRing, movePoint, deletePoint,
    hitTest, place, sidesOf, signedArea, validate, toUnits, toRings, toDomainJson,
  };
});
