"""Pydantic models for configuration and WebSocket messages.

These models are the single source of truth for what a valid settings file, aircraft
profile and WebSocket message look like. All validation happens here so that the rest
of the application can assume well-formed data.

Security note: aircraft profiles are authored server-side. The browser only ever sends
a ``widget_id``; it never sends AAO references, script names or file paths. The fields
below that hold AAO references (``event`` / ``rpn`` / ``set_var`` / ``*_variable``) are
therefore only ever populated from trusted local JSON, never from client input.
"""

from __future__ import annotations

import logging
from typing import Annotated, Literal, Optional, Union
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

logger = logging.getLogger("src.config")


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
class Settings(BaseModel):
    """Server settings, loaded from ``config/settings.json``."""

    model_config = ConfigDict(extra="forbid")

    host: str = "0.0.0.0"
    port: int = Field(default=8000, ge=1, le=65535)
    aao_base_url: str = "http://127.0.0.1:43380/webapi"
    poll_interval_ms: int = Field(default=250, gt=0)
    active_aircraft: str
    request_timeout_seconds: float = Field(default=2.0, gt=0)
    websocket_ping_interval_seconds: int = Field(default=20, ge=0)
    log_level: str = "INFO"
    # Numeric values closer together than this are treated as unchanged.
    float_tolerance: float = Field(default=1e-6, ge=0)
    # When true, a background task reads the sim aircraft title (A:TITLE) and switches
    # ``active_aircraft`` to whichever profile's ``match`` patterns fit. ``active_aircraft``
    # remains the startup default / fallback when nothing matches.
    autoswitch: bool = False
    # Extra host names whose pages may open the WebSocket. Only needed behind a proxy that
    # passes on neither the original Host nor X-Forwarded-Host, e.g. ["aao.example.lan"].
    # Full URLs are accepted too and reduced to their host name.
    allowed_origins: list[str] = Field(default_factory=list)

    @field_validator("allowed_origins")
    @classmethod
    def _host_names_only(cls, value: list[str]) -> list[str]:
        hosts = []
        for entry in value:
            entry = entry.strip()
            host = urlsplit(entry if "://" in entry else f"//{entry}").hostname
            if not host:
                raise ValueError(f"'{entry}' is not a host name or URL")
            hosts.append(host)
        return hosts


# ---------------------------------------------------------------------------
# AAO actions (write) and state (read)
# ---------------------------------------------------------------------------
class Action(BaseModel):
    """A single write to AAO. Exactly one of ``event`` / ``rpn`` / ``set_var`` is set.

    - ``event``   -> AAO ``K:`` trigger, e.g. ``"Fenix-APU_MASTER"`` or sim event ``"AP_MASTER"``.
    - ``rpn``     -> AAO ``S:`` script code sent verbatim, e.g. ``"1 (>L:S_OH_ELEC_BAT1)"``.
    - ``set_var`` -> writes ``value`` to an L:Var, e.g. ``set_var="S_OH_EXT_LT_NOSE"``.
    """

    model_config = ConfigDict(extra="forbid")

    event: Optional[str] = None
    rpn: Optional[str] = None
    set_var: Optional[str] = None
    value: float = 1.0

    @model_validator(mode="after")
    def _exactly_one(self) -> "Action":
        chosen = [f for f in (self.event, self.rpn, self.set_var) if f]
        if len(chosen) != 1:
            raise ValueError("action must set exactly one of: event, rpn, set_var")
        return self


class StateMapping(BaseModel):
    """One discrete state of a multi-state button (e.g. OFF / TAXI / T.O)."""

    model_config = ConfigDict(extra="forbid")

    when: float
    label: Optional[str] = None
    style: str = "active"


class StateSpec(BaseModel):
    """How a button derives its visual state from an AAO read variable."""

    model_config = ConfigDict(extra="forbid")

    variable: Optional[str] = None
    active_when: Optional[float] = None
    disabled_when: Optional[float] = None
    states: Optional[list[StateMapping]] = None
    # Optional color for a binary button's active state (off/warning/danger/active).
    # Defaults to the green "active" look. Ignored when multi-state ``states`` is used.
    style: Optional[str] = None


# ---------------------------------------------------------------------------
# Widgets
# ---------------------------------------------------------------------------
class _WidgetBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    row: int = Field(ge=1)
    col: int = Field(ge=1)
    row_span: int = Field(default=1, ge=1)
    col_span: int = Field(default=1, ge=1)


class ButtonWidget(_WidgetBase):
    type: Literal["button"]
    label: str
    press_action: Action
    release_action: Optional[Action] = None
    repeat_action: Optional[Action] = None
    repeat_interval_ms: Optional[int] = Field(default=None, gt=0)
    state: Optional[StateSpec] = None


class GaugeWidget(_WidgetBase):
    type: Literal["gauge"]
    label: Optional[str] = None
    value_variable: str
    min: float
    max: float
    unit: Optional[str] = None
    decimals: int = Field(default=0, ge=0)
    warning_from: Optional[float] = None
    danger_from: Optional[float] = None

    @model_validator(mode="after")
    def _min_lt_max(self) -> "GaugeWidget":
        if self.min >= self.max:
            raise ValueError(f"gauge '{self.id}': min ({self.min}) must be < max ({self.max})")
        return self


class DisplayAlt(BaseModel):
    """Alternate source for a display, used while ``when`` reads truthy (non-zero).

    Example: show ground speed instead of IAS while on the ground.
    """

    model_config = ConfigDict(extra="forbid")

    when: str               # AAO read reference; non-zero => use this alternate
    value_variable: str
    label: Optional[str] = None
    # Presentation overrides while the alternate is active (None => keep the display's own).
    decimals: Optional[int] = Field(default=None, ge=0)
    format: Optional[str] = None
    pad: Optional[int] = Field(default=None, ge=0)
    scale: Optional[float] = None


class DisplayWidget(_WidgetBase):
    type: Literal["display"]
    label: Optional[str] = None
    value_variable: str
    unit: Optional[str] = None
    decimals: Optional[int] = Field(default=None, ge=0)
    format: str = "{value}"
    alt: Optional[DisplayAlt] = None
    # Autopilot-panel extras (e.g. an Airbus FCU window):
    pad: int = Field(default=0, ge=0)       # zero-pad the integer part to this many digits
    signed: bool = False                    # prefix positive values with "+"
    scale: float = 1.0                      # factor applied to the value before display
    dashed_when: Optional[str] = None       # non-zero => show ``dashes`` instead of the value
    dashes: str = "---"
    dot_when: Optional[str] = None          # non-zero => show the "managed" dot
    style: Optional[Literal["fcu"]] = None  # "fcu" => amber on black, like an Airbus FCU


class MultilineRow(BaseModel):
    """One value line inside a ``multiline`` widget (a mini display).

    Each row carries its own AAO read reference plus its own presentation, so a single
    cell can stack e.g. IAS / ALT / V/S, each formatted independently.
    """

    model_config = ConfigDict(extra="forbid")

    value_variable: str
    label: Optional[str] = None
    unit: Optional[str] = None
    decimals: Optional[int] = Field(default=None, ge=0)
    format: str = "{value}"


class MultilineWidget(_WidgetBase):
    """Several read-only value lines stacked in one cell (e.g. IAS / ALT / V/S)."""

    type: Literal["multiline"]
    label: Optional[str] = None
    rows: list[MultilineRow] = Field(min_length=1)


class Lamp(BaseModel):
    """One annunciator with an upper and a lower half, lit while its variable is non-zero."""

    model_config = ConfigDict(extra="forbid")

    upper_variable: str
    lower_variable: str


class AnnunciatorWidget(_WidgetBase):
    """A row of small read-only cockpit lamps in one cell (e.g. LDG GEAR)."""

    type: Literal["annunciator"]
    label: Optional[str] = None
    lamps: list[Lamp] = Field(min_length=1)
    upper_text: str = "UNLK"
    lower_text: str = "\u25bc"
    upper_style: Literal["active", "warning", "danger"] = "danger"
    lower_style: Literal["active", "warning", "danger"] = "active"


class LabelWidget(_WidgetBase):
    type: Literal["label"]
    label: str


class SpacerWidget(_WidgetBase):
    type: Literal["spacer"]


class SeparatorWidget(_WidgetBase):
    """A non-interactive divider line used to group widgets visually.

    ``orientation`` controls the line direction:
    - ``horizontal`` -> a line across the cell, separating top from bottom.
    - ``vertical``   -> a line down the cell, separating left from right.
    - ``auto`` (default) -> the client picks based on the cell's shape: a wide cell
      becomes horizontal, a tall cell vertical.

    An optional ``label`` is rendered centered on the line (e.g. "LIGHTS", "APU").
    """

    type: Literal["separator"]
    label: Optional[str] = None
    orientation: Literal["horizontal", "vertical", "auto"] = "auto"
    # Line thickness in pixels (the stroke width of the divider).
    thickness: int = Field(default=2, ge=1)
    # For a vertical separator: read the label bottom-to-top instead of the default
    # top-to-bottom. Ignored for horizontal separators.
    label_up: bool = False


class SliderStep(BaseModel):
    """One discrete step of a slider indicator (e.g. an Airbus flap detent)."""

    model_config = ConfigDict(extra="forbid")

    value: float
    label: Optional[str] = None
    style: Optional[str] = None


class SliderWidget(_WidgetBase):
    """Read-only multi-step indicator (e.g. flaps 0/1/2/3/FULL); highlights the active step."""

    type: Literal["slider"]
    label: Optional[str] = None
    value_variable: str
    steps: list[SliderStep] = Field(min_length=1)
    orientation: Literal["vertical", "horizontal"] = "vertical"


Widget = Annotated[
    Union[
        ButtonWidget,
        GaugeWidget,
        DisplayWidget,
        MultilineWidget,
        AnnunciatorWidget,
        LabelWidget,
        SpacerWidget,
        SeparatorWidget,
        SliderWidget,
    ],
    Field(discriminator="type"),
]


# ---------------------------------------------------------------------------
# Pages and aircraft
# ---------------------------------------------------------------------------
class Grid(BaseModel):
    model_config = ConfigDict(extra="forbid")

    columns: int = Field(ge=1)
    rows: int = Field(ge=1)
    gap: int = Field(default=12, ge=0)
    # Optional per-column / per-row size weights (in ``fr`` units). When given, the
    # list length must match ``columns`` / ``rows``; omitted means every track is 1fr
    # (equal size). Use e.g. 0.5 to make a separator's column half the normal width.
    col_widths: Optional[list[float]] = None
    row_heights: Optional[list[float]] = None

    @model_validator(mode="after")
    def _check_track_sizes(self) -> "Grid":
        for name, sizes, count in (
            ("col_widths", self.col_widths, self.columns),
            ("row_heights", self.row_heights, self.rows),
        ):
            if sizes is None:
                continue
            if len(sizes) != count:
                raise ValueError(f"grid '{name}' has {len(sizes)} entries but grid has {count} tracks")
            if any(s <= 0 for s in sizes):
                raise ValueError(f"grid '{name}' entries must all be > 0")
        return self


class Page(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    grid: Grid
    widgets: list[Widget]

    @model_validator(mode="after")
    def _check_layout(self) -> "Page":
        seen: set[str] = set()
        occupied: dict[tuple[int, int], str] = {}
        for w in self.widgets:
            if w.id in seen:
                raise ValueError(f"page '{self.id}': duplicate widget id '{w.id}'")
            seen.add(w.id)

            # Widgets may not exceed the grid.
            if w.col + w.col_span - 1 > self.grid.columns:
                raise ValueError(
                    f"widget '{w.id}' exceeds grid width "
                    f"(col {w.col} + span {w.col_span} > {self.grid.columns} columns)"
                )
            if w.row + w.row_span - 1 > self.grid.rows:
                raise ValueError(
                    f"widget '{w.id}' exceeds grid height "
                    f"(row {w.row} + span {w.row_span} > {self.grid.rows} rows)"
                )

            # Overlaps are allowed in v1, but warned about at load time.
            for r in range(w.row, w.row + w.row_span):
                for c in range(w.col, w.col + w.col_span):
                    other = occupied.get((r, c))
                    if other is not None:
                        logger.warning(
                            "page '%s': widget '%s' overlaps '%s' at row %d, col %d",
                            self.id, w.id, other, r, c,
                        )
                    else:
                        occupied[(r, c)] = w.id
        return self


class Aircraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    # Case-insensitive ``fnmatch`` glob patterns matched against the sim aircraft title
    # (``A:TITLE``) for autoswitch, e.g. ``["*ifly*737*max 8*"]``. Empty => never
    # auto-selected (the profile can still be chosen manually / as the default).
    match: list[str] = Field(default_factory=list)
    pages: list[Page]

    @model_validator(mode="after")
    def _unique_ids(self) -> "Aircraft":
        if not self.pages:
            raise ValueError(f"aircraft '{self.id}': needs at least one page")
        page_ids: set[str] = set()
        # A widget id may appear on several pages only if it is the *same* widget
        # (a shared/reused definition); two different widgets must not share an id.
        seen_widgets: dict[str, dict] = {}
        for page in self.pages:
            if page.id in page_ids:
                raise ValueError(f"aircraft '{self.id}': duplicate page id '{page.id}'")
            page_ids.add(page.id)
            for w in page.widgets:
                shape = w.model_dump(exclude={"row", "col", "row_span", "col_span"})
                prev = seen_widgets.get(w.id)
                if prev is not None and prev != shape:
                    raise ValueError(
                        f"aircraft '{self.id}': widget id '{w.id}' is used for two different "
                        f"widgets on different pages (ids must identify one widget)"
                    )
                seen_widgets[w.id] = shape
        return self

    def widget_index(self) -> dict[str, Widget]:
        """Map every widget id to its widget (across all pages)."""
        return {w.id: w for page in self.pages for w in page.widgets}


# ---------------------------------------------------------------------------
# Inbound WebSocket messages (strictly validated — this is client input)
# ---------------------------------------------------------------------------
class PressMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["press"]
    widget_id: str


class ReleaseMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["release"]
    widget_id: str


class PingMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["ping"]


ClientMessage = Annotated[
    Union[PressMessage, ReleaseMessage, PingMessage],
    Field(discriminator="type"),
]


# ---------------------------------------------------------------------------
# Computed widget state (internal + broadcast payload)
# ---------------------------------------------------------------------------
class WidgetState(BaseModel):
    """The computed runtime state of a single widget, sent to browsers."""

    value: Union[float, int, str, bool, None] = None
    # Multiline widgets carry one value per row here (same order as the config rows).
    values: Optional[list[Union[float, int, str, bool, None]]] = None
    active: Optional[bool] = None
    available: bool = False
    disabled: bool = False
    # Multi-state buttons: which mapping currently matches.
    state_index: Optional[int] = None
    state_label: Optional[str] = None
    state_style: Optional[str] = None
    # Displays: value is dashed out / managed dot lit / alternate source in use.
    dashed: bool = False
    dot: bool = False
    alt: bool = False
