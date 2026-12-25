/* aao-touch frontend — vanilla JS, no build step, no external libraries.
 *
 * Talks to the backend over a single WebSocket. The browser only ever sends widget ids
 * plus press/release; it never knows AAO scripts or variables. Button "active" state is
 * never set optimistically — it comes exclusively from backend widget_state messages.
 */
(() => {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";

  // ---- Runtime state ----
  let pages = [];
  let activePageId = null;
  const widgetDefs = new Map();   // id -> public widget definition
  const updaters = new Map();     // id -> function(stateObj)
  const latestStates = new Map(); // id -> last known state object
  const heldButtons = new Map();  // id -> function() that lets go of a pressed button
  let wsConnected = false;

  // ---- DOM refs ----
  const el = {
    name: document.getElementById("aircraft-name"),
    tabs: document.getElementById("tabs"),
    grid: document.getElementById("grid"),
    main: document.getElementById("main"),
    wsDot: document.getElementById("ws-dot"),
    wsText: document.getElementById("ws-text"),
    aaoDot: document.getElementById("aao-dot"),
    aaoText: document.getElementById("aao-text"),
  };

  // Touch hardening: kill context menu / drag / selection globally.
  document.addEventListener("contextmenu", (e) => e.preventDefault());
  document.addEventListener("dragstart", (e) => e.preventDefault());
  document.addEventListener("selectstart", (e) => e.preventDefault());

  // ---- Tactile click feedback (synthesized, no audio file) ----
  const CLICK_FEEDBACK = true;
  let audioCtx = null;
  function clickFeedback() {
    if (!CLICK_FEEDBACK) return;
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) {
        if (!audioCtx) audioCtx = new AC();
        if (audioCtx.state === "suspended") audioCtx.resume();
        const t = audioCtx.currentTime;
        const osc = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.type = "square";
        osc.frequency.setValueAtTime(1100, t);
        gain.gain.setValueAtTime(0.0001, t);
        gain.gain.exponentialRampToValueAtTime(0.25, t + 0.004);
        gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.045);
        osc.connect(gain).connect(audioCtx.destination);
        osc.start(t);
        osc.stop(t + 0.05);
      }
    } catch (_) {}
    // Haptic buzz on devices that support it (Android); ignored on iOS.
    if (navigator.vibrate) { try { navigator.vibrate(8); } catch (_) {} }
  }

  // ------------------------------------------------------------------
  // WebSocket with auto-reconnect
  // ------------------------------------------------------------------
  let ws = null;
  let reconnectDelay = 500;

  // A dropped Wi-Fi link does not close the socket, so probe it: if nothing at all has
  // arrived for two consecutive pings, the connection is dead and stale values must not
  // keep looking live.
  const PING_INTERVAL_MS = 5000;
  const MAX_MISSED_PINGS = 2;
  let missedPings = 0;

  function connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws`);
    missedPings = 0;

    ws.onopen = () => {
      reconnectDelay = 500;
      missedPings = 0;
      setWsConnected(true);
    };
    ws.onclose = onConnectionLost;
    ws.onerror = () => { try { ws.close(); } catch (_) {} };
    ws.onmessage = (ev) => {
      missedPings = 0;
      let msg;
      try { msg = JSON.parse(ev.data); } catch (_) { return; }
      handleMessage(msg);
    };
  }

  function onConnectionLost() {
    setWsConnected(false);
    setTimeout(connect, reconnectDelay);
    reconnectDelay = Math.min(reconnectDelay * 1.6, 5000);
  }

  function checkConnection() {
    // CLOSED: onclose has already scheduled the reconnect.
    if (!ws || ws.readyState === WebSocket.CLOSED) return;
    if (missedPings >= MAX_MISSED_PINGS) {
      // close() on a dead link can take a minute to fire onclose, so abandon the socket
      // (handlers detached, or it would reconnect a second time) and move on right away.
      const dead = ws;
      ws = null;
      dead.onopen = dead.onclose = dead.onerror = dead.onmessage = null;
      try { dead.close(); } catch (_) {}
      onConnectionLost();
      return;
    }
    missedPings += 1;
    send({ type: "ping" });
  }

  function send(obj) {
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(obj));
  }

  function setWsConnected(connected) {
    wsConnected = connected;
    el.wsDot.className = "dot" + (connected ? " ok" : "");
    el.wsText.textContent = connected ? "online" : "reconnecting…";
    el.main.classList.toggle("ws-down", !connected);
    if (!connected) setAaoStatus(false, "disconnected");
    document.querySelectorAll(".widget-button").forEach((b) =>
      b.classList.toggle("ws-down", !connected)
    );
  }

  function setAaoStatus(connected, message) {
    el.aaoDot.className = "dot" + (connected ? " ok" : " warn");
    el.aaoText.textContent = "AAO " + (connected ? "ok" : (message || "down"));
  }

  // ------------------------------------------------------------------
  // Message handling
  // ------------------------------------------------------------------
  function handleMessage(msg) {
    switch (msg.type) {
      case "initial_state": return onInitialState(msg);
      case "widget_states": return onWidgetStates(msg);
      case "aao_status": return setAaoStatus(msg.connected, msg.message);
      case "error": return onError(msg);
      case "pong": return;
      default: return;
    }
  }

  function onError(msg) {
    console.warn("server error:", msg.code, msg.message);
    if (!msg.widget_id) return;
    // Flash the button whose press/release did not get through.
    const node = Array.from(el.grid.children).find((n) => n.dataset.widget === msg.widget_id);
    if (!node) return;
    node.classList.add("failed");
    setTimeout(() => node.classList.remove("failed"), 1500);
  }

  function onInitialState(msg) {
    el.name.textContent = msg.aircraft ? msg.aircraft.name : "AAO-Touch";
    pages = msg.pages || [];
    latestStates.clear();
    if (msg.states) {
      for (const [id, st] of Object.entries(msg.states)) latestStates.set(id, st);
    }
    setAaoStatus(!!msg.aao_connected, msg.aao_connected ? "ok" : "down");
    renderTabs();
    // Prefer the page the user is already on (survives live profile reloads), then the
    // server's default, then the first page.
    const wanted =
      (activePageId && pages.some((p) => p.id === activePageId) && activePageId) ||
      (msg.active_page && pages.some((p) => p.id === msg.active_page) && msg.active_page) ||
      (pages[0] && pages[0].id);
    showPage(wanted);
  }

  function onWidgetStates(msg) {
    for (const [id, state] of Object.entries(msg.states)) {
      latestStates.set(id, state);
      const fn = updaters.get(id);
      if (fn) fn(state);
    }
  }

  // A button that is removed from the page or hidden while held never gets a pointerup.
  function releaseHeldButtons() {
    for (const letGo of Array.from(heldButtons.values())) letGo();
  }

  // ------------------------------------------------------------------
  // Rendering
  // ------------------------------------------------------------------
  function renderTabs() {
    el.tabs.innerHTML = "";
    for (const page of pages) {
      const btn = document.createElement("button");
      btn.className = "tab" + (page.id === activePageId ? " active" : "");
      btn.textContent = page.label;
      btn.addEventListener("click", () => showPage(page.id));
      btn.dataset.page = page.id;
      el.tabs.appendChild(btn);
    }
  }

  // Set an explicit grid-template-(columns|rows) from per-track fr weights, or clear
  // the inline value so the stylesheet's equal-track default applies when none given.
  function applyTrackSizes(prop, weights, count) {
    if (Array.isArray(weights) && weights.length === count) {
      el.grid.style[prop] = weights.map((w) => `minmax(0, ${w}fr)`).join(" ");
    } else {
      el.grid.style[prop] = "";
    }
  }

  function showPage(pageId) {
    const page = pages.find((p) => p.id === pageId);
    if (!page) return;
    releaseHeldButtons();
    activePageId = pageId;
    el.tabs.querySelectorAll(".tab").forEach((t) =>
      t.classList.toggle("active", t.dataset.page === pageId)
    );

    updaters.clear();
    el.grid.innerHTML = "";
    el.grid.style.setProperty("--grid-columns", page.grid.columns);
    el.grid.style.setProperty("--grid-rows", page.grid.rows);
    el.grid.style.setProperty("--grid-gap", page.grid.gap + "px");
    // Per-track weights (fr units) override the default equal columns/rows; e.g. a
    // separator's column can be set to 0.5 so it takes half the width of a button.
    applyTrackSizes("gridTemplateColumns", page.grid.col_widths, page.grid.columns);
    applyTrackSizes("gridTemplateRows", page.grid.row_heights, page.grid.rows);

    for (const def of page.widgets) {
      widgetDefs.set(def.id, def);
      const node = buildWidget(def);
      node.dataset.widget = def.id;
      node.style.gridColumn = `${def.col} / span ${def.col_span}`;
      node.style.gridRow = `${def.row} / span ${def.row_span}`;
      el.grid.appendChild(node);
      // Apply any cached state for this widget immediately.
      const cached = latestStates.get(def.id);
      const fn = updaters.get(def.id);
      if (cached && fn) fn(cached);
    }
  }

  function buildWidget(def) {
    switch (def.type) {
      case "button": return buildButton(def);
      case "gauge": return buildGauge(def);
      case "display": return buildDisplay(def);
      case "multiline": return buildMultiline(def);
      case "slider": return buildSlider(def);
      case "annunciator": return buildAnnunciator(def);
      case "label": return buildLabel(def);
      case "spacer": return buildSpacer(def);
      case "separator": return buildSeparator(def);
      default: return buildLabel({ ...def, label: def.type });
    }
  }

  // ---- Label / Spacer ----
  function buildLabel(def) {
    const d = document.createElement("div");
    d.className = "widget widget-label";
    const t = document.createElement("div");
    t.className = "widget-label-text";
    t.textContent = def.label || "";
    d.appendChild(t);
    return d;
  }

  function buildSpacer() {
    const d = document.createElement("div");
    d.className = "widget widget-spacer";
    return d;
  }

  // ---- Separator (divider line, optional centered label) ----
  function buildSeparator(def) {
    // "auto" resolves from the cell shape: wider-than-tall => horizontal line.
    let orientation = def.orientation || "auto";
    if (orientation === "auto") {
      orientation = (def.col_span || 1) >= (def.row_span || 1) ? "horizontal" : "vertical";
    }
    const d = document.createElement("div");
    d.className = `widget widget-separator ${orientation}`;
    // Stroke width: thickness sets the line's height (horizontal) or width (vertical).
    const dim = orientation === "horizontal" ? "height" : "width";
    const px = (typeof def.thickness === "number" ? def.thickness : 2) + "px";
    const addLine = () => {
      const s = d.appendChild(document.createElement("span"));
      s.className = "sep-line";
      s.style[dim] = px;
    };
    addLine();
    if (def.label) {
      const t = document.createElement("div");
      t.className = "widget-label-text sep-label" + (def.label_up ? " up" : "");
      t.textContent = def.label;
      d.appendChild(t);
      addLine(); // second half; an unlabelled separator is one unbroken line
    }
    return d;
  }

  // ---- Slider (multi-step indicator, e.g. flaps) ----
  function buildSlider(def) {
    const d = document.createElement("div");
    d.className = "widget widget-slider unavailable";
    if (def.orientation === "horizontal") d.classList.add("horizontal");
    if (def.label) {
      const t = document.createElement("div");
      t.className = "widget-label-text";
      t.textContent = def.label;
      d.appendChild(t);
    }
    const track = document.createElement("div");
    track.className = "slider-track";
    track.style.setProperty("--steps", (def.steps || []).length || 1); // for the font size
    const segs = (def.steps || []).map((s) => {
      const seg = document.createElement("div");
      seg.className = "slider-step";
      seg.textContent = s.label != null ? s.label : String(s.value);
      track.appendChild(seg);
      return { el: seg, step: s };
    });
    d.appendChild(track);

    updaters.set(def.id, (state) => {
      const ok = state.available && typeof state.value === "number";
      d.classList.toggle("unavailable", !ok);
      let bestIdx = -1, bestDiff = Infinity;
      if (ok) {
        segs.forEach((sg, i) => {
          const diff = Math.abs(sg.step.value - state.value);
          if (diff < bestDiff) { bestDiff = diff; bestIdx = i; }
        });
      }
      segs.forEach((sg, i) => {
        sg.el.classList.remove("active", "seg-warning", "seg-danger", "seg-active", "seg-off");
        if (i === bestIdx) {
          sg.el.classList.add("active");
          if (sg.step.style) sg.el.classList.add(`seg-${sg.step.style}`);
        }
      });
    });
    return d;
  }

  // ---- Annunciator (row of two-part cockpit lamps, e.g. LDG GEAR) ----
  function buildAnnunciator(def) {
    const d = document.createElement("div");
    d.className = "widget widget-annunciator unavailable";
    if (def.label) {
      const t = document.createElement("div");
      t.className = "widget-label-text";
      t.textContent = def.label;
      d.appendChild(t);
    }
    const row = d.appendChild(document.createElement("div"));
    row.className = "ann-row";
    const halves = []; // same order as state.values: upper, lower per lamp
    for (let i = 0; i < def.lamps; i++) {
      const lamp = row.appendChild(document.createElement("div"));
      lamp.className = "ann-lamp";
      for (const [text, style] of [[def.upper_text, def.upper_style], [def.lower_text, def.lower_style]]) {
        const half = lamp.appendChild(document.createElement("div"));
        half.className = `ann-half ann-${style}`;
        half.textContent = text;
        halves.push(half);
      }
    }

    updaters.set(def.id, (state) => {
      const ok = state.available && Array.isArray(state.values);
      d.classList.toggle("unavailable", !ok);
      halves.forEach((half, i) =>
        half.classList.toggle("lit", ok && Number(state.values[i]) > 0)
      );
    });
    return d;
  }

  // ---- Button ----
  function buildButton(def) {
    const d = document.createElement("div");
    // Dim only while there is really no connection; setWsConnected toggles it later.
    d.className = "widget widget-button inactive" + (wsConnected ? "" : " ws-down");
    const title = document.createElement("div");
    title.className = "btn-title";
    title.textContent = def.label || "";
    const sub = document.createElement("div");
    sub.className = "btn-sub";
    d.appendChild(title);
    d.appendChild(sub);

    let activePointer = null;

    const pressable = () =>
      wsConnected && !d.classList.contains("disabled") && !d.classList.contains("unavailable");

    d.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      if (activePointer !== null || !pressable()) return;
      activePointer = e.pointerId;
      d.classList.add("pressed");
      clickFeedback();
      try { d.setPointerCapture(e.pointerId); } catch (_) {}
      heldButtons.set(def.id, letGo);
      send({ type: "press", widget_id: def.id });
    });

    const letGo = () => {
      activePointer = null;
      heldButtons.delete(def.id);
      d.classList.remove("pressed");
      send({ type: "release", widget_id: def.id });
    };
    const release = (e) => {
      if (activePointer !== null && e.pointerId === activePointer) letGo();
    };
    d.addEventListener("pointerup", (e) => { e.preventDefault(); release(e); });
    d.addEventListener("pointercancel", (e) => release(e));
    d.addEventListener("pointerleave", (e) => {
      // Treat leaving while held as a release so the button does not stick.
      if (activePointer !== null && e.pointerId === activePointer) release(e);
    });

    updaters.set(def.id, (state) => {
      d.classList.remove("active", "inactive", "unavailable", "disabled",
        "substate-off", "substate-warning", "substate-danger", "substate-active");
      if (!state.available) {
        d.classList.add("unavailable");
        sub.textContent = "";
        return;
      }
      if (state.disabled) d.classList.add("disabled");

      if (state.state_style) {
        // Explicit colour: multi-state mapping, or a binary button's active style.
        d.classList.add(`substate-${state.state_style}`);
        d.classList.add(state.state_style === "active" ? "active" : "inactive");
        sub.textContent =
          state.state_label != null
            ? state.state_label
            : (def.has_state ? (state.active ? "ON" : "OFF") : "");
      } else if (state.active === true) {
        d.classList.add("active");
        sub.textContent = def.has_state ? "ON" : "";
      } else if (state.active === false) {
        d.classList.add("inactive");
        sub.textContent = def.has_state ? "OFF" : "";
      } else {
        d.classList.add("inactive");
        sub.textContent = "";
      }
    });
    return d;
  }

  // ---- Display ----
  function buildDisplay(def) {
    const d = document.createElement("div");
    d.className = "widget widget-display unavailable";
    if (def.style) d.classList.add(`style-${def.style}`);
    if (def.has_dot) d.classList.add("has-dot");
    const title = document.createElement("div");
    title.className = "widget-label-text";
    title.textContent = def.label || "";
    const value = document.createElement("div");
    value.className = "disp-value";
    value.textContent = "---";
    d.appendChild(title);
    d.appendChild(value);

    updaters.set(def.id, (state) => {
      // Optional dynamic label (e.g. IAS <-> GS via a display `alt` source).
      title.textContent = state.state_label != null ? state.state_label : (def.label || "");
      d.classList.toggle("dot-on", !!(state.available && state.dot));
      if (!state.available || state.value === null || state.value === undefined) {
        d.classList.add("unavailable");
        value.textContent = "---";
        return;
      }
      d.classList.remove("unavailable");
      const view = state.alt && def.alt ? { ...def, ...def.alt } : def;
      if (state.dashed) {
        // Drawn bars instead of "-" glyphs: their height varies with the device font,
        // which would put them out of line with the managed dot.
        value.replaceChildren(...Array.from(def.dashes, () => {
          const bar = document.createElement("span");
          bar.className = "dash";
          return bar;
        }));
      } else {
        value.textContent = formatDisplay(view, state.value);
      }
    });
    return d;
  }

  // ---- Multiline (several value rows stacked in one cell) ----
  function buildMultiline(def) {
    const d = document.createElement("div");
    d.className = "widget widget-multiline unavailable";
    if (def.label) {
      const t = document.createElement("div");
      t.className = "widget-label-text";
      t.textContent = def.label;
      d.appendChild(t);
    }
    const wrap = document.createElement("div");
    wrap.className = "ml-rows";
    const rows = (def.rows || []).map((r) => {
      const row = document.createElement("div");
      row.className = "ml-row";
      const lab = document.createElement("span");
      lab.className = "ml-label";
      lab.textContent = r.label || "";
      const val = document.createElement("span");
      val.className = "ml-value";
      val.textContent = "---";
      row.appendChild(lab);
      row.appendChild(val);
      wrap.appendChild(row);
      return { val, def: r };
    });
    d.appendChild(wrap);

    updaters.set(def.id, (state) => {
      const vals = state.values;
      const ok = state.available && Array.isArray(vals);
      d.classList.toggle("unavailable", !ok);
      rows.forEach((row, i) => {
        const v = ok ? vals[i] : null;
        row.val.textContent =
          v === null || v === undefined ? "---" : formatDisplay(row.def, v);
      });
    });
    return d;
  }

  function formatDisplay(def, raw) {
    let v = raw;
    if (typeof raw === "number") {
      const n = raw * (def.scale != null ? def.scale : 1);
      v = def.decimals != null ? n.toFixed(def.decimals) : n;
      if (def.pad) {
        const [int, frac] = String(Math.abs(Number(v))).split(".");
        v = (n < 0 ? "-" : "") + int.padStart(def.pad, "0") + (frac ? "." + frac : "");
      }
      if (def.signed && n > 0) v = "+" + v;
    }
    const fmt = def.format || "{value}";
    return fmt.replace("{value}", v).replace("{unit}", def.unit || "").trim();
  }

  // ---- Gauge (SVG) ----
  const G = { cx: 100, cy: 100, r: 78, start: 225, end: 495 }; // 270° sweep, 0° = up, open at the bottom

  function polar(cx, cy, r, angleDeg) {
    const a = ((angleDeg - 90) * Math.PI) / 180;
    return { x: cx + r * Math.cos(a), y: cy + r * Math.sin(a) };
  }
  function arcPath(cx, cy, r, startAngle, endAngle) {
    const s = polar(cx, cy, r, startAngle);
    const e = polar(cx, cy, r, endAngle);
    const large = endAngle - startAngle > 180 ? 1 : 0;
    return `M ${s.x} ${s.y} A ${r} ${r} 0 ${large} 1 ${e.x} ${e.y}`;
  }
  function valueToAngle(def, v) {
    const frac = Math.max(0, Math.min(1, (v - def.min) / (def.max - def.min)));
    return G.start + frac * (G.end - G.start);
  }

  function buildGauge(def) {
    const d = document.createElement("div");
    d.className = "widget widget-gauge unavailable";
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 200 200");
    svg.setAttribute("preserveAspectRatio", "xMidYMid meet");

    const mk = (tag, attrs, cls) => {
      const n = document.createElementNS(SVG_NS, tag);
      if (cls) n.setAttribute("class", cls);
      for (const [k, val] of Object.entries(attrs)) n.setAttribute(k, val);
      return n;
    };

    svg.appendChild(mk("path", { d: arcPath(G.cx, G.cy, G.r, G.start, G.end), "stroke-width": 10 }, "gauge-track"));

    if (def.warning_from != null) {
      const a = valueToAngle(def, def.warning_from);
      const end = def.danger_from != null ? valueToAngle(def, def.danger_from) : G.end;
      svg.appendChild(mk("path", { d: arcPath(G.cx, G.cy, G.r, a, end), "stroke-width": 10 }, "gauge-warn-arc"));
    }
    if (def.danger_from != null) {
      const a = valueToAngle(def, def.danger_from);
      svg.appendChild(mk("path", { d: arcPath(G.cx, G.cy, G.r, a, G.end), "stroke-width": 10 }, "gauge-danger-arc"));
    }

    const valueArc = mk("path", { d: arcPath(G.cx, G.cy, G.r, G.start, G.start), "stroke-width": 10 }, "gauge-value-arc");
    svg.appendChild(valueArc);

    const needle = mk("line", { x1: G.cx, y1: G.cy, x2: G.cx, y2: G.cy - G.r + 12, "stroke-width": 4 }, "gauge-needle");
    svg.appendChild(needle);
    svg.appendChild(mk("circle", { cx: G.cx, cy: G.cy, r: 6 }, "gauge-hub"));

    svg.appendChild(mk("text", { x: G.cx, y: 54, "text-anchor": "middle", "font-size": 15 }, "gauge-title-text"))
      .textContent = def.label || "";
    const valueText = mk("text", { x: G.cx, y: 162, "text-anchor": "middle", "font-size": 34 }, "gauge-value-text");
    valueText.textContent = "---";
    svg.appendChild(valueText);
    svg.appendChild(mk("text", { x: G.cx, y: 182, "text-anchor": "middle", "font-size": 14 }, "gauge-unit-text"))
      .textContent = def.unit || "";

    const minPt = polar(G.cx, G.cy, G.r + 12, G.start);
    const maxPt = polar(G.cx, G.cy, G.r + 12, G.end);
    svg.appendChild(mk("text", { x: minPt.x, y: minPt.y + 4, "text-anchor": "middle", "font-size": 11 }, "gauge-minmax-text"))
      .textContent = String(def.min);
    svg.appendChild(mk("text", { x: maxPt.x, y: maxPt.y + 4, "text-anchor": "middle", "font-size": 11 }, "gauge-minmax-text"))
      .textContent = String(def.max);

    d.appendChild(svg);

    updaters.set(def.id, (state) => {
      const setNeedle = (angle) => {
        const tip = polar(G.cx, G.cy, G.r - 12, angle);
        needle.setAttribute("x2", tip.x);
        needle.setAttribute("y2", tip.y);
      };
      if (!state.available || typeof state.value !== "number") {
        d.classList.add("unavailable");
        valueText.textContent = "---";
        setNeedle(G.start);
        valueArc.setAttribute("d", arcPath(G.cx, G.cy, G.r, G.start, G.start));
        return;
      }
      d.classList.remove("unavailable");
      const clamped = Math.max(def.min, Math.min(def.max, state.value));
      const angle = valueToAngle(def, clamped);
      setNeedle(angle);
      valueArc.setAttribute("d", arcPath(G.cx, G.cy, G.r, G.start, Math.max(G.start + 0.001, angle)));
      valueText.textContent = state.value.toFixed(def.decimals != null ? def.decimals : 0);
    });
    return d;
  }

  // ---- PWA: register the service worker (installable, cached app shell) ----
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch((err) =>
        console.warn("Service worker registration failed:", err)
      );
    });
  }

  // ---- Screen Wake Lock: keep the tablet display awake during a flight ----
  // The lock is released by the browser whenever the page is hidden (tab switch,
  // screen off), so we re-acquire it every time the page becomes visible again.
  let wakeLock = null;
  async function acquireWakeLock() {
    if (!("wakeLock" in navigator)) return;
    try {
      wakeLock = await navigator.wakeLock.request("screen");
      wakeLock.addEventListener("release", () => { wakeLock = null; });
    } catch (err) {
      // Denied (e.g. low battery) or not allowed — non-fatal, the deck still works.
      console.warn("Wake lock request failed:", err);
    }
  }
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") releaseHeldButtons();
    if (document.visibilityState === "visible" && wakeLock === null) acquireWakeLock();
  });
  acquireWakeLock();

  connect();
  setInterval(checkConnection, PING_INTERVAL_MS);
})();
