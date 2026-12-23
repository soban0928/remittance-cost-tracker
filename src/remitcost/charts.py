"""Altair charts for the dashboard. They draw values from the API and calculate none."""

from typing import Any

import altair as alt
import pandas as pd

INK = "#1b2430"
MUTED = "#586270"
RULE = "#dfe3e8"
OTHERS = "#b8bec6"
REFERENCE = "#87919e"  # wide and pale, so it stays visible under a line that follows it
ACCENT = "#8a1c4a"  # the selected service, and nothing else in a chart
FEE = "#2f6db3"  # this pair passes the colour-blind and 3:1 contrast checks on white
MARKUP = "#c9741a"
FONT = '"Source Sans", "Source Sans 3", sans-serif'

PADDING = {"left": 4, "top": 4, "right": 4, "bottom": 4}  # Streamlit fails on a plain number

# The key of ``service`` is "provider | how it is paid and received"; the bar splits the label.
TWO_LINES = "split(datum.label, ' | ')"


def breakdown(quotes: list[dict[str, Any]]) -> alt.LayerChart:
    """Fee and markup either side of zero, with a tick and a label at their sum."""
    order = [quote["service"] for quote in quotes]
    parts = pd.DataFrame(
        [
            {"service": q["service"], "part": part, "AED": q[field], "order": position}
            for q in quotes
            for position, (part, field) in enumerate(
                (("Fee", "fee"), ("Exchange-rate markup", "markup_cost"))
            )
        ]
    )
    totals = pd.DataFrame(
        [
            {
                "service": q["service"],
                "total": q["total_cost"],
                "end": max(q["fee"], 0) + max(q["markup_cost"], 0),
                "label": number(q["total_cost"]),
            }
            for q in quotes
        ]
    )
    two_lines = any("|" in service for service in order)
    y = alt.Y(
        "service:N",
        sort=order,
        title=None,
        axis=alt.Axis(
            labelExpr=TWO_LINES, labelLimit=170, labelPadding=8, domain=False, ticks=False
        ),
    )
    bars = (
        alt.Chart(parts)
        .mark_bar(size=12, stroke="white", strokeWidth=1)
        .encode(
            y=y,
            x=alt.X("AED:Q", title="AED", axis=alt.Axis(tickCount=6), stack="zero"),
            color=alt.Color(
                "part:N",
                scale=alt.Scale(domain=["Fee", "Exchange-rate markup"], range=[FEE, MARKUP]),
                legend=None,
            ),
            order="order:O",
            tooltip=["service:N", "part:N", alt.Tooltip("AED:Q", format=",.2f")],
        )
    )
    base = alt.Chart(totals).encode(y=y)
    ticks = base.mark_tick(color=INK, thickness=2, size=20).encode(
        x="total:Q", tooltip=["service:N", alt.Tooltip("total:Q", format=",.2f")]
    )
    labels = base.mark_text(align="left", dx=8, color=INK, fontSize=13).encode(
        x="end:Q", text="label:N"
    )
    zero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color=INK, strokeWidth=1).encode(x="x:Q")
    return _styled(
        alt.layer(bars, zero, ticks, labels),
        height=alt.Step(40 if two_lines else 28),
        description="Bar chart of the fee and exchange-rate markup in AED for each service",
    )


def cost_trend(
    points: list[dict[str, Any]], field: str, selected: str, *, quarterly: bool
) -> alt.LayerChart:
    """The selected service over the others. Missing periods break the line."""
    frame = pd.DataFrame(points)
    # An excluded reading is a gap here. It is listed on the data page, not plotted.
    frame["cost"] = frame[field].astype("float64").where(frame["status"] == "observed")
    frame = frame[["service", "period", "period_start", "cost", "status", "reference_status"]]
    encodings = {
        "x": _time(quarterly),
        "y": alt.Y("cost:Q", title=None, axis=alt.Axis(format=".1%", tickCount=6)),
    }
    mine = frame["service"] == selected
    others = (
        alt.Chart(frame[~mine])
        .mark_line(color=OTHERS, strokeWidth=1, opacity=0.75, point=_dot(OTHERS, 12, quarterly))
        .encode(**encodings, detail="service:N", tooltip=_cost_tooltip())
    )
    line = (
        alt.Chart(frame[mine])
        .mark_line(color=ACCENT, strokeWidth=2, point=_dot(ACCENT, 45, quarterly))
        .encode(**encodings, tooltip=_cost_tooltip())
    )
    stale = frame[mine & (frame["reference_status"] == "stale") & frame["cost"].notna()]
    hollow = (
        alt.Chart(stale)
        .mark_point(shape="circle", size=30, filled=True, fill="white", stroke=ACCENT)
        .encode(**encodings, tooltip=_cost_tooltip())
    )
    return _styled(
        alt.layer(others, line, hollow),
        height=320,
        description=f"Line chart of cost over time for {selected}, with other services in grey",
    )


def rate_trend(points: list[dict[str, Any]], *, quarterly: bool) -> alt.LayerChart:
    """Quoted and reference rates of one service."""
    frame = pd.DataFrame(points)
    for name in ("quoted_rate", "reference_rate"):
        # A quote that failed a check, such as a slipped decimal, would flatten the scale.
        frame[name] = frame[name].astype("float64").where(frame["status"] == "observed")
    rates = alt.Chart(frame).encode(x=_time(quarterly))
    scale = alt.Scale(zero=False)
    tooltip = [
        alt.Tooltip("period:N", title="Period"),
        alt.Tooltip("quoted_rate:Q", title="Quoted", format=".4f"),
        alt.Tooltip("reference_rate:Q", title="Reference", format=".4f"),
    ]
    reference = rates.mark_line(
        color=REFERENCE, strokeWidth=4, point=_dot(REFERENCE, 110, quarterly)
    ).encode(y=alt.Y("reference_rate:Q", title=None, scale=scale), tooltip=tooltip)
    quoted = rates.mark_line(color=ACCENT, strokeWidth=2, point=_dot(ACCENT, 45, quarterly)).encode(
        y=alt.Y("quoted_rate:Q", title=None, scale=scale), tooltip=tooltip
    )
    return _styled(
        alt.layer(reference, quoted),
        height=240,
        description="Line chart of the quoted exchange rate and the reference rate, PKR per AED",
    )


def annual(first: tuple[str, float], second: tuple[str, float]) -> alt.LayerChart:
    """Two yearly costs on one scale."""
    frame = pd.DataFrame(
        [{"cost": name, "AED": value, "label": number(value)} for name, value in (first, second)]
    )
    base = alt.Chart(frame).encode(
        y=alt.Y(
            "cost:N",
            sort=None,
            title=None,
            axis=alt.Axis(domain=False, ticks=False, labelPadding=8),
        ),
        x=alt.X("AED:Q", title="AED a year", axis=alt.Axis(tickCount=6)),
    )
    bars = base.mark_bar(size=18, color=MUTED).encode(
        tooltip=["cost:N", alt.Tooltip("AED:Q", format=",.2f")]
    )
    labels = base.mark_text(align="left", dx=8, color=INK, fontSize=13).encode(text="label:N")
    return _styled(
        alt.layer(bars, labels),
        height=alt.Step(40),
        description="Bar chart of yearly cost at each of the two percentages",
    )


def number(value: float, decimals: int = 2) -> str:
    """Format with thousands separators, a true minus sign and no negative zero."""
    text = f"{round(value, decimals) + 0.0:,.{decimals}f}"
    return text.replace("-", "\N{MINUS SIGN}")


def _time(quarterly: bool) -> alt.X:
    axis = alt.Axis(format="%Y" if quarterly else "%b %Y", tickCount="year" if quarterly else 6)
    return alt.X("period_start:T", title=None, axis=axis)


def _dot(color: str, size: int, quarterly: bool) -> alt.OverlayMarkDef | bool:
    """Survey quarters are single readings, so each is marked."""
    return alt.OverlayMarkDef(color=color, size=size) if quarterly else False


def _cost_tooltip() -> list[alt.Tooltip]:
    return [
        alt.Tooltip("service:N", title="Service"),
        alt.Tooltip("period:N", title="Period"),
        alt.Tooltip("cost:Q", title="Cost", format=".2%"),
        alt.Tooltip("reference_status:N", title="Reference rate"),
    ]


def _styled(chart: alt.LayerChart, *, height: Any, description: str) -> alt.LayerChart:
    return (
        chart.properties(height=height, width="container", description=description)
        .configure(font=FONT, background="white", padding=PADDING)
        .configure_view(stroke=None)
        .configure_axis(
            labelColor=MUTED,
            titleColor=MUTED,
            labelFontSize=13,
            titleFontSize=13,
            titleFontWeight="normal",
            gridColor=RULE,
            domainColor=RULE,
            tickColor=RULE,
        )
        .configure_axisY(labelColor=INK)
        .configure_axisX(grid=True)
    )
