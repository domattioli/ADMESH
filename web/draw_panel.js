/* The "Draw a domain" panel: canvas, pointer and keyboard input, coordinate
   list. Geometry and validation live in draw_geometry.js. */
(function (root) {
  "use strict";

  const G = root.DrawGeometry;
  const $ = (id) => document.getElementById(id);
  const DRAG_START = 4; /* pixels a press may move before it becomes a drag */
  const HIT_RADIUS = { mouse: 10, other: 18 }; /* pixels */

  /* onChange() runs after every change to the drawing or its scale. */
  root.createDrawPanel = function (onChange) {
    const panel = $("draw-panel");
    const canvas = $("draw-canvas");
    const scaleInput = $("draw-scale");
    const snapInput = $("draw-snap");
    const statusLine = $("draw-status");
    const pointerLine = $("draw-pointer");
    const xInput = $("draw-x");
    const yInput = $("draw-y");
    const lists = $("draw-lists");

    let drawing = G.newDrawing();
    let past = []; /* earlier drawings, for Undo */
    let problems = G.validate(drawing);
    let units = Number(scaleInput.value); /* last valid units per grid square */
    let selected = null; /* {ring, index} */
    let pointer = null; /* where the next point would go, in grid squares */
    let press = null; /* the pointer press in progress */
    let view = null; /* grid square size and plot origin, in CSS pixels */
    let paintId = null;

    /* ---- state changes ---- */
    function change(next, keepSelection) {
      if (next === drawing) return;
      past.push(drawing);
      show(next, keepSelection);
    }

    function show(next, keepSelection) {
      drawing = next;
      if (!keepSelection) selected = null;
      problems = G.validate(drawing);
      refresh();
      onChange();
    }

    function undo() {
      if (past.length > 0) show(past.pop());
    }

    function close() { change(G.closeRing(drawing)); }

    function deleteSelected() {
      if (selected) change(G.deletePoint(drawing, selected.ring, selected.index));
    }

    /* ---- text and buttons ---- */
    function format(squares) { return String(G.toUnits(squares, units)); }

    function hint() {
      const index = G.openRing(drawing);
      if (index === -1) {
        return selected
          ? "Point selected. Drag it, press Delete point, or click an empty spot to let go."
          : "Ready to mesh. To add an island, click inside the boundary.";
      }
      const count = drawing.rings[index].points.length;
      const name = index === 0 ? "outer boundary" : "island";
      if (count === 0) return "Click to place the first point of the outer boundary.";
      if (count < 3) return "Click to place the next point of the " + name + ". It needs at least 3.";
      return "Add more points, or click the first point to close the " + name + ".";
    }

    function setText(element, text) {
      if (element.textContent !== text) element.textContent = text;
    }

    function refresh() {
      const wrong = problems.find((p) => !p.unfinished);
      setText(statusLine, wrong ? wrong.message : hint());
      statusLine.classList.toggle("fail", Boolean(wrong));
      $("draw-close").disabled = !G.canClose(drawing);
      $("draw-undo").disabled = past.length === 0;
      $("draw-delete").disabled = selected === null;
      $("draw-clear").disabled = drawing.rings.every((r) => r.points.length === 0);
      $("draw-download").disabled = problems.length > 0;
      setText($("draw-area"), format(G.COLUMNS) + " by " + format(G.ROWS));
      refreshLists();
      redraw();
    }

    /* ---- coordinate list ---- */
    function refreshLists() {
      const shape = drawing.rings.map((r) => r.points.length).join();
      if (lists.dataset.shape !== shape) {
        lists.dataset.shape = shape;
        lists.replaceChildren(...drawing.rings.map(ringTable).filter(Boolean));
      }
      lists.querySelectorAll("input").forEach((input) => {
        const point = drawing.rings[input.dataset.ring].points[input.dataset.index];
        input.value = format(point[input.dataset.axis]);
      });
    }

    function ringTable(ring, r) {
      if (ring.points.length === 0) return null;
      const name = r === 0 ? "Outer boundary" : "Island " + r;
      const table = document.createElement("table");
      table.createCaption().textContent = name;
      const head = table.createTHead().insertRow();
      ["Point", "x", "y", "Delete"].forEach((text) => {
        const cell = document.createElement("th");
        cell.scope = "col";
        cell.textContent = text;
        head.append(cell);
      });
      const body = table.createTBody();
      ring.points.forEach((_, i) => {
        const row = body.insertRow();
        const number = document.createElement("th");
        number.scope = "row";
        number.textContent = String(i + 1);
        row.append(number);
        ["x", "y"].forEach((axis, a) => {
          const input = document.createElement("input");
          input.type = "number";
          input.step = "any";
          input.dataset.ring = r;
          input.dataset.index = i;
          input.dataset.axis = a;
          input.setAttribute("aria-label", name + ", point " + (i + 1) + ", " + axis);
          row.insertCell().append(input);
        });
        const button = document.createElement("button");
        button.type = "button";
        button.className = "secondary";
        button.textContent = "×";
        button.dataset.ring = r;
        button.dataset.index = i;
        button.setAttribute("aria-label", "Delete point " + (i + 1) + " of " + name.toLowerCase());
        row.insertCell().append(button);
      });
      return table;
    }

    /* Read a typed coordinate as grid squares, or explain what is wrong. */
    function readCoordinate(input, axis) {
      const value = input.value.trim() === "" ? NaN : Number(input.value);
      const max = axis === 0 ? G.COLUMNS : G.ROWS;
      const squares = value / units;
      /* Division can overshoot the edge by one rounding step. */
      if (!(squares >= 0 && squares <= max * (1 + 1e-12))) {
        const error = new Error((axis === 0 ? "x" : "y") + " must be a number from 0 to " + format(max) +
          ". To reach farther, raise the units per grid square first.");
        throw Object.assign(error, { input });
      }
      return Math.min(squares, max);
    }

    function reject(message) {
      setText(statusLine, message);
      statusLine.classList.add("fail");
    }

    function addTyped() {
      let point;
      try {
        point = [readCoordinate(xInput, 0), readCoordinate(yInput, 1)];
      } catch (error) {
        reject(error.message);
        error.input.select();
        return;
      }
      const next = G.addPoint(drawing, point);
      if (next === drawing) {
        reject("This shape already has a point there.");
        return;
      }
      change(next);
      xInput.value = "";
      yInput.value = "";
      xInput.focus();
    }

    lists.addEventListener("change", (event) => {
      const { ring, index, axis } = event.target.dataset;
      const r = Number(ring), i = Number(index), a = Number(axis);
      try {
        const point = drawing.rings[r].points[i].slice();
        const typed = readCoordinate(event.target, a);
        if (format(typed) === format(point[a])) return; /* nothing to undo */
        point[a] = typed;
        change(G.movePoint(drawing, r, i, point));
      } catch (error) {
        refreshLists();
        reject(error.message);
      }
    });
    lists.addEventListener("click", (event) => {
      const button = event.target.closest("button");
      if (!button) return;
      const { ring, index } = button.dataset;
      change(G.deletePoint(drawing, Number(ring), Number(index)));
      /* The list was rebuilt, so put the focus on a neighbour of the old button. */
      const left = lists.querySelectorAll('button[data-ring="' + ring + '"]');
      (left[Math.min(Number(index), left.length - 1)] || xInput).focus();
    });
    /* Enter in a panel field must not submit the mesh form. */
    panel.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" || event.target.tagName !== "INPUT") return;
      event.preventDefault();
      if (event.target === xInput || event.target === yInput) addTyped();
      else event.target.dispatchEvent(new Event("change", { bubbles: true }));
    });

    /* ---- pointer input ---- */
    function locate(event) {
      const box = canvas.getBoundingClientRect();
      return [
        (event.clientX - box.left - canvas.clientLeft - view.left) / view.cell,
        G.ROWS - (event.clientY - box.top - canvas.clientTop - view.top) / view.cell,
      ];
    }

    function hitRadius(event) {
      const pixels = event.pointerType === "mouse" ? HIT_RADIUS.mouse : HIT_RADIUS.other;
      /* With snapping on, neighbouring grid points must stay reachable. */
      return (snapInput.checked ? Math.min(pixels, 0.6 * view.cell) : pixels) / view.cell;
    }

    canvas.addEventListener("pointerdown", (event) => {
      if (event.button !== 0 || !event.isPrimary) return;
      canvas.setPointerCapture(event.pointerId);
      const at = locate(event);
      const hit = G.hitTest(drawing, at, hitRadius(event));
      press = { hit, x: event.clientX, y: event.clientY, before: drawing, moved: false };
      setPointer(hit ? null : G.place(at, snapInput.checked));
    });

    canvas.addEventListener("pointermove", (event) => {
      if (!event.isPrimary) return;
      let to = G.place(locate(event), snapInput.checked);
      if (!press) {
        const over = G.hitTest(drawing, locate(event), hitRadius(event));
        canvas.style.cursor = over ? "pointer" : "";
        if (over) to = drawing.rings[over.ring].points[over.index];
      }
      if (press && press.hit) {
        press.moved = press.moved || Math.hypot(event.clientX - press.x, event.clientY - press.y) > DRAG_START;
        if (!press.moved) return;
        selected = press.hit;
        show(G.movePoint(drawing, press.hit.ring, press.hit.index, to), true);
      }
      setPointer(to);
    });

    canvas.addEventListener("pointerup", (event) => {
      if (!press || !event.isPrimary) return;
      const { hit, moved, before } = press;
      press = null;
      if (moved) {
        past.push(before);
        refresh();
      } else if (hit) {
        const closes = G.canClose(drawing) && hit.index === 0 && hit.ring === G.openRing(drawing);
        if (closes) {
          close();
        } else {
          selected = hit;
          refresh();
        }
      } else if (selected && G.openRing(drawing) === -1) {
        selected = null; /* let go of a point without starting an island */
        refresh();
      } else {
        change(G.addPoint(drawing, G.place(locate(event), snapInput.checked)));
      }
      if (event.pointerType !== "mouse") setPointer(null);
    });

    canvas.addEventListener("pointercancel", () => {
      if (press && press.moved) show(press.before);
      press = null;
      setPointer(null);
    });
    canvas.addEventListener("pointerleave", () => { if (!press) setPointer(null); });

    canvas.addEventListener("keydown", (event) => {
      if (event.key === "Delete" || event.key === "Backspace") deleteSelected();
      else if (event.key === "Escape") { selected = null; refresh(); }
      else if (event.key.toLowerCase() === "z" && (event.ctrlKey || event.metaKey)) undo();
      else return;
      event.preventDefault();
    });

    function setPointer(at) {
      pointer = at;
      setText(pointerLine, at ? "x " + format(at[0]) + ", y " + format(at[1]) : "");
      redraw();
    }

    /* ---- painting ---- */
    function redraw() {
      if (paintId === null) paintId = requestAnimationFrame(() => { paintId = null; paint(); });
    }

    function paint() {
      const width = canvas.clientWidth;
      if (panel.hidden || width === 0) return;
      const css = getComputedStyle(document.documentElement);
      const color = (name) => css.getPropertyValue(name).trim();
      const ctx = canvas.getContext("2d");
      const font = "12px " + color("--font-sans");
      const ratio = window.devicePixelRatio || 1;

      ctx.font = font;
      const labelWidth = Math.max(...[0, 5, 10].map((r) => ctx.measureText(format(r)).width));
      const left = Math.ceil(labelWidth) + 14, right = 14, top = 12, bottom = 26;
      const cell = (width - left - right) / G.COLUMNS;
      const height = Math.round(top + G.ROWS * cell + bottom);
      view = { left, top, cell };
      canvas.style.height = height + "px";
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      const px = (p) => [left + p[0] * cell, top + (G.ROWS - p[1]) * cell];
      const line = (a, b) => { ctx.beginPath(); ctx.moveTo(...px(a)); ctx.lineTo(...px(b)); ctx.stroke(); };
      const trace = (points) => points.forEach((p, i) => (i ? ctx.lineTo(...px(p)) : ctx.moveTo(...px(p))));
      const dot = (p, radius) => { ctx.beginPath(); ctx.arc(...px(p), radius, 0, 2 * Math.PI); };

      /* Grid, with a stronger line and a label every 5 squares. */
      ctx.font = font;
      ctx.lineWidth = 1;
      ctx.fillStyle = color("--fg-muted");
      for (const major of [false, true]) {
        ctx.strokeStyle = color(major ? "--border-strong" : "--border");
        for (let c = 0; c <= G.COLUMNS; c++) if ((c % 5 === 0) === major) line([c, 0], [c, G.ROWS]);
        for (let r = 0; r <= G.ROWS; r++) if ((r % 5 === 0) === major) line([0, r], [G.COLUMNS, r]);
      }
      ctx.textBaseline = "top";
      for (let c = 0; c <= G.COLUMNS; c += 5) {
        ctx.textAlign = c === G.COLUMNS ? "right" : "center";
        const [x, y] = px([c, 0]);
        ctx.fillText(format(c), c === G.COLUMNS ? x + right - 2 : x, y + 8);
      }
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      for (let r = 0; r <= G.ROWS; r += 5) {
        const [x, y] = px([0, r]);
        ctx.fillText(format(r), x - 8, y);
      }

      /* Water: the closed outer boundary with the closed islands cut out. */
      const accent = color("--accent"), surface = color("--bg-elevated"), wrong = color("--error");
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      if (drawing.rings[0].closed) {
        ctx.beginPath();
        drawing.rings.filter((r) => r.closed).forEach((r) => { trace(r.points); ctx.closePath(); });
        ctx.globalAlpha = 0.18;
        ctx.fillStyle = accent;
        ctx.fill("evenodd");
        ctx.globalAlpha = 1;
      }

      /* Sides. Those at fault are thicker and dashed as well as red. */
      const faults = new Set(problems.flatMap((p) => p.sides.map(String)));
      drawing.rings.forEach((ring, r) => G.sidesOf(ring).forEach(([a, b], i) => {
        const fault = faults.has(r + "," + i);
        ctx.strokeStyle = fault ? wrong : accent;
        ctx.lineWidth = fault ? 3.5 : 2;
        ctx.setLineDash(fault ? [8, 6] : []);
        line(a, b);
      }));
      ctx.setLineDash([]);

      /* Preview of the next side and point. */
      const openIndex = G.openRing(drawing);
      const open = openIndex === -1 ? null : drawing.rings[openIndex];
      if (pointer && !(press && press.hit)) {
        ctx.strokeStyle = accent;
        ctx.lineWidth = 1.5;
        if (open && open.points.length > 0) {
          ctx.setLineDash([4, 5]);
          line(open.points[open.points.length - 1], pointer);
          ctx.setLineDash([]);
        }
        dot(pointer, 5);
        ctx.stroke();
      }

      /* Points. A ring around the first point shows that it closes the shape. */
      drawing.rings.forEach((ring, r) => ring.points.forEach((p, i) => {
        const chosen = selected && selected.ring === r && selected.index === i;
        dot(p, chosen ? 7 : 5);
        ctx.fillStyle = chosen ? surface : accent;
        ctx.strokeStyle = chosen ? accent : surface;
        ctx.lineWidth = chosen ? 3.5 : 1.5;
        ctx.fill();
        ctx.stroke();
      }));
      if (G.canClose(drawing)) {
        ctx.strokeStyle = accent;
        ctx.lineWidth = 2;
        dot(open.points[0], 10);
        ctx.stroke();
      }
    }

    /* ---- controls ---- */
    scaleInput.addEventListener("input", () => {
      const value = Number(scaleInput.value);
      if (!Number.isFinite(value) || value <= 0) return;
      units = value;
      refresh();
      onChange();
    });
    $("draw-add").addEventListener("click", addTyped);
    $("draw-close").addEventListener("click", close);
    $("draw-undo").addEventListener("click", undo);
    $("draw-delete").addEventListener("click", deleteSelected);
    $("draw-clear").addEventListener("click", () => change(G.newDrawing()));
    window.addEventListener("resize", redraw);

    return {
      redraw,
      refresh,
      /* What stops the drawing from being meshed, or null. */
      problem() {
        if (!(Number(scaleInput.value) > 0)) return "Units per grid square must be a positive number.";
        return problems.length > 0 ? problems[0].message : null;
      },
      json(name) { return G.toDomainJson(drawing, units, name); },
    };
  };
})(self);
