# Aircraft profiles

A profile describes the panel of one aircraft: which buttons and displays exist, what they do and
where they sit. Each profile is a JSON file in `config/aircraft/`.

- [Change an included profile](#change-an-included-profile)
- [A small example](#a-small-example)
- [Layout](#layout)
- [Button actions](#button-actions)
- [Button states](#button-states)
- [Reading values](#reading-values)
- [Widget types](#widget-types)

**Tip:** keep the panel open while you edit. The profile currently shown is reloaded as soon as you
save, and the open page stays open. If the file contains a mistake, the last working version stays
and the `start.bat` window tells you what is wrong.

## Change an included profile

Do not edit the included files, an update can overwrite them. Work on a copy:

1. Copy the profile and add `.local` to the name, for example `b777.json` to `b777.local.json`.
2. Change the copy. Leave its `id` as it is.

AAO-Touch now uses your copy instead of the included profile, also for automatic switching. Git
ignores the file, so updates do not touch it. Delete it to return to the included profile.

Your copy replaces the whole profile. Improvements to the included one do not appear in it, so
compare the two after an update.

## A small example

Save this as `config/aircraft/my_aircraft.json`:

```json
{
  "id": "my_aircraft",
  "name": "My aircraft",
  "match": ["*my aircraft*"],
  "widgets": [
    { "id": "beacon", "type": "button", "label": "BEACON",
      "press_action": { "event": "TOGGLE_BEACON_LIGHTS" },
      "state": { "variable": "A:LIGHT BEACON, Bool", "active_when": 1 } },
    { "id": "landing", "type": "button", "label": "LANDING",
      "press_action": { "event": "LANDING_LIGHTS_TOGGLE" },
      "state": { "variable": "A:LIGHT LANDING, Bool", "active_when": 1 } },
    { "id": "ias", "type": "display", "label": "IAS", "unit": "kt", "decimals": 0,
      "format": "{value} {unit}",
      "value_variable": "A:AIRSPEED INDICATED, knots" }
  ],
  "pages": [
    {
      "id": "main",
      "label": "MAIN",
      "grid": { "gap": 12 },
      "layout": [
        ["beacon", "landing", "landing", "ias"],
        [".",      "landing", "landing", "ias"]
      ]
    }
  ]
}
```

- `id` is the file name without `.json`.
- `match` selects the profile
  [automatically](configuration.md#automatic-aircraft-switching). To show it right away, set
  `active_aircraft` to `my_aircraft` and `autoswitch` to `false` in
  [`settings.local.json`](configuration.md#settings) and restart.
- `widgets` defines each button or display once.
- `pages` are the tabs at the top. Add an entry to get another tab.

This example uses standard simulator events. Complex aircraft often ignore those and need their own
[scripts or variables](#button-actions).

## Layout

You draw the page as a table of widget ids. To move a widget, move its id.

- Repeat an id in neighbouring cells to make the widget larger. The cells must form a rectangle. In
  the example, `landing` covers two by two cells.
- `"."` leaves a cell empty.
- `gap` is the space between cells in pixels.
- The same widget can be used on several pages.

### Narrow columns and rows

All cells have the same size. `width` and `height` on a widget change the column or row it is in:
`1` is normal, `0.4` is 40 %. This is mostly useful for [separators](#separator).

You can also set the sizes for the whole page. These take precedence:

```json
"grid": { "gap": 12, "col_widths": [1, 1, 0.4, 1] }
```

`row_heights` works the same way.

### Placing widgets without a layout

Instead of `layout`, a page can have its own `widgets` list with a position for each widget: `row`
and `col`, counted from 1, and optionally `row_span` and `col_span`. The `grid` then needs
`columns` and `rows`.

## Button actions

An action uses exactly **one** of these:

| Field | What it does | Example |
|---|---|---|
| `event` | Runs an AAO script or a simulator event | `{ "event": "aao_touch-fenix_a320_nose" }` |
| `rpn` | Runs RPN code directly | `{ "rpn": "1 (>L:S_OH_ELEC_BAT1)" }` |
| `set_var` | Writes a value to an L:Var | `{ "set_var": "S_OH_EXT_LT_NOSE", "value": 2 }` |

You find your scripts in AAO under *Scripting → Manage RPN scripts*. The name for `event` is
`group-script`, without `K:` or brackets.

The included profiles use the scripts from
[`config/aao/aao_touch_scripts.xml`](../config/aao/aao_touch_scripts.xml), named `aao_touch-<profile>_<function>`.
You can use your own scripts just as well.

A button has up to three actions:

| Field | When it runs |
|---|---|
| `press_action` | When you touch the button (required) |
| `repeat_action` | Again and again while you hold it, every `repeat_interval_ms` milliseconds (default 250, at least 50) |
| `release_action` | When you let go |

If the device loses its connection while you hold a button, `release_action` still runs, after 12
seconds at the latest.

## Button states

`state` tells the button what to show. It always follows the aircraft, never the touch itself.

On or off, lit when the variable has the value `active_when`:

```json
"state": { "variable": "L:S_OH_EXT_LT_BEACON, Number", "active_when": 1 }
```

Several positions:

```json
"state": {
  "variable": "L:S_OH_EXT_LT_NOSE, Number",
  "states": [
    { "when": 0, "label": "OFF",  "style": "off" },
    { "when": 1, "label": "TAXI", "style": "warning" },
    { "when": 2, "label": "T.O",  "style": "active" }
  ]
}
```

| `style` | Color |
|---|---|
| `off` | gray |
| `active` | green |
| `warning` | amber |
| `danger` | red |

An on/off button can have a `style` inside `state` too, for example to light up amber. With
`disabled_when`, the button cannot be pressed while the variable has that value.

## Reading values

`variable` and `value_variable` take an AAO expression **without the outer brackets**:

| Example | Reads |
|---|---|
| `A:AIRSPEED INDICATED, knots` | a simulator variable with its unit |
| `L:S_OH_EXT_LT_NOSE, Number` | an L:Var of the aircraft |
| `L:myscript, String` | text instead of a number |
| `S:(L:LIGHT_A, Number) 1 == if{ 2 } els{ 0 }` | the result of RPN code |

The last form combines several variables into one state. The APU START button in
`fenix_a320.json` uses it to tell OFF, AVAIL and ON apart.

You find variable names in AAO under *Observe Variables*. In the Fenix A320, `S_OH_...` is the
position of a switch and `I_OH_...` its light, with `_U` for the upper and `_L` for the lower half.

## Widget types

Every widget needs an `id` and a `type`. The examples below go into the `widgets` list.

| Type | Shows |
|---|---|
| [`button`](#button) | something to press, with its state |
| [`display`](#display) | one value |
| [`multiline`](#multiline) | several values below each other |
| [`gauge`](#gauge) | a round gauge with a needle |
| [`slider`](#slider) | the position of a lever, such as the flaps |
| [`annunciator`](#annunciator) | a row of cockpit lamps, such as LDG GEAR |
| [`label`](#label-and-spacer) | fixed text |
| [`separator`](#separator) | a dividing line |
| [`spacer`](#label-and-spacer) | nothing |

### Button

```json
{ "id": "nose", "type": "button", "label": "NOSE",
  "press_action": { "event": "aao_touch-fenix_a320_nose" },
  "state": { "variable": "L:S_OH_EXT_LT_NOSE, Number", "active_when": 2 } }
```

`label` and `press_action` are required. See [actions](#button-actions) and
[states](#button-states).

### Display

```json
{ "id": "alt", "type": "display", "label": "ALT",
  "value_variable": "A:INDICATED ALTITUDE, feet",
  "unit": "ft", "decimals": 0, "format": "{value} {unit}" }
```

The unit only appears if `format` contains `{unit}`. More options, mainly for autopilot panels:

| Field | Effect |
|---|---|
| `style: "fcu"` | Amber digits on black, like an Airbus FCU |
| `pad` | Fill with leading zeros to this many digits: `3` shows `075` |
| `signed` | `true` puts a `+` in front of positive values |
| `scale` | Multiply the value before showing it |
| `dashed_when` | Show dashes while this variable is not zero |
| `dashes` | How many dashes, default `"---"` |
| `dot_when` | Show the "managed" dot while this variable is not zero |
| `alt` | Show something else while a variable is not zero, see below |

With `alt`, a display can switch between two values, for example from speed to Mach:

```json
{ "id": "fcu_spd", "type": "display", "style": "fcu", "label": "SPD",
  "value_variable": "L:N_FCU_SPEED, Number", "decimals": 0,
  "dashed_when": "L:B_FCU_SPEED_DASHED, Number",
  "dot_when": "L:I_FCU_SPEED_MANAGED, Number",
  "alt": { "when": "L:I_FCU_MACH_MODE, Number",
           "value_variable": "L:N_FCU_SPEED, Number",
           "label": "MACH", "format": ".{value}", "pad": 2 } }
```

Inside `alt`, `when` and `value_variable` are required. `label`, `decimals`, `format`, `pad` and
`scale` replace the normal settings if given.

### Multiline

```json
{ "id": "pfd", "type": "multiline", "label": "FLIGHT",
  "rows": [
    { "label": "IAS", "value_variable": "A:AIRSPEED INDICATED, knots",
      "unit": "kt", "decimals": 0, "format": "{value} {unit}" },
    { "label": "ALT", "value_variable": "A:INDICATED ALTITUDE, feet",
      "unit": "ft", "decimals": 0, "format": "{value} {unit}" }
  ] }
```

### Gauge

```json
{ "id": "eng1_n1", "type": "gauge", "label": "ENG 1 N1",
  "value_variable": "A:TURB ENG N1:1, percent",
  "min": 0, "max": 110, "unit": "%", "decimals": 1,
  "warning_from": 95, "danger_from": 100 }
```

`min` and `max` are required. `warning_from` and `danger_from` mark the amber and red range.

### Slider

Shows a lever with fixed positions. It only displays the position, you cannot drag it.

```json
{ "id": "flaps", "type": "slider", "label": "FLAPS",
  "value_variable": "L:S_FC_FLAPS, Number",
  "orientation": "vertical",
  "steps": [
    { "value": 0, "label": "0" },
    { "value": 1, "label": "1+F" },
    { "value": 2, "label": "2" },
    { "value": 3, "label": "3" },
    { "value": 4, "label": "FULL", "style": "active" }
  ] }
```

The step closest to the current value is highlighted. `orientation` is `vertical` (default) or
`horizontal`. A step can have its own `style`: `active`, `warning` or `danger`.

### Annunciator

Small cockpit lamps side by side, each with an upper and a lower half. It only displays them.

```json
{ "id": "ldg_gear", "type": "annunciator", "label": "LDG GEAR",
  "lamps": [
    { "upper_variable": "L:I_MIP_GEAR_1_U, Number", "lower_variable": "L:I_MIP_GEAR_1_L, Number" },
    { "upper_variable": "L:I_MIP_GEAR_2_U, Number", "lower_variable": "L:I_MIP_GEAR_2_L, Number" }
  ] }
```

A half lights up while its variable is above zero. By default the upper half shows a red `UNLK` and
the lower half a green triangle. Change this with `upper_text`, `lower_text`, `upper_style` and
`lower_style` (`active`, `warning` or `danger`).

### Separator

```json
{ "id": "sep_apu", "type": "separator", "label": "APU",
  "orientation": "vertical", "width": 0.1, "label_up": true }
```

Fill a whole column or row of the layout with its id.

| Field | Effect |
|---|---|
| `orientation` | `vertical`, `horizontal` or `auto` (default, depends on the shape of the cell) |
| `thickness` | Width of the line in pixels, default `2` |
| `label` | Optional text in the middle of the line |
| `label_up` | `true` makes the text on a vertical line read from bottom to top |
| `width`, `height` | [Makes the column or row narrower](#narrow-columns-and-rows) |

### Label and spacer

```json
{ "id": "title", "type": "label", "label": "ELECTRICAL" }
```

```json
{ "id": "gap1", "type": "spacer" }
```

A `spacer` does the same as `"."` in the layout. You only need it on pages without `layout`.
