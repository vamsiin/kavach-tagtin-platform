"""SIP import: fills a station's Lines, Adjacent stations and border lines from its Signal Interlocking Plan, so they
need not be typed in by hand.

What a SIP can and cannot give (checked on the Aler SIP IPU.1100B-ALT.2):

  from the SIP        the station's centre chainage ("Km.262.75 / CH:0.00m"), the SIP drawing number
                      (SIP.SCR.SC.ALER.IPU.1100B), the line names (DN MAIN, UP MAIN, UP LOOP, COMMON LOOP), and each
                      neighbouring station with its code and distance ("(WANGAPALLI-10.45Km)(WP)"), on the left
                      (lower km) or right (higher km) of the plan.
  NOT in the SIP      the chainage where a line starts and ends, and where the border line with a neighbour is: a SIP is
                      not drawn to scale and gives no such chainage. These are filled with provisional values
                      (stated in each row's remarks) that the designer confirms from the RFID layout or the survey.

Only what is missing is added: a line, neighbour or border that already exists is left exactly as it is.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# provisional values for what the SIP does not give
MAIN_DEFAULT_REACH_M = 3000.0      # a main line with no neighbour on that side: this far from the centre
LOOP_REACH_M = 500.0               # a loop: this far either side of the centre
BORDER_FRACTION = 0.5              # the border line: half way to the neighbouring station


class SipUnreadable(Exception):
    """The SIP could not be read as text (no PDF reader installed, a scanned image, a .dwg ...)."""


# ---------------------------------------------------------------------------
# reading the text of the file: [(x, y, text)]
# ---------------------------------------------------------------------------
def text_items(path: str, ext: str) -> list[tuple[float, float, str]]:
    ext = (ext or "").lower()
    if ext == ".dxf":
        return _dxf_items(path)
    if ext == ".pdf":
        return _pdf_items(path)
    raise SipUnreadable(f"A {ext or 'this'} file cannot be read for lines and neighbouring stations. Upload the SIP as a "
                        f"PDF with text, or export it to DXF.")


def _dxf_items(path: str) -> list[tuple[float, float, str]]:
    import ezdxf
    try:
        doc = ezdxf.readfile(path)
    except Exception as ex:                                  # a damaged file is a reason, not a crash
        raise SipUnreadable(f"The DXF could not be read: {ex}")
    out = []
    for e in doc.modelspace().query("TEXT MTEXT"):
        try:
            text = e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.text
            x, y = e.dxf.insert.x, e.dxf.insert.y
        except Exception:
            continue
        for line in str(text).splitlines():
            if line.strip():
                out.append((float(x), float(y), line.strip()))
    return out


def _pdf_items(path: str) -> list[tuple[float, float, str]]:
    """Text with positions. PyMuPDF if it is installed, else pypdf; a PDF that is only a scanned picture has no text."""
    items: list[tuple[float, float, str]] = []
    try:
        try:
            import pymupdf as mu
        except ImportError:
            import fitz as mu
    except ImportError:
        mu = None
    if mu is not None:
        with mu.open(path) as pdf:
            for page in pdf:
                for b in page.get_text("dict").get("blocks", []):
                    for ln in b.get("lines", []):
                        for sp in ln.get("spans", []):
                            t = sp.get("text", "").strip()
                            if t:
                                items.append((sp["bbox"][0], sp["bbox"][1], t))
    else:
        try:
            import pypdf
        except ImportError:
            raise SipUnreadable("Reading a PDF needs the 'pypdf' package (pip install pypdf), which is not installed on "
                                "this server. Install it, or upload the SIP as a DXF.")
        reader = pypdf.PdfReader(path)
        for page in reader.pages:
            def visit(text, cm, tm, font_dict, font_size, _acc=items):
                t = (text or "").strip()
                if t:
                    _acc.append((float(tm[4]), float(tm[5]), t))
            page.extract_text(visitor_text=visit)
    if not items:
        raise SipUnreadable("The PDF has no text to read (it is a scanned picture). Upload the SIP as a PDF exported from "
                            "the CAD drawing, or as a DXF.")
    return items


# ---------------------------------------------------------------------------
# understanding it
# ---------------------------------------------------------------------------
@dataclass
class SipLine:
    name: str
    track_type: str            # Main / Loop
    line_type: str


@dataclass
class SipAdjacent:
    name: str
    code: str
    distance_m: float
    side: str                  # "Lower km" (left of the plan) / "Higher km" (right)
    lines: int                 # how many lines run to it on the plan: 2 = double, 1 = single


@dataclass
class SipData:
    drawing_no: str = ""
    zone: str = ""
    station_code: str = ""
    centre_m: float | None = None
    lines: list[SipLine] = field(default_factory=list)
    adjacent: list[SipAdjacent] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


_LINE_RE = re.compile(r"^(DN|UP|COMMON)\s+(MAIN|LOOP)(\s+LINE)?$")
_ADJ_RE = re.compile(r"\(\s*([A-Za-z][A-Za-z .]*?)\s*-\s*(\d+(?:\.\d+)?)\s*Km\s*\)\s*\(\s*([A-Za-z]+)\s*\)", re.I)
_KM_RE = re.compile(r"^Km\.?\s*(\d{1,4}(?:\.\d+)?)$", re.I)
_CH0_RE = re.compile(r"^CH\s*:\s*0+(?:\.0+)?\s*m$", re.I)
_DWG_RE = re.compile(r"SIP\.([A-Z]+)\.([A-Z]+)\.([A-Z0-9 ]+?)\.IPU\.([A-Z0-9]+)", re.I)


def parse_sip_items(items: list[tuple[float, float, str]]) -> SipData:
    d = SipData()
    # the SIP drawing number and the zone / division / station in it
    for _, _, t in items:
        m = _DWG_RE.search(t)
        if m:
            d.drawing_no = m.group(0).upper()
            d.zone, d.station_code = m.group(1).upper(), m.group(3).strip().upper()
            break

    # the station centre: "Km.262.75" with "CH:0.00m" just under it
    centre_x = None
    kms = [(x, y, float(m.group(1))) for x, y, t in items for m in [_KM_RE.match(t.strip())] if m]
    zero = [(x, y) for x, y, t in items if _CH0_RE.match(t.strip())]
    # the two sit close together; "close" is measured against the size of the sheet, because the units differ between
    # a DXF, PyMuPDF and pypdf
    xs = [x for x, _, _ in items]
    spread = (max(xs) - min(xs)) or 1.0
    best = min(((((x - zx) ** 2 + (y - zy) ** 2) ** 0.5, x, km) for x, y, km in kms for zx, zy in zero), default=None)
    if best is not None and best[0] < 0.05 * spread:
        d.centre_m, centre_x = round(best[2] * 1000.0, 3), best[1]
    if d.centre_m is None:
        d.warnings.append("The station centre (Km. and CH:0.00m) was not found in the SIP.")

    # lines
    seen: dict[str, SipLine] = {}
    for _, _, t in items:
        key = re.sub(r"\s+", " ", t.strip().upper())
        m = _LINE_RE.match(key)
        if m:
            name = f"{m.group(1)} {m.group(2)}"
            seen.setdefault(name, SipLine(name, "Main" if m.group(2) == "MAIN" else "Loop", name))
    order = ["DN MAIN", "UP MAIN", "DN LOOP", "UP LOOP", "COMMON LOOP"]
    d.lines = sorted(seen.values(), key=lambda l: order.index(l.name) if l.name in order else 99)

    # neighbouring stations: "(WANGAPALLI-10.45Km)(WP)", once for each line drawn to it
    found: dict[str, dict] = {}
    for x, y, t in items:
        for m in _ADJ_RE.finditer(t):
            code = m.group(3).upper()
            e = found.setdefault(code, dict(name=m.group(1).strip(), km=float(m.group(2)), xs=[], count=0))
            e["xs"].append(x)
            e["count"] += 1
    xs_all = [sum(e["xs"]) / len(e["xs"]) for e in found.values()]
    mid = centre_x if centre_x is not None else (sum(xs_all) / len(xs_all) if len(xs_all) > 1 else None)
    for code, e in found.items():
        x = sum(e["xs"]) / len(e["xs"])
        if mid is None:
            d.warnings.append(f"Could not tell which side of the station {e['name']} is on; taken as the lower-km side.")
            side = "Lower km"
        else:
            side = "Higher km" if x > mid else "Lower km"      # a SIP is drawn with chainage increasing to the right
        d.adjacent.append(SipAdjacent(name=e["name"].title(), code=code, distance_m=round(e["km"] * 1000.0),
                                      side=side, lines=2 if e["count"] >= 2 else 1))
    d.adjacent.sort(key=lambda a: (a.side != "Lower km", a.name))
    if not d.lines:
        d.warnings.append("No line names (DN MAIN, UP MAIN, loops) were found in the SIP.")
    if not d.adjacent:
        d.warnings.append("No neighbouring stations (e.g. '(WANGAPALLI-10.45Km)(WP)') were found in the SIP.")
    return d


# ---------------------------------------------------------------------------
# putting it in the registers
# ---------------------------------------------------------------------------
def _tokens(s: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", (s or "").lower()) if t}


def apply_sip(db, station, data: SipData, doc) -> dict:
    """Add the missing lines, neighbours and borders. Never changes or removes a row that exists."""
    from . import models
    from .domain import expected_line_direction, guess_line_type
    out = dict(read=True, drawing_no=data.drawing_no, centre_m=data.centre_m, centre_set=False, lines_added=[],
               adjacent_added=[], borders_added=[], already_there=[], warnings=list(data.warnings))
    note = f"Auto-filled from SIP {doc.original_filename} (revision {doc.revision})"

    if data.drawing_no:
        if not station.sip_drawing_number:
            station.sip_drawing_number = data.drawing_no
        elif station.sip_drawing_number.strip().upper() != data.drawing_no:
            out["warnings"].append(f"The SIP's drawing number is {data.drawing_no}, the station's is "
                                   f"{station.sip_drawing_number}.")
    if data.station_code and station.name and data.station_code.lower() not in station.name.lower().replace("-", " "):
        if not _tokens(data.station_code) <= _tokens(station.name):
            out["warnings"].append(f"The SIP is for '{data.station_code}', this station is '{station.name}'.")

    centre = station.centre_line_m
    if centre is None and data.centre_m is not None:
        station.centre_line_m = centre = data.centre_m
        out["centre_set"] = True
    elif centre is not None and data.centre_m is not None and abs(centre - data.centre_m) > 1:
        out["warnings"].append(f"The SIP's station centre is {data.centre_m:g} m; the station has {centre:g} m (kept).")
    if centre is None:
        out["warnings"].append("No station centre is known, so the lines' chainages and the borders were not filled. "
                               "Enter the station centre line and read the SIP again.")
        db.commit()
        return out

    lower = next((a for a in data.adjacent if a.side == "Lower km"), None)
    higher = next((a for a in data.adjacent if a.side == "Higher km"), None)
    have = {t.name.strip().lower(): t for t in station.tracks}
    for ln in data.lines:
        if ln.name.lower() in have:
            out["already_there"].append(f"line {ln.name}")
            continue
        if ln.track_type == "Main":
            lo = centre - (lower.distance_m * BORDER_FRACTION if lower else MAIN_DEFAULT_REACH_M)
            hi = centre + (higher.distance_m * BORDER_FRACTION if higher else MAIN_DEFAULT_REACH_M)
        else:
            lo, hi = centre - LOOP_REACH_M, centre + LOOP_REACH_M
        direction = expected_line_direction(ln.line_type, getattr(station, "dn_direction", None) or "Nominal")
        t = models.TrackORM(station_id=station.id, name=ln.name, track_type=ln.track_type, start_m=max(lo, 0.0),
                            end_m=hi, direction=direction if direction in ("Nominal", "Reverse") else None,
                            line_type=ln.line_type or guess_line_type(ln.name), is_kavach=True,
                            sort_order=len(have) + len(out["lines_added"]), source_document_id=doc.id,
                            remarks=f"{note}. Start and end are provisional (a SIP gives no chainage): confirm them "
                                    f"from the RFID layout or the survey.")
        db.add(t)
        station.tracks.append(t)
        have[ln.name.lower()] = t
        out["lines_added"].append(ln.name)
    db.flush()

    # neighbours and the border line on each of the station's main lines
    mains = {t.line_type or guess_line_type(t.name): t for t in station.tracks}
    try:
        from .allotment import service as allot
        rows = allot.current_rows(db, station.workspace_id)
    except Exception:
        rows = []
    for a in data.adjacent:
        existing = next((x for x in station.adjacent_stations
                         if (x.short_code or "").lower() == a.code.lower() or _tokens(a.code) <= _tokens(x.name)
                         or _tokens(a.name) <= _tokens(x.name)), None)
        row = None
        # the block section to a neighbour is its "<neighbour>-<station> IB" row of the allotment chart (the block TINs and tags)
        try:
            row = next((r for r in rows if _tokens(a.name) <= _tokens(r.name) and _tokens(station.name) <= _tokens(r.name)), None)
            if row is None:
                from .allotment import service as allot
                row = allot.find_row(rows, None, a.name) if rows else None
        except Exception:
            row = None
        if existing is None:
            existing = models.AdjacentStationORM(
                station_id=station.id, name=a.name, side=a.side, short_code=a.code, distance_m=a.distance_m,
                kavach_station_id=(row.station_id if row is not None and row.station_id else None),
                line_config="Double" if a.lines >= 2 else "Single",
                remarks=f"{note}. The border chainage is provisional (half way to the neighbour): confirm it from the "
                        f"RFID layout.")
            db.add(existing)
            station.adjacent_stations.append(existing)
            db.flush()
            out["adjacent_added"].append(f"{a.name} ({a.code}), {a.distance_m / 1000:g} km, {a.side}")
        else:
            out["already_there"].append(f"neighbour {existing.name}")
            if row is not None and row.station_id and (
                    not existing.kavach_station_id or
                    ((existing.remarks or "").startswith("Auto-filled from SIP") and existing.kavach_station_id != row.station_id)):
                existing.kavach_station_id = row.station_id          # a blank one, or one this import set from the wrong row
        labels = [("DN line", "DN MAIN"), ("UP line", "UP MAIN")] if a.lines >= 2 else \
            [("Line", "DN MAIN" if "DN MAIN" in mains else "UP MAIN")]
        sign = -1 if a.side == "Lower km" else 1
        for label, lt in labels:
            tr = mains.get(lt)
            if tr is None:
                continue
            dup = any(b.track_id == tr.id or b.line_label.strip().lower() == label.lower() for b in existing.borders)
            if dup:
                continue
            existing.borders.append(models.StationBorderORM(
                line_label=label, track_id=tr.id, border_m=round(centre + sign * a.distance_m * BORDER_FRACTION)))
            out["borders_added"].append(f"{a.name} / {label}")
    db.commit()
    return out


def import_from_document(db, station, doc) -> dict:
    """Read the stored SIP and fill the registers. Never raises: a SIP that cannot be read is reported."""
    from .documents import service as docsvc
    ext = docsvc.file_extension(doc.original_filename)
    try:
        items = text_items(str(docsvc.absolute_path(doc)), ext)
        data = parse_sip_items(items)
    except SipUnreadable as ex:
        return dict(read=False, reason=str(ex), lines_added=[], adjacent_added=[], borders_added=[], already_there=[],
                    warnings=[], centre_set=False, centre_m=None, drawing_no="")
    except Exception as ex:                                  # never let a parser problem lose the upload
        return dict(read=False, reason=f"The SIP could not be read ({type(ex).__name__}: {ex}).", lines_added=[],
                    adjacent_added=[], borders_added=[], already_there=[], warnings=[], centre_set=False,
                    centre_m=None, drawing_no="")
    return apply_sip(db, station, data, doc)
