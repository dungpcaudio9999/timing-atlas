"""Streamlit Web Dashboard for EDA Timing & QoR Analysis."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from src.charts import (
    plot_depth_vs_slack_scatter,
    plot_module_heatmap,
    plot_qor_trend,
    plot_slack_histogram,
)
from src.mock_data import generate_mock_runs
from src.parser import (
    compute_run_kpis,
    enrich_paths_df,
    find_run_paths_file,
    list_available_runs,
    load_paths,
    load_runs_summary,
)

RUNS_DIR = Path("data/runs")

st.set_page_config(
    page_title="Timing Atlas — EDA Timing & QoR Analyzer",
    page_icon="📊",
    layout="wide",
)

st.title("🗺️ Timing Atlas")
st.caption("EDA Timing & QoR Analyzer • Module-to-Module Heatmap • RTL vs PD Diagnosis • QoR Trends")

# --- Sidebar Controls ---
with st.sidebar:
    st.header("⚙️ Configuration")

    runs = list_available_runs(RUNS_DIR)
    if not runs:
        st.info("No runs found in `data/runs/`. Generate mock data to preview.")
        if st.button("Generate Sample Runs", type="primary"):
            generate_mock_runs(RUNS_DIR)
            st.rerun()

    source_mode = st.radio("Data Source", ["Workspace Runs", "Upload CSV/JSON"], horizontal=True)

    uploaded_file = None
    selected_run = None
    if source_mode == "Workspace Runs":
        if runs:
            selected_run = st.selectbox("Select Run", options=runs, index=len(runs) - 1)
    else:
        uploaded_file = st.file_uploader("Upload paths.csv or paths.json", type=["csv", "json"])

    st.divider()
    st.subheader("Hierarchy & Diagnosis")
    hierarchy_depth = st.slider(
        "Module Hierarchy Depth",
        min_value=1,
        max_value=4,
        value=2,
        help="Number of hierarchical prefix levels to cluster (e.g., 2 -> u_cpu/u_exu).",
    )
    wire_ratio_pct = st.slider(
        "Wire Delay Threshold (%)",
        min_value=10,
        max_value=70,
        value=35,
        step=5,
        help="Failing paths above this wire delay share are flagged as PD / Wire-Dominated.",
    )
    logic_depth_thr = st.slider(
        "Logic Depth Threshold (Levels)",
        min_value=8,
        max_value=40,
        value=18,
        step=1,
        help="Failing paths at or above this logic depth are flagged as RTL / Logic-Dominated.",
    )

# --- Load Active Run Data ---
raw_df = pd.DataFrame()
if source_mode == "Upload CSV/JSON" and uploaded_file is not None:
    if uploaded_file.name.endswith(".json"):
        tmp_df = pd.read_json(uploaded_file)
    else:
        tmp_df = pd.read_csv(uploaded_file)
    raw_df = enrich_paths_df(
        tmp_df,
        hierarchy_depth=hierarchy_depth,
        wire_ratio_threshold=wire_ratio_pct / 100.0,
        logic_depth_threshold=logic_depth_thr,
    )
elif selected_run is not None:
    paths_file = find_run_paths_file(RUNS_DIR, selected_run)
    raw_df = load_paths(
        paths_file,
        hierarchy_depth=hierarchy_depth,
        wire_ratio_threshold=wire_ratio_pct / 100.0,
        logic_depth_threshold=logic_depth_thr,
    )

if raw_df.empty:
    st.warning("Select a run or upload a timing report file to begin.")
    st.stop()

# --- Sidebar Filters ---
with st.sidebar:
    st.divider()
    st.subheader("Filters")
    all_clocks = sorted(raw_df["clock_domain"].dropna().unique().tolist())
    selected_clocks = st.multiselect("Clock Domain", options=all_clocks, default=all_clocks)

    all_groups = sorted(raw_df["path_group"].dropna().unique().tolist())
    selected_groups = st.multiselect("Path Group", options=all_groups, default=all_groups)

    only_failing = st.checkbox("Show Only Failing Paths (Slack < 0)", value=False)

filtered_df = raw_df[
    raw_df["clock_domain"].isin(selected_clocks) & raw_df["path_group"].isin(selected_groups)
]
if only_failing:
    filtered_df = filtered_df[filtered_df["slack"] < 0.0]

# --- KPI Summary Row ---
kpis = compute_run_kpis(filtered_df)
col1, col2, col3, col4, col5 = st.columns(5)
col1.metric("WNS (ns)", f"{kpis['wns']:.3f}")
col2.metric("TNS (ns)", f"{kpis['tns']:.2f}")
col3.metric("Failing Endpoints (FEP)", f"{kpis['fep']}")
col4.metric("Total Paths", f"{kpis['total_paths']}")
col5.metric("Avg Wire Delay %", f"{kpis['avg_wire_ratio'] * 100:.1f}%")

# --- 3 Core Dashboard Tabs ---
tab1, tab2, tab3 = st.tabs(
    [
        "🔥 Module-to-Module Heatmap",
        "🔬 Slack & Logic Depth (RTL vs PD)",
        "📈 QoR Trend Chart",
    ]
)

with tab1:
    hm_metric = st.radio(
        "Heatmap Metric",
        options=["tns", "fep", "wns"],
        format_func=lambda m: {"tns": "Total Negative Slack (TNS)", "fep": "Failing Endpoints (FEP)", "wns": "Worst Negative Slack (WNS)"}[m],
        horizontal=True,
    )
    st.plotly_chart(plot_module_heatmap(filtered_df, metric=hm_metric), use_container_width=True)

    st.subheader("Top Failing Module Pairs")
    failing_df = filtered_df[filtered_df["slack"] < 0.0]
    if failing_df.empty:
        st.success("No timing violations under the current filter.")
    else:
        pair_summary = (
            failing_df.groupby(["start_mod", "end_mod"], as_index=False)
            .agg(
                fep=("slack", "count"),
                tns=("slack", "sum"),
                wns=("slack", "min"),
                avg_depth=("logic_depth", "mean"),
                avg_wire_pct=("wire_ratio", lambda s: s.mean() * 100.0),
            )
            .sort_values("tns", ascending=True)
            .head(15)
        )
        st.dataframe(
            pair_summary.style.format(
                {"tns": "{:.3f}", "wns": "{:.3f}", "avg_depth": "{:.1f}", "avg_wire_pct": "{:.1f}%"}
            ),
            use_container_width=True,
            hide_index=True,
        )

with tab2:
    c_left, c_right = st.columns([1, 1.35])
    with c_left:
        st.plotly_chart(plot_slack_histogram(filtered_df), use_container_width=True)
    with c_right:
        st.plotly_chart(
            plot_depth_vs_slack_scatter(filtered_df, logic_depth_threshold=logic_depth_thr),
            use_container_width=True,
        )

    st.subheader("Root-Cause Breakdown (Failing Paths)")
    failing_only = filtered_df[filtered_df["slack"] < 0.0]
    if not failing_only.empty:
        rc_table = (
            failing_only.groupby("root_cause", as_index=False)
            .agg(
                fep=("slack", "count"),
                tns=("slack", "sum"),
                wns=("slack", "min"),
                avg_depth=("logic_depth", "mean"),
                avg_wire_pct=("wire_ratio", lambda s: s.mean() * 100.0),
            )
            .sort_values("tns", ascending=True)
        )
        st.dataframe(
            rc_table.style.format(
                {"tns": "{:.3f}", "wns": "{:.3f}", "avg_depth": "{:.1f}", "avg_wire_pct": "{:.1f}%"}
            ),
            use_container_width=True,
            hide_index=True,
        )

        st.subheader("Worst 20 Timing Paths")
        worst_cols = [
            "start_mod",
            "end_mod",
            "startpoint",
            "endpoint",
            "clock_domain",
            "logic_depth",
            "wire_delay",
            "cell_delay",
            "slack",
            "root_cause",
        ]
        st.dataframe(
            failing_only.sort_values("slack").head(20)[worst_cols],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.success("All filtered paths meet timing!")

with tab3:
    summary_df = load_runs_summary(RUNS_DIR)
    if summary_df.empty:
        st.info("No `summary.json` files found in `data/runs/*/`.")
    else:
        st.plotly_chart(plot_qor_trend(summary_df), use_container_width=True)
        st.subheader("Run History Table")
        st.dataframe(summary_df, use_container_width=True, hide_index=True)
