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
    from ..allotment import service as allot
    from ..tag_proposal import propose_tags
    st = _get_station_or_404(station_id, db)
    if apply:
        _require_editable(st)
        _require_register_editor(user, st)
    d = st.to_domain()
    els = [e.to_domain() for e in db.query(models.ElementORM).filter_by(station_id=station_id).all()]
    tags = [t.to_domain() for t in db.query(models.TagORM).filter_by(station_id=station_id).all()]
    if not any(e.track_id is not None for e in els):
        raise HTTPException(422, "No element is placed on a line yet. Assign each element its line in Registers > Elements "
                                 "first: a tag needs the line and the direction.")
    try:
        al = allot.station_allotment(db, st)
        free = sorted(al.own.tags) if al is not None and al.own is not None else None
    except Exception:
        free = None
    prop = propose_tags(d, els, tags, free)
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
                             linked_element_id=p.linked_element_id,
                             remarks=f"Proposed by the tag rules ({p.why}). Check it against the layout before use."))
        used_refs.add(p.ref)
        out.created += 1
    db.commit()
    if out.skipped_unnumbered:
        out.warnings.append(f"{out.skipped_unnumbered} tags had no number to give (no allotment chart, or no free number) "
                            f"and were not added.")
    return out
