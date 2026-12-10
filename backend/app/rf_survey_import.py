"""Borders from the RF field survey ("RSSI survey and tower location plan").

The survey report (V Link, RF field survey) lists, section by section ("Section GT ALER-KHAZIPET", "ALER-SECUNDRABAD", ...), the
RSSI measured at each mast or signal along the line, from the station's tower to the neighbour's. A row marked **BORDER POINT**
is where the two Stationary KAVACH areas meet: the station border on that line. Each row is placed by its OHE mast, "264/5" =
km 264, mast 5 of 40, i.e. 264 000 + 5 x 25 m (which puts S6 at 263/11 = 263 275, as on the register), or by the signal it names.

From a border point this works out, for the station:
  * the border's chainage (snapped to the border signal when one stands within 80 m: S1D, S7D ...) and the signal as its tag,
  * which of the station's border lines it is (by the side of the station centre and the line),
  * the foot tag of that signal, marked as the border tag,
  * and the communication at it: a train running up to the border from outside enters this station's KAVACH (COMM. ENTRY), one
    running out of the station leaves it (COMM. EXIT); on the DN line (running to higher km on SCR) that is ENTRY at the lower-km
    border and EXIT at the higher-km one, the other way round on the UP line.
It also adds the towers and their RSSI readings; borders the survey does not mark are left as they are.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

MAST_M = 25.0                 # 40 masts to the km
SNAP_M = 80.0


class RfSurveyUnreadable(Exception):
    pass


@dataclass
class Row:
    label: str
    rssi: float | None
    remark: str
    chainage_m: float | None = None


@dataclass
class Section:
    name: str
    rows: list[Row] = field(default_factory=list)


_ROW = re.compile(r"^\s*(?:\d{1,3}\s+)?(?P<label>\S.*?)\s+(?P<rssi>-?\d{1,3}(?:\.\d+)?)\b(?!\s*/)(?P<rest>.*)$")
_MAST = re.compile(r"(\d{3})\s*/\s*(\d{1,2})")
_SIG = re.compile(r"\bS\s?\d+[A-Za-z0-9/]*")


def pdf_text(path: str) -> str:
    try:
        try:
            import pymupdf as mu
        except ImportError:
            import fitz as mu
        with mu.open(path) as pdf:
            return "\n".join(p.get_text() for p in pdf)
    except ImportError:
        pass
    try:
        import pypdf
    except ImportError:
        raise RfSurveyUnreadable("Reading a PDF needs the 'pypdf' package (pip install pypdf), which is not installed here.")
    text = "\n".join((p.extract_text() or "") for p in pypdf.PdfReader(path).pages)
    if not text.strip():
        raise RfSurveyUnreadable("The PDF has no text to read (it is a scanned picture).")
    return text


def parse_report(text: str) -> list[Section]:
    sections: list[Section] = []
    cur: Section | None = None
    pending_name = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^Section\s+(.*)$", line, re.I)
        if m:
            cur = Section(re.sub(r"\s+", " ", m.group(1)).strip())
            sections.append(cur)
            pending_name = cur
            continue
        if pending_name is not None and not re.match(r"^(\d+\s+)?(Tower|TOWER|\d{3}/|S\d|STD|LC)", line) and not _ROW.match(line):
            pending_name.name = (pending_name.name + " " + line).strip()          # a section name that runs on to the next line
            continue
        pending_name = None
        if cur is None:
            continue
        mr = _ROW.match(line)
        if not mr or re.match(r"^(Sl\.?No|REMAST|Registered|Branch|Email|Delhi|A Block|Phone)", line, re.I):
            continue
        cur.rows.append(Row(label=mr.group("label").strip(), rssi=float(mr.group("rssi")),
                            remark=re.sub(r"\s+", " ", mr.group("rest")).strip()))
    for s in sections:
        _place(s)
    return sections


def _place(s: Section) -> None:
    """Chainage of each row: its mast, else halfway between the masts either side of it."""
    last = None
    for r in s.rows:
        m = _MAST.search(r.label)
        if m:
            r.chainage_m = int(m.group(1)) * 1000 + int(m.group(2)) * MAST_M
    for i, r in enumerate(s.rows):
        if r.chainage_m is not None:
            continue
        prev = next((x.chainage_m for x in reversed(s.rows[:i]) if x.chainage_m is not None), None)
        nxt = next((x.chainage_m for x in s.rows[i + 1:] if x.chainage_m is not None), None)
        if prev is not None and nxt is not None:
            r.chainage_m = (prev + nxt) / 2
        else:
            r.chainage_m = prev if prev is not None else nxt


def border_points(sections: list[Section]) -> list[dict]:
    out = []
    for s in sections:
        for r in s.rows:
            blob = f"{r.label} {r.remark}"
            if not re.search(r"BOR?DER", blob, re.I):
                continue
            sig = _SIG.search(blob.replace("BODER", "").replace("BORDER", ""))
            out.append(dict(section=s.name, chainage_m=r.chainage_m, signal=re.sub(r"\s+", "", sig.group(0)) if sig else None,
                            rssi=r.rssi))
    return out


def _key(s: str) -> str:
    return re.sub(r"[\s\-]+", "", (s or "").upper())


def comm_for(line_type: str, side: str, dn_direction: str = "Nominal") -> tuple[str, str]:
    """(what a train running along this line does at the border: 'ENTRY' into this station or 'EXIT' out of it, its direction)."""
    is_dn = (line_type or "").upper().startswith("DN")
    nominal = (dn_direction == "Nominal") == is_dn
    lower = "lower" in (side or "").lower()
    entering = nominal == lower                   # running towards higher km from the lower-km border, or the reverse
    return ("ENTRY" if entering else "EXIT"), ("Nominal" if nominal else "Reverse")


def import_from_document(db, station, doc) -> dict:
    """Read the stored RF survey and update the station's borders and border tags. Never raises."""
    from . import models
    from .documents import service as docsvc
    out = dict(read=False, reason=None, borders_found=0, borders_updated=[], border_tags=[], communication=[], warnings=[],
               towers_added=[], readings_added=0)
    ext = docsvc.file_extension(doc.original_filename)
    try:
        if ext != ".pdf":
            raise RfSurveyUnreadable("Only the RF field survey as a PDF with text can be read for the borders.")
        sections = parse_report(pdf_text(str(docsvc.absolute_path(doc))))
    except RfSurveyUnreadable as ex:
        return {**out, "reason": str(ex)}
    except Exception as ex:
        return {**out, "reason": f"The survey could not be read ({type(ex).__name__}: {ex})."}
    out["read"] = True
    pts = border_points(sections)
    centre = station.centre_line_m
    if centre is None:
        return {**out, "reason": "The station centre is not known yet: upload the SIP or enter it, then read the survey again."}
    borders = [(a, b) for a in station.adjacent_stations for b in a.borders]
    if not borders:
        return {**out, "reason": "The station has no border lines yet: upload the SIP (it gives the neighbours) first."}
    elements = db.query(models.ElementORM).filter_by(station_id=station.id).all()
    tags = db.query(models.TagORM).filter_by(station_id=station.id).all()
    tracks = {t.id: t for t in station.tracks}
    dn = getattr(station, "dn_direction", None) or "Nominal"
    # the station's own tower sections ("GT ALER-KHAZIPET", "GT ALER-SECUNDRABAD"): the other sections of the report belong to
    # other stations, and an IB section that merely mentions Aler ("GT PAMBERTHI-ALER IB") measures somebody else's border
    own = re.compile(r"^(?:GS?T\s+)?" + re.escape((station.name or "").strip()) + r"(?![A-Za-z])", re.I)
    mine = [p for p in pts if p["chainage_m"] is not None and own.match(p["section"])]
    out["borders_found"] = len(mine)
    used = set()
    for p in sorted(mine, key=lambda p: p["chainage_m"]):
        lower = p["chainage_m"] < centre
        # a signal the survey names, or the signal nearest the point, is the border signal; it also says which line
        el = None
        if p["signal"]:
            el = next((e for e in elements if _key(e.element_ref) == _key(p["signal"])), None)
            if el is not None and abs(el.location_m - p["chainage_m"]) > 2 * SNAP_M:
                el = None                                  # a named signal far from the point: not this border
        if el is None:
            near = [e for e in elements if "Signal" in (e.element_type or "") and abs(e.location_m - p["chainage_m"]) <= SNAP_M]
            el = min(near, key=lambda e: abs(e.location_m - p["chainage_m"]), default=None)
        if el is None or el.track_id is None:
            out["warnings"].append(f"Border point at {p['chainage_m']:.0f} m ({p['section']}): no signal on a line stands there, so "
                                   f"the border line it belongs to is not known. Fill the Elements first (the Site Survey).")
            continue
        cands = [(abs((b.border_m or 0) - p["chainage_m"]), a, b) for a, b in borders
                 if ("lower" in (a.side or "").lower()) == lower and b.track_id == el.track_id and id(b) not in used]
        if not cands:
            out["warnings"].append(f"Border point at {p['chainage_m']:.0f} m ({el.element_ref}): the station has no border line on "
                                   f"that line and side.")
            continue
        cands.sort(key=lambda c: c[0])
        dist, a, b = cands[0]
        if a.hand_edited:
            if abs((b.border_m or 0) - el.location_m) > 0.5:
                out["warnings"].append(f"{a.name} / {b.line_label}: border changed by hand to {b.border_m} m and kept; "
                                       f"the survey gives {el.location_m:g} m ({el.element_ref}).")
            used.add(id(b))
            continue
        new_m = el.location_m
        used.add(id(b))
        old = b.border_m
        b.border_m = float(new_m)
        if el is not None:
            b.border_tag_ref = el.element_ref
            if b.track_id is None and el.track_id is not None:
                b.track_id = el.track_id
        out["borders_updated"].append(f"{a.name} / {b.line_label}: {old if old is None else round(old)} -> {new_m:g}"
                                      + (f" ({el.element_ref})" if el is not None else ""))
        lt = (tracks[b.track_id].line_type if b.track_id in tracks else "") or b.line_label
        kind, trav = comm_for(lt, a.side, dn)
        left, right = (a.name, station.name) if "lower" in (a.side or "").lower() else (station.name, a.name)
        # the border tag: the foot tag of the border signal
        tag = None
        if el is not None:
            tag = next((t for t in tags if t.linked_element_id == el.id and t.tag_type in ("S", "N")), None)
        if tag is None:
            tag = min((t for t in tags if abs(t.location_m - new_m) <= 5 and (b.track_id is None or t.track_id in (None, b.track_id))),
                      key=lambda t: abs(t.location_m - new_m), default=None)
        txt = (f"{station.name}: COMM. {kind}" + (f" at the {'lower' if 'lower' in (a.side or '').lower() else 'higher'}-km border "
               f"with {a.name} ({'DN' if trav == 'Nominal' and dn == 'Nominal' else 'UP'} line)"))
        out["communication"].append(txt)
        if tag is not None:
            tag.is_border_tag = True
            tag.remarks = ((tag.remarks or "").rstrip() + f" Border tag with {a.name} ({p['section']}). {txt}.").strip()
            b.border_tag_ref = tag.tag_ref if not el else b.border_tag_ref
            out["border_tags"].append(tag.tag_ref)
        else:
            out["warnings"].append(f"{a.name} / {b.line_label}: no tag stands at the border ({new_m:g} m), so no border tag could be "
                                   f"marked; the Tags register has none there yet.")
    if not mine:
        out["warnings"].append("No row marked BORDER POINT was found near this station in the survey.")
    _towers(db, station, doc, sections, out)
    db.commit()
    out["border_tags"] += mark_border_tags(db, station)
    return out


AUTO_TOWER = "From the RF field survey"
_TOWER_ROW = re.compile(r"^TOWER\b", re.I)


def _sound(name: str) -> str:
    """A station name without vowels and "h", so that the report's spellings agree with the register's
    (Pembarti = "PAMBERTHI" = "PAMBARTI")."""
    return re.sub(r"[^a-z]|[aeiouh]", "", (name or "").lower())


def _title(section: str) -> str:
    return re.sub(r"^(GS?T)\s+", "", section.strip(), flags=re.I)


def is_ib_section(section: str) -> bool:
    """Whether a section is measured from an intermediate block hut's tower: "IB-PAMBERTHI", "WANGAPALLI IB",
    "ALER-PAMBARTI (IB- ALER)". In "PAMBERTHI-ALER IB" the IB is where the measuring goes to, not the tower."""
    t = _title(section).upper()
    return bool(re.search(r"\(\s*IB\b", t) or re.match(r"IB\b", t) or re.search(r"\bIB\b", t.split("-")[0]))


def reading_location(row: Row, elements: list) -> float:
    """Where a reading was taken, in the register's terms. A row that names a signal of the station ("266/14 ... S30D") was
    read at that signal, and a BORDER POINT row at the border signal: both are placed where the register has the signal,
    which can be some tens of metres from the mast. Every other row stays at its mast."""
    blob = f"{row.label} {row.remark}"
    at_border = bool(re.search(r"BOR?DER", blob, re.I))
    named = {_key(m.group(0)) for m in _SIG.finditer(re.sub(r"BOR?DER", " ", blob, flags=re.I))}
    hit = [e for e in elements if _key(e.element_ref) in named and abs(e.location_m - row.chainage_m) <= 2 * SNAP_M]
    if not hit and at_border:
        hit = [e for e in elements if "Signal" in (e.element_type or "") and abs(e.location_m - row.chainage_m) <= SNAP_M]
    return min(hit, key=lambda e: abs(e.location_m - row.chainage_m)).location_m if hit else row.chainage_m


def _towers(db, station, doc, sections: list[Section], out: dict) -> None:
    """The Stationary KAVACH towers and the RSSI readings of the survey. A section "A-B" is measured from A's tower: the
    station's own ("ALER-..."), a neighbour station's ("PAMBERTHI-..."), or that of the IB between them. A tower stands at
    the mast its "Tower 267/14" row names, else at the first mast measured from it. What an earlier reading added is
    replaced; towers and readings a person entered are left alone."""
    from . import models
    centre = station.centre_line_m
    name = (station.name or "").strip()
    own = re.compile(r"^" + re.escape(name) + r"(?![A-Za-z])", re.I)
    mine = [s for s in sections if own.match(_title(s.name)) and not is_ib_section(s.name)]
    groups: list[tuple[str, str, list[Section]]] = []                  # (tower ref, owner, sections)
    if mine:
        groups.append((f"T-{name.upper()}", "", mine))
    for a in station.adjacent_stations:
        sound = _sound(a.name)
        if len(sound) < 3:
            sound = a.name.lower()
        code = a.short_code or a.name.upper()[:4]
        others = [s for s in sections if s not in mine]
        ib = [s for s in others if is_ib_section(s.name) and sound in _sound(s.name)]
        its = [s for s in others if not is_ib_section(s.name) and _sound(_title(s.name)).startswith(sound)]
        if ib:
            groups.append((f"T-{code}-IB", f"{a.name} IB", ib))
        if its:
            groups.append((f"T-{code}", a.name, its))

    docs = [d.id for d in db.query(models.InputDocumentORM).filter_by(station_id=station.id, doc_type=doc.doc_type).all()]
    for r in db.query(models.RssiReadingORM).filter_by(station_id=station.id).all():
        if r.source_document_id in docs:
            db.delete(r)
    db.flush()
    have = {t.tower_ref: t for t in db.query(models.TowerORM).filter_by(station_id=station.id).all()}
    seen = {(r.tower_ref, round(r.location_m), r.rssi_dbm) for r in db.query(models.RssiReadingORM).filter_by(station_id=station.id).all()}
    elements = db.query(models.ElementORM).filter_by(station_id=station.id).all()
    wanted = set()
    for ref, owner, secs in groups:
        rows = [r for s in secs for r in s.rows if r.chainage_m is not None and r.rssi is not None
                and abs(r.chainage_m - centre) <= 12000 and -130 <= r.rssi < 0]
        if not rows:
            continue
        named = next((r for s in secs for r in s.rows if _TOWER_ROW.match(r.label) and _MAST.search(r.label)), None)
        at = named or next((r for r in secs[0].rows if r.chainage_m is not None), rows[0])
        how = f"the mast the report gives for the tower ({at.label})" if named else "the first mast measured from it"
        remark = f"{AUTO_TOWER} {doc.original_filename} ({secs[0].name}); chainage is {how}."
        wanted.add(ref)
        t = have.get(ref)
        if t is None:
            db.add(models.TowerORM(station_id=station.id, tower_ref=ref, location_m=float(round(at.chainage_m)), owner=owner or None,
                                   height_m=38.0 if not owner else None, source_document_id=doc.id, remarks=remark))
            out["towers_added"].append(ref)
        elif (t.remarks or "").startswith(AUTO_TOWER) and not t.hand_edited:
            t.location_m, t.owner, t.source_document_id, t.remarks = float(round(at.chainage_m)), owner or None, doc.id, remark
        for r in rows:
            where = round(reading_location(r, elements))
            key = (ref, where, r.rssi)
            if key not in seen:
                seen.add(key)
                db.add(models.RssiReadingORM(station_id=station.id, tower_ref=ref, location_m=float(where),
                                             rssi_dbm=r.rssi, source_document_id=doc.id, remarks=r.label))
                out["readings_added"] += 1
    used = {r.tower_ref for r in db.query(models.RssiReadingORM).filter_by(station_id=station.id).all()
            if r.source_document_id not in docs}
    for ref, t in have.items():                    # e.g. a tower an earlier reading named differently
        if ref not in wanted and ref not in used and (t.remarks or "").startswith(AUTO_TOWER) and not t.hand_edited:
            db.delete(t)


def mark_border_tags(db, station) -> list[str]:
    """Mark the foot tag of every border signal as a border tag. The report marks BORDER POINT on some lines only; the
    other borders stand at their signals, which the Site Survey gives. Returns the tags newly marked."""
    from . import models
    elements = {_key(e.element_ref): e for e in db.query(models.ElementORM).filter_by(station_id=station.id).all()}
    tags = db.query(models.TagORM).filter_by(station_id=station.id).all()
    dn = getattr(station, "dn_direction", None) or "Nominal"
    tracks = {t.id: t for t in station.tracks}
    marked = []
    for a in station.adjacent_stations:
        for b in a.borders:
            el = elements.get(_key(b.border_tag_ref))
            if el is None or b.border_m is None or "Signal" not in (el.element_type or "") or abs(el.location_m - b.border_m) > 1:
                continue
            tag = next((t for t in tags if t.linked_element_id == el.id and t.tag_type == "S"), None)
            if tag is None or tag.is_border_tag:
                continue
            lt = (tracks[b.track_id].line_type if b.track_id in tracks else "") or b.line_label
            kind, _ = comm_for(lt, a.side, dn)
            tag.is_border_tag = True
            tag.remarks = ((tag.remarks or "").rstrip() + f" Border tag with {a.name} (border signal {el.element_ref}). "
                           f"{station.name}: COMM. {kind}.").strip()
            marked.append(tag.tag_ref)
    db.commit()
    return marked
