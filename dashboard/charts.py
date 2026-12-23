"""Plotly charts. One look for all of them, in light and dark."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from parts import TOKENS, mode

# A fixed order that stays distinguishable for color-blind readers. A market keeps its
# color whatever else is selected.
SERIES = {
    "light": ["#257de0", "#f47230", "#00b894", "#f2a600"],
    "dark": ["#338ced", "#e76624", "#00a888", "#d28e05"],
}
UP_DOWN = {"light": ("#257de0", "#ec4647"), "dark": ("#338ced", "#eb6263")}


def _layout(figure: go.Figure, height: int) -> go.Figure:
    tokens = TOKENS[mode()]
    font = {"family": "Libre Franklin, sans-serif", "size": 13, "color": tokens["soft"]}
    figure.update_layout(
        height=height,
        margin={"l": 8, "r": 8, "t": 8, "b": 8},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=font,
        hoverlabel={"bgcolor": tokens["wash"], "bordercolor": tokens["rule"], "font": {**font, "color": tokens["ink"]}},
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0, "font": {"color": tokens["ink"]}},
    )
    axis = {"gridcolor": tokens["rule"], "linecolor": tokens["rule"], "zeroline": False, "automargin": True}
    figure.update_xaxes(**axis)
    figure.update_yaxes(**axis)
    return figure


def performance(history: pd.DataFrame, names: dict[str, str], slots: dict[str, int]) -> go.Figure:
    """Several markets on one scale: each starts at 100."""
    tokens, colors = TOKENS[mode()], SERIES[mode()]
    figure, ends = go.Figure(), []
    for symbol in history.columns:
        closes = history[symbol].dropna()
        indexed = closes / closes.iloc[0] * 100
        color = colors[slots[symbol]]
        figure.add_scatter(
            x=indexed.index, y=indexed, name=names[symbol], mode="lines", line={"color": color, "width": 2},
            customdata=closes, hovertemplate="%{y:.1f} (close %{customdata:,.2f})",
        )  # fmt: skip
        ends.append((float(indexed.iloc[-1]), indexed.index[-1], names[symbol], color))

    # Name each line at its end, but only where the labels do not sit on top of each other.
    low, high = min(e[0] for e in ends), max(e[0] for e in ends)
    span = max(
        float(history.div(history.bfill().iloc[0]).mul(100).max().max())
        - float(history.div(history.bfill().iloc[0]).mul(100).min().min()),
        1.0,
    )
    ends.sort()
    apart = all(b[0] - a[0] > span * 0.06 for a, b in zip(ends, ends[1:], strict=False)) and high >= low
    for value, day, name, _ in ends if apart else []:
        figure.add_annotation(
            x=day, y=value, text=name, xanchor="left", xshift=6, showarrow=False, font={"color": tokens["ink"], "size": 12}
        )
    figure.add_hline(y=100, line={"color": tokens["soft"], "width": 1})
    _layout(figure, 380)
    figure.update_layout(hovermode="x unified", margin={"l": 8, "r": 120 if apart else 8, "t": 8, "b": 8})
    figure.update_yaxes(title="Start = 100")
    figure.update_xaxes(showgrid=False)
    return figure


def day_changes(names: list[str], changes: list[float]) -> go.Figure:
    """The latest day's change, best at the top. Up and down use two colors and a sign."""
    tokens, (up, down) = TOKENS[mode()], UP_DOWN[mode()]
    rows = sorted(zip(changes, names, strict=True))
    figure = go.Figure(
        go.Bar(
            x=[c for c, _ in rows], y=[n for _, n in rows], orientation="h",
            marker={"color": [up if c >= 0 else down for c, _ in rows], "cornerradius": 4},
            text=[f"{c:+.2f}%" for c, _ in rows], textposition="outside", cliponaxis=False,
            textfont={"color": tokens["ink"]}, hovertemplate="%{y}: %{x:+.2f}%<extra></extra>",
        )
    )  # fmt: skip
    _layout(figure, 60 + 26 * len(rows))
    figure.update_layout(bargap=0.45, showlegend=False)
    widest = max((abs(c) for c in changes), default=1) * 1.3 or 1
    figure.update_xaxes(range=[-widest, widest], ticksuffix="%", showgrid=False)
    figure.update_yaxes(showgrid=False, tickfont={"color": tokens["ink"]})
    figure.add_vline(x=0, line={"color": tokens["soft"], "width": 1})
    return figure


def single_line(closes: pd.Series) -> go.Figure:
    color = SERIES[mode()][0]
    figure = go.Figure(
        go.Scatter(
            x=closes.index,
            y=closes,
            mode="lines",
            line={"color": color, "width": 2},
            hovertemplate="%{x|%d %b %Y}: %{y:,.2f}<extra></extra>",
        )
    )
    _layout(figure, 170)
    figure.update_xaxes(showgrid=False, nticks=4)
    figure.update_yaxes(nticks=5, tickformat=",")
    return figure


def correlations(labels: list[str], values: list[float]) -> go.Figure:
    """Dots on a scale from -1 to 1. Zero means the two did not move together."""
    tokens, color = TOKENS[mode()], SERIES[mode()][0]
    figure = go.Figure()
    for label, value in zip(labels, values, strict=True):
        figure.add_shape(type="line", x0=0, x1=value, y0=label, y1=label, line={"color": color, "width": 2})
    figure.add_scatter(
        x=values, y=labels, mode="markers+text", marker={"color": color, "size": 11},
        text=[f"{v:+.2f}" for v in values], textposition=["middle right" if v >= 0 else "middle left" for v in values],
        textfont={"color": tokens["ink"]}, hovertemplate="%{y}: %{x:+.2f}<extra></extra>", showlegend=False,
    )  # fmt: skip
    _layout(figure, 70 + 34 * len(labels))
    figure.update_xaxes(range=[-1.08, 1.08], tickvals=[-1, -0.5, 0, 0.5, 1])
    figure.update_yaxes(showgrid=False, autorange="reversed", tickfont={"color": tokens["ink"]})
    figure.add_vline(x=0, line={"color": tokens["soft"], "width": 1})
    return figure
