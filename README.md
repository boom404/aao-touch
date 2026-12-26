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
2. Import the button scripts into AAO, see [AAO scripts](#aao-scripts).
3. Start the simulator and AAO.
4. Double-click **`start.bat`**. The first start takes a little longer because it installs what it
   needs.
5. Open <http://localhost:8000> on the PC. **online** and **AAO ok** in the top right corner mean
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
| iniBuilds A350 | MAIN, AP, ENG, ADIRS, COM |
| PMDG 777 | LIGHTS, APU |

## AAO scripts

The buttons call scripts that have to exist in your AAO. They are included in
[`config/aao/aao_touch_scripts.xml`](config/aao/aao_touch_scripts.xml). Import them once, and again when an
update changes the file:

1. Start AAO **without the simulator**. AAO cannot import while it is connected.
2. Open *Scripting → Import scripts* and choose `config/aao/aao_touch_scripts.xml`.

All scripts are in the group `aao_touch`, so they do not get in the way of your own.

## Documentation

- [Tablet setup](docs/tablet-setup.md): fullscreen app, HTTPS and keeping the display on
- [Start with the simulator](docs/autostart.md): launch AAO-Touch automatically through `exe.xml`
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
