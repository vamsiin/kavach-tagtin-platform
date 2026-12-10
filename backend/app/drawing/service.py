"""Station (ORM) -> DrawingData for the layout sheet."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from .. import models
from ..allotment.ranges import TAG_MAX, TIN_MAX, RangeError, compact, parse_ranges
from ..allotment.service import chart_ref, current_rows, find_row
from .layout import (DAllotRow, DAnnotation, DBorder, DElement, DrawingData, DTag, DTin, DTower, DTrack)

SIGN_ACTIONS = {"Prepared": "self_check", "Checked": "check", "Approved": "approve"}


def _nums(text, hi):
    try:
        return set(parse_ranges(text, hi))
    except RangeError:
        return set()


def build_data(db: Session, st: models.StationORM, user: models.UserORM) -> DrawingData:
    ws = st.workspace
    d = DrawingData(
        station_name=st.name, kavach_station_id=st.kavach_station_id,
        sip_drawing_number=st.sip_drawing_number or "", layout_version=st.layout_version,
        zone=f"{ws.code} - {ws.name}" if ws is not None else "", dn_direction=ws.dn_direction if ws else "Nominal",
        drawn_to_scale=False,   # the generated sheet's chainage axis is always compressed (H2.26)
        centre_line_m=st.centre_line_m,
        generated_at=datetime.now(timezone.utc).isoformat(), generated_by=user.full_name or user.username)
    from ..domain import guess_line_type
    d.tracks = [DTrack(t.id, t.name, t.start_m, t.end_m, t.is_kavach is not False,
                       t.line_type or guess_line_type(t.name), t.sort_order or 0) for t in st.tracks]
    d.tins = [DTin(n.tin_no, n.start_m, n.end_m, n.track_id, n.color, n.section_type,
                   bool(n.is_non_kavach_territory)) for n in st.tins]
    el_ref = {e.id: e.element_ref for e in st.elements}
    d.tags = [DTag(t.tag_ref, t.tag_type, t.location_m, t.track_id, t.tag_number, t.direction, t.legend_shape,
                   t.pair_group_id, bool(t.is_border_tag), t.abs2_m, el_ref.get(t.linked_element_id))
              for t in st.tags]
    from ..domain import default_aspects
    d.elements = []
    for e in st.elements:
        stated = (e.aspects or "").strip() or None
        d.elements.append(DElement(e.element_ref, e.element_type, e.location_m, e.track_id, e.to_track_id,
                                   e.direction, stated or default_aspects(e.element_type),
                                   aspects_default=stated is None and default_aspects(e.element_type) is not None,
                                   b_end_m=e.b_end_m, lc_class=e.lc_class, lc_manning=e.lc_manning,
                                   side_pref=e.signal_side, siding_name=e.siding_name, siding_shed=e.siding_shed,
                                   tin_a_no=e.tin_a_no, tin_b_no=e.tin_b_no))
    for a in st.adjacent_stations:
        d.neighbours.append((a.name, a.side, a.distance_m, a.kavach_station_id or "", a.short_code or ""))
        for b in a.borders:
            d.borders.append(DBorder(a.name, a.side, b.line_label, b.border_m, b.border_tag_ref or "", b.track_id))
        if not a.borders and a.border_m is not None:
            d.borders.append(DBorder(a.name, a.side, "All lines", a.border_m))
    d.annotations = [DAnnotation(a.kind, a.label, a.track_id, a.start_m, a.end_m) for a in st.annotations]
    d.towers = [DTower(t.tower_ref, t.location_m, t.owner or "", t.side or "") for t in st.towers]
    d.revisions = [(r.rev_no, r.date, r.description) for r in
                   db.query(models.RevisionORM).filter_by(station_id=st.id).order_by(models.RevisionORM.id)]

    d.deviations = [(f"{v.clause} {v.subject_ref or ''}".strip(), v.reason, v.accepted_by or "") for v in st.deviations]

    # signature block: latest self-check / check / approval in the workflow history
    events = (db.query(models.WorkflowEventORM).filter_by(station_id=st.id)
              .order_by(models.WorkflowEventORM.id.desc()).all())
    names = {u.username: u.full_name for u in db.query(models.UserORM).all()}
    for role, action in SIGN_ACTIONS.items():
        ev = next((e for e in events if e.action == action), None)
        if ev is not None:
            d.signatures[role] = (names.get(ev.actor_username) or ev.actor_username, (ev.timestamp or "")[:10])

    # allotment block (H2.23), as on the approved layouts: per section (this station and
    # its neighbours) the range, the numbers used on this layout and the spare ones
    rows = current_rows(db, st.workspace_id)
    used_tags = {t.tag_number for t in st.tags if t.tag_number is not None}
    border_tags = {t.tag_number for t in st.tags if t.tag_number is not None and t.is_border_tag}
    used_tins = {n.tin_no for n in st.tins}
    own = find_row(rows, st.kavach_station_id, st.name) if rows else None
    if own is not None:
        d.allotment_ref = chart_ref(own.chart)
        seen_rows = set()
        for label, r in [(st.name, own)] + [(a.name, find_row(rows, a.kavach_station_id, a.name))
                                            for a in st.adjacent_stations]:
            if r is not None:
                if r.id in seen_rows:
                    continue                  # two neighbours matched to the same chart row
                seen_rows.add(r.id)
            if r is None:
                d.allotment.append(DAllotRow(f"{label} (not on chart)", "", None, None, "", None, None))
                continue
            tg, tn = _nums(r.tag_ranges, TAG_MAX), _nums(r.tin_ranges, TIN_MAX)
            d.allotment.append(DAllotRow(
                r.name, r.tag_ranges or "", len(tg & used_tags), len(tg - used_tags),
                r.tin_ranges or "", len(tn & used_tins), len(tn - used_tins),
                station_id=r.station_id or r.station_code or "",
                tags_allotted=compact(tg & used_tags), tags_spare=compact(tg - used_tags),
                tins_allotted=compact(tn & used_tins), tins_spare=compact(tn - used_tins),
                border_tags=compact(tg & border_tags)))
    return d
