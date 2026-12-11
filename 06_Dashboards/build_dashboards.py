"""
build_dashboards.py
Builds the 3 required dashboards as Excel files, straight from the warehouse:

    executive_dashboard.xlsx    high-level KPIs for the Library Director
    department_dashboard.xlsx   usage by academic unit (pick a department)
    operational_dashboard.xlsx  daily operational metrics, peak times

How the files work (explain this in your defense)
  * Sheet "Data"       : numbers read from the warehouse by SQL queries.
  * Sheet "ChartData"  : small tables of FORMULAS that react to the yellow
                         selector cell (filters).
  * Sheet "Dashboard"  : KPI cards + charts that read from ChartData.
  Change the yellow cell on the Dashboard sheet and every number and chart
  updates. That is the "interactive" part.

Needs: MySQL running, and run_queries.py already executed once
(it creates the view v_daily_usage = the OLAP cube).

Run:   python build_dashboards.py
"""
import os
import sys
from datetime import date, timedelta
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
ETL_DIR = os.path.join(os.path.dirname(HERE), "04_ETL_Files")
sys.path.insert(0, ETL_DIR)
try:
    import etl_config as cfg
except ImportError:
    print("Cannot find etl_config.py in", ETL_DIR)
    print("Folders 04_ETL_Files and 06_Dashboards must be side by side.")
    sys.exit(1)

import pymysql
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, PieChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.properties import PageSetupProperties

FONT = "Arial"
NAVY, BLUE, ORANGE, GREEN = "1F3864", "2E75B6", "ED7D31", "70AD47"
LIGHT, GREY = "EAF1FB", "595959"
INPUT_FILL = PatternFill("solid", fgColor="FFF2CC")
THIN = Side(style="thin", color="BFBFBF")


# =====================================================================
# 1. READ THE DATA FROM THE WAREHOUSE
# =====================================================================
def num(v):
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    return v


def to_date(v):
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def fetch(cur, sql):
    cur.execute(sql)
    return [tuple(num(v) for v in row) for row in cur.fetchall()]


def load_data():
    conn = pymysql.connect(host=cfg.DB_HOST, port=cfg.DB_PORT, user=cfg.DB_USER,
                           password=cfg.DB_PASSWORD, database=cfg.DB_NAME,
                           charset="utf8mb4")
    with conn.cursor() as cur:
        try:
            cur.execute("SELECT 1 FROM v_daily_usage LIMIT 1")
            cur.fetchall()
        except Exception:
            print("The view v_daily_usage is missing. Run run_queries.py first.")
            sys.exit(1)

        d = {}
        d["monthly_dept"] = fetch(cur, """
            SELECT dt.calendar_year, dt.month_num, dt.month_name, dep.department_name,
                   SUM(v.book_loans), SUM(v.digital_downloads), SUM(v.room_bookings)
            FROM v_daily_usage v
            JOIN dim_date dt ON dt.date_key = v.date_key
            JOIN dim_department dep ON dep.department_key = v.department_key
            GROUP BY dt.calendar_year, dt.month_num, dt.month_name, dep.department_name
            ORDER BY dt.calendar_year, dt.month_num, dep.department_name""")
        d["loan_stats"] = fetch(cur, """
            SELECT dt.calendar_year, dep.department_name, b.book_category,
                   COUNT(*), SUM(f.is_returned), SUM(COALESCE(f.loan_days, 0))
            FROM fact_book_loan f
            JOIN dim_date dt ON dt.date_key = f.checkout_date_key
            JOIN dim_department dep ON dep.department_key = f.department_key
            JOIN dim_book b ON b.book_key = f.book_key
            GROUP BY dt.calendar_year, dep.department_name, b.book_category
            ORDER BY dt.calendar_year, dep.department_name, b.book_category""")
        d["resource"] = fetch(cur, """
            SELECT dep.department_name, r.resource_type, SUM(f.download_count)
            FROM fact_digital_download f
            JOIN dim_department dep ON dep.department_key = f.department_key
            JOIN dim_digital_resource r ON r.resource_key = f.resource_key
            GROUP BY dep.department_name, r.resource_type
            ORDER BY dep.department_name, r.resource_type""")
        d["day_slot"] = fetch(cur, """
            SELECT dt.day_of_week, dt.day_name, s.slot_name, SUM(f.booking_count)
            FROM fact_room_booking f
            JOIN dim_date dt ON dt.date_key = f.date_key
            JOIN dim_time_slot s ON s.time_slot_key = f.time_slot_key
            GROUP BY dt.day_of_week, dt.day_name, s.slot_name
            ORDER BY dt.day_of_week, s.slot_name""")
        d["rooms"] = fetch(cur, """
            SELECT r.room_number, SUM(f.booking_count), SUM(f.duration_hours)
            FROM fact_room_booking f JOIN dim_room r ON r.room_key = f.room_key
            GROUP BY r.room_number ORDER BY r.room_number""")
        d["purpose"] = fetch(cur, """
            SELECT purpose, SUM(booking_count) FROM fact_room_booking
            GROUP BY purpose ORDER BY purpose""")
        daily = fetch(cur, """
            SELECT dt.full_date, SUM(v.book_loans), SUM(v.digital_downloads),
                   SUM(v.room_bookings)
            FROM v_daily_usage v JOIN dim_date dt ON dt.date_key = v.date_key
            GROUP BY dt.full_date ORDER BY dt.full_date""")
        open_dates = [to_date(r[0]) for r in fetch(cur, """
            SELECT dt.full_date FROM fact_book_loan f
            JOIN dim_date dt ON dt.date_key = f.checkout_date_key
            WHERE f.is_returned = 0""")]
    conn.close()

    # "As of" = the last day that has recorded activity (NOT today's date,
    # because the warehouse holds a fixed historical data set).
    by_day = {to_date(r[0]): r[1:] for r in daily}
    as_of = max(by_day)
    last30 = []
    for i in range(29, -1, -1):
        day = as_of - timedelta(days=i)
        loans, downloads, bookings = by_day.get(day, (0, 0, 0))
        last30.append((day, loans, downloads, bookings))
    d["last30"] = last30
    d["as_of"] = as_of
    d["open_loans"] = len(open_dates)
    d["open_over_30"] = sum(1 for x in open_dates if x <= as_of - timedelta(days=30))
    return d


# =====================================================================
# 2. SMALL STYLING / DRAWING HELPERS
# =====================================================================
def style(cell, size=10, bold=False, color="000000", fill=None, align=None,
          italic=False, fmt=None):
    cell.font = Font(name=FONT, size=size, bold=bold, color=color, italic=italic)
    if fill:
        cell.fill = PatternFill("solid", fgColor=fill)
    if align:
        cell.alignment = Alignment(horizontal=align, vertical="center", wrap_text=True)
    if fmt:
        cell.number_format = fmt


def page(ws, title, subtitle):
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 2
    for col in "BCDEFGHIJKLM":
        ws.column_dimensions[col].width = 12
    ws.merge_cells("B1:M1")
    ws["B1"] = title
    style(ws["B1"], 18, True, "FFFFFF", NAVY, "left")
    ws.row_dimensions[1].height = 34
    ws.merge_cells("B2:M2")
    ws["B2"] = subtitle
    style(ws["B2"], 9, False, GREY, None, "left", italic=True)
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)


def selector(ws, label, options, default):
    ws["B4"] = label
    style(ws["B4"], 10, True, NAVY)
    ws["C4"] = default
    style(ws["C4"], 11, True, "0000FF", None, "center")
    ws["C4"].fill = INPUT_FILL
    ws["C4"].border = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
    ws.merge_cells("D4:M4")
    ws["D4"] = "<- Change the yellow cell (use the drop-down arrow): every number and chart updates."
    style(ws["D4"], 9, False, GREY, None, "left", italic=True)
    dv = DataValidation(type="list", formula1='"' + ",".join(map(str, options)) + '"',
                        allow_blank=False)
    ws.add_data_validation(dv)
    dv.add("C4")


def kpi(ws, first_col, label, formula, fmt):
    """A KPI card: label on row 6, big number on row 7, two columns wide."""
    c1 = first_col
    c2 = chr(ord(first_col) + 1)
    ws.merge_cells(f"{c1}6:{c2}6")
    ws.merge_cells(f"{c1}7:{c2}7")
    ws[f"{c1}6"] = label
    style(ws[f"{c1}6"], 9, True, GREY, LIGHT, "center")
    ws[f"{c1}7"] = formula
    style(ws[f"{c1}7"], 18, True, NAVY, LIGHT, "center", fmt=fmt)
    ws.row_dimensions[6].height = 30
    ws.row_dimensions[7].height = 34
    for col in (c1, c2):
        ws[f"{col}6"].fill = PatternFill("solid", fgColor=LIGHT)
        ws[f"{col}7"].fill = PatternFill("solid", fgColor=LIGHT)
        ws[f"{col}6"].border = Border(top=THIN, left=THIN if col == c1 else None,
                                      right=THIN if col == c2 else None)
        ws[f"{col}7"].border = Border(bottom=THIN, left=THIN if col == c1 else None,
                                      right=THIN if col == c2 else None)


def heading(ws, cell, text):
    ws[cell] = text
    style(ws[cell], 11, True, NAVY)


def table(ws, row, col, headers, rows, fmts=None):
    """Write a header + rows. Returns (first_data_row, last_data_row)."""
    for j, h in enumerate(headers):
        c = ws.cell(row=row, column=col + j, value=h)
        style(c, 10, True, "FFFFFF", BLUE, "center")
    for i, r in enumerate(rows, start=1):
        for j, v in enumerate(r):
            c = ws.cell(row=row + i, column=col + j, value=v)
            style(c, 10)
            if fmts and fmts[j]:
                c.number_format = fmts[j]
    return row + 1, row + len(rows)


def autowidth(ws, minimum=10, maximum=34):
    for col in ws.columns:
        w = max((len(str(c.value)) for c in col if c.value is not None), default=0)
        ws.column_dimensions[col[0].column_letter].width = max(minimum, min(w + 2, maximum))


def finish(ch, title, w=13.5, h=7.5):
    ch.title = title
    ch.width, ch.height = w, h
    ch.roundedCorners = False
    ch.title.overlay = False
    if ch.legend is not None:
        ch.legend.overlay = False
        ch.legend.position = "b"
    if not isinstance(ch, PieChart):
        ch.x_axis.delete = False
        ch.y_axis.delete = False
        ch.y_axis.number_format = "#,##0"
    return ch


def line_chart(ws_data, title, cats, series_cols, hdr_row, first, last, colors):
    ch = LineChart()
    for col in series_cols:
        ch.add_data(Reference(ws_data, min_col=col, min_row=hdr_row, max_row=last),
                    titles_from_data=True)
    ch.set_categories(cats)
    for s, color in zip(ch.series, colors):
        s.graphicalProperties.line.solidFill = color
        s.graphicalProperties.line.width = 24000
        s.smooth = False
    if len(series_cols) == 1:
        ch.legend = None
    return finish(ch, title)


def bar_chart(ws_data, title, cats, col, hdr_row, last, color, fmt=None, horizontal=False):
    ch = BarChart()
    ch.type = "bar" if horizontal else "col"
    ch.add_data(Reference(ws_data, min_col=col, min_row=hdr_row, max_row=last),
                titles_from_data=True)
    ch.set_categories(cats)
    ch.series[0].graphicalProperties.solidFill = color
    ch.legend = None
    ch.dataLabels = DataLabelList()
    ch.dataLabels.showVal = True
    ch.dataLabels.showSerName = False
    ch.dataLabels.showCatName = False
    ch.dataLabels.showLegendKey = False
    finish(ch, title)
    ch.y_axis.scaling.min = 0          # honest axis: bars always start at zero
    if fmt:
        ch.y_axis.number_format = fmt
        ch.dataLabels.numFmt = fmt
    return ch


def pie_chart(ws_data, title, cats, col, hdr_row, last, w=13.5):
    ch = PieChart()
    ch.add_data(Reference(ws_data, min_col=col, min_row=hdr_row, max_row=last),
                titles_from_data=True)
    ch.set_categories(cats)
    ch.dataLabels = DataLabelList()
    ch.dataLabels.showPercent = True
    ch.dataLabels.showVal = False
    ch.dataLabels.showSerName = False
    ch.dataLabels.showCatName = False
    ch.dataLabels.showLegendKey = False
    return finish(ch, title, w=w)


def rng(col, n, sheet="Data"):
    return f"{sheet}!${col}$2:${col}${n + 1}"


# =====================================================================
# 3. EXECUTIVE DASHBOARD
# =====================================================================
def build_executive(d, path):
    wb = Workbook()
    ws, cd, da = wb.active, wb.create_sheet("ChartData"), wb.create_sheet("Data")
    ws.title = "Dashboard"
    ws.sheet_properties.tabColor = NAVY

    # ---- Data sheet (values from the warehouse)
    mh = ["Year", "Month", "MonthName", "Department", "Loans", "Downloads", "Bookings"]
    table(da, 1, 1, mh, d["monthly_dept"])
    nA = len(d["monthly_dept"])
    table(da, 1, 9, ["Year", "Department", "Category", "Loans", "Returned", "TotalLoanDays"],
          d["loan_stats"])
    nB = len(d["loan_stats"])
    table(da, 1, 16, ["Department", "ResourceType", "Downloads"], d["resource"])
    nC = len(d["resource"])
    autowidth(da)

    years = sorted({r[0] for r in d["monthly_dept"]})
    sel = "Dashboard!$C$4"
    loans, downs, books = rng("E", nA), rng("F", nA), rng("G", nA)
    yrA, moA, deA = rng("A", nA), rng("B", nA), rng("D", nA)

    # ---- ChartData: month table (rows 2-13)
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    for j, h in enumerate(["Month #", "Month", "Book loans", "Room bookings", "Downloads"], 1):
        style(cd.cell(row=1, column=j, value=h), 10, True, "FFFFFF", BLUE, "center")
    for i, name in enumerate(names, start=2):
        cd.cell(row=i, column=1, value=i - 1)
        cd.cell(row=i, column=2, value=name)
        for col, src in ((3, loans), (4, books), (5, downs)):
            cd.cell(row=i, column=col, value=(
                f'=IF({sel}="All",SUMIFS({src},{moA},$A{i}),'
                f'SUMIFS({src},{yrA},{sel},{moA},$A{i}))')).number_format = "#,##0"

    # ---- ChartData: department table (rows 16-22)
    totals = {}
    for r in d["monthly_dept"]:
        t = totals.setdefault(r[3], [0, 0, 0])
        t[0] += r[4]; t[1] += r[5]; t[2] += r[6]
    depts = [k for k in totals if k != "Unknown"]
    sums = [sum(totals[k][i] for k in depts) or 1 for i in range(3)]
    depts.sort(key=lambda k: -sum(totals[k][i] / sums[i] for i in range(3)))
    for j, h in enumerate(["Department", "Loans", "Downloads", "Bookings",
                           "Usage index", "Rank"], 1):
        style(cd.cell(row=16, column=j, value=h), 10, True, "FFFFFF", BLUE, "center")
    r0, r1 = 17, 16 + len(depts)
    for i, dep in enumerate(depts, start=r0):
        cd.cell(row=i, column=1, value=dep)
        for col, src in ((2, loans), (3, downs), (4, books)):
            cd.cell(row=i, column=col, value=(
                f'=IF({sel}="All",SUMIFS({src},{deA},$A{i}),'
                f'SUMIFS({src},{yrA},{sel},{deA},$A{i}))')).number_format = "#,##0"
        cd.cell(row=i, column=5, value=(
            f"=IFERROR((B{i}/SUM(B${r0}:B${r1})+C{i}/SUM(C${r0}:C${r1})"
            f"+D{i}/SUM(D${r0}:D${r1}))/3,0)")).number_format = "0.0%"
        cd.cell(row=i, column=6, value=f"=RANK(E{i},E${r0}:E${r1})")

    # ---- ChartData: resource table (rows 25-28)
    rtypes = sorted({r[1] for r in d["resource"]})
    for j, h in enumerate(["Resource type", "Downloads"], 1):
        style(cd.cell(row=25, column=j, value=h), 10, True, "FFFFFF", BLUE, "center")
    for i, t in enumerate(rtypes, start=26):
        cd.cell(row=i, column=1, value=t)
        cd.cell(row=i, column=2, value=(
            f"=SUMIFS({rng('R', nC)},{rng('Q', nC)},$A{i})")).number_format = "#,##0"
    cd["D25"] = "Note: resource mix covers all years (not filtered by the year selector)."
    style(cd["D25"], 9, False, GREY, italic=True)
    autowidth(cd)

    # ---- Dashboard sheet
    page(ws, "University Library Analytics - Executive Dashboard",
         "Source: library_dw data warehouse (books, digital downloads, study rooms). "
         f"Data covers {years[0]} to {years[-1]}.")
    selector(ws, "Select year:", ["All"] + years, "All")
    L, Dn, B = loans, downs, books
    kpi(ws, "B", "BOOK LOANS", f'=IF({sel}="All",SUM({L}),SUMIFS({L},{yrA},{sel}))', "#,##0")
    kpi(ws, "D", "DIGITAL DOWNLOADS", f'=IF({sel}="All",SUM({Dn}),SUMIFS({Dn},{yrA},{sel}))', "#,##0")
    kpi(ws, "F", "ROOM BOOKINGS", f'=IF({sel}="All",SUM({B}),SUMIFS({B},{yrA},{sel}))', "#,##0")
    yrB, retB, daysB, lnB = rng("I", nB), rng("M", nB), rng("N", nB), rng("L", nB)
    kpi(ws, "H", "AVG LOAN DURATION (DAYS)",
        f'=IFERROR(IF({sel}="All",SUM({daysB})/SUM({retB}),'
        f'SUMIFS({daysB},{yrB},{sel})/SUMIFS({retB},{yrB},{sel})),0)', "0.0")
    kpi(ws, "J", "LOANS RETURNED (%)",
        f'=IFERROR(IF({sel}="All",SUM({retB})/SUM({lnB}),'
        f'SUMIFS({retB},{yrB},{sel})/SUMIFS({lnB},{yrB},{sel})),0)', "0.0%")

    heading(ws, "B9", "Monthly trends (selected year; 'All' adds the years together)")
    cats = Reference(cd, min_col=2, min_row=2, max_row=13)
    ws.add_chart(line_chart(cd, "Book loans and room bookings per month", cats,
                            [3, 4], 1, 2, 13, [BLUE, ORANGE]), "B10")
    ws.add_chart(line_chart(cd, "Digital downloads per month", cats, [5], 1, 2, 13, [GREEN]), "H10")
    heading(ws, "B26", "Who and what")
    ws.add_chart(bar_chart(cd, "Department usage index", Reference(cd, min_col=1, min_row=r0, max_row=r1),
                           5, 16, r1, BLUE, "0%"), "B27")
    ws.add_chart(pie_chart(cd, "Digital downloads by resource type",
                           Reference(cd, min_col=1, min_row=26, max_row=25 + len(rtypes)),
                           2, 25, 25 + len(rtypes)), "H27")
    wb.save(path)


# =====================================================================
# 4. DEPARTMENT DASHBOARD
# =====================================================================
def build_department(d, path):
    wb = Workbook()
    ws, cd, da = wb.active, wb.create_sheet("ChartData"), wb.create_sheet("Data")
    ws.title = "Dashboard"
    ws.sheet_properties.tabColor = BLUE

    table(da, 1, 1, ["Year", "Month", "MonthName", "Department", "Loans", "Downloads",
                     "Bookings"], d["monthly_dept"])
    nA = len(d["monthly_dept"])
    table(da, 1, 9, ["Year", "Department", "Category", "Loans", "Returned", "TotalLoanDays"],
          d["loan_stats"])
    nB = len(d["loan_stats"])
    table(da, 1, 16, ["Department", "ResourceType", "Downloads"], d["resource"])
    nC = len(d["resource"])
    autowidth(da)

    depts = sorted({r[3] for r in d["monthly_dept"] if r[3] != "Unknown"})
    cats_book = sorted({r[2] for r in d["loan_stats"]})
    rtypes = sorted({r[1] for r in d["resource"]})
    months = sorted({(r[0], r[1]) for r in d["monthly_dept"]})
    sel = "Dashboard!$C$4"
    yrA, moA, deA = rng("A", nA), rng("B", nA), rng("D", nA)
    loans, downs, books = rng("E", nA), rng("F", nA), rng("G", nA)
    deB, catB = rng("J", nB), rng("K", nB)
    lnB, retB, daysB = rng("L", nB), rng("M", nB), rng("N", nB)
    deC, tyC, dlC = rng("P", nC), rng("Q", nC), rng("R", nC)

    # ChartData: 24-month table (header row 1)
    for j, h in enumerate(["Year", "Month #", "Month", "Book loans", "Room bookings",
                           "Downloads"], 1):
        style(cd.cell(row=1, column=j, value=h), 10, True, "FFFFFF", BLUE, "center")
    for i, (y, m) in enumerate(months, start=2):
        cd.cell(row=i, column=1, value=y)
        cd.cell(row=i, column=2, value=m)
        cd.cell(row=i, column=3, value=f"{y}-{m:02d}")
        for col, src in ((4, loans), (5, books), (6, downs)):
            cd.cell(row=i, column=col, value=(
                f"=SUMIFS({src},{yrA},$A{i},{moA},$B{i},{deA},{sel})")).number_format = "#,##0"
    mlast = 1 + len(months)

    # ChartData: category table
    c0 = mlast + 4
    for j, h in enumerate(["Book category", "Returned loans", "Total loan days",
                           "Avg loan days"], 1):
        style(cd.cell(row=c0 - 1, column=j, value=h), 10, True, "FFFFFF", BLUE, "center")
    for i, cat in enumerate(cats_book, start=c0):
        cd.cell(row=i, column=1, value=cat)
        cd.cell(row=i, column=2, value=f"=SUMIFS({retB},{deB},{sel},{catB},$A{i})")
        cd.cell(row=i, column=3, value=f"=SUMIFS({daysB},{deB},{sel},{catB},$A{i})")
        cd.cell(row=i, column=4, value=f"=IFERROR(C{i}/B{i},0)").number_format = "0.0"
    clast = c0 + len(cats_book) - 1

    # ChartData: resource table
    r0 = clast + 4
    for j, h in enumerate(["Resource type", "Downloads"], 1):
        style(cd.cell(row=r0 - 1, column=j, value=h), 10, True, "FFFFFF", BLUE, "center")
    for i, t in enumerate(rtypes, start=r0):
        cd.cell(row=i, column=1, value=t)
        cd.cell(row=i, column=2, value=f"=SUMIFS({dlC},{deC},{sel},{tyC},$A{i})").number_format = "#,##0"
    rlast = r0 + len(rtypes) - 1
    autowidth(cd)

    page(ws, "University Library Analytics - Department Dashboard",
         "Usage by academic unit. Pick a department in the yellow cell. "
         "Source: library_dw data warehouse.")
    selector(ws, "Department:", depts, depts[0])
    kpi(ws, "B", "BOOK LOANS", f"=SUMIFS({loans},{deA},{sel})", "#,##0")
    kpi(ws, "D", "DIGITAL DOWNLOADS", f"=SUMIFS({downs},{deA},{sel})", "#,##0")
    kpi(ws, "F", "ROOM BOOKINGS", f"=SUMIFS({books},{deA},{sel})", "#,##0")
    kpi(ws, "H", "AVG LOAN DURATION (DAYS)",
        f"=IFERROR(SUMIFS({daysB},{deB},{sel})/SUMIFS({retB},{deB},{sel}),0)", "0.0")
    kpi(ws, "J", "BOOKS STILL OUT",
        f"=SUMIFS({lnB},{deB},{sel})-SUMIFS({retB},{deB},{sel})", "#,##0")

    heading(ws, "B9", "Usage over time (every month in the data)")
    cats = Reference(cd, min_col=3, min_row=2, max_row=mlast)
    ws.add_chart(line_chart(cd, "Book loans and room bookings per month", cats,
                            [4, 5], 1, 2, mlast, [BLUE, ORANGE]), "B10")
    ws.add_chart(line_chart(cd, "Digital downloads per month", cats, [6], 1, 2, mlast,
                            [GREEN]), "H10")
    heading(ws, "B26", "What this department uses")
    ws.add_chart(pie_chart(cd, "Digital downloads by resource type",
                           Reference(cd, min_col=1, min_row=r0, max_row=rlast),
                           2, r0 - 1, rlast), "B27")
    ws.add_chart(bar_chart(cd, "Average loan duration by book category (days)",
                           Reference(cd, min_col=1, min_row=c0, max_row=clast),
                           4, c0 - 1, clast, ORANGE, "0.0"), "H27")
    wb.save(path)


# =====================================================================
# 5. OPERATIONAL DASHBOARD
# =====================================================================
def build_operational(d, path):
    wb = Workbook()
    ws, da = wb.active, wb.create_sheet("Data")
    ws.title = "Dashboard"
    ws.sheet_properties.tabColor = GREEN

    table(da, 1, 1, ["DayOfWeek", "Day", "TimeSlot", "Bookings"], d["day_slot"])
    nS = len(d["day_slot"])
    table(da, 1, 6, ["Room", "Bookings", "HoursBooked"], d["rooms"])
    nR = len(d["rooms"])
    table(da, 1, 10, ["Purpose", "Bookings"], d["purpose"])
    nP = len(d["purpose"])
    table(da, 1, 13, ["Date", "Loans", "Downloads", "Bookings"], d["last30"],
          [("yyyy-mm-dd"), None, None, None])
    # key values (documented: they come straight from the warehouse)
    for i, (k, v, f) in enumerate([("As-of date", d["as_of"], "yyyy-mm-dd"),
                                   ("Open loans (not returned)", d["open_loans"], "#,##0"),
                                   ("Open loans older than 30 days", d["open_over_30"], "#,##0")],
                                  start=2):
        da.cell(row=i, column=18, value=k)
        c = da.cell(row=i, column=19, value=v)
        c.number_format = f
    style(da.cell(row=1, column=18, value="Key value"), 10, True, "FFFFFF", BLUE, "center")
    style(da.cell(row=1, column=19, value="Value"), 10, True, "FFFFFF", BLUE, "center")
    da["R6"] = ("As-of date = last day with recorded activity in the warehouse "
                "(a fixed historical data set), not today's date.")
    style(da["R6"], 9, False, GREY, italic=True)
    autowidth(da)

    page(ws, "University Library Analytics - Operational Dashboard",
         "Daily operations and peak times. Source: library_dw data warehouse.")
    ws["B4"] = "Data as of:"
    style(ws["B4"], 10, True, NAVY)
    ws["C4"] = "=Data!$S$2"
    style(ws["C4"], 11, True, NAVY, None, "center", fmt="yyyy-mm-dd")
    ws.merge_cells("D4:M4")
    ws["D4"] = "Last 30 days are counted back from this date."
    style(ws["D4"], 9, False, GREY, None, "left", italic=True)

    l30 = lambda col: f"Data!${col}$2:${col}$31"
    kpi(ws, "B", "OPEN LOANS (NOT RETURNED)", "=Data!$S$3", "#,##0")
    kpi(ws, "D", "OPEN LOANS OVER 30 DAYS", "=Data!$S$4", "#,##0")
    kpi(ws, "F", "ROOM BOOKINGS (LAST 30 DAYS)", f"=SUM({l30('P')})", "#,##0")
    kpi(ws, "H", "BOOK LOANS (LAST 30 DAYS)", f"=SUM({l30('N')})", "#,##0")
    kpi(ws, "J", "AVG BOOKING LENGTH (HOURS)",
        f"=IFERROR(SUM({rng('H', nR)})/SUM({rng('G', nR)}),0)", "0.0")

    # Heat map: day x time slot
    heading(ws, "B9", "Peak times: room bookings by day and time slot (darker = busier)")
    slots = ["Morning", "Afternoon", "Evening"]
    days = []
    for r in d["day_slot"]:
        if r[1] not in days:
            days.append(r[1])
    for j, h in enumerate(["Day"] + slots + ["Total"]):
        c = ws.cell(row=10, column=2 + j, value=h)
        style(c, 10, True, "FFFFFF", BLUE, "center")
    for i, day in enumerate(days, start=11):
        style(ws.cell(row=i, column=2, value=day), 10, True)
        for j, _ in enumerate(slots):
            col = chr(ord("C") + j)
            c = ws.cell(row=i, column=3 + j, value=(
                f"=SUMIFS({rng('D', nS)},{rng('B', nS)},$B{i},{rng('C', nS)},{col}$10)"))
            style(c, 10, False, "000000", None, "center", fmt="#,##0")
        style(ws.cell(row=i, column=6, value=f"=SUM(C{i}:E{i})"), 10, True,
              "000000", None, "center", fmt="#,##0")
    last_day_row = 10 + len(days)
    ws.conditional_formatting.add(
        f"C11:E{last_day_row}",
        ColorScaleRule(start_type="min", start_color="FFFFFF",
                       mid_type="percentile", mid_value=50, mid_color="9DC3E6",
                       end_type="max", end_color="1F4E79"))

    ws.add_chart(bar_chart(da, "Bookings by room",
                           Reference(da, min_col=6, min_row=2, max_row=1 + nR),
                           7, 1, 1 + nR, BLUE), "H10")
    ws.add_chart(pie_chart(da, "Why rooms are booked (purpose)",
                           Reference(da, min_col=10, min_row=2, max_row=1 + nP),
                           11, 1, 1 + nP, w=11.5), "B19")
    heading(ws, "B35", "Daily activity - last 30 days")
    cats = Reference(da, min_col=13, min_row=2, max_row=31)
    ws.add_chart(line_chart(da, "Book loans and room bookings per day", cats,
                            [14, 16], 1, 2, 31, [BLUE, ORANGE]), "B36")
    ws.add_chart(line_chart(da, "Digital downloads per day", cats, [15], 1, 2, 31,
                            [GREEN]), "H36")
    wb.save(path)


def main():
    print("=== Building dashboards ===\n")
    data = load_data()
    jobs = [("executive_dashboard.xlsx", build_executive),
            ("department_dashboard.xlsx", build_department),
            ("operational_dashboard.xlsx", build_operational)]
    for name, fn in jobs:
        path = os.path.join(HERE, name)
        try:
            fn(data, path)
        except PermissionError:
            print(f"Cannot write {name}. Close it in Excel and run again.")
            sys.exit(1)
        print("Created", path)
    print("\nDone. Open the three files in Excel and try the yellow selector cells.")
    print(f"Data as of {data['as_of']}  |  open loans: {data['open_loans']}  "
          f"|  over 30 days: {data['open_over_30']}")


if __name__ == "__main__":
    main()
