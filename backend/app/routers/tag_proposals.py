"""Tag proposal: the tags the design rules call for, from the station's Elements (see app/tag_proposal.py)."""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import models
from ..auth.deps import get_current_user
from ..database import get_db
from .stations import _get_station_or_404, _require_editable, _require_register_editor

router = APIRouter(prefix="/stations", tags=["tag proposal"])


class ProposedTagOut(BaseModel):
    ref: str = ""
    number: int | None = None
    tag_type: str
    direction: str
    location_m: int
    track_id: int | None = None
    track_name: str = ""
    linked_element_ref: str = ""
    why: str = ""


class TagProposalOut(BaseModel):
    applied: bool = False
    tags: list[ProposedTagOut] = []
    created: int = 0
    skipped_unnumbered: int = 0
    already_there: int = 0
    warnings: list[str] = []


@router.post("/{station_id}/tags/propose", response_model=TagProposalOut)
def propose(station_id: int, apply: bool = Query(False, description="false = show the proposal only; true = add the tags"),
            db: Session = Depends(get_db), user: models.UserORM = Depends(get_current_user)):
    st = _get_station_or_404(station_id, db)
    if apply:
        _require_editable(st)
        _require_register_editor(user, st)
    return build_tag_proposal(db, st, apply)


def build_tag_proposal(db: Session, st: models.StationORM, apply: bool) -> TagProposalOut:
    from ..allotment import service as allot
    from ..tag_proposal import propose_tags
    station_id = st.id
    d = st.to_domain()
    els = [e.to_domain() for e in db.query(models.ElementORM).filter_by(station_id=station_id).all()]
    tags_orm = db.query(models.TagORM).filter_by(station_id=station_id).all()
    tags = [t.to_domain() for t in tags_orm]
    if not any(e.track_id is not None for e in els):
        raise HTTPException(422, "No element is placed on a line yet. Assign each element its line in Registers > Elements "
                                 "first: a tag needs the line and the direction.")
    neighbours: dict = {}
    try:
        al = allot.station_allotment(db, st)
        free = sorted(al.own.tags) if al is not None and al.own is not None else None
        sides = {x.name: x.side for x in st.adjacent_stations}
        for n, entry in (al.adjacent if al is not None else []):
            neighbours[sides.get(n, "")] = sorted(entry.tags)
    except Exception:
        free = None
    prop = propose_tags(d, els, tags, free, neighbours)
    names = {t.id: t.name for t in d.tracks}
    refs = {e.id: e.element_ref for e in els}
    out = TagProposalOut(warnings=list(prop.warnings), applied=apply)
    used_refs = {t.tag_ref for t in tags}
    for p in prop.tags:
        out.tags.append(ProposedTagOut(ref=p.ref, number=p.number, tag_type=p.tag_type, direction=p.direction,
                                       location_m=p.location_m, track_id=p.track_id, track_name=names.get(p.track_id, ""),
                                       linked_element_ref=refs.get(p.linked_element_id, ""), why=p.why))
    if not apply:
        return out
    for p in prop.tags:
        if p.number is None:
            out.skipped_unnumbered += 1
            continue
        if p.ref in used_refs:
            out.already_there += 1
            continue
        db.add(models.TagORM(station_id=station_id, tag_ref=p.ref, tag_number=p.number, tag_type=p.tag_type,
                             direction=p.direction, location_m=float(p.location_m), track_id=p.track_id,
                             linked_element_id=p.linked_element_id, legend_shape=p.legend,
                             exit_set=p.exit_set,
                             exit_comm={"1st": "ENTRY", "2nd": "NONE"}.get(p.exit_set),
                             remarks=f"Proposed by the tag rules ({p.why}). Check it against the layout before use."))
        used_refs.add(p.ref)
        out.created += 1
    for t in tags_orm:                                   # proposed tags added before the legend was filled in
        if (t.remarks or "").startswith("Proposed by the tag rules") and not t.legend_shape:
            t.legend_shape = "Rectangle" if t.tag_type == "T" else "Triangle"
    db.commit()
    if out.skipped_unnumbered:
        out.warnings.append(f"{out.skipped_unnumbered} tags had no number to give (no allotment chart, or no free number) "
                            f"and were not added.")
    return out


class ProposedTinOut(BaseModel):
    tin_no: int | None = None
    section_type: str
    color: str
    start_m: float
    end_m: float
    track_id: int
    track_name: str = ""
    why: str = ""


class TinProposalOut(BaseModel):
    applied: bool = False
    tins: list[ProposedTinOut] = []
    created: int = 0
    skipped_unnumbered: int = 0
    warnings: list[str] = []


@router.post("/{station_id}/tins/propose", response_model=TinProposalOut)
def propose_tin_rows(station_id: int, apply: bool = Query(False, description="false = show the proposal only; true = add the TINs"),
                     db: Session = Depends(get_db), user: models.UserORM = Depends(get_current_user)):
    """The block and station TINs the layout needs, from the Elements (on their lines), the borders and the allotment chart."""
    st = _get_station_or_404(station_id, db)
    if apply:
        _require_editable(st)
        _require_register_editor(user, st)
    return build_tin_proposal(db, st, apply)


def build_tin_proposal(db: Session, st: models.StationORM, apply: bool) -> TinProposalOut:
    from ..allotment import service as allot
    from ..tin_proposal import propose_tins
    station_id = st.id
    d = st.to_domain()
    els = [e.to_domain() for e in db.query(models.ElementORM).filter_by(station_id=station_id).all()]
    tins = [t.to_domain() for t in db.query(models.TINORM).filter_by(station_id=station_id).all()]
    if not any(e.track_id is not None for e in els):
        raise HTTPException(422, "No element is placed on a line yet. Assign each element its line in Registers > Elements "
                                 "first: the TINs are cut at the signals on each line.")
    own, adj = None, {}
    try:
        al = allot.station_allotment(db, st)
        if al is not None and al.own is not None:
            own = sorted(al.own.tins)
            adj = {n: sorted(e.tins) for n, e in al.adjacent}
    except Exception:
        own, adj = None, {}
    prop = propose_tins(d, els, tins, own, adj)
    names = {t.id: t.name for t in d.tracks}
    out = TinProposalOut(applied=apply, warnings=list(prop.warnings))
    for p in prop.tins:
        out.tins.append(ProposedTinOut(tin_no=p.tin_no, section_type=p.section_type, color=p.color, start_m=p.start_m,
                                       end_m=p.end_m, track_id=p.track_id, track_name=names.get(p.track_id, ""), why=p.why))
    if not apply:
        return out
    for p in prop.tins:
        if p.tin_no is None:
            out.skipped_unnumbered += 1
            continue
        db.add(models.TINORM(station_id=station_id, tin_no=p.tin_no, section_type=p.section_type, color=p.color,
                             start_m=float(p.start_m), end_m=float(p.end_m), track_id=p.track_id, direction=p.direction,
                             remarks=f"Proposed by the TIN rules ({p.why}). A TIN shared through a turnout, or split at one for "
                                     f"the permitted routes, is set by the designer from the ToC."))
        out.created += 1
    line_dir = {}
    from ..domain import expected_line_direction
    for tr in d.tracks:                                   # proposed TINs added before the direction was filled in
        x = expected_line_direction(tr.line_type, getattr(d, "dn_direction", "Nominal") or "Nominal")
        line_dir[tr.id] = x if x in ("Nominal", "Reverse", "Both") else None
    for t in db.query(models.TINORM).filter_by(station_id=station_id).all():
        if (t.remarks or "").startswith("Proposed by the TIN rules") and not t.direction and line_dir.get(t.track_id):
            t.direction = line_dir[t.track_id]
    db.commit()
    if out.skipped_unnumbered:
        out.warnings.append(f"{out.skipped_unnumbered} TINs had no number to give and were not added.")
    return out
