# Troubleshooting

The top right corner shows two states: the connection between your **device and the PC** (*online*)
and between the **PC and AAO** (*AAO ok*). It tells you where to look. The window opened by
`start.bat` shows warnings and errors.

## The page does not open on the tablet

- Check on the PC that <http://localhost:8000> works.
- Tablet and PC must be in the same network. Guest Wi-Fi is often separated.
- Allow inbound connections on TCP port 8000 for private networks in the Windows Firewall.
- The IP address of the PC may have changed. Check it again with `ipconfig`.

## The page opens but stays on "reconnecting…"

- Is the `start.bat` window still open? Pressing Ctrl+C in it stops the server, even if you only
  wanted to copy text. To copy, select the text and press Enter. To start again, close the window
  and double-click `start.bat`.
- Behind a proxy, WebSocket connections and the original host name must be passed on. See
  [Tablet setup](tablet-setup.md#https-with-a-reverse-proxy).

## AAO is shown as down

- Start AAO **as administrator** and check that the WebAPI is enabled. The two small LEDs at the
  bottom right of the AAO window show its status.
- If you changed the port in AAO (*Tools → Configure WebAPI Port*), change `aao_base_url` in
  your [settings](configuration.md#settings) as well.
- Use `127.0.0.1` in `aao_base_url`, not `localhost`.
- If a firewall blocks port `43380`, add an inbound **and** an outbound rule for the port. Allowing
  only the AAO program is not enough.

## A button does nothing

- **It flashes red:** the command did not reach AAO.
- **No button works in an included profile:** the [AAO scripts](../README.md#aao-scripts) are not
  imported yet.
- **Nothing happens in the aircraft:** the script or variable name in the profile is probably
  wrong, or the script does not exist in your AAO. Compare it under *Scripting → Manage RPN
  scripts*.
- **The aircraft reacts but the button does not light up:** the variable under `state` is wrong.
  Look it up in AAO under *Observe Variables*.

## A gauge or display shows `---`

AAO has not delivered a value. Check that the simulator is running and that the variable and its
unit are spelled correctly.

## My profile change does not show up

- Only the profile currently shown is reloaded.
- If there is a `.local.json` file for the aircraft, only that one is used.
- If the file contains a mistake, the last working version stays. The `start.bat` window explains
  what is wrong.

## The wrong aircraft is shown

See [Automatic aircraft switching](configuration.md#automatic-aircraft-switching).
