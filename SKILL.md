---
name: vietnam-car-gps-analyst
description: >-
  分析越南分公司業務車輛的 GPS 定位 Excel 日誌，自動推斷資料列與欄位，產出中越雙語 PDF 分析報告、行程流程圖與數據 CSV。
---

# Vietnam Car GPS Analyst

## Overview
此 Skill 用於將越南子公司（例如 Uni-President Vietnam）的業務車輛 GPS 定位系統導出的 Excel 日報表（包含行駛里程、發動時間、熄火時間、怠速時間、收費站、超速記錄、GPS 地址起訖點等欄位），自動清理並分析其：
1. **里程與出差行程軌跡**（自動分析跨省出差行為與行經地點流程圖）。
2. **用車工時與效率**（分析停等怠速比例、週末用車是否合理）。
3. **安全防護與成本**（計算超速次數、估算燃油消耗與油資成本、過路費核銷對照）。

本工具會自動推斷 Excel 中的欄位配置，以容許表頭位置、列數的些微差異。

## Dependencies
*   **System Binaries**: `dot` (Graphviz) 必須安裝於系統中以繪製流程圖。
*   **Python Libraries**: `pandas`, `openpyxl`, `fpdf2`, `matplotlib`, `seaborn`, `graphviz`。

## Quick Start
將 Excel 定位日誌轉換為中越文 PDF 報告：
```bash
python3 /Users/elliot/Downloads/業務用車分析/vietnam-car-gps-analyst/scripts/analyze_gps.py \
  --input "/path/to/gps_log.xlsx" \
  --output-pdf "/path/to/report.pdf" \
  --export-csv "/path/to/clean_data.csv"
```

## Utility Scripts
所有的邏輯整合於 `scripts/analyze_gps.py` 下，提供三個主要 Command Line 參數：

*   `--input`: 傳入越南業務車 GPS Excel 檔案。
*   `--output-pdf`: 指定輸出的 PDF 報告存放路徑。
*   `--export-csv`: (選填) 指定將清洗後的標準化數據存為 CSV 格式的檔案路徑。

### 欄位自動對齊機制
核心 Python 模組會讀取 Excel，利用正則表達式（Regex）對齊越文欄位：
*   `Ngày/Giờ` $\to$ 日期
*   `Quãng Đường` $\to$ 里程
*   `Lần Mở Máy Đầu Tiên` $\to$ 每日首次發動時間
*   `T.G Dừng Mở Máy` $\to$ 發動中怠速停等時間
*   `V.Tốc Lớn Nhất` $\to$ 最高時速
*   `Trạm Thu Phí` $\to$ 通過收費站次數
*   `Vị Trí Bắt Đầu / Kết Thúc` $\to$ 起訖點

並提取出地址最後面的行政區域名稱（例如：`TP. Hồ Chí Minh` $\to$ HCMC, `T. Tây Ninh` $\to$ 西寧省）用於行程軌跡建模。

## Common Mistakes
1.  **無中越文字型庫支援**：如果 PDF 報表中的中文字元或越文聲調字元出現亂碼，請確認 Mac 上是否有安裝並指向 `/Library/Fonts/Arial Unicode.ttf`（Arial Unicode MS 支持多國語系字元集）。
2.  **Graphviz 缺失**：若未安裝系統 Graphviz 軟體包，腳本將無法在第一頁產出出差起訖行程圖。
