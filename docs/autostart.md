# Start with the simulator

Microsoft Flight Simulator can start other programs together with itself. They are listed in a file
called `exe.xml`. Add AAO-Touch there and you no longer have to double-click `start.bat` before a
flight.

## Before you begin

- Start `start.bat` once by hand and check that <http://localhost:8000> works. The first start
  installs what AAO-Touch needs.
- Close the simulator.

## 1. Find exe.xml

Press **Windows + R**, paste the folder for your version and press Enter:

| Simulator | Folder |
|---|---|
| MSFS 2024, Microsoft Store / Xbox app | `%LOCALAPPDATA%\Packages\Microsoft.Limitless_8wekyb3d8bbwe\LocalCache` |
| MSFS 2024, Steam | `%APPDATA%\Microsoft Flight Simulator 2024` |
| MSFS 2020, Microsoft Store / Xbox app | `%LOCALAPPDATA%\Packages\Microsoft.FlightSimulator_8wekyb3d8bbwe\LocalCache` |
| MSFS 2020, Steam | `%APPDATA%\Microsoft Flight Simulator` |

If the file exists, **make a copy of it first**. Other add-ons use it too, and a mistake in it can
keep all of them from starting.

## 2. Add AAO-Touch

Open `exe.xml` in a text editor and insert this block directly **above** the last line,
`</SimBase.Document>`. Leave the other entries as they are.

```xml
  <Launch.Addon>
    <Name>AAO-Touch</Name>
    <Disabled>False</Disabled>
    <ManualLoad>False</ManualLoad>
    <Path>C:\Windows\System32\cmd.exe</Path>
    <CommandLine>/c call "C:\aao-touch\start.bat"</CommandLine>
    <NewConsole>True</NewConsole>
  </Launch.Addon>
```

Replace `C:\aao-touch\start.bat` with the location of your own `start.bat` and keep the quotation
marks. If the path contains an `&`, write it as `&amp;`.

`start.bat` is a script, not a program, so the entry starts the Windows command prompt, which then
runs it.

### If there is no exe.xml

Create a new text file named `exe.xml` in the folder. Make sure it does not end up as
`exe.xml.txt`. Complete content:

```xml
<?xml version="1.0" encoding="utf-8"?>
<SimBase.Document Type="Launch" version="1,0">
  <Descr>Launch</Descr>
  <Filename>EXE.xml</Filename>
  <Disabled>False</Disabled>
  <Launch.ManualLoad>False</Launch.ManualLoad>
  <Launch.Addon>
    <Name>AAO-Touch</Name>
    <Disabled>False</Disabled>
    <ManualLoad>False</ManualLoad>
    <Path>C:\Windows\System32\cmd.exe</Path>
    <CommandLine>/c call "C:\aao-touch\start.bat"</CommandLine>
    <NewConsole>True</NewConsole>
  </Launch.Addon>
</SimBase.Document>
```

## 3. Try it

Start the simulator. The AAO-Touch window opens while it loads. It does not matter whether AAO is
already running: the panel connects as soon as AAO is there.

The window stays open when you quit the simulator. Close it yourself if you no longer need it.

## If it does not start

- **No window appears:** check the path in `<CommandLine>` and that you edited the file of the
  right simulator version.
- **Other add-ons no longer start either:** the file contains a mistake. Open it in a browser, which
  shows where, or restore your copy.
- **The window reports that the address or port is already in use:** AAO-Touch is still running from
  before. Close the new window and keep using the old one, or close both and run `start.bat`.

To turn the automatic start off again, set `<Disabled>` to `True` in the AAO-Touch block.

For everything else, see [Troubleshooting](troubleshooting.md).
