/* ADMESH browser app: form handling, canvas drawing and downloads.
   All meshing happens in worker.js. The "Draw a domain" panel is in draw_panel.js. */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const worker = new Worker("worker.js");
  const form = $("mesh-form");
  const fileInput = $("domain-file");
  const button = $("mesh-button");
  const exampleSelect = $("example-select");
  const exampleNote = $("example-note");
  const canvas = $("mesh-canvas");
  const progressCanvas = $("progress-canvas");
  const STATES = ["loading", "empty", "error", "ready"];
  const DOMAIN_EXTENSIONS = [".json", ".toml", ".14"];
  const DRAWING_NAME = "drawn-domain";

  let runtimeReady = false;
  let busy = false;
  let last = null;
  let lastName = "mesh"; /* download name of the mesh on show */
  let pendingName = "mesh"; /* download name of the mesh being made */
  let examples = [];
  let example = null; /* {entry, text} while an example is chosen */
  let exampleRequest = 0;
  let drawingActive = false; /* true while the drawing is the domain source */
  let drawingError = false; /* true while the error on show is about the drawing */
  let latestFrame = null;
  let frameAnimId = null;

  function setState(name) {
    drawingError = false;
    STATES.forEach((s) => {
      const el = document.querySelector('[data-state="' + s + '"]');
      el.hidden = s !== name;
    });
    document.querySelector('[data-state="loading"]').setAttribute("aria-busy", String(name === "loading"));
  }

  function showError(message) {
    $("error-text").textContent = message;
    setState("error");
  }

  function refreshButton() {
    button.disabled = !runtimeReady || busy || (fileInput.files.length === 0 && !example && !drawingActive);
  }

  function hasDomainExtension(name) {
    const lower = name.toLowerCase();
    return DOMAIN_EXTENSIONS.some((ext) => lower.endsWith(ext));
  }

  /* ---- theme toggle ---- */
  const root = document.documentElement;
  function currentTheme() {
    return root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  }
  function paintToggle() {
    $("theme-toggle").textContent = currentTheme() === "dark" ? "☀" : "☾";
  }
  $("theme-toggle").addEventListener("click", () => {
    const next = currentTheme() === "dark" ? "light" : "dark";
    root.dataset.theme = next;
    try { localStorage.setItem("dvs-theme", next); } catch (e) { /* storage blocked */ }
    paintToggle();
    draw();
    drawPanel.redraw();
  });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { paintToggle(); draw(); drawPanel.redraw(); });
  paintToggle();

  /* ---- worker messages ---- */
  worker.onmessage = (event) => {
    const msg = event.data;
    if (msg.type === "status") {
      $("status-text").textContent = msg.text;
    } else if (msg.type === "ready") {
      runtimeReady = true;
      if (!last && !busy) setState("empty");
      refreshButton();
    } else if (msg.type === "frame") {
      latestFrame = msg;
      if (frameAnimId === null) {
        frameAnimId = requestAnimationFrame(() => {
          frameAnimId = null;
          if (!latestFrame || !busy) return; /* the result or an error arrived first */
          progressCanvas.hidden = false;
          drawFrame();
          const nodeCount = latestFrame.frame.nodes.length / 2;
          $("status-text").textContent = "Meshing: iteration " + (latestFrame.iter + 1) + ", " + nodeCount + " points";
        });
      }
    } else if (msg.type === "result") {
      busy = false;
      last = msg.result;
      lastName = pendingName;
      latestFrame = null;
      progressCanvas.hidden = true;
      showResult(last);
      refreshButton();
    } else if (msg.type === "error") {
      busy = false;
      latestFrame = null;
      progressCanvas.hidden = true;
      showError(msg.message);
      refreshButton();
    }
  };
  worker.onerror = () => {
    busy = false;
    showError("The meshing worker stopped unexpectedly. Reload the page to try again.");
    refreshButton();
  };

  /* ---- form ---- */
  function clearExample() {
    exampleRequest += 1;
    /* The example's sizes fit only the example, so do not carry them over. */
    if (example && $("h-min").value === String(example.entry.h_min) && $("h-max").value === String(example.entry.h_max)) {
      $("h-min").value = "";
      $("h-max").value = "";
    }
    example = null;
    exampleSelect.value = "";
    exampleNote.textContent = "";
  }

  fileInput.addEventListener("change", () => {
    if (fileInput.files.length > 0) {
      clearExample();
      useDrawing(false);
    }
    refreshButton();
    const file = fileInput.files[0];
    if (file && !hasDomainExtension(file.name)) {
      showError("'" + file.name + "' is not a domain file. Upload a .json, .toml or fort.14 file. Registry names are not looked up in the browser.");
    }
  });

  function readNumber(id, label) {
    const raw = $(id).value.trim();
    if (raw === "") return null;
    const value = Number(raw);
    if (!Number.isFinite(value) || value <= 0) throw new Error(label + " must be a positive number.");
    return value;
  }

  /* ---- examples ---- */
  async function loadExamples() {
    try {
      const response = await fetch("examples/manifest.json");
      if (!response.ok) throw new Error("HTTP " + response.status);
      examples = (await response.json()).examples || [];
    } catch (e) {
      return; /* the control stays disabled; uploading still works */
    }
    examples.forEach((entry) => {
      const option = document.createElement("option");
      option.value = entry.id;
      option.textContent = entry.label;
      exampleSelect.append(option);
    });
    exampleSelect.disabled = examples.length === 0;
  }

  exampleSelect.addEventListener("change", async () => {
    const entry = examples.find((x) => x.id === exampleSelect.value);
    if (!entry) {
      clearExample();
      refreshButton();
      return;
    }
    const request = ++exampleRequest;
    example = null;
    exampleNote.textContent = "";
    refreshButton();
    let text;
    try {
      const response = await fetch("examples/" + entry.file);
      if (!response.ok) throw new Error("HTTP " + response.status);
      text = await response.text();
    } catch (e) {
      if (request !== exampleRequest) return;
      exampleSelect.value = "";
      showError("Could not load the example '" + entry.label + "'. Check your connection and try again.");
      refreshButton();
      return;
    }
    if (request !== exampleRequest) return;
    example = { entry, text };
    fileInput.value = "";
    useDrawing(false);
    $("h-min").value = entry.h_min;
    $("h-max").value = entry.h_max;
    exampleNote.textContent = entry.attribution;
    if (runtimeReady && !busy && !last) setState("empty");
    refreshButton();
  });

  /* ---- drawing ---- */
  const drawPanel = createDrawPanel(() => {
    if (drawingError) setState(busy || !runtimeReady ? "loading" : last ? "ready" : "empty");
  });

  function useDrawing(on) {
    drawingActive = on;
    $("draw-panel").hidden = !on;
    $("draw-button").setAttribute("aria-expanded", String(on));
    $("draw-button").textContent = on ? "Hide the drawing" : "Draw a domain";
    if (on) {
      clearExample();
      fileInput.value = "";
      drawPanel.refresh();
    }
    refreshButton();
  }
  $("draw-button").addEventListener("click", () => useDrawing(!drawingActive));
  $("draw-download").addEventListener("click", () => {
    const problem = drawPanel.problem();
    if (problem) showDrawingError(problem);
    else download(DRAWING_NAME + ".json", drawPanel.json(DRAWING_NAME));
  });

  function showDrawingError(message) {
    showError(message);
    drawingError = true;
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const file = example || drawingActive ? null : fileInput.files[0];
    const name = drawingActive ? DRAWING_NAME + ".json" : example ? example.entry.file : file && file.name;
    if (!name || busy || !runtimeReady) return;
    if (drawingActive && drawPanel.problem()) {
      showDrawingError(drawPanel.problem());
      return;
    }
    if (!hasDomainExtension(name)) {
      showError("'" + name + "' is not a domain file. Upload a .json, .toml or fort.14 file. Registry names are not looked up in the browser.");
      return;
    }
    let hMin, hMax;
    try {
      hMin = readNumber("h-min", "h_min");
      hMax = readNumber("h-max", "h_max");
      if (hMin !== null && hMax !== null && hMin > hMax) throw new Error("h_min must not be larger than h_max.");
    } catch (err) {
      showError(err.message);
      return;
    }
    busy = true;
    pendingName = example ? example.entry.id : name.replace(/\.[^.]+$/, "") || "mesh";
    refreshButton();
    latestFrame = null;
    progressCanvas.hidden = true;
    $("status-text").textContent = "Reading file";
    setState("loading");
    const text = drawingActive ? drawPanel.json(DRAWING_NAME) : example ? example.text : await file.text();
    worker.postMessage({ type: "mesh", name, text, hMin, hMax });
  });

  /* ---- result ---- */
  function fmt(x) { return Number.isFinite(x) ? x.toFixed(3) : "n/a"; }

  function showResult(result) {
    $("stat-nodes").textContent = String(result.stats.nodes);
    $("stat-elements").textContent = String(result.stats.elements);
    $("stat-min").textContent = fmt(result.stats.minQuality);
    $("stat-mean").textContent = fmt(result.stats.meanQuality);
    const c = result.checks;
    const rows = [
      ["Every triangle has positive area", c.positive_area, "triangles with zero or negative area"],
      ["Every point lies inside the domain", c.inside_domain, "points outside the domain"],
      ["The boundary is watertight", c.watertight, "open or over-shared edges"],
    ];
    const list = $("checks");
    list.replaceChildren();
    rows.forEach(([label, check, failText]) => {
      const li = document.createElement("li");
      const tag = document.createElement("span");
      tag.className = check.ok ? "pass" : "fail";
      tag.textContent = check.ok ? "Pass" : "Fail";
      li.append(tag, " " + label + (check.ok ? "" : " (" + check.count + " " + failText + ")"));
      list.append(li);
    });
    setState("ready");
    draw();
  }

  function cssVar(name) { return getComputedStyle(root).getPropertyValue(name).trim(); }

  function mix(a, b, t) {
    return [0, 1, 2].map((i) => Math.round(a[i] + (b[i] - a[i]) * t));
  }
  function parseColor(value) {
    const probe = document.createElement("canvas").getContext("2d");
    probe.fillStyle = value;
    probe.fillRect(0, 0, 1, 1);
    const d = probe.getImageData(0, 0, 1, 1).data;
    return [d[0], d[1], d[2]];
  }

  function drawMesh(targetCanvas, nodes, elements, quality) {
    let xmin = Infinity, xmax = -Infinity, ymin = Infinity, ymax = -Infinity;
    for (let i = 0; i < nodes.length; i += 2) {
      xmin = Math.min(xmin, nodes[i]); xmax = Math.max(xmax, nodes[i]);
      ymin = Math.min(ymin, nodes[i + 1]); ymax = Math.max(ymax, nodes[i + 1]);
    }
    const dpr = window.devicePixelRatio || 1;
    const cssWidth = targetCanvas.clientWidth || 600;
    const pad = 12;
    const spanX = (xmax - xmin) || 1, spanY = (ymax - ymin) || 1;
    const cssHeight = Math.max(160, Math.min(cssWidth * (spanY / spanX), cssWidth * 1.2));
    targetCanvas.width = Math.round(cssWidth * dpr);
    targetCanvas.height = Math.round(cssHeight * dpr);
    targetCanvas.style.height = cssHeight + "px";
    const ctx = targetCanvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cssWidth, cssHeight);
    const scale = Math.min((cssWidth - 2 * pad) / spanX, (cssHeight - 2 * pad) / spanY);
    const ox = (cssWidth - scale * spanX) / 2, oy = (cssHeight - scale * spanY) / 2;
    const px = (i) => ox + (nodes[2 * i] - xmin) * scale;
    const py = (i) => cssHeight - (oy + (nodes[2 * i + 1] - ymin) * scale);
    const mid = parseColor(cssVar("--q-mid"));
    ctx.lineWidth = 0.6;
    ctx.strokeStyle = cssVar("--mesh-line");
    ctx.lineJoin = "round";
    if (quality === null) {
      ctx.fillStyle = "rgba(" + mid.join(",") + ",0.55)";
      for (let e = 0; e < elements.length; e += 3) {
        ctx.beginPath();
        ctx.moveTo(px(elements[e]), py(elements[e]));
        ctx.lineTo(px(elements[e + 1]), py(elements[e + 1]));
        ctx.lineTo(px(elements[e + 2]), py(elements[e + 2]));
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      }
    } else {
      const low = parseColor(cssVar("--q-low")), high = parseColor(cssVar("--q-high"));
      for (let e = 0; e < elements.length; e += 3) {
        const q = Math.max(0, Math.min(1, quality[e / 3]));
        const rgb = q < 0.5 ? mix(low, mid, q / 0.5) : mix(mid, high, (q - 0.5) / 0.5);
        ctx.fillStyle = "rgba(" + rgb.join(",") + ",0.55)";
        ctx.beginPath();
        ctx.moveTo(px(elements[e]), py(elements[e]));
        ctx.lineTo(px(elements[e + 1]), py(elements[e + 1]));
        ctx.lineTo(px(elements[e + 2]), py(elements[e + 2]));
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      }
    }
  }

  function draw() {
    if (!last || document.querySelector('[data-state="ready"]').hidden) return;
    const { nodes, elements, quality } = last;
    drawMesh(canvas, nodes, elements, quality);
  }

  function drawFrame() {
    if (!latestFrame) return;
    const { frame } = latestFrame;
    drawMesh(progressCanvas, frame.nodes, frame.elements, null);
  }

  window.addEventListener("resize", draw);

  /* ---- downloads ---- */
  function download(filename, text) {
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  $("download-fort14").addEventListener("click", () => last && download(lastName + ".14", last.fort14));
  $("download-msh").addEventListener("click", () => last && download(lastName + ".msh", last.msh));

  setState("loading");
  loadExamples();
})();
