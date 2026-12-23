# Timing Atlas

**Timing Atlas** (`timing-atlas`) là công cụ thu thập báo cáo timing từ Synthesis/STA (Tcl) và trực quan hóa phân tích QoR trên web (Python + Pandas + Plotly + Streamlit).

## Cấu trúc dự án

```text
timing-atlas/
├── tcl/
│   ├── extract_opensta.tcl    # Script trích xuất CSV + JSON cho OpenSTA
│   └── extract_pt.tcl         # Script trích xuất CSV + JSON cho Synopsys PrimeTime
├── data/
│   └── runs/                  # Thư mục lưu dữ liệu từng lần chạy (run_xxx/paths.csv + summary.json)
├── src/
│   ├── parser.py              # Đọc CSV/JSON/Parquet, gom cụm hierarchy, phân loại RTL vs PD
│   ├── charts.py              # 3 biểu đồ Plotly cốt lõi (Heatmap, Scatter/Hist, QoR Trend)
│   └── mock_data.py           # Sinh 6 lần chạy giả lập để dev/demo ngay
├── app.py                     # Web UI Streamlit
└── requirements.txt
```

## Cài đặt & Chạy nhanh

1. Tạo môi trường ảo và cài thư viện:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. Sinh dữ liệu mẫu (nếu chưa có dữ liệu từ STA):
   ```bash
   python3 -m src.mock_data
   ```

3. Khởi chạy Web Dashboard:
   ```bash
   streamlit run app.py
   ```

## Tích hợp vào flow STA (OpenSTA / PrimeTime)

Cuối bước STA, chạy script Tcl tương ứng để xuất `paths.csv` và `summary.json` vào `data/runs/<run_id>/`:

```tcl
set ::env(RUN_OUT_DIR) "data/runs/run_007_route"
set ::env(RUN_ID)      "run_007_route"
set ::env(GIT_COMMIT)  "abc1234"
set ::env(RUN_STAGE)   "route"

# Với OpenSTA:
source tcl/extract_opensta.tcl

# Hoặc với Synopsys PrimeTime:
source tcl/extract_pt.tcl
```

## 3 Biểu đồ cốt lõi

1. **Module-to-Module Heatmap:** Gom cụm theo `N` cấp phân cấp đầu tiên (mặc định 2 cấp, vd `u_cpu/u_exu -> u_cpu/u_lsu`), hỗ trợ chuyển đổi nhanh giữa **TNS**, **FEP**, và **WNS**.
2. **Slack Histogram & Logic Depth Scatter:** Tách biệt lỗi **Logic-Dominated (RTL)** (Logic Depth cao) và **Wire-Dominated (PD)** (tỷ lệ `wire_delay / total_delay` cao).
3. **QoR Trend Chart:** Theo dõi sự thay đổi của **WNS**, **TNS**, và **Total Area** qua các lần chạy hoặc từng commit RTL.
