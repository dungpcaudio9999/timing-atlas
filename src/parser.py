"""Timing report parser, hierarchy clustering, and QoR summary loader."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable

import pandas as pd

REQUIRED_COLUMNS: list[str] = [
    "startpoint",
    "endpoint",
    "path_group",
    "clock_domain",
    "logic_depth",
    "wire_delay",
    "cell_delay",
    "slack",
]

_BUS_INDEX_RE = re.compile(r"\[\d+(?::\d+)?\]")


def extract_module_prefix(pin_path: str, depth: int = 2, role: str = "startpoint") -> str:
    """Extract the top `depth` hierarchical module levels from an instance/pin path.

    Examples:
        "u_cpu/u_exu/u_alu/res_reg[3]/Q" (depth=2) -> "u_cpu/u_exu"
        "clk_i" (no slash) -> "INPUT_PORTS" or "OUTPUT_PORTS"
    """
    if not isinstance(pin_path, str) or not pin_path.strip():
        return "UNKNOWN"

    cleaned = pin_path.strip().lstrip("/")
    if "/" not in cleaned:
        return "INPUT_PORTS" if role == "startpoint" else "OUTPUT_PORTS"

    parts = cleaned.split("/")
    # Drop the leaf pin (e.g., Q, D, CK) when there are at least 2 segments
    hierarchy_parts = parts[:-1] if len(parts) > 1 else parts
    # If the last remaining segment looks like a leaf reg and we have deeper hierarchy, keep prefix
    selected = hierarchy_parts[: max(1, depth)]
    # Remove bit-selects on module names if present
    normalized = [_BUS_INDEX_RE.sub("", seg) for seg in selected]
    return "/".join(normalized)


def classify_root_cause(
    slack: float,
    logic_depth: int,
    wire_ratio: float,
    wire_ratio_threshold: float = 0.35,
    logic_depth_threshold: int = 18,
) -> str:
    """Classify failing timing paths into RTL vs PD root-cause buckets."""
    if slack >= 0.0:
        return "Passing"
    high_wire = wire_ratio >= wire_ratio_threshold
    high_logic = logic_depth >= logic_depth_threshold
    if high_wire and high_logic:
        return "Mixed (RTL + PD)"
    if high_wire:
        return "Wire-Dominated (PD)"
    if high_logic:
        return "Logic-Dominated (RTL)"
    return "Other Violation"


def load_paths(
    file_path: str | Path,
    hierarchy_depth: int = 2,
    wire_ratio_threshold: float = 0.35,
    logic_depth_threshold: int = 18,
) -> pd.DataFrame:
    """Load a timing paths file (CSV, JSON, or Parquet) and enrich with derived columns."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Timing report file not found: {path}")

    suffix = path.suffix.lower()
    if suffix == ".csv":
        df = pd.read_csv(path)
    elif suffix == ".json":
        df = pd.read_json(path)
    elif suffix == ".parquet":
        df = pd.read_parquet(path)
    else:
        raise ValueError(f"Unsupported file format: {suffix}. Use .csv, .json, or .parquet.")

    missing = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns in {path.name}: {missing}")

    return enrich_paths_df(
        df,
        hierarchy_depth=hierarchy_depth,
        wire_ratio_threshold=wire_ratio_threshold,
        logic_depth_threshold=logic_depth_threshold,
    )


def enrich_paths_df(
    df: pd.DataFrame,
    hierarchy_depth: int = 2,
    wire_ratio_threshold: float = 0.35,
    logic_depth_threshold: int = 18,
) -> pd.DataFrame:
    """Add module hierarchy prefixes, wire_ratio, and root_cause columns."""
    out = df.copy()
    for num_col in ("logic_depth", "wire_delay", "cell_delay", "slack"):
        out[num_col] = pd.to_numeric(out[num_col], errors="coerce").fillna(0.0)
    out["logic_depth"] = out["logic_depth"].astype(int)

    out["start_mod"] = out["startpoint"].apply(
        lambda x: extract_module_prefix(x, depth=hierarchy_depth, role="startpoint")
    )
    out["end_mod"] = out["endpoint"].apply(
        lambda x: extract_module_prefix(x, depth=hierarchy_depth, role="endpoint")
    )

    out["total_delay"] = out["wire_delay"] + out["cell_delay"]
    out["wire_ratio"] = out.apply(
        lambda r: (r["wire_delay"] / r["total_delay"]) if r["total_delay"] > 0 else 0.0,
        axis=1,
    )
    out["is_failing"] = out["slack"] < 0.0
    out["root_cause"] = out.apply(
        lambda r: classify_root_cause(
            slack=r["slack"],
            logic_depth=r["logic_depth"],
            wire_ratio=r["wire_ratio"],
            wire_ratio_threshold=wire_ratio_threshold,
            logic_depth_threshold=logic_depth_threshold,
        ),
        axis=1,
    )
    return out


def build_module_matrix(df: pd.DataFrame, metric: str = "tns") -> pd.DataFrame:
    """Build a 2D pivot table (index=end_mod, columns=start_mod) for the heatmap.

    Supported metrics:
        - "tns": Sum of negative slack (failing paths only, <= 0)
        - "fep": Count of failing endpoints (slack < 0)
        - "wns": Worst (minimum) slack per module pair
    """
    if df.empty:
        return pd.DataFrame()

    if metric == "tns":
        failing = df[df["slack"] < 0.0]
        if failing.empty:
            return pd.DataFrame()
        pivot = pd.pivot_table(
            failing,
            values="slack",
            index="end_mod",
            columns="start_mod",
            aggfunc="sum",
            fill_value=0.0,
        )
    elif metric == "fep":
        failing = df[df["slack"] < 0.0]
        if failing.empty:
            return pd.DataFrame()
        pivot = pd.pivot_table(
            failing,
            values="slack",
            index="end_mod",
            columns="start_mod",
            aggfunc="count",
            fill_value=0,
        )
    elif metric == "wns":
        pivot = pd.pivot_table(
            df,
            values="slack",
            index="end_mod",
            columns="start_mod",
            aggfunc="min",
        )
    else:
        raise ValueError(f"Unknown heatmap metric: {metric}")

    # Sort rows/cols alphabetically for stable visual layout
    return pivot.sort_index(axis=0).sort_index(axis=1)


def list_available_runs(runs_dir: str | Path) -> list[str]:
    """Return sorted run directory names that contain a paths.csv/json/parquet file."""
    base = Path(runs_dir)
    if not base.exists():
        return []

    runs: list[str] = []
    for child in sorted(base.iterdir()):
        if not child.is_dir():
            continue
        if any((child / f"paths{ext}").exists() for ext in (".csv", ".json", ".parquet")):
            runs.append(child.name)
    return runs


def find_run_paths_file(runs_dir: str | Path, run_id: str) -> Path:
    """Locate the paths file inside a specific run directory."""
    run_path = Path(runs_dir) / run_id
    for ext in (".csv", ".parquet", ".json"):
        candidate = run_path / f"paths{ext}"
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"No paths.(csv|parquet|json) found in {run_path}")


def load_runs_summary(runs_dir: str | Path) -> pd.DataFrame:
    """Load all summary.json files under runs_dir into a sorted DataFrame."""
    base = Path(runs_dir)
    if not base.exists():
        return pd.DataFrame()

    records: list[dict] = []
    for summary_file in sorted(base.glob("*/summary.json")):
        try:
            with summary_file.open("r", encoding="utf-8") as f:
                data = json.load(f)
            data.setdefault("run_id", summary_file.parent.name)
            records.append(data)
        except (json.JSONDecodeError, OSError):
            continue

    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records)
    if "timestamp" in df.columns:
        df = df.sort_values(by=["timestamp", "run_id"]).reset_index(drop=True)
    else:
        df = df.sort_values(by="run_id").reset_index(drop=True)
    return df


def compute_run_kpis(df: pd.DataFrame) -> dict[str, float | int]:
    """Compute WNS, TNS, FEP, and average wire ratio directly from a paths DataFrame."""
    if df.empty:
        return {"wns": 0.0, "tns": 0.0, "fep": 0, "total_paths": 0, "avg_wire_ratio": 0.0}

    failing = df[df["slack"] < 0.0]
    return {
        "wns": float(df["slack"].min()),
        "tns": float(failing["slack"].sum()) if not failing.empty else 0.0,
        "fep": int(len(failing)),
        "total_paths": int(len(df)),
        "avg_wire_ratio": float(failing["wire_ratio"].mean()) if not failing.empty else float(df["wire_ratio"].mean()),
    }
