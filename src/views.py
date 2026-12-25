"""Frontend-safe serialization of aircraft layouts.

The browser must never learn AAO endpoints, script names or variable references. These
helpers project the validated server-side models down to exactly the display information a
touch client needs: grid geometry, widget positions and presentation metadata.
"""

from __future__ import annotations

from .models import (
    Aircraft,
    AnnunciatorWidget,
    ButtonWidget,
    DisplayWidget,
    GaugeWidget,
    MultilineWidget,
    Page,
    SeparatorWidget,
    SliderWidget,
    Widget,
)


def public_widget(widget: Widget) -> dict:
    """Serialize a widget without any AAO references."""
    base = {
        "id": widget.id,
        "type": widget.type,
        "row": widget.row,
        "col": widget.col,
        "row_span": widget.row_span,
        "col_span": widget.col_span,
        "label": getattr(widget, "label", None),
    }
    if isinstance(widget, ButtonWidget):
        base["multi_state"] = bool(widget.state and widget.state.states)
        base["has_state"] = bool(widget.state and widget.state.variable)
    elif isinstance(widget, GaugeWidget):
        base.update(
            min=widget.min,
            max=widget.max,
            unit=widget.unit,
            decimals=widget.decimals,
            warning_from=widget.warning_from,
            danger_from=widget.danger_from,
        )
    elif isinstance(widget, DisplayWidget):
        base.update(
            unit=widget.unit,
            decimals=widget.decimals,
            format=widget.format,
            pad=widget.pad,
            signed=widget.signed,
            scale=widget.scale,
            dashes=widget.dashes,
            style=widget.style,
            has_dot=widget.dot_when is not None,
            # Presentation overrides only - never the alternate's AAO references.
            alt=widget.alt.model_dump(
                include={"decimals", "format", "pad", "scale"}, exclude_none=True
            ) if widget.alt else None,
        )
    elif isinstance(widget, MultilineWidget):
        base.update(
            rows=[
                {"label": r.label, "unit": r.unit, "decimals": r.decimals, "format": r.format}
                for r in widget.rows
            ]
        )
    elif isinstance(widget, AnnunciatorWidget):
        base.update(
            lamps=len(widget.lamps),
            upper_text=widget.upper_text,
            lower_text=widget.lower_text,
            upper_style=widget.upper_style,
            lower_style=widget.lower_style,
        )
    elif isinstance(widget, SeparatorWidget):
        base.update(
            orientation=widget.orientation,
            thickness=widget.thickness,
            label_up=widget.label_up,
        )
    elif isinstance(widget, SliderWidget):
        base.update(
            orientation=widget.orientation,
            steps=[{"value": s.value, "label": s.label, "style": s.style} for s in widget.steps],
        )
    return base


def public_page(page: Page) -> dict:
    return {
        "id": page.id,
        "label": page.label,
        "grid": {
            "columns": page.grid.columns,
            "rows": page.grid.rows,
            "gap": page.grid.gap,
            "col_widths": page.grid.col_widths,
            "row_heights": page.grid.row_heights,
        },
        "widgets": [public_widget(w) for w in page.widgets],
    }


def public_pages(aircraft: Aircraft) -> list[dict]:
    return [public_page(p) for p in aircraft.pages]


def public_aircraft(aircraft: Aircraft) -> dict:
    return {"id": aircraft.id, "name": aircraft.name}
