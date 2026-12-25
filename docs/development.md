# Development

## How it works

```
Tablet / browser
   │  WebSocket: widget ids and values
   ▼
AAO-Touch (Python, FastAPI)
   │  HTTP
   ▼
Axis and Ohs WebAPI  ──►  Microsoft Flight Simulator
```

The backend reads all variables of the active profile from AAO at a fixed interval and sends only
the changes to the browsers. When a button is touched, the browser sends its widget id. The backend
looks up the action in the profile and passes it to AAO.

The frontend in `static/` is plain HTML, CSS and JavaScript without a build step. There is no
database. The main parts of the backend:

| File | Job |
|---|---|
| [`src/main.py`](../src/main.py) | Web server, WebSocket, live reload |
| [`src/aao_client.py`](../src/aao_client.py) | The only place that talks to AAO. The message format is documented at the top |
| [`src/models.py`](../src/models.py) | Every valid field of settings, profiles and messages |
| [`src/config.py`](../src/config.py) | Loads files and turns `layout` into positions |
| [`src/polling.py`](../src/polling.py), [`src/state_manager.py`](../src/state_manager.py) | Read values, work out widget states |
| [`src/services.py`](../src/services.py) | Button presses, including held buttons |
| [`src/autoswitch.py`](../src/autoswitch.py) | Automatic aircraft switching |

## Setup

`start.bat` is all you need to run it. To do the same by hand:

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m src.app
```

## Running without a simulator

```bat
set AAO_TOUCH_FAKE=1
start.bat
```

A stand-in then replaces AAO. It starts without any values, so gauges and displays show `---`. That
is enough to work on the layout. Buttons can be pressed, but only simple writes such as `set_var`
change anything.

After changing files in `static/`, raise `CACHE_VERSION` in [`static/sw.js`](../static/sw.js) so
that installed apps pick up the new version.

## Tests

```bat
.venv\Scripts\activate
pytest
```

The tests need neither AAO nor a simulator.

## Security model

- The browser only ever sends widget ids. It cannot send script names, RPN code or file paths, and
  it never receives them.
- Only widgets of type `button` can trigger an action, and only the one in the profile.
- Pages from other websites cannot connect. The WebSocket accepts only pages from its own host name
  or from `allowed_origins`.
- There is no login. Anyone who can open the page can press the buttons.
- Profiles are trusted: they can run any AAO script or RPN code. Look through a profile from
  someone else before you use it.
