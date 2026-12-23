"""Generate realistic synthetic EDA timing runs for development and demos."""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd


MODULES = [
    "u_cpu/u_ifu/u_fetch",
    "u_cpu/u_idu/u_decode",
    "u_cpu/u_exu/u_alu",
    "u_cpu/u_exu/u_mul",
    "u_cpu/u_lsu/u_agu",
    "u_mem/u_icache/u_tag",
    "u_mem/u_dcache/u_bank0",
    "u_bus/u_xbar/u_arb",
    "u_periph/u_dma/u_ch0",
]

CLOCK_DOMAINS = ["clk_core", "clk_bus", "clk_mem"]
PATH_GROUPS = ["reg2reg", "in2reg", "reg2out"]


def _random_pin(module_prefix: str, rng: random.Random, is_start: bool) -> str:
    reg_idx = rng.randint(0, 63)
    bit_idx = rng.randint(0, 31)
    pin = "Q" if is_start else "D"
    return f"{module_prefix}/r_pipe_{reg_idx}_reg[{bit_idx}]/{pin}"


def generate_mock_runs(runs_dir: str | Path = "data/runs", seed: int = 42) -> list[Path]:
    """Create 6 progressive runs showing RTL & PD optimization over time."""
    rng = random.Random(seed)
    base_dir = Path(runs_dir)
    base_dir.mkdir(parents=True, exist_ok=True)

    run_specs = [
        {
            "run_id": "run_001_synth_base",
            "git_commit": "c1a01b2",
            "stage": "synth",
            "rtl_penalty": 0.45,
            "wire_penalty": 0.25,
            "total_area": 142500.0,
            "cell_count": 48200,
        },
        {
            "run_id": "run_002_place_init",
            "git_commit": "c1a01b2",
            "stage": "place",
            "rtl_penalty": 0.42,
            "wire_penalty": 0.55,
            "total_area": 145100.0,
            "cell_count": 49500,
        },
        {
            "run_id": "run_003_rtl_pipe_exu",
            "git_commit": "d4f92e1",
            "stage": "place",
            "rtl_penalty": 0.20,
            "wire_penalty": 0.50,
            "total_area": 149800.0,
            "cell_count": 51300,
        },
        {
            "run_id": "run_004_cts_route",
            "git_commit": "d4f92e1",
            "stage": "route",
            "rtl_penalty": 0.18,
            "wire_penalty": 0.62,
            "total_area": 152400.0,
            "cell_count": 52400,
        },
        {
            "run_id": "run_005_pd_floorplan",
            "git_commit": "e7b31a9",
            "stage": "route",
            "rtl_penalty": 0.15,
            "wire_penalty": 0.28,
            "total_area": 151200.0,
            "cell_count": 51900,
        },
        {
            "run_id": "run_006_eco_signoff",
            "git_commit": "f9c88d4",
            "stage": "signoff",
            "rtl_penalty": 0.06,
            "wire_penalty": 0.12,
            "total_area": 153600.0,
            "cell_count": 52750,
        },
    ]

    start_time = datetime(2026, 12, 18, 9, 0, 0)
    created_dirs: list[Path] = []

    for idx, spec in enumerate(run_specs):
        run_path = base_dir / spec["run_id"]
        run_path.mkdir(parents=True, exist_ok=True)
        rows: list[dict] = []

        # 1. Logic-dominated hotspot: u_cpu/u_exu -> u_cpu/u_lsu
        for _ in range(90):
            depth = rng.randint(18, 32)
            cell_d = round(depth * rng.uniform(0.055, 0.085), 4)
            wire_d = round(rng.uniform(0.12, 0.35), 4)
            slack = round(2.15 - (cell_d + wire_d) - spec["rtl_penalty"] + rng.uniform(-0.12, 0.18), 4)
            rows.append(
                {
                    "startpoint": _random_pin(rng.choice(["u_cpu/u_exu/u_alu", "u_cpu/u_exu/u_mul"]), rng, True),
                    "endpoint": _random_pin("u_cpu/u_lsu/u_agu", rng, False),
                    "path_group": "reg2reg",
                    "clock_domain": "clk_core",
                    "logic_depth": depth,
                    "wire_delay": wire_d,
                    "cell_delay": cell_d,
                    "slack": slack,
                }
            )

        # 2. Wire-dominated hotspot: u_cpu/u_lsu -> u_mem/u_dcache & u_bus/u_xbar -> u_periph/u_dma
        wire_pairs = [
            ("u_cpu/u_lsu/u_agu", "u_mem/u_dcache/u_bank0", "clk_mem"),
            ("u_bus/u_xbar/u_arb", "u_periph/u_dma/u_ch0", "clk_bus"),
            ("u_cpu/u_ifu/u_fetch", "u_mem/u_icache/u_tag", "clk_core"),
        ]
        for _ in range(95):
            sp_mod, ep_mod, clk = rng.choice(wire_pairs)
            depth = rng.randint(6, 13)
            cell_d = round(depth * rng.uniform(0.045, 0.070), 4)
            wire_d = round(rng.uniform(0.75, 1.45) * (0.6 + spec["wire_penalty"]), 4)
            slack = round(1.85 - (cell_d + wire_d) + rng.uniform(-0.15, 0.25), 4)
            rows.append(
                {
                    "startpoint": _random_pin(sp_mod, rng, True),
                    "endpoint": _random_pin(ep_mod, rng, False),
                    "path_group": "reg2reg",
                    "clock_domain": clk,
                    "logic_depth": depth,
                    "wire_delay": wire_d,
                    "cell_delay": cell_d,
                    "slack": slack,
                }
            )

        # 3. General background paths (mostly passing, some minor violations)
        for _ in range(220):
            sp_mod = rng.choice(MODULES)
            ep_mod = rng.choice(MODULES)
            pgroup = rng.choices(PATH_GROUPS, weights=[0.8, 0.1, 0.1])[0]
            sp = f"in_port_{rng.randint(0, 15)}" if pgroup == "in2reg" else _random_pin(sp_mod, rng, True)
            ep = f"out_port_{rng.randint(0, 15)}" if pgroup == "reg2out" else _random_pin(ep_mod, rng, False)
            depth = rng.randint(4, 19)
            cell_d = round(depth * rng.uniform(0.04, 0.068), 4)
            wire_d = round(rng.uniform(0.08, 0.52), 4)
            slack = round(1.95 - (cell_d + wire_d) + rng.uniform(-0.15, 0.45), 4)
            rows.append(
                {
                    "startpoint": sp,
                    "endpoint": ep,
                    "path_group": pgroup,
                    "clock_domain": rng.choice(CLOCK_DOMAINS),
                    "logic_depth": depth,
                    "wire_delay": wire_d,
                    "cell_delay": cell_d,
                    "slack": slack,
                }
            )

        df = pd.DataFrame(rows)
        df.to_csv(run_path / "paths.csv", index=False)

        failing = df[df["slack"] < 0.0]
        summary = {
            "run_id": spec["run_id"],
            "timestamp": (start_time + timedelta(hours=idx * 18)).isoformat(),
            "git_commit": spec["git_commit"],
            "stage": spec["stage"],
            "wns": round(float(df["slack"].min()), 4),
            "tns": round(float(failing["slack"].sum()), 4) if not failing.empty else 0.0,
            "fep": int(len(failing)),
            "total_area": spec["total_area"],
            "cell_count": spec["cell_count"],
        }
        with (run_path / "summary.json").open("w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)

        created_dirs.append(run_path)

    return created_dirs


if __name__ == "__main__":
    dirs = generate_mock_runs()
    print(f"Generated {len(dirs)} mock runs in data/runs/")
