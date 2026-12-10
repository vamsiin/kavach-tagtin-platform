"""Controls added after the end-to-end test of December 2026."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from test_register_crud import client, _make_admin_designer_checker  # noqa: E402,F401  (fixture)

STATION = {"centre_line_m": 262750, "name": "Aler", "kavach_station_id": "00103", "sip_drawing_number": "SIP-1",
           "kavach_version": "4", "sip_version": "1", "guideline_version": "5",
           "adjacent_stations": [{"name": "Wangapalli", "side": "Lower km", "border_m": 258000}]}


def _station(client, des):
    return client.post("/stations", json=STATION, headers=des).json()["id"]


def _tag(client, sid, headers, **kw):
    body = {"tag_ref": "R-775", "tag_type": "N", "location_m": 262000, "tag_number": 775, **kw}
    return client.post(f"/stations/{sid}/tags", json=body, headers=headers)


def test_values_that_can_never_be_right_are_refused(client):
    _, des, _ = _make_admin_designer_checker(client)
    sid = _station(client, des)
    assert _tag(client, sid, des).status_code == 200
    for bad in (dict(), dict(tag_ref="R-9"), dict(tag_number=777), dict(tag_ref="R-0", tag_number=0),
                dict(tag_ref="R-7", tag_number=99999), dict(tag_ref="R-7", tag_number=777, location_m=-5),
                dict(tag_ref="R-7", tag_number=777, location_m=900000),
                dict(tag_ref="R-7", tag_number=777, tag_type="A")):
        assert _tag(client, sid, des, **bad).status_code == 422, bad


def test_an_entered_tag_replaces_a_proposed_one(client):
    _, des, _ = _make_admin_designer_checker(client)
    sid = _station(client, des)
    assert _tag(client, sid, des, remarks="Proposed by the tag rules (test).").status_code == 200
    assert _tag(client, sid, des, tag_type="S").status_code == 200
    assert [t["tag_type"] for t in client.get(f"/stations/{sid}/tags", headers=des).json()] == ["S"]


def test_a_hand_edit_is_marked(client):
    _, des, _ = _make_admin_designer_checker(client)
    sid = _station(client, des)
    el = client.post(f"/stations/{sid}/elements", json={"element_ref": "S3", "element_type": "Shunt Signal",
                                                        "location_m": 262910}, headers=des).json()
    from app import models
    from app.database import SessionLocal

    def edited():
        with SessionLocal() as db:
            return db.get(models.ElementORM, el["id"]).hand_edited

    same = {"element_ref": "S3", "element_type": "Shunt Signal", "location_m": 262910}
    client.put(f"/stations/{sid}/elements/{el['id']}", json=same, headers=des)
    assert not edited()
    client.put(f"/stations/{sid}/elements/{el['id']}", json={**same, "location_m": 262912}, headers=des)
    assert edited()


def test_deviation_needs_a_second_person(client):
    admin, des, chk = _make_admin_designer_checker(client)
    sid = _station(client, des)
    _tag(client, sid, des, tag_number=500, tag_ref="R-500")
    from app import models
    from app.database import SessionLocal
    with SessionLocal() as db:
        db.query(models.TagORM).update({"tag_number": 2000})    # a number outside 1-1023 fails H2.23
        db.commit()
    failing = next(r for r in client.get(f"/stations/{sid}/verify", headers=des).json()["results"]
                   if r["status"] == "FAIL")
    d = client.post(f"/stations/{sid}/deviations", headers=des,
                    json={"clause": failing["clause"], "subject_ref": failing["subject_ref"],
                          "reason": "as per the SIP"}).json()
    url = f"/stations/{sid}/deviations/{d['id']}/accept"
    assert client.post(url, headers=chk).status_code == 409                 # not under review yet
    with SessionLocal() as db:
        db.get(models.StationORM, sid).status = "submitted"
        db.commit()
    assert client.post(url, headers=des).status_code == 403
    r = client.post(url, headers=chk)
    assert r.status_code == 200 and r.json()["accepted_by"] == "cara"


def test_a_deleted_station_leaves_no_history_for_the_next_one(client):
    admin, des, _ = _make_admin_designer_checker(client)
    sid = _station(client, des)
    from app import models
    from app.database import SessionLocal
    with SessionLocal() as db:
        db.add(models.WorkflowEventORM(station_id=sid, from_status="draft", to_status="self_checked",
                                       action="self_check", actor_username="dana", actor_role="designer",
                                       timestamp="2026-01-01T00:00:00+00:00"))
        db.commit()
    assert client.delete(f"/stations/{sid}", headers=admin).status_code == 204
    with SessionLocal() as db:
        assert db.query(models.WorkflowEventORM).filter_by(station_id=sid).count() == 0


def test_block_section_row_comes_before_the_neighbouring_station():
    from types import SimpleNamespace as R
    from app.allotment.service import find_adjacent_row
    rows = [R(station_id="00105", station_code=None, name="Wangapalli"),
            R(station_id="00104", station_code=None, name="Wangapalli-Aler IB")]
    assert find_adjacent_row(rows, None, "Wangapalli", "Aler").station_id == "00104"
    assert find_adjacent_row(rows, "105", "Wangapalli", "Aler").station_id == "00105"
    assert find_adjacent_row(rows, None, "Wangapalli", "Bibinagar").station_id == "00105"


def test_upgrade_makes_unedited_manual_items_required(client):
    _make_admin_designer_checker(client)
    from app import models
    from app.database import SessionLocal
    from app.rules.store import seed_rules
    with SessionLocal() as db:
        renamed, edited = (db.query(models.ChecklistRuleORM).filter_by(key=k).one()
                           for k in ("manual.h2_16", "manual.h2_3"))
        renamed.blocking = edited.blocking = False
        edited.updated_by = "admin"
        db.add(models.ChecklistChangeORM(rule_id=renamed.id, rule_key=renamed.key, action="migrate", reason="renamed",
                                         changed_by="system", changed_at="2026-01-01"))
        db.commit()
        seed_rules(db)
        assert renamed.blocking and not edited.blocking


def test_signing_key_is_never_the_public_one(tmp_path, monkeypatch):
    from app.auth import secret
    monkeypatch.setattr(secret, "secret_path", lambda: tmp_path / ".jwt_secret")
    for value in ("", "CHANGE-ME-INSECURE-DEV-ONLY-SECRET"):
        monkeypatch.setenv("JWT_SECRET", value)
        key = secret.load_secret()
        assert len(key) == 64 and key == secret.load_secret()
