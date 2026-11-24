"""Normalize the original Montería Excel workbook to a stable hourly CSV."""

import argparse
import csv
import re
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET

NAMESPACE = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
EXCEL_EPOCH = datetime(1899, 12, 30)
REQUIRED = ("DateTime", "Temperature", "Dissolved_Oxygen", "pH", "Turbidity", "Date", "Hour")


def _strings(archive: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    return ["".join(t.text or "" for t in item.iter(f"{NAMESPACE}t")) for item in root]


def _cells(row: ET.Element, shared: list[str]) -> dict[str, str]:
    result = {}
    for cell in row.findall(f"{NAMESPACE}c"):
        col = re.match(r"[A-Z]+", cell.get("r", ""))
        if col is None:
            continue
        value = cell.find(f"{NAMESPACE}v")
        if value is None:
            if cell.get("t") == "inlineStr":
                result[col.group()] = "".join(t.text or "" for t in cell.iter(f"{NAMESPACE}t"))
            continue
        result[col.group()] = shared[int(value.text)] if cell.get("t") == "s" else value.text
    return result


def normalize(source: Path, destination: Path) -> int:
    destination.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(source) as archive:
        shared = _strings(archive)
        sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        rows = sheet.findall(f".{NAMESPACE}sheetData/{NAMESPACE}row")
        if not rows:
            raise ValueError("Workbook contains no rows in the first sheet")
        header = _cells(rows[0], shared)
        actual = tuple(header.get(chr(ord("A") + i)) for i in range(len(REQUIRED)))
        if actual != REQUIRED:
            raise ValueError(f"Unexpected first-sheet columns: {actual}")
        with destination.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["timestamp", "DO", "PH", "TEMPERATURE", "TURBIDITY"])
            for row in rows[1:]:
                cells = _cells(row, shared)
                if not cells:
                    continue
                day = EXCEL_EPOCH + timedelta(days=int(float(cells["F"])))
                hour = int(float(cells["G"]))
                if not 0 <= hour <= 23:
                    raise ValueError(f"Invalid hour at source Excel row {row.get('r')}")
                timestamp = (day + timedelta(hours=hour)).strftime("%Y-%m-%dT%H:%M:%S")
                writer.writerow([timestamp, cells["C"], cells["D"], cells["B"], cells["E"]])
                count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description="Normalize Montería's Hourly Data Excel sheet")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    count = normalize(args.input, args.output)
    print(f"Wrote {count} hourly rows to {args.output}")


if __name__ == "__main__":
    main()
