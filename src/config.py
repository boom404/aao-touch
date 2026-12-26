"""Loading and validating configuration from JSON files.

No external database is used; everything lives in ``config/settings.json`` and one JSON
file per aircraft under ``config/aircraft/``. All files are validated with Pydantic at
startup so that a malformed profile fails loudly and early instead of at runtime.
"""

from __future__ import annotations

import copy
import json
import logging
from pathlib import Path

from pydantic import ValidationError

from .models import Aircraft, Settings

logger = logging.getLogger("src.config")

# config/ lives next to the src package, i.e. <project>/config/.
CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
SETTINGS_FILE = CONFIG_DIR / "settings.json"
LOCAL_SETTINGS_NAME = "settings.local.json"  # personal overrides, ignored by git
AIRCRAFT_DIR = CONFIG_DIR / "aircraft"
LOCAL_PROFILE_SUFFIX = ".local.json"  # personal profiles, ignored by git


class ConfigError(RuntimeError):
    """Raised when configuration is missing or invalid."""


def _read_json(path: Path) -> dict:
    if not path.exists():
        raise ConfigError(f"configuration file not found: {path}")
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except OSError as exc:  # e.g. briefly locked by an editor while saving
        raise ConfigError(f"cannot read {path}: {exc}") from exc
    except ValueError as exc:  # malformed JSON or not UTF-8
        raise ConfigError(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"invalid JSON in {path}: top level must be an object")
    return data


def load_settings(path: Path = SETTINGS_FILE) -> Settings:
    """Load ``settings.json``, apply ``settings.local.json`` next to it, and validate.

    The local file is optional and only holds the settings that differ.
    """
    data = _read_json(path)
    local = path.with_name(LOCAL_SETTINGS_NAME)
    source = str(path)
    if local.exists():
        data.update(_read_json(local))
        source += f" + {local.name}"
    try:
        settings = Settings(**data)
    except ValidationError as exc:
        raise ConfigError(f"invalid settings ({source}):\n{exc}") from exc
    logger.info("Loaded settings from %s", source)
    return settings


_EMPTY_CELLS = {".", "", None}


def _expand_layouts(data: dict, path: Path) -> None:
    """Expand any ``layout`` 2D array on a page into widget row/col/spans + grid size.

    A page may, instead of per-widget positions, provide::

        "layout": [
          ["bat1",  "bat2",  "apu"],
          ["gauge", "gauge", "apu"],
          [".",     ".",     "apu"]
        ]

    Each widget id occupies a rectangular block; ``"."`` (or empty) is an empty cell.
    The widget's row/col/row_span/col_span and the page grid columns/rows are derived
    from this array.

    Widgets may also be defined once in an aircraft-level ``widgets`` block and referenced
    by id from any page's ``layout`` — so a widget (e.g. an IAS display) can be reused on
    several pages, positioned independently per page.

    Mutates ``data`` in place; raises ConfigError on problems.
    """
    # Aircraft-level shared widget pool (reusable, position-less definitions).
    pool: dict[str, dict] = {}
    for w in data.pop("widgets", []) or []:
        if isinstance(w, dict) and w.get("id"):
            pool[w["id"]] = w

    for page in data.get("pages", []):
        if not isinstance(page, dict):
            continue
        layout = page.pop("layout", None)
        if layout is None:
            continue
        page_id = page.get("id", "?")
        if not isinstance(layout, list) or not layout or not all(isinstance(r, list) for r in layout):
            raise ConfigError(f"page '{page_id}': 'layout' must be a non-empty list of rows")

        rows = len(layout)
        cols = max(len(r) for r in layout)

        # Bounding box (and filled-cell count) per widget id.
        boxes: dict[str, dict] = {}
        for r, line in enumerate(layout):
            for c, cell in enumerate(line):
                if cell in _EMPTY_CELLS:
                    continue
                b = boxes.get(cell)
                if b is None:
                    boxes[cell] = {"r0": r, "c0": c, "r1": r, "c1": c, "cells": 1}
                else:
                    b["r0"], b["c0"] = min(b["r0"], r), min(b["c0"], c)
                    b["r1"], b["c1"] = max(b["r1"], r), max(b["c1"], c)
                    b["cells"] += 1

        # Grid size comes from the array (gap preserved if already set).
        grid = page.setdefault("grid", {})
        grid["columns"], grid["rows"] = cols, rows
        grid.setdefault("gap", 12)

        widgets = page.setdefault("widgets", [])
        page_ids = {w.get("id") for w in widgets if isinstance(w, dict)}

        # Pull referenced-but-not-local widgets in from the shared pool.
        for cell_id in boxes:
            if cell_id in page_ids:
                continue
            if cell_id in pool:
                widgets.append(copy.deepcopy(pool[cell_id]))
                page_ids.add(cell_id)
            else:
                raise ConfigError(
                    f"page '{page_id}': layout references '{cell_id}' but no such widget is "
                    f"defined (neither on the page nor in the shared 'widgets' block)"
                )

        # Inject positions; every page widget must be placed somewhere in the layout.
        # Per-widget ``width`` / ``height`` are authoring sugar: they size the grid
        # column(s) / row(s) the widget occupies (in fr units, 1 = normal). Because the
        # sizing is derived from where the widget sits in the matrix, cells can be moved
        # around freely and the narrow column follows the widget. Compiles down to the
        # grid's ``col_widths`` / ``row_heights``.
        col_widths = [1.0] * cols
        row_heights = [1.0] * rows
        for w in widgets:
            if not isinstance(w, dict):
                continue
            b = boxes.get(w.get("id"))
            if b is None:
                raise ConfigError(
                    f"page '{page_id}': widget '{w.get('id')}' is not placed anywhere in 'layout'"
                )
            area = (b["r1"] - b["r0"] + 1) * (b["c1"] - b["c0"] + 1)
            if b["cells"] != area:
                raise ConfigError(
                    f"page '{page_id}': widget '{w.get('id')}' does not form a solid rectangle in 'layout'"
                )
            w["row"], w["col"] = b["r0"] + 1, b["c0"] + 1
            w["row_span"], w["col_span"] = b["r1"] - b["r0"] + 1, b["c1"] - b["c0"] + 1
            width, height = w.pop("width", None), w.pop("height", None)
            if width is not None:
                for c in range(b["c0"], b["c1"] + 1):
                    col_widths[c] = width
            if height is not None:
                for r in range(b["r0"], b["r1"] + 1):
                    row_heights[r] = height

        # Only emit explicit track sizes when a widget opted in, and never clobber sizes
        # the page set by hand.
        if any(x != 1.0 for x in col_widths):
            grid.setdefault("col_widths", col_widths)
        if any(x != 1.0 for x in row_heights):
            grid.setdefault("row_heights", row_heights)


def profile_path(aircraft_id: str, directory: Path = AIRCRAFT_DIR) -> Path:
    """Return the file a profile is read from.

    ``<id>.local.json`` replaces ``<id>.json`` completely; the two are never merged.
    """
    local = directory / f"{aircraft_id}{LOCAL_PROFILE_SUFFIX}"
    return local if local.exists() else directory / f"{aircraft_id}.json"


def load_aircraft(aircraft_id: str, directory: Path = AIRCRAFT_DIR) -> Aircraft:
    """Load and validate a single aircraft profile by id."""
    path = profile_path(aircraft_id, directory)
    data = _read_json(path)
    try:
        _expand_layouts(data, path)
    except (TypeError, AttributeError, ValueError) as exc:
        # Valid JSON of the wrong shape (e.g. a list where an id is expected).
        raise ConfigError(f"malformed layout in {path}: {exc}") from exc
    try:
        aircraft = Aircraft(**data)
    except ValidationError as exc:
        raise ConfigError(f"invalid aircraft profile ({path}):\n{exc}") from exc
    if aircraft.id != aircraft_id:
        logger.warning(
            "aircraft file '%s' declares id '%s'; using file id for lookups",
            path.name, aircraft.id,
        )
    n_widgets = sum(len(p.widgets) for p in aircraft.pages)
    logger.info(
        "Loaded aircraft '%s' (%s) from %s: %d page(s), %d widget(s)",
        aircraft.id, aircraft.name, path.name, len(aircraft.pages), n_widgets,
    )
    return aircraft


def list_aircraft_ids(directory: Path = AIRCRAFT_DIR) -> list[str]:
    """Return the ids of all aircraft profiles found on disk (sorted).

    A profile and its ``.local.json`` replacement share one id.
    """
    if not directory.exists():
        return []
    return sorted({
        p.name.removesuffix(LOCAL_PROFILE_SUFFIX).removesuffix(".json")
        for p in directory.glob("*.json")
    })


def load_all_aircraft(directory: Path = AIRCRAFT_DIR) -> dict[str, Aircraft]:
    """Load every aircraft profile. Invalid profiles raise immediately."""
    result: dict[str, Aircraft] = {}
    for aircraft_id in list_aircraft_ids(directory):
        result[aircraft_id] = load_aircraft(aircraft_id, directory)
    return result
