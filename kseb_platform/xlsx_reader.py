"""Pure-stdlib .xlsx reader (zipfile + ElementTree).

Used to read Voice2KSEB_Complaint_Mapping.xlsx without any external pip package.
Works on Python 3.11 and 3.12 (including on Windows).
"""

from __future__ import annotations

from pathlib import Path
import posixpath
import zipfile
import xml.etree.ElementTree as ET

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
MAIN_NS = NS["m"]
REL_ID_ATTR = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _col_index(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha()).upper()
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n - 1


def read_workbook(path: str | Path) -> dict[str, list[dict[int, str]]]:
    """Return {sheet_name: [ {col_index: cell_text}, ... ]} for all sheets."""
    path = Path(path)
    result: dict[str, list[dict[int, str]]] = {}
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            sroot = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in sroot.findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{MAIN_NS}}}t")))

        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels_root = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        rels = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels_root}

        sheets_node = wb.find("m:sheets", NS)
        if sheets_node is None:
            return result

        for sh in sheets_node:
            sheet_name = sh.attrib["name"]
            target_rel = rels.get(sh.attrib.get(REL_ID_ATTR, ""), "")
            t = target_rel.lstrip("/")
            target = t if t.startswith("xl/") else posixpath.normpath(posixpath.join("xl", t))
            if target not in names:
                continue
            sroot = ET.fromstring(z.read(target))
            rows: list[dict[int, str]] = []
            for row in sroot.findall(".//m:sheetData/m:row", NS):
                vals: dict[int, str] = {}
                for c in row.findall("m:c", NS):
                    ref = c.attrib.get("r", "")
                    idx = _col_index(ref) if ref else len(vals)
                    ctype = c.attrib.get("t", "s")
                    val = ""
                    if ctype == "inlineStr":
                        is_el = c.find("m:is", NS)
                        if is_el is not None:
                            val = "".join(t2.text or "" for t2 in is_el.iter(f"{{{MAIN_NS}}}t"))
                    else:
                        v = c.find("m:v", NS)
                        if v is not None and v.text is not None:
                            if ctype == "s":
                                try:
                                    val = shared[int(v.text)]
                                except (IndexError, ValueError):
                                    val = ""
                            else:
                                val = v.text
                    vals[idx] = val
                rows.append(vals)
            result[sheet_name] = rows
    return result


def read_mapping_tables(xlsx_path: str | Path) -> dict:
    """Extract structured category & subcategory lists verbatim from Master Mapping."""
    book = read_workbook(xlsx_path)
    m1 = book.get("1 Master mapping", [])
    categories = []
    for row in m1[1:]:
        if not (row.get(1) or "").strip():
            continue
        categories.append({
            "ordinal": int(float(row.get(0, len(categories) + 1))),
            "official_name": (row.get(1) or "").strip(),
            "subcategories_raw": (row.get(2) or "").strip(),
            "consumer_rule_raw": (row.get(3) or "").strip(),
            "nature": (row.get(4) or "").strip(),
            "customer_needs": (row.get(5) or "").strip(),
            "documents_raw": (row.get(6) or "").strip(),
            "suitability": (row.get(7) or "").strip(),
            "tier": (row.get(8) or "").strip(),
            "proposed_workflow": (row.get(9) or "").strip(),
            "proposed_slots_raw": (row.get(10) or "").strip(),
            "proposed_priority": (row.get(11) or "").strip(),
            "backend_requirement": (row.get(12) or "").strip(),
            "verify_note": (row.get(13) or "").strip(),
        })

    m2 = book.get("2 Sub-type detail", [])
    subcategories = []
    for row in m2[1:]:
        if not (row.get(1) or "").strip():
            continue
        sub_name_raw = row.get(2) or ""
        subcategories.append({
            "ordinal": int(float(row.get(0, len(subcategories) + 1))),
            "category_official_name": (row.get(1) or "").strip(),
            "name_en": sub_name_raw,  # verbatim from sheet (may contain intentional double space)
            "display_name_en": " ".join(sub_name_raw.split()),
            "consumer_rule_raw": (row.get(3) or "").strip(),
            "consumer_number_required": 1 if (row.get(3) or "").strip().lower() == "yes" else 0,
            "tier": (row.get(4) or "").strip(),
            "note": (row.get(5) or "").strip(),
            "priority_proposed": (row.get(6) or "").strip(),
            "routing_key": (row.get(7) or "").strip(),
            "has_wss_subcategory": sub_name_raw.strip() != "(no sub-category on WSS)",
        })

    sources = []
    m7 = book.get("7 Sources", [])
    for row in m7[1:]:
        if (row.get(0) or "").strip():
            sources.append({
                "id": (row.get(0) or "").strip(),
                "description": (row.get(1) or "").strip(),
                "url": (row.get(2) or "").strip(),
            })

    return {"categories": categories, "subcategories": subcategories, "sources": sources}
