"""Directions from the RFID layout / chart: the tag numbers tell which way each signal runs.

On an SCR layout the DN line takes odd tag numbers and the UP line even ones (R-783 on the DN MAIN, R-788 on the UP MAIN), so
a layout that shows each tag's number with its chainage (R-783 261.789) gives the direction of whatever stands at that
chainage. The uploaded document must carry that as text (a PDF exported from the CAD drawing, or a DXF); a scanned picture has
no text to read. A common loop carries both directions, so its tags settle nothing there.

It sets the direction of the signals and boards that have none, or whose direction the survey only guessed, moves a guessed
line to the main line of that direction, and gives the register's tags with a number but no direction theirs. It never changes
a direction a designer entered.
"""
from __future__ import annotations

import math
import re

from .sip_import import SipUnreadable, text_items

TAG_RE = re.compile(r"^R-(\d{1,4})$")
KM_RE = re.compile(r"^(\d{3})\.(\d{3})$")


def tag_chainages(items: list[tuple[float, float, str]]) -> dict[int, int]:
    """{tag number: chainage in metres}: each tag label is paired with the km text nearest to it."""
    tags = [(x, y, int(TAG_RE.match(t.strip()).group(1))) for x, y, t in items if TAG_RE.match(t.strip())]
    kms = [(x, y, int(KM_RE.match(t.strip()).group(1)) * 1000 + int(KM_RE.match(t.strip()).group(2)))
           for x, y, t in items if KM_RE.match(t.strip())]
    if not tags or not kms:
        return {}
    pairs = []
    for x, y, n in tags:
        k = min(kms, key=lambda k: (k[0] - x) ** 2 + (k[1] - y) ** 2)
        pairs.append((math.hypot(k[0] - x, k[1] - y), n, k[2]))
    typical = sorted(p[0] for p in pairs)[len(pairs) // 2]
    return {n: m for d, n, m in pairs if d <= typical * 3}          # a label with no km text of its own is not guessed


def direction_of(number: int, dn_direction: str = "Nominal") -> str:
    """Nominal for an odd number (the DN line on SCR), Reverse for an even one."""
    return "Nominal" if number % 2 == 1 else "Reverse"


def apply_directions(db, station, found: dict[int, int], filename: str) -> dict:
    """Set the directions from {tag number: chainage}. Returns what changed."""
    from . import models
    from .domain import is_signal_type
    out = dict(elements_updated=[], tags_updated=0, unmatched=[], warnings=[])
    dn = getattr(station, "dn_direction", None) or "Nominal"
    tracks = {t.id: t for t in station.tracks}
    by_type = {(t.line_type or ""): t for t in station.tracks}
    els = db.query(models.ElementORM).filter_by(station_id=station.id).all()

    def name_dir(nominal: bool) -> str:
        return "Down" if nominal == (dn == "Nominal") else "Up"
    for e in els:
        t = e.element_type or ""
        if not (is_signal_type(t) or t in ("BSLB Board", "Stop Board/Buffer Stop")):
            continue
        near = sorted(((abs(m - e.location_m), n) for n, m in found.items() if abs(m - e.location_m) <= 3))
        if not near:
            out["unmatched"].append(e.element_ref)
            continue
        number = near[0][1]
        newdir = name_dir(direction_of(number) == "Nominal")
        auto = (e.remarks or "").startswith("Auto-filled")
        cur = tracks.get(e.track_id)
        loop = cur is not None and "LOOP" in (cur.line_type or "")
        if cur is not None and (cur.line_type or "") == "COMMON LOOP":
            continue                               # a common loop carries both directions: its tags settle nothing
        changed = False
        if e.direction is None:
            e.direction = newdir
            changed = True
            if e.track_id is None or (auto and not loop):
                want = by_type.get("DN MAIN" if newdir == "Down" else "UP MAIN")
                if want is not None and e.track_id != want.id:
                    e.track_id = want.id
        elif e.direction != newdir:
            # a direction already there (entered, or read from the survey) is kept: a loop's tags are odd whichever way they
            # run, so parity is only trusted where nothing else says
            out.setdefault("warnings", []).append(
                f"{e.element_ref}: its direction is {e.direction}, but tag R-{number} ({'odd' if number % 2 else 'even'}) points to "
                f"{newdir} -- kept as it is (a loop line's tags are odd or even whichever way they run)")
        if changed:
            e.remarks = ((e.remarks or "").rstrip() + f" Direction {newdir} from tag R-{number} "
                         f"({'odd' if number % 2 else 'even'}) in {filename}.").strip()
            out["elements_updated"].append(f"{e.element_ref} {newdir} (R-{number})")
    for t in db.query(models.TagORM).filter_by(station_id=station.id).all():
        if t.direction is None and t.tag_number is not None:
            t.direction = direction_of(t.tag_number)
            out["tags_updated"] += 1
    db.commit()
    return out


def apply_chart_if_present(db, station) -> list[str]:
    """Used by the survey import: if an RFID layout / chart with readable tag numbers is already uploaded, apply it."""
    try:
        from .documents import service as docsvc
        doc = docsvc.current_documents(db, station.id).get(docsvc.RFID_ALLOCATION_CHART)
        if doc is None:
            return []
        found = tag_chainages(text_items(str(docsvc.absolute_path(doc)), docsvc.file_extension(doc.original_filename)))
        return apply_directions(db, station, found, doc.original_filename)["elements_updated"] if found else []
    except Exception:
        return []


def import_from_document(db, station, doc) -> dict:
    """Read the stored RFID layout and set the directions. Never raises."""
    from .documents import service as docsvc
    out = dict(read=False, reason=None, tags_read=0, elements_updated=[], tags_updated=0, unmatched=[], warnings=[],
               tags_created=0, tins_created=0, proposal_warnings=[])
    try:
        items = text_items(str(docsvc.absolute_path(doc)), docsvc.file_extension(doc.original_filename))
        found = tag_chainages(items)
    except SipUnreadable as ex:
        msg = str(ex).replace("SIP", "layout")
        if "scanned picture" in msg:
            msg = ("This PDF is a scanned picture of the printed layout (an image, with no text), so the tag numbers cannot be read "
                   "from it. Upload the layout as exported from the CAD drawing (the '...-Model.pdf' file, whose tag numbers are text), "
                   "or as a DXF.")
        return {**out, "reason": msg}
    except Exception as ex:
        return {**out, "reason": f"The document could not be read ({type(ex).__name__}: {ex})."}
    out["read"] = True
    out["tags_read"] = len(found)
    if not found:
        return {**out, "reason": "No tag numbers with chainages (R-783 with 261.789) were found as text in this document, so no "
                                 "direction can be read. Upload the RFID layout as a PDF exported from the CAD drawing; a scanned "
                                 "picture has no text."}
    out.update(apply_directions(db, station, found, doc.original_filename))
    out["warnings"] = out.get("warnings", [])
    if out["elements_updated"]:
        from .survey_import import auto_propose
        db.refresh(station)
        out.update(auto_propose(db, station))
    return out
