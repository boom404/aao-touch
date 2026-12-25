"""Central state: variable cache, widget-state computation and change detection.

The polling task feeds raw variable values in; this manager turns them into per-widget
states (active / multi-state / available / disabled) and reports which widgets changed so
that only deltas are broadcast.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .aao_client import Value
from .models import (
    Aircraft,
    AnnunciatorWidget,
    ButtonWidget,
    DisplayWidget,
    GaugeWidget,
    MultilineWidget,
    SliderWidget,
    Widget,
    WidgetState,
)


def _close(a: Value, b: float, tol: float) -> bool:
    """Robust numeric equality with a small tolerance; falls back to ==."""
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return a == b


def _truthy(v: Value) -> bool:
    """True if a read value is present and non-zero (used for display alt conditions)."""
    try:
        return float(v) != 0.0
    except (TypeError, ValueError):
        return bool(v)


@dataclass
class UpdateResult:
    changes: list[tuple[str, WidgetState]] = field(default_factory=list)
    connected_changed: bool = False


class StateManager:
    """Owns the variable cache and the computed widget states for the active aircraft."""

    def __init__(self, aircraft: Aircraft, float_tolerance: float = 1e-6) -> None:
        self.aircraft = aircraft
        self.tol = float_tolerance
        self._widgets: dict[str, Widget] = aircraft.widget_index()
        self._values: dict[str, Value] = {}
        self._states: dict[str, WidgetState] = {}
        self.aao_connected: bool = False

    # -- reference collection -------------------------------------------------
    def read_refs(self) -> list[str]:
        """All distinct AAO read references needed by the active aircraft."""
        refs: list[str] = []
        for w in self._widgets.values():
            refs.extend(self._widget_refs(w))
        return list(dict.fromkeys(refs))

    @staticmethod
    def _read_ref(widget: Widget) -> Optional[str]:
        if isinstance(widget, ButtonWidget):
            return widget.state.variable if widget.state else None
        if isinstance(widget, (GaugeWidget, DisplayWidget, SliderWidget)):
            return widget.value_variable
        return None

    @staticmethod
    def _widget_refs(widget: Widget) -> list[str]:
        """Every read reference a widget needs (displays may need several)."""
        if isinstance(widget, DisplayWidget):
            refs = [widget.value_variable]
            if widget.alt:
                refs += [widget.alt.when, widget.alt.value_variable]
            refs += [r for r in (widget.dashed_when, widget.dot_when) if r]
            return refs
        if isinstance(widget, MultilineWidget):
            return [r.value_variable for r in widget.rows]
        if isinstance(widget, AnnunciatorWidget):
            return [r for lamp in widget.lamps for r in (lamp.upper_variable, lamp.lower_variable)]
        ref = StateManager._read_ref(widget)
        return [ref] if ref else []

    # -- per-widget computation ----------------------------------------------
    def _compute(self, widget: Widget) -> WidgetState:
        # Static widgets never depend on AAO.
        if widget.type in ("label", "spacer"):
            return WidgetState(value=None, active=None, available=True)

        ref = self._read_ref(widget)
        value = self._values.get(ref) if ref else None
        available = self.aao_connected

        if isinstance(widget, ButtonWidget):
            state = WidgetState(value=value, available=available)
            spec = widget.state
            if spec is None or spec.variable is None:
                state.active = None
                return state
            if value is None:
                # Connected but value not (yet) known.
                state.active = None
                return state
            if spec.disabled_when is not None and _close(value, spec.disabled_when, self.tol):
                state.disabled = True
            if spec.states:
                for idx, mapping in enumerate(spec.states):
                    if _close(value, mapping.when, self.tol):
                        state.state_index = idx
                        state.state_label = mapping.label
                        state.state_style = mapping.style
                        state.active = mapping.style == "active"
                        break
            elif spec.active_when is not None:
                state.active = _close(value, spec.active_when, self.tol)
                # Optional custom colour for the active state (e.g. amber SEAT BELT).
                if state.active and spec.style:
                    state.state_style = spec.style
            return state

        if isinstance(widget, DisplayWidget):
            label_override: Optional[str] = None
            use_alt = bool(widget.alt) and _truthy(self._values.get(widget.alt.when))
            if use_alt:
                value = self._values.get(widget.alt.value_variable)
                label_override = widget.alt.label
            else:
                value = self._values.get(widget.value_variable)
            return WidgetState(
                value=value, active=None, available=available, state_label=label_override,
                dashed=bool(widget.dashed_when) and _truthy(self._values.get(widget.dashed_when)),
                dot=bool(widget.dot_when) and _truthy(self._values.get(widget.dot_when)),
                alt=use_alt,
            )

        if isinstance(widget, MultilineWidget):
            values = [self._values.get(r.value_variable) for r in widget.rows]
            return WidgetState(values=values, active=None, available=available)

        if isinstance(widget, AnnunciatorWidget):
            # Flat list: upper, lower of the first lamp, then of the second, and so on.
            values = [self._values.get(r) for r in self._widget_refs(widget)]
            return WidgetState(values=values, active=None, available=available)

        # gauge / slider
        return WidgetState(value=value, active=None, available=available)

    # -- update cycle ---------------------------------------------------------
    def update(self, values: dict[str, Value], connected: bool) -> UpdateResult:
        """Apply a poll result and return changed widget states.

        On a connectivity transition, ``connected_changed`` is set and the caller should
        broadcast a full snapshot (all widgets) plus an ``aao_status`` message.
        """
        connected_changed = connected != self.aao_connected
        self.aao_connected = connected
        self._values = dict(values) if connected else {}

        changes: list[tuple[str, WidgetState]] = []
        for wid, widget in self._widgets.items():
            new_state = self._compute(widget)
            old_state = self._states.get(wid)
            if old_state is None or self._changed(old_state, new_state):
                self._states[wid] = new_state
                changes.append((wid, new_state))
        return UpdateResult(changes=changes, connected_changed=connected_changed)

    def _changed(self, old: WidgetState, new: WidgetState) -> bool:
        if (
            old.available != new.available
            or old.active != new.active
            or old.disabled != new.disabled
            or old.state_index != new.state_index
            or old.dashed != new.dashed
            or old.dot != new.dot
            or old.alt != new.alt
        ):
            return True
        # Multiline widgets compare their per-row value lists (same tolerance rules).
        if old.values is not None or new.values is not None:
            return self._values_changed(old.values, new.values)
        # Numeric values are compared with the configured tolerance so that tiny
        # fluctuations do not generate a broadcast every poll cycle.
        if isinstance(old.value, (int, float)) and isinstance(new.value, (int, float)):
            return abs(float(old.value) - float(new.value)) > self.tol
        return old.value != new.value

    def _values_changed(self, old: Optional[list], new: Optional[list]) -> bool:
        if old is None or new is None or len(old) != len(new):
            return True
        for a, b in zip(old, new):
            if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                if abs(float(a) - float(b)) > self.tol:
                    return True
            elif a != b:
                return True
        return False

    def snapshot(self) -> dict[str, WidgetState]:
        """Current state of every widget (recomputed to be authoritative)."""
        return {wid: self._compute(widget) for wid, widget in self._widgets.items()}

    def initial_states_payload(self) -> dict[str, dict]:
        """Widget states serialized for the ``initial_state`` message."""
        return {wid: st.model_dump() for wid, st in self.snapshot().items()}
