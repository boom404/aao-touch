# aao-touch

A local, free **touch StreamDeck replacement** for Microsoft Flight Simulator. On a tablet
(or in the browser) it shows a freely configurable cockpit grid: buttons run existing
**Axis and Ohs (AAO)** scripts, gauges and displays show sim values. AAO handles all of the
simulator and script logic; this application is only a touch frontend, profile manager and
WebSocket bridge.

```
Tablet / Browser
   │  WebSocket
   ▼
FastAPI backend (this tool)
   │  HTTP
   ▼
Axis and Ohs WebAPI  ──►  Microsoft Flight Simulator
```

The frontend knows **no** AAO endpoints and no real script names. The browser only sends
widget IDs and actions (`press`/`release`); the backend resolves these server-side to the
allowed AAO references defined in the configuration.

- **Backend:** Python 3.12+ / FastAPI · **Frontend:** HTML/CSS/vanilla JS · **Browser:** WebSocket
- No external database, no cloud, no Node.js, no UI/chart libraries, no Elgato hardware.
  Configuration exclusively via JSON files.

---

## Requirements

- Windows with **64-bit Python 3.12 or newer** (`py -0p` lists the installed versions).
- **Axis and Ohs** (Lorby-SI), **started as administrator**, with the WebAPI enabled
  (default port `43380`). The two small LEDs in the bottom-right of the AAO window show the status.
- Microsoft Flight Simulator with AAO connected.

## Installation & start (Windows)

```bat
cd aao-touch
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m src.app
```

Or simply double-click **`start.bat`** – on the first start the virtual environment is created,
the requirements are installed and then the server is started (the window stays open on errors).

Alternatively, directly with Uvicorn:

```bat
uvicorn src.main:app --host 0.0.0.0 --port 8000
```

### Developing the frontend without a simulator

With `set AAO_TOUCH_FAKE=1` before the start, the backend runs against an in-memory fake instead
of AAO – useful for testing the touch layout without a running sim.

## Access

- **On the PC:** <http://localhost:8000>
- **From a tablet on the same Wi-Fi:** `http://<local-windows-ip>:8000`
  - Determine the local IP: Command Prompt → `ipconfig` → "IPv4 Address" of the active adapter
    (e.g. `192.168.178.50`).
  - **Windows Firewall:** allow inbound connections on **TCP port 8000** for the private network,
    otherwise the server is not reachable from the tablet.

The tablet only needs a modern browser – just open it in fullscreen/kiosk mode.

### As an app on the tablet (PWA)

The frontend is an **installable PWA**: its own icon on the home screen, launches fullscreen
(landscape) without a browser bar, and a **Screen Wake Lock** keeps the display on during the
flight. The service worker caches the app shell, so the layout still loads even if the PC is
briefly unreachable (the live data keeps flowing over the WebSocket `/ws`).

For Android to create a **real** app window (WebAPK) instead of a tab shortcut, the page must be
served over a **secure context** – i.e. `https://` with a certificate trusted by the tablet.
Plain `http://<ip>:8000` only yields a shortcut that opens in a browser tab. Two ways:

- **Reverse proxy with HTTPS (recommended):** serve aao-touch behind e.g. Traefik/Caddy/nginx on
  its own host domain at the **root** (`https://aao.example.lan/`, *not* under a subpath – the
  manifest scope and asset paths are absolute `/`). The proxy terminates TLS and proxies
  internally to `http://<pc-ip>:8000`; pass through the WebSocket upgrade on `/ws` (default in
  Traefik) and the original host name (`Host` or `X-Forwarded-Host`; nginx needs
  `proxy_set_header Host $host;`). The frontend picks the WS URL automatically (`wss://` on HTTPS). Chrome then offers
  **"Install app"** → its own window.
- **For a single test tablet without a proxy:** in Chrome under `chrome://flags`, add the origin
  `http://<ip>:8000` to *"Insecure origins treated as secure"* and fully restart Chrome. This
  enables the service worker + wake lock, but usually still yields only a tab shortcut, not a
  separate window – for real fullscreen use the HTTPS route.

---

## Configuration

Everything lives under `config/`:

```
config/
├── settings.json
└── aircraft/
    ├── fenix_a320.json
    └── ifly_b38m.json
```

### settings.json

```json
{
  "host": "0.0.0.0",
  "port": 8000,
  "aao_base_url": "http://127.0.0.1:43380/webapi",
  "poll_interval_ms": 250,
  "active_aircraft": "fenix_a320",
  "request_timeout_seconds": 2.0,
  "websocket_ping_interval_seconds": 20,
  "log_level": "INFO",
  "float_tolerance": 0.0001
}
```

- Adjust `aao_base_url` to your AAO port if you changed it (the secondary port is always primary + 1).
- `active_aircraft` = filename (without `.json`) of the startup profile.
- `poll_interval_ms` = how often the backend asks AAO for the required variables.
- `allowed_origins` (optional) = extra host names whose pages may connect, e.g.
  `["aao.example.lan"]`. Only needed behind a proxy that does not pass on the original host name.

### Structure of an aircraft profile

A profile has an `id`, a `name`, a shared **`widgets`** block (all widgets defined once) and
several **`pages`**, each of which populates its page only via a **`layout`** array. This lets a
widget (e.g. an IAS display) be **reused** on multiple pages.

```json
{
  "id": "fenix_a320",
  "name": "Fenix A320",
  "widgets": [
    { "id": "nav",  "type": "button", "label": "NAV",  "press_action": { "...": "..." } },
    { "id": "land", "type": "button", "label": "LAND", "press_action": { "...": "..." } },
    { "id": "ias",  "type": "display", "label": "IAS", "value_variable": "A:AIRSPEED INDICATED, knots" }
  ],
  "pages": [
    {
      "id": "main", "label": "MAIN", "grid": { "gap": 12 },
      "layout": [
        ["nav",      "land", "land", "ias"],
        ["rwy_turn", ".",    ".",    "ias"]
      ]
    }
  ]
}
```

#### Positioning via `layout`

You **draw the grid as a 2D array** and the backend derives position, spans and grid size
automatically. A widget is defined **once** (ID + what it does) and only placed by ID in the
`layout` – to move it, rearrange the ID in the array.

- The same ID in adjacent cells ⇒ automatic **span** (`land` across 2 columns, `ias` across 2 rows).
- `"."` (or empty) = empty cell.
- `columns`/`rows` are derived from the array – you only still specify `gap`.
- An ID must form a **contiguous rectangular block**, otherwise you get a clear error message
  (likewise for an ID in the layout without a matching widget).
- A widget may appear in multiple page `layout`s – it is positioned independently per page but
  shows the same live state everywhere.
- Widgets may alternatively sit directly in the page (with their own `widgets` block) or carry
  the classic `row`/`col`/`row_span`/`col_span` – mixable per page.

New pages are created by adding more entries to `pages`; they appear automatically as tabs in the
frontend. Page IDs must be unique; a widget ID identifies exactly one widget.

**Live reload:** the active profile (`config/aircraft/<active_aircraft>.json`) is watched while
running. When you save changes (moving buttons, adjusting spans …), the server reloads the file,
validates it and immediately sends all connected tablets the new layout — no restart needed, the
currently open page is preserved. If the file is briefly invalid (half-saved / typo), the last
valid profile stays active and only a warning goes to the log. Ideal for experimenting while
editing.

### Widget types

**Label** – static text:
```json
{ "id": "title", "type": "label", "label": "ELECTRICAL",
  "row": 1, "col": 1, "row_span": 1, "col_span": 6 }
```

**Spacer** – empty cell (placeholder only):
```json
{ "id": "gap1", "type": "spacer", "row": 6, "col": 1, "row_span": 1, "col_span": 1 }
```

**Separator** – a dividing line for visual grouping, with an optional centered label.
`orientation` is `"horizontal"` (line across, separates top/bottom), `"vertical"`
(line lengthwise, separates left/right) or `"auto"` (default: derived from the cell shape –
wide cell → horizontal, tall cell → vertical);
`thickness` sets the line width in pixels (default `2`):
```json
{ "id": "sep_apu", "type": "separator", "label": "APU", "orientation": "vertical", "thickness": 4 }
```
In the `layout` grid it's enough to fill the cell(s) with the separator ID – e.g. a whole
column between lights and electrics for a vertical line, or a whole row between the top and
bottom block for a horizontal one.

`width` (and analogously `height`) narrows the column(s) or row(s) the widget sits in –
`1` = normal width, `0.4` = 40 %. Useful e.g. so a vertical separator occupies only a narrow
column instead of a full button width. The value sticks to the widget and travels with it in
the `layout` grid, no matter which column it's moved to:
```json
{ "id": "sep_apu", "type": "separator", "orientation": "vertical", "width": 0.4 }
```
Alternatively, column/row widths can be set directly on the grid
(`"grid": { "gap": 12, "col_widths": [1, 1, 0.4, 1] }`); a manually set
`col_widths`/`row_heights` takes precedence over the widgets' `width`/`height` values.

**Display** – formatted value:
```json
{ "id": "ias", "type": "display", "label": "IAS",
  "row": 5, "col": 1, "row_span": 1, "col_span": 3,
  "value_variable": "A:AIRSPEED INDICATED, knots",
  "unit": "kt", "decimals": 0, "format": "{value} {unit}" }
```

Optional for autopilot panels: `pad` (leading zeros), `signed` (`+` prefix), `scale`
(factor), `dashed_when` / `dashes` (show dashes while a variable is non-zero), `dot_when`
(“managed” dot), `style: "fcu"` (amber on black) and `alt` (switch source, label and format, e.g. SPD ↔ MACH).

**Gauge** – circular SVG display with an arc, a needle and an optional warning/danger range:
```json
{ "id": "eng1_n1", "type": "gauge", "label": "ENG 1 N1",
  "row": 2, "col": 1, "row_span": 3, "col_span": 3,
  "value_variable": "A:TURB ENG N1:1, percent",
  "min": 0, "max": 110, "unit": "%", "decimals": 1,
  "warning_from": 95, "danger_from": 100 }
```

**Button** – runs an AAO action; the state is read **exclusively** from AAO (no optimistic
display). Binary:
```json
{ "id": "beacon", "type": "button", "label": "BEACON",
  "row": 3, "col": 5, "row_span": 1, "col_span": 2,
  "press_action": { "rpn": "1 (L:S_OH_EXT_LT_BEACON) - (>L:S_OH_EXT_LT_BEACON)" },
  "state": { "variable": "L:S_OH_EXT_LT_BEACON", "active_when": 1 } }
```

Multi-state (e.g. OFF / TAXI / T.O):
```json
{ "id": "nose_light", "type": "button", "label": "NOSE LT",
  "row": 3, "col": 3, "row_span": 1, "col_span": 2,
  "press_action": { "rpn": "(L:S_OH_EXT_LT_NOSE) 1 + 3 % (>L:S_OH_EXT_LT_NOSE)" },
  "state": { "variable": "L:S_OH_EXT_LT_NOSE",
    "states": [
      { "when": 0, "label": "OFF",  "style": "off" },
      { "when": 1, "label": "TAXI", "style": "warning" },
      { "when": 2, "label": "T.O",  "style": "active" }
    ] } }
```

Optional button fields: `release_action`, `repeat_action`, `repeat_interval_ms`, plus
`disabled_when` inside `state`.

While a button is held, `repeat_action` runs every `repeat_interval_ms` (default 250, at least
50). `release_action` runs when the button is let go, and also if the tablet disconnects or goes
silent for 12 seconds while holding it.

---

## AAO references (hybrid: scripts **and** LVars)

Each action (`press_action` / `release_action`) sets **exactly one** of these fields:

| Field | Effect | AAO call |
|-------|--------|----------|
| `"event": "Fenix-APU_START"` | trigger an existing **AAO script** or sim event via `K:` | `{"triggers":[{"evt":"(>K:Fenix-APU_START)","value":1}]}` |
| `"rpn": "1 (>L:S_OH_ELEC_BAT1)"` | send **RPN code** directly (`S:`) | `{"scripts":[{"code":"1 (>L:S_OH_ELEC_BAT1)"}]}` |
| `"set_var": "S_OH_EXT_LT_NOSE", "value": 2` | write an **L:Var** directly | `{"setvars":[{"var":"(>L:S_OH_EXT_LT_NOSE)","value":2}]}` |

Read references (`value_variable`, `state.variable`) are the **inner** AAO expression without
parentheses; the backend adds the parentheses itself:

- `"A:AIRSPEED INDICATED, knots"` – standard SimVar
- `"L:S_OH_EXT_LT_NOSE, Number"` – L:Var (Fenix switch LVar; `I_OH_*` are the annunciator indicators)
- `"L:mygroup-myscript"` – a numeric value computed by an AAO script
- `"L:myscript, String"` – string value (automatically lands in `getstringvars`)
- `"S:(L:I_OH_ELEC_APU_START_L, Number) 1 == if{ 2 } els{ 0 }"` – **inline RPN** as a read value
  (for combined states, e.g. AVAIL/ON from two indicator LVars). It is evaluated by AAO and
  returned as a number – ideal as the `state.variable` of a multi-state button.

**Referencing existing AAO scripts:** in AAO under *Scripting → Manage RPN scripts*, a script is
named `group-scriptname`. Enter exactly that name in `event` (without `K:`/parentheses), e.g.
`"event": "Fenix-APU_START"`. For switches AAO doesn't know as a script, use `rpn` instead
(toggle the L:Var directly) – both are mixable within the same profile.

> The bundled `fenix_a320.json` (pages **LIGHTS** and **APU / ELEC**) mirrors a real Fenix
> StreamDeck setup: buttons call the AAO scripts of the group **`FENIX_A3XX`**
> (e.g. `FENIX_A3XX-LIGHT_EXT_Nose_TOGGLE`), lights read the switch LVars `S_OH_EXT_LT_*`,
> APU/ELEC annunciators the indicator LVars `I_OH_*` (`_L` = lower, `_U` = upper light), and the
> N1 gauges the Fenix LVar `L:A320_Sound:ENG_x_N1`. If a switch doesn't respond: in AAO under
> *Scripting → Manage RPN scripts* check the script name, or under *Observe Variables* the exact
> LVar name, and adjust the profile.

### Where is the AAO integration touched?

**All** AAO communication is contained exclusively in
[`src/aao_client.py`](src/aao_client.py). The wire format (POST JSON to `…/webapi` with
`getvars`/`getstringvars`/`triggers`/`scripts`/`setvars`) was verified against the official AAO
StreamDeck plugin and is fully documented there. No other module talks to AAO directly.

---

## Security

- **No authentication in version 1.** Run the server only on a **trusted local network**, do not
  expose it to the internet. The code is structured so that auth can be added later (one place:
  the WebSocket/HTTP layer in `main.py`).
- Pages from **other websites** cannot connect: the WebSocket only accepts pages served from its
  own host name (or one listed in `allowed_origins`).
- The browser **cannot** inject arbitrary script names, RPN code or file paths: it only sends
  widget IDs that are resolved server-side against the profile configuration. Actions are only
  possible for widgets of type `button`. There is no `eval`/`exec`, no shell calls and no dynamic
  imports from profiles.

## Tests

```bat
.venv\Scripts\activate
pytest
```

The tests run without AAO/simulator (via a fake AAO client) and cover configuration validation,
widget resolution, active/multi-state logic, change detection and the behavior on AAO outage.

## Common problems with the AAO connection

| Symptom | Cause / fix |
|---------|-------------|
| Header permanently shows "AAO down" | AAO not started **as administrator** or the WebAPI is off. Check the LEDs in the bottom-right of AAO. |
| Connection fails | Port `43380` blocked by the firewall – add an inbound **and** outbound TCP rule for the port (allowing just the AAO app is not enough). |
| Different port | Changed in AAO under *Tools → Configure WebAPI Port*? Then adjust `aao_base_url` in `settings.json`. |
| `localhost` doesn't respond | Use `127.0.0.1` instead of `localhost` in `settings.json`. |
| Button doesn't respond | The LVar/script name is wrong – look up the exact name in AAO and correct it in the profile. |
| Gauge shows `---` | Value not (yet) available or AAO disconnected; with the sim running, check the SimVar/unit. |
