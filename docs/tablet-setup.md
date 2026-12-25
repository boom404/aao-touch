# Tablet setup

Opening `http://<pc-ip>:8000` in the browser is enough to use the panel. This page is about the
extras: a fullscreen app with its own icon, and a display that stays on during the flight.

Browsers only allow both over **HTTPS** with a certificate the tablet trusts. Over plain `http://`
you can still add a shortcut to the home screen, but it may open as a normal browser tab, and the
display goes dark after the tablet's usual timeout.

| | `http://` | `https://` |
|---|---|---|
| Buttons, gauges, displays | yes | yes |
| Installable as an app | no | yes |
| Keeps the display on | no | yes |

If you only want the display to stay on, raising the screen timeout in the tablet's settings is
the easier way.

## HTTPS with a reverse proxy

Put a proxy such as Caddy, Traefik or nginx in front of AAO-Touch:

- Give it its **own host name**, for example `https://aao.example.lan/`. A subpath such as
  `https://example.lan/aao/` does not work.
- Forward to `http://<pc-ip>:8000`.
- Pass on WebSocket connections for `/ws`.
- Pass on the original host name, as `Host` or `X-Forwarded-Host`. Otherwise AAO-Touch rejects the
  connection. If your proxy cannot do this, add its address to
  [`allowed_origins`](configuration.md#settings) in `config/settings.local.json`.

Caddy and Traefik handle the last two points by default. For nginx:

```nginx
location / {
    proxy_pass http://192.168.178.50:8000;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
}
```

Then open the address in Chrome on the tablet and choose **Install app** from the menu.

## Trying it without a proxy

For a test on a single Android tablet, Chrome can treat the plain address as secure:

1. Open `chrome://flags`.
2. Find *Insecure origins treated as secure* and add `http://<pc-ip>:8000`.
3. Restart Chrome completely.

The display then stays on. You usually still get a browser tab instead of a separate app window.
