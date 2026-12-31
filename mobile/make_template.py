"""Builds the Excel files the staff download: static/Plant_Data_Template.xlsx and static/Incoming_QC_Template.xlsx.
Run again after changing this file:  python make_template.py
"""
import os
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.formatting.rule import FormulaRule
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter
from excel import SHEETS, PLANTS, IQC_HDR, CELLS, LAST_ROW

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
NAVY = PatternFill("solid", start_color="1D3B5C", end_color="1D3B5C")
INPUT = PatternFill("solid", start_color="FFF4D6", end_color="FFF4D6")
RED = PatternFill("solid", start_color="FFC7CE", end_color="FFC7CE")
ORANGE = PatternFill("solid", start_color="FFD8A8", end_color="FFD8A8")
MODULE_RULE = 'AND(OR(LEN(C2)=12,LEN(C2)=8),ISERROR(FIND(" ",C2)))'
# Values outside these are only marked orange (check the typing); the upload still accepts them.
USUAL = {"Cell Sorting": {"OCV (V)": (2.5, 3.65), "IR (mΩ)": (0.05, 2)},
         "ACIR": {"Voltage (V)": (50, 75), "Resistance (mΩ)": (1, 50)},
         "EOL": {"Voltage (V)": (50, 75), "ACR (mΩ)": (1, 50)}}


def header(ws, names, widths):
    for i, (n, w) in enumerate(zip(names, widths), 1):
        c = ws.cell(row=1, column=i, value=n)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), NAVY
        c.alignment = Alignment(vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = w


def validate(ws, rng, message, **kw):
    dv = DataValidation(allow_blank=True, showErrorMessage=True, errorTitle="Check this value", error=message, **kw)
    dv.add(rng)
    ws.add_data_validation(dv)


def mark(ws, rng, formula, fill):
    ws.conditional_formatting.add(rng, FormulaRule(formula=[formula], fill=fill))


def data_sheet(wb, name, cols):
    ws = wb.create_sheet(name)
    header(ws, cols + (["Cells entered"] if name == "Module Assembly" else []),
           [12 if c in ("Date", "Time") else 18 if c in ("Module No", "Pack No") or c.startswith("Cell ") else
            26 if c in ("Station", "NG reason", "NG pole numbers") else 15 for c in cols] + [14])
    ws.freeze_panes = "D2" if name == "Module Assembly" else "A2"
    last = get_column_letter(len(cols))
    for i, col in enumerate(cols, 1):
        L = get_column_letter(i)
        rng = f"{L}2:{L}{LAST_ROW}"
        fmt = "dd-mm-yyyy" if col == "Date" else "hh:mm" if col == "Time" else \
              "@" if col in ("Module No", "Pack No", "Cell No", "NG pole numbers") or col.startswith("Cell ") else None
        if fmt:
            for r in range(2, LAST_ROW + 1):
                ws.cell(row=r, column=i).number_format = fmt
        if col == "Date":
            validate(ws, rng, "Type a date like 29-12-2026.", type="date", operator="greaterThanOrEqual", formula1="DATE(2025,1,1)")
        elif col == "Time":
            validate(ws, rng, "Type a time like 06:30.", type="time", operator="between", formula1="0", formula2="0.999999")
        elif col in ("Module No", "Pack No"):
            validate(ws, rng, "8 or 12 characters with no spaces, like BE00326J0049.", type="custom",
                     formula1=MODULE_RULE.replace("C2", f"{L}2"))
        elif col == "Result":
            validate(ws, rng, "OK or NG.", type="list", formula1='"OK,NG"')
        elif col == "Station":
            validate(ws, rng, "Pick the station from the list.", type="list",
                     formula1='"Polarity Checking,Laser Cleaning,Laser Welding"')
        elif col == "Tester":
            validate(ws, rng, "Tester 1 to 10.", type="list", formula1='"1,2,3,4,5,6,7,8,9,10"')
        elif col == "Channel":
            validate(ws, rng, "A whole number, 1 or more.", type="whole", operator="greaterThanOrEqual", formula1="1")
        elif col.endswith(("(V)", "(mΩ)")) or col == "Discharge Ah":
            validate(ws, rng, "A number only, without units.", type="decimal", operator="greaterThan", formula1="0")
        # red = the row is started but this needed cell is empty
        if not col.startswith("Cell ") and col not in ("NG reason", "NG pole numbers"):
            mark(ws, rng, f'AND(COUNTA($A2:${last}2)>0,{L}2="")', RED)
        if col in USUAL.get(name, {}):
            lo, hi = USUAL[name][col]
            mark(ws, rng, f"AND(ISNUMBER({L}2),OR({L}2<{lo},{L}2>{hi}))", ORANGE)
    if name == "Module Assembly":
        first, end = "D", get_column_letter(3 + CELLS)
        n = get_column_letter(4 + CELLS)
        for r in range(2, LAST_ROW + 1):
            ws[f"{n}{r}"] = f'=IF(COUNTA(A{r}:{end}{r})=0,"",COUNTA({first}{r}:{end}{r}))'
        mark(ws, f"{n}2:{n}{LAST_ROW}", f'AND(ISNUMBER({n}2),{n}2<>{CELLS})', RED)
        mark(ws, f"{first}2:{end}{LAST_ROW}", f'AND({first}2<>"",COUNTIF(${first}$2:${end}${LAST_ROW},{first}2)>1)', RED)
    if name == "Welding":
        mark(ws, f"F2:F{LAST_ROW}", 'AND($E2="NG",F2="")', RED)
    if name == "PDI":
        mark(ws, f"E2:E{LAST_ROW}", 'AND($D2="NG",E2="")', RED)


INSTRUCTIONS = [
    ("Pack 2 / Pack 3 Noida - production data entry", "title"),
    ("", None),
    ("1. Fill the File Info sheet first: the plant, the shift, the shift date and your name.", None),
    ("2. Fill one file for each shift. Do not rename sheets or columns or add columns.", None),
    ("3. Date: dd-mm-yyyy. Time: 24-hour, like 06:30. Use the date and time the work was really done "
     "(after midnight in C shift, type the new date).", None),
    ("4. Numbers only in number columns, without units. Result is OK or NG.", None),
    ("5. Module No and Pack No are the same number at every stage, like BE00326J0049. No spaces.", None),
    ("6. A retest is a new row with its own time. Do not delete the earlier test.", None),
    ("7. To correct a mistake: fix the row and upload the file again. Rows with the same number, date and time are "
     "replaced. If the number, date or time itself was wrong, delete that upload in the app first.", None),
    ("Red cell = something is missing or repeated. The upload is refused until it is fixed.", None),
    ("Orange cell = unusual value. Check your typing; the upload still accepts it.", None),
    ("", None),
    ("What goes in each sheet", "bold"),
    ("Cell Sorting - each cell test: cell number, OCV, IR and result.", None),
    (f"Module Assembly - each module: date, time, module number, then its {CELLS} cell numbers across the row.", None),
    ("Welding - each module at each station: if all 40 poles are good, OK and leave the last column empty. "
     "If any are bad, NG and the pole numbers (1 to 40) with commas, like 7, 12.", None),
    ("ACIR - each ACIR test: voltage, resistance and result.", None),
    ("EOL - each EOL test: voltage, ACR and result.", None),
    ("Testing - each pack capacity test: tester, channel and discharge capacity. OK / NG is worked out by the app "
     "from the Ah limits.", None),
    ("PDI - each pack checked: result; if NG, the reason.", None),
    ("", None),
    ("Two other files are uploaded separately: the Production Tracker (plan and loss codes; the PWO number is the "
     "start of the module number) and Incoming QC (supplier cell data).", None),
]


def plant_template():
    wb = Workbook()
    info = wb.active
    info.title = "File Info"
    info.column_dimensions["A"].width, info.column_dimensions["B"].width = 16, 30
    info["A1"] = "About this file (fill all four)"
    info["A1"].font = Font(bold=True, size=14)
    for r, lab in enumerate(("Plant", "Shift", "Shift date", "Filled by"), 2):
        info[f"A{r}"], info[f"B{r}"].fill = lab, INPUT
        info[f"A{r}"].font = Font(bold=True)
    info["B4"].number_format = "dd-mm-yyyy"
    validate(info, "B2", "Pick the plant from the list.", type="list", formula1='"%s"' % ",".join(PLANTS.values()))
    validate(info, "B3", "Pick A, B or C.", type="list", formula1='"A,B,C"')
    validate(info, "B4", "Type a date like 29-12-2026.", type="date", operator="greaterThanOrEqual", formula1="DATE(2025,1,1)")
    ins = wb.create_sheet("Instructions")
    ins.column_dimensions["A"].width = 110
    for r, (text, style) in enumerate(INSTRUCTIONS, 1):
        c = ins.cell(row=r, column=1, value=text or None)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        if style:
            c.font = Font(bold=True, size=14 if style == "title" else 11)
    for name, cols in SHEETS.items():
        data_sheet(wb, name, cols)
    wb.save(os.path.join(OUT, "Plant_Data_Template.xlsx"))


def iqc_template():
    wb = Workbook()
    ws = wb.active
    ws.title = "Incoming Cell  QC"
    header(ws, IQC_HDR, [14, 22, 26, 14, 14, 14, 18])
    ws.freeze_panes = "A2"
    wb.save(os.path.join(OUT, "Incoming_QC_Template.xlsx"))


if __name__ == "__main__":
    plant_template()
    iqc_template()
    print("written to", OUT)
