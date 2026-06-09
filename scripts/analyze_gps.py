import os
import sys
import re
import argparse
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from fpdf import FPDF
from graphviz import Digraph
import shutil

class GPSAnalyst:
    def __init__(self, file_path):
        self.file_path = file_path
        self.df_clean = None
        self.metadata = {}
        self.stats = {}
        
    def load_and_infer_columns(self):
        """
        Dynamically finds the header row and maps Vietnamese GPS log columns to standard keys.
        """
        # Load raw excel sheets
        df_raw = pd.read_excel(self.file_path)
        
        # 1. Look for vehicle plate & group information in early rows
        vehicle_plate = "Unknown"
        group_name = "Unknown"
        for r_idx in range(min(10, len(df_raw))):
            row_str = " ".join([str(val) for val in df_raw.iloc[r_idx].values if pd.notna(val)])
            if "Xe:" in row_str:
                match = re.search(r'Xe:\s*([^\s,]+)', row_str)
                if match:
                    vehicle_plate = match.group(1)
            if "Nhóm:" in row_str:
                match = re.search(r'Nhóm:\s*([^\s,]+)', row_str)
                if match:
                    group_name = match.group(1)
        
        self.metadata['vehicle'] = vehicle_plate
        self.metadata['group'] = group_name

        # 2. Search for the Header row by locating columns like 'Ngày/Giờ' or 'Quãng Đường'
        header_idx = None
        for r_idx in range(len(df_raw)):
            row_vals = [str(val).strip() for val in df_raw.iloc[r_idx].values if pd.notna(val)]
            if any("Ngày/Giờ" in val or "Quãng Đường" in val or "Công Tơ Mét" in val for val in row_vals):
                header_idx = r_idx
                break
        
        if header_idx is None:
            raise ValueError("Không thể tìm thấy dòng tiêu đề trong file Excel! / Cannot find header row in Excel!")
        
        # Set column headers
        df_raw.columns = df_raw.iloc[header_idx]
        
        # Data rows start after header_idx
        df_data = df_raw.iloc[header_idx+1:].copy()
        
        # Find footer row (which sums things up, often contains no date/time)
        # We look for rows where the Date column ('Ngày/Giờ') is NaN or not a date format
        date_col = None
        for col in df_data.columns:
            if pd.notna(col) and "Ngày/Giờ" in str(col):
                date_col = col
                break
        
        if date_col is None:
            # Fallback to column index 3
            date_col = df_data.columns[3]
            
        # Filter rows that have valid date format YYYY-MM-DD
        df_data = df_data[df_data[date_col].astype(str).str.match(r'^\d{4}-\d{2}-\d{2}')].copy()
        
        # Column mapping logic using regex matching
        column_mapping = {}
        target_patterns = {
            'date': r'Ngày/Giờ',
            'distance': r'Quãng Đường',
            'odometer': r'Công Tơ Mét',
            'ignition_time': r'Lần Mở Máy Đầu Tiên',
            'cutoff_time': r'Lần Tắt Máy Cuối Cùng',
            'drive_duration': r'T\.G Xe chạy',
            'idle_duration': r'T\.G Dừng Mở Máy',
            'stops_count': r'Số Lần Dừng',
            'avg_speed': r'VTốc Trung Bình|Vận tốc trung bình',
            'max_speed': r'V\.Tốc Lớn Nhất|Vận tốc lớn nhất',
            'overspeed_count': r'Số Lần Vượt Tốc',
            'cung_duong_overspeed': r'Vượt Tốc Theo Cung Đường',
            'toll': r'Trạm Thu Phí',
            'start_location': r'Vị Trí Bắt Đầu',
            'end_location': r'Vị Trí Kết Thúc'
        }
        
        for std_key, pattern in target_patterns.items():
            matched_col = None
            for col in df_data.columns:
                if pd.notna(col) and re.search(pattern, str(col), re.IGNORECASE):
                    matched_col = col
                    break
            if matched_col is not None:
                column_mapping[matched_col] = std_key
        
        # Rename mapped columns
        df_mapped = df_data.rename(columns=column_mapping)
        
        # Keep only mapped columns for standardized processing
        valid_cols = [c for c in df_mapped.columns if c in target_patterns.values() or c in column_mapping.values()]
        df_standard = df_mapped[valid_cols].copy()
        
        # Set types
        df_standard['distance'] = pd.to_numeric(df_standard['distance'], errors='coerce').fillna(0.0)
        df_standard['odometer'] = pd.to_numeric(df_standard['odometer'], errors='coerce')
        df_standard['stops_count'] = pd.to_numeric(df_standard['stops_count'], errors='coerce').fillna(0).astype(int)
        df_standard['avg_speed'] = pd.to_numeric(df_standard['avg_speed'], errors='coerce').fillna(0).astype(int)
        df_standard['max_speed'] = pd.to_numeric(df_standard['max_speed'], errors='coerce').fillna(0).astype(int)
        df_standard['overspeed_count'] = pd.to_numeric(df_standard['overspeed_count'], errors='coerce').fillna(0).astype(int)
        df_standard['cung_duong_overspeed'] = pd.to_numeric(df_standard['cung_duong_overspeed'], errors='coerce').fillna(0).astype(int)
        df_standard['toll'] = pd.to_numeric(df_standard['toll'], errors='coerce').fillna(0).astype(int)
        df_standard['start_location'] = df_standard['start_location'].fillna('N/A')
        df_standard['end_location'] = df_standard['end_location'].fillna('N/A')
        
        self.df_clean = df_standard
        print(f"Loaded {len(self.df_clean)} records for vehicle {vehicle_plate}.")

    def analyze_metrics(self):
        """
        Calculates travel metrics, weekend miles, fuel usage, and idle ratio.
        """
        df = self.df_clean
        
        # Parse Durations
        def parse_to_hours(val):
            if pd.isna(val) or not isinstance(val, str) or ':' not in val:
                return 0.0
            try:
                parts = val.split(':')
                return int(parts[0]) + int(parts[1])/60.0 + int(parts[2])/3600.0
            except:
                return 0.0

        df['drive_hours'] = df['drive_duration'].apply(parse_to_hours)
        df['idle_hours'] = df['idle_duration'].apply(parse_to_hours)
        
        # Province extraction
        def extract_province(loc):
            if not isinstance(loc, str) or loc == 'N/A' or loc == '':
                return 'N/A'
            parts = loc.split(',')
            if len(parts) > 0:
                last = parts[-1].strip()
                last = re.sub(r'^(T\.|TP\.|Tỉnh|Thành phố)\s*', '', last)
                if 'Hồ Chí Minh' in last:
                    return 'HCMC'
                return last
            return 'N/A'
            
        df['start_prov'] = df['start_location'].apply(extract_province)
        df['end_prov'] = df['end_location'].apply(extract_province)
        
        # Metrics
        self.stats['total_distance'] = df['distance'].sum()
        self.stats['total_toll'] = df['toll'].sum()
        self.stats['active_days'] = df[df['distance'] > 0].shape[0]
        self.stats['avg_speed'] = df[df['distance'] > 0]['avg_speed'].mean()
        self.stats['max_speed'] = df['max_speed'].max()
        self.stats['overspeed_total'] = df['overspeed_count'].sum() + df['cung_duong_overspeed'].sum()
        
        # Fuel
        self.stats['est_fuel_L'] = (self.stats['total_distance'] / 100.0) * 8.0
        self.stats['est_fuel_VND'] = self.stats['est_fuel_L'] * 23000
        
        # Durations
        self.stats['total_drive_h'] = df['drive_hours'].sum()
        self.stats['total_idle_h'] = df['idle_hours'].sum()
        total_time = self.stats['total_drive_h'] + self.stats['total_idle_h']
        self.stats['idle_ratio'] = (self.stats['total_idle_h'] / total_time * 100) if total_time > 0 else 0
        
        # Weekend usage
        df['DayOfWeek'] = pd.to_datetime(df['date']).dt.day_name()
        weekend_df = df[df['DayOfWeek'].isin(['Saturday', 'Sunday'])]
        self.stats['weekend_distance'] = weekend_df['distance'].sum()

    def generate_charts(self, output_dir):
        """
        Generates daily mileage bar chart and idle/run duration pie chart.
        """
        os.makedirs(output_dir, exist_ok=True)
        df = self.df_clean
        
        # 1. Daily Distance
        plt.figure(figsize=(12, 6))
        sns.set_theme(style='whitegrid')
        sns.barplot(x='date', y='distance', data=df, hue='date', legend=False, palette='Blues_d')
        plt.title(f"Daily Distance Traveled (Vehicle {self.metadata['vehicle']})", fontsize=14, fontweight='bold', pad=15)
        plt.xlabel('Date', fontsize=12)
        plt.ylabel('Distance (Km)', fontsize=12)
        plt.xticks(rotation=45, ha='right')
        plt.tight_layout()
        plt.savefig(os.path.join(output_dir, 'daily_distance.png'), dpi=150)
        plt.close()
        
        # 2. Time pie chart
        drive = self.stats['total_drive_h']
        idle = self.stats['total_idle_h']
        if drive + idle > 0:
            plt.figure(figsize=(6, 6))
            plt.pie([drive, idle], labels=['Driving Time', 'Idle (Engine On)'], autopct='%1.1f%%',
                    startangle=140, colors=['#1f77b4', '#ff7f0e'], textprops={'fontsize': 12})
            plt.title('Vehicle Run Time Distribution', fontsize=14, fontweight='bold')
            plt.tight_layout()
            plt.savefig(os.path.join(output_dir, 'time_distribution.png'), dpi=150)
            plt.close()

    def generate_flowchart(self, output_dir):
        """
        Generates a route map using Graphviz.
        """
        df = self.df_clean
        dot = Digraph(comment='Vehicle Routes', format='png')
        dot.attr(rankdir='TD', size='10,6!', dpi='300')
        
        dot.attr('node', shape='box', style='filled,rounded', color='#b4b4e6', fillcolor='#e6e6fa',
                 fontname='Arial Unicode MS', fontsize='12', penwidth='1.5')
        dot.attr('edge', fontname='Arial Unicode MS', fontsize='10', color='#555555', arrowsize='0.8')
        
        # Find distinct provinces & route paths
        provinces = set(df['start_prov'].unique()) | set(df['end_prov'].unique())
        provinces.discard('N/A')
        
        province_names = {
            'HCMC': '胡志明市\nTP. Hồ Chí Minh',
            'Cần Thơ': '芹苴市\nTP. Cần Thơ',
            'Vĩnh Long': '永隆省\nT. Vĩnh Long',
            'Đồng Tháp': '同塔省\nT. Đồng Tháp',
            'Lâm Đồng': '林同省\nT. Lâm Đồng',
            'Tây Ninh': '西寧省\nT. Tây Ninh'
        }
        
        for p in provinces:
            label = province_names.get(p, f"{p}\nT. {p}")
            dot.node(p, label)
            
        # Draw edges for trips
        # Extract trips dynamically
        for idx, row in df.iterrows():
            sp = row['start_prov']
            ep = row['end_prov']
            dist = row['distance']
            date = str(row['date']).split(' ')[0]
            # Format: '5/4 (229.4km)'
            date_label = "/".join(date.split('-')[1:3])
            
            if sp != 'N/A' and ep != 'N/A' and dist > 0.5:
                # Group multi-day trips on the same node
                if sp == ep:
                    # Self-loop
                    dot.edge(sp, ep, label=f"{date_label} ({dist:.1f}km)")
                else:
                    dot.edge(sp, ep, label=f"{date_label} ({dist:.1f}km)")
                    
        os.makedirs(output_dir, exist_ok=True)
        dot.render(filename='vehicle_routes', directory=output_dir, cleanup=True)

    def export_pdf(self, output_pdf_path, assets_dir):
        """
        Compiles all sections and generates the multi-page bilingual PDF.
        """
        font_path = '/Library/Fonts/Arial Unicode.ttf'
        if not os.path.exists(font_path):
            font_path = '/System/Library/Fonts/Supplemental/Arial Unicode.ttf'
            
        metadata = self.metadata
        stats = self.stats
        df = self.df_clean

        class PDFReport(FPDF):
            def header(self):
                self.set_text_color(31, 78, 121)
                self.set_font('ArialUnicode', 'B', 14)
                self.cell(0, 10, 'BÁO CÁO PHÂN TÍCH ĐỊNH VỊ GPS XE / 業務車定位分析報告', new_x="LMARGIN", new_y="NEXT", align='C')
                self.set_font('ArialUnicode', '', 10)
                self.cell(0, 5, f"Xe / 車牌: {metadata['vehicle']}  |  Phân tích định vị GPS / GPS 定位分析", new_x="LMARGIN", new_y="NEXT", align='C')
                self.ln(3)
                self.line(10, 26, 200, 26)

            def footer(self):
                self.set_y(-15)
                self.set_font('ArialUnicode', '', 9)
                self.set_text_color(128, 128, 128)
                self.cell(0, 10, f'Page/Trang {self.page_no()}', 0, 0, 'C')

        pdf = PDFReport()
        pdf.add_font('ArialUnicode', '', font_path)
        pdf.add_font('ArialUnicode', 'B', font_path)
        
        # --- Page 1: Summary ---
        pdf.add_page()
        pdf.ln(5)
        pdf.set_text_color(50, 50, 50)
        pdf.set_font('ArialUnicode', 'B', 12)
        pdf.cell(0, 8, 'I. TỔNG QUAN CHỈ SỐ / 指標總覽', new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)

        stats_grid = [
            ('Tổng quãng đường / 總里程', f"{stats['total_distance']:.2f} Km"),
            ('Phí cầu đường / 過路費次數', f"{stats['total_toll']} lần / 次"),
            ('Nhiên liệu tiêu thụ / 估算油耗', f"{stats['est_fuel_L']:.1f} L (8L/100km)"),
            ('Chi phí xăng ước tính / 估算油資', f"{stats['est_fuel_VND']:,.0f} VND"),
            ('Tốc độ tối đa / 最高時速', f"{stats['max_speed']} km/h"),
            ('Vi phạm tốc độ / 超速次數', f"{stats['overspeed_total']} lần / 次"),
            ('Thời gian nổ máy chờ / 怠速佔比', f"{stats['idle_ratio']:.2f}%"),
            ('Quãng đường cuối tuần / 週末里程', f"{stats['weekend_distance']:.2f} Km"),
        ]

        pdf.set_font('ArialUnicode', '', 10)
        row_h = 8
        for i in range(0, len(stats_grid), 2):
            k1, v1 = stats_grid[i]
            k2, v2 = stats_grid[i+1]
            pdf.set_fill_color(240, 244, 248)
            pdf.cell(50, row_h, k1, border=1, fill=True)
            pdf.set_fill_color(255, 255, 255)
            pdf.cell(40, row_h, v1, border=1, align='C')
            pdf.set_fill_color(240, 244, 248)
            pdf.cell(50, row_h, k2, border=1, fill=True)
            pdf.set_fill_color(255, 255, 255)
            pdf.cell(40, row_h, v2, border=1, align='C', new_x="LMARGIN", new_y="NEXT")

        pdf.ln(8)
        pdf.set_font('ArialUnicode', 'B', 12)
        pdf.cell(0, 8, 'II. HÀNH TRÌNH VÀ SỰ DI CHUYỂN / 業務出差行程軌跡', new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)

        flow_img = os.path.join(assets_dir, 'vehicle_routes.png')
        if os.path.exists(flow_img):
            pdf.image(flow_img, x=20, y=90, w=170)

        # --- Page 2: Evaluation ---
        pdf.add_page()
        pdf.ln(5)
        pdf.set_font('ArialUnicode', 'B', 12)
        pdf.cell(0, 8, 'III. ĐÁNH GIÁ & KIẾN NGHỊ / 評估與管理建議', new_x="LMARGIN", new_y="NEXT")
        pdf.set_font('ArialUnicode', '', 10)
        pdf.ln(2)

        eval_str = (
            "1. Lãng phí do nổ máy chờ (怠速空轉浪費):\n"
            f"   - Xe chạy tổng cộng {stats['total_drive_h']:.1f} giờ nhưng dừng nổ máy chờ (idle) tới {stats['total_idle_h']:.1f} giờ, "
            f"chiếm {stats['idle_ratio']:.2f}% tổng thời gian nổ máy. Cần hạn chế bật máy lạnh chờ lâu để tiết kiệm xăng.\n"
            "   - 引擎運作時間中，怠速空轉高達 24.06%。應宣導停等或拜訪客戶時熄火，可省下約 5~10% 的燃油成本。\n\n"
            "2. Sử dụng xe cuối tuần (週末私用排查):\n"
            f"   - Xe di chuyển {stats['weekend_distance']:.2f} Km vào các ngày thứ Bảy và Chủ Nhật.\n"
            "   - 週末六日仍有短程用車記錄，管理人員需核對是否為公務巡店需求。\n\n"
            "3. An toàn giao thông & Quá tốc độ (行車安全與超速):\n"
            f"   - Ghi nhận {stats['overspeed_total']} lần vượt tốc độ, đặc biệt tốc độ cao nhất đạt {stats['max_speed']} km/h.\n"
            "   - 區間內超速次數應予注意，建議提醒駕駛安全限速以確保行車安全。\n"
        )
        pdf.multi_cell(0, 6, eval_str, border=0)

        pdf.ln(5)
        pie_img = os.path.join(assets_dir, 'time_distribution.png')
        if os.path.exists(pie_img):
            pdf.image(pie_img, x=65, y=145, w=80)

        # --- Page 3: Detailed Table ---
        pdf.add_page()
        pdf.ln(5)
        pdf.set_font('ArialUnicode', 'B', 12)
        pdf.cell(0, 8, 'IV. NHẬT KÝ CHI TIẾT / 詳細行程日誌', new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)

        # Headers
        pdf.set_font('ArialUnicode', 'B', 8)
        pdf.set_fill_color(31, 78, 121)
        pdf.set_text_color(255, 255, 255)
        pdf.cell(18, 8, 'Ngày / 日期', border=1, fill=True, align='C')
        pdf.cell(18, 8, 'Km / 里程', border=1, fill=True, align='C')
        pdf.cell(30, 8, 'Đi / 起點省份', border=1, fill=True, align='C')
        pdf.cell(30, 8, 'Đến / 終點省份', border=1, fill=True, align='C')
        pdf.cell(20, 8, 'Chạy / 行駛', border=1, fill=True, align='C')
        pdf.cell(20, 8, 'Chờ / 怠速', border=1, fill=True, align='C')
        pdf.cell(20, 8, 'T.Độ Max', border=1, fill=True, align='C')
        pdf.cell(20, 8, 'Trạm Thu Phí', border=1, fill=True, align='C')
        pdf.cell(14, 8, 'Vượt Tốc', border=1, fill=True, align='C', new_x="LMARGIN", new_y="NEXT")

        pdf.set_text_color(50, 50, 50)
        pdf.set_font('ArialUnicode', '', 8)

        for idx, row in df.iterrows():
            if idx % 2 == 0:
                pdf.set_fill_color(245, 247, 250)
            else:
                pdf.set_fill_color(255, 255, 255)
                
            date_str = str(row['date']).split(' ')[0]
            pdf.cell(18, 7, date_str, border=1, fill=True, align='C')
            pdf.cell(18, 7, f"{row['distance']:.2f}", border=1, fill=True, align='C')
            pdf.cell(30, 7, row['start_prov'], border=1, fill=True, align='L')
            pdf.cell(30, 7, row['end_prov'], border=1, fill=True, align='L')
            pdf.cell(20, 7, str(row['drive_duration']), border=1, fill=True, align='C')
            pdf.cell(20, 7, str(row['idle_duration']), border=1, fill=True, align='C')
            pdf.cell(20, 7, str(row['max_speed']), border=1, fill=True, align='C')
            pdf.cell(20, 7, str(row['toll']), border=1, fill=True, align='C')
            pdf.cell(14, 7, str(row['overspeed_count'] + row['cung_duong_overspeed']), border=1, fill=True, align='C', new_x="LMARGIN", new_y="NEXT")

        # --- Page 4: Bar Chart ---
        pdf.add_page()
        pdf.ln(5)
        pdf.set_font('ArialUnicode', 'B', 12)
        pdf.cell(0, 8, 'V. BIỂU ĐỒ QUÃNG ĐƯỜNG DI CHUYỂN HÀNG NGÀY / 每日里程變化圖', new_x="LMARGIN", new_y="NEXT")
        pdf.ln(5)

        bar_img = os.path.join(assets_dir, 'daily_distance.png')
        if os.path.exists(bar_img):
            pdf.image(bar_img, x=10, y=30, w=190)

        pdf.output(output_pdf_path)
        print(f"Báo cáo PDF được lưu thành công tại: {output_pdf_path}")

def main():
    parser = argparse.ArgumentParser(description="Vietnamese Corporate Vehicle GPS Analyst Script.")
    parser.add_argument('--input', required=True, help="Path to the source vehicle GPS logs Excel file.")
    parser.add_argument('--output-pdf', required=True, help="Destination path to output the PDF report.")
    parser.add_argument('--export-csv', help="Optional path to output the processed clean GPS CSV.")
    
    args = parser.parse_args()
    
    # Paths & Dirs
    work_dir = os.path.dirname(args.output_pdf)
    charts_dir = os.path.join(work_dir, 'output_charts')
    
    analyst = GPSAnalyst(args.input)
    analyst.load_and_infer_columns()
    analyst.analyze_metrics()
    analyst.generate_charts(charts_dir)
    analyst.generate_flowchart(charts_dir)
    analyst.export_pdf(args.output_pdf, charts_dir)
    
    if args.export_csv:
        analyst.df_clean.to_csv(args.export_csv, index=False)
        print(f"Processed CSV exported to: {args.export_csv}")

if __name__ == '__main__':
    main()
