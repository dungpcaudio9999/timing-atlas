"""Plotly visualization builders for EDA Timing & QoR analysis."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from src.parser import build_module_matrix


def plot_module_heatmap(df: pd.DataFrame, metric: str = "tns") -> go.Figure:
    """Chart 1: Module-to-Module Heatmap (X: Startpoint Module, Y: Endpoint Module)."""
    matrix = build_module_matrix(df, metric=metric)
    if matrix.empty:
        fig = go.Figure()
        fig.add_annotation(
            text="No failing paths for the selected filters.",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font={"size": 14},
        )
        fig.update_layout(height=420, title="Module-to-Module Heatmap")
        return fig

    if metric == "tns":
        # Negative values are worse -> reverse Reds so most negative is darkest red
        colorscale = "Reds_r"
        colorbar_title = "TNS (ns)"
        text_template = "%{z:.2f}"
        title = "Module-to-Module Heatmap — Total Negative Slack (TNS)"
    elif metric == "fep":
        colorscale = "Reds"
        colorbar_title = "FEP (count)"
        text_template = "%{z:d}"
        title = "Module-to-Module Heatmap — Failing Endpoints (FEP)"
    else:
        colorscale = "RdYlGn"
        colorbar_title = "WNS (ns)"
        text_template = "%{z:.3f}"
        title = "Module-to-Module Heatmap — Worst Negative Slack (WNS)"

    fig = go.Figure(
        data=go.Heatmap(
            z=matrix.values,
            x=matrix.columns.tolist(),
            y=matrix.index.tolist(),
            colorscale=colorscale,
            colorbar={"title": colorbar_title},
            texttemplate=text_template,
            hovertemplate=(
                "Startpoint: <b>%{x}</b><br>"
                "Endpoint: <b>%{y}</b><br>"
                f"{colorbar_title}: <b>%{{z}}</b><extra></extra>"
            ),
        )
    )
    fig.update_layout(
        title=title,
        xaxis_title="Startpoint Module",
        yaxis_title="Endpoint Module",
        xaxis={"tickangle": -30},
        height=520,
        margin={"l": 20, "r": 20, "t": 55, "b": 80},
    )
    return fig


def plot_slack_histogram(df: pd.DataFrame) -> go.Figure:
    """Chart 2a: Slack distribution histogram separating failing (< 0) and passing (>= 0)."""
    if df.empty:
        return go.Figure().update_layout(title="Slack Histogram (No Data)")

    plot_df = df.copy()
    plot_df["status"] = plot_df["slack"].apply(lambda s: "Failing (Slack < 0)" if s < 0 else "Passing (Slack >= 0)")

    fig = px.histogram(
        plot_df,
        x="slack",
        color="status",
        nbins=45,
        color_discrete_map={
            "Failing (Slack < 0)": "#E53935",
            "Passing (Slack >= 0)": "#43A047",
        },
        title="Slack Distribution Histogram",
        labels={"slack": "Slack (ns)", "count": "Path Count"},
    )
    fig.add_vline(x=0.0, line_dash="dash", line_color="#212121", annotation_text="0 ns")
    fig.update_layout(
        barmode="overlay",
        height=400,
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "xanchor": "right", "x": 1},
    )
    return fig


def plot_depth_vs_slack_scatter(
    df: pd.DataFrame,
    logic_depth_threshold: int = 18,
) -> go.Figure:
    """Chart 2b: Logic Depth vs Slack scatter colored by Wire Delay Ratio (RTL vs PD split)."""
    if df.empty:
        return go.Figure().update_layout(title="Logic Depth vs Slack (No Data)")

    plot_df = df.copy()
    plot_df["wire_pct"] = (plot_df["wire_ratio"] * 100.0).round(1)

    fig = px.scatter(
        plot_df,
        x="logic_depth",
        y="slack",
        color="wire_pct",
        symbol="root_cause",
        color_continuous_scale="Turbo",
        range_color=[0, 80],
        hover_data={
            "start_mod": True,
            "end_mod": True,
            "startpoint": True,
            "endpoint": True,
            "wire_delay": ":.3f",
            "cell_delay": ":.3f",
            "wire_pct": ":.1f",
            "clock_domain": True,
        },
        labels={
            "logic_depth": "Logic Depth (Levels)",
            "slack": "Slack (ns)",
            "wire_pct": "Wire Delay (%)",
            "root_cause": "Category",
        },
        title="Logic Depth vs Slack (Color = Wire Delay % → RTL vs PD Diagnosis)",
    )
    fig.add_hline(y=0.0, line_dash="dash", line_color="#E53935", annotation_text="Timing Target (0 ns)")
    fig.add_vline(
        x=logic_depth_threshold,
        line_dash="dot",
        line_color="#1E88E5",
        annotation_text=f"Depth={logic_depth_threshold} (RTL)",
    )
    fig.update_layout(height=450)
    return fig


def plot_qor_trend(summary_df: pd.DataFrame) -> go.Figure:
    """Chart 3: QoR Trend Chart tracking WNS, TNS, and Area across runs / RTL commits."""
    if summary_df.empty:
        return go.Figure().update_layout(title="QoR Trend Chart (No Run Summaries Found)")

    df = summary_df.copy()
    df["label"] = df.apply(
        lambda r: f"{r['run_id']}<br>({r.get('git_commit', '')})",
        axis=1,
    )

    fig = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.08,
        subplot_titles=("Worst Negative Slack — WNS (ns)", "Total Negative Slack — TNS (ns)", "Total Area (µm²)"),
    )

    fig.add_trace(
        go.Scatter(
            x=df["label"],
            y=df["wns"],
            mode="lines+markers+text",
            name="WNS (ns)",
            text=df["wns"].round(3),
            textposition="top center",
            line={"color": "#E53935", "width": 2.5},
        ),
        row=1,
        col=1,
    )
    fig.add_hline(y=0.0, line_dash="dash", line_color="gray", row=1, col=1)

    fig.add_trace(
        go.Scatter(
            x=df["label"],
            y=df["tns"],
            mode="lines+markers+text",
            name="TNS (ns)",
            text=df["tns"].round(1),
            textposition="top center",
            line={"color": "#FB8C00", "width": 2.5},
            fill="tozeroy",
            fillcolor="rgba(251, 140, 0, 0.12)",
        ),
        row=2,
        col=1,
    )

    fig.add_trace(
        go.Scatter(
            x=df["label"],
            y=df["total_area"],
            mode="lines+markers+text",
            name="Area (µm²)",
            text=df["total_area"].round(0),
            textposition="top center",
            line={"color": "#1E88E5", "width": 2.5},
        ),
        row=3,
        col=1,
    )

    fig.update_layout(
        height=720,
        showlegend=False,
        title_text="QoR Trend Across Runs / RTL Commits",
        margin={"t": 65, "b": 60},
    )
    fig.update_yaxes(title_text="ns", row=1, col=1)
    fig.update_yaxes(title_text="ns", row=2, col=1)
    fig.update_yaxes(title_text="µm²", row=3, col=1)
    return fig
