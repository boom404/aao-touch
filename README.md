![AAO-Touch: touch panels for Microsoft Flight Simulator](docs/images/banner.png)

# Your cockpit, on a tablet

Turn a tablet or phone into a touch panel for **Microsoft Flight Simulator**. Buttons, gauges and
displays run in the browser and talk to your aircraft through **Axis and Ohs (AAO)**. No Stream
Deck, no cloud, no subscription.

![The Fenix A320 page with lights, APU, engine and FCU sections](docs/images/fenix-a320.png)

- **Shows the real cockpit state.** A button lights up when the switch in the aircraft has moved,
  not just because you touched it.
- **Follows your aircraft.** Load another aircraft and the matching panel appears.
- **Yours to change.** Panels are plain JSON files. Save a change and the tablet updates at once.

## What you need

- Windows with 64-bit [Python](https://www.python.org/downloads/) 3.12 or newer
- Microsoft Flight Simulator
- Axis and Ohs by Lorby-SI, **started as administrator**, with its WebAPI enabled
- A tablet, phone or second screen with a modern browser

## Get started

1. Download or clone this repository.
2. Start the simulator and AAO.
3. Double-click **`start.bat`**. The first start takes a little longer because it installs what it
   needs.
4. Open <http://localhost:8000> on the PC. **online** and **AAO ok** in the top right corner mean
   that everything is connected.

## Open it on your tablet

1. On the PC, open a Command Prompt and run `ipconfig`. Note the **IPv4 Address**, for example
   `192.168.178.50`.
2. On the tablet, in the same Wi-Fi, open `http://192.168.178.50:8000` with your own address.

If the page does not load, allow inbound connections on **TCP port 8000** for private networks in
the Windows Firewall.

To run it fullscreen like an app and keep the display on, see [Tablet setup](docs/tablet-setup.md).

## Included aircraft

| Aircraft | Pages |
|---|---|
| Fenix A320 | MAIN, N1 / SPD |
| iFly 737 MAX 8 | LIGHTS, N1 / SPD, OVHD |
| PMDG 777 | LIGHTS, APU |

Many buttons call AAO scripts, for example those in the group `FENIX_A3XX`. The scripts are **not
part of this repository**. If they are missing in your AAO, or have other names, the button does
nothing until you [adjust the profile](docs/profiles.md#button-actions).

## Documentation

- [Tablet setup](docs/tablet-setup.md): fullscreen app, HTTPS and keeping the display on
- [Configuration](docs/configuration.md): settings and automatic aircraft switching
- [Aircraft profiles](docs/profiles.md): change a panel or build your own
- [Troubleshooting](docs/troubleshooting.md): when something does not connect or respond
- [Development](docs/development.md): how it works, running without a simulator, tests

## Security

There is **no login**. Everyone in your network who can open the page can press the buttons, so use
it only in a network you trust and never expose it to the internet.
[More on what the browser can and cannot do](docs/development.md#security-model).

## License

[MIT](LICENSE)
