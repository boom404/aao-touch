# Configuration

Everything you can change is in the `config` folder:

```
config/
├── settings.json          server settings
├── settings.local.json    your own settings (optional, you create it)
├── aao/
│   └── aao_touch_scripts.xml    button scripts to import into AAO
└── aircraft/              one profile per aircraft
    ├── b777.json
    ├── b777.local.json    your own version of a profile (optional, you create it)
    ├── fenix_a320.json
    ├── ifly_b38m.json
    └── ini_a350.json
```

This page covers `settings.json` and automatic switching. What goes into a profile is described in
[Aircraft profiles](profiles.md), including how to
[change an included one](profiles.md#change-an-included-profile) without losing it in an update.
How to import the scripts in `aao` is described under [AAO scripts](../README.md#aao-scripts).

## Settings

Put your own settings into a new file `config/settings.local.json`. It only needs what differs from
`settings.json`:

```json
{
  "allowed_origins": ["https://aao.example.lan"]
}
```

Git ignores this file, so updates do not overwrite it and your addresses stay private. Changes to
either file take effect after a restart. Profile changes do not need one.

| Setting | Bundled value | Meaning |
|---|---|---|
| `active_aircraft` | `"fenix_a320"` | Profile shown at startup: the file name without `.json` |
| `autoswitch` | `true` | Follow the aircraft loaded in the simulator |
| `aao_base_url` | `"http://127.0.0.1:43380/webapi"` | Address of the AAO WebAPI. Change it if you use another port in AAO |
| `host` | `"0.0.0.0"` | `0.0.0.0` allows other devices to connect, `127.0.0.1` only this PC |
| `port` | `8000` | Port of the web page |
| `poll_interval_ms` | `250` | How often values are read from AAO, in milliseconds |
| `request_timeout_seconds` | `2.0` | How long to wait for an answer from AAO |
| `websocket_ping_interval_seconds` | `20` | How often the server checks the connection to each device, `0` turns it off |
| `float_tolerance` | `0.0001` | Smaller changes of a value are ignored |
| `log_level` | `"INFO"` | `"DEBUG"` shows more, `"WARNING"` less |
| `allowed_origins` | not set | Extra addresses whose pages may connect, for example `["https://aao.example.lan"]`. Only needed behind [some proxies](tablet-setup.md#https-with-a-reverse-proxy) |

## Automatic aircraft switching

With `autoswitch` on, AAO-Touch reads the title of the loaded aircraft every two seconds and
compares it with the `match` patterns of all profiles:

```json
{
  "id": "ifly_b38m",
  "name": "iFly 737 MAX 8",
  "match": ["*ifly*737*max*8*", "*737 max 8*", "*b38m*"]
}
```

- `*` stands for any text. Upper and lower case do not matter.
- If several profiles match, the one with the longest matching pattern wins.
- If none matches, the current panel stays. The log then shows the title, so you can copy it into a
  pattern: `no profile matches sim aircraft '...'`.
- A profile without `match` is never selected automatically.

To always use the same profile, set `autoswitch` to `false` and choose it with `active_aircraft`
in your `settings.local.json`.
