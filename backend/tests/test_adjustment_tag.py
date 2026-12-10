"""Adjustment (A) tags re-base the chainage of their line: Fill Registers registers what lies beyond at corrected locations."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from test_phase1_inputs import client, users, _upload  # noqa: F401 (fixtures)
from test_sip_import import ALER_ITEMS, _dxf, _station
from test_survey_import import _csv
from _aler_survey_rows import ALER_SURVEY_ROWS

from app.adjustment import Adjustment, corrected


def test_only_what_lies_beyond_the_tag_on_its_line_moves():
    adj = [Adjustment("R-862", 2, "Reverse", 261083, 261144)]
    assert corrected(adj, 2, 257965) == (258026, ["R-862"])        # an up train meets the tag first, then S24D
    assert corrected(adj, 2, 261724) == (261724, [])               # before the tag
    assert corrected(adj, 1, 259740) == (259740, [])               # another line


def test_fill_registers_applies_an_adjustment_tag_once(client, users):
    from test_allotment import CHART
    des = users["des"]
    r = client.post("/allotment-charts", json=CHART, headers=users["admin"])
    assert r.status_code in (200, 201), r.text
    sid = _station(client, des, centre=None)
    _upload(client, des, sid, "SIP", "sip.dxf", _dxf(ALER_ITEMS))
    doc = _upload(client, des, sid, "SITE_SURVEY", "survey.csv", _csv(ALER_SURVEY_ROWS)).json()["id"]
    up = next(t["id"] for t in client.get(f"/stations/{sid}/tracks", headers=des).json() if t["name"] == "UP MAIN")

    def s24d():
        return next(e for e in client.get(f"/stations/{sid}/elements", headers=des).json() if e["element_ref"] == "S24D")

    physical = s24d()["location_m"]
    assert client.post(f"/stations/{sid}/tags", json={"tag_ref": "R-862", "tag_type": "A", "location_m": 261083,
                       "abs2_m": 261144, "direction": "Reverse", "track_id": up}, headers=des).status_code == 200
    for _ in range(2):                                              # filling again does not move it again
        r = client.post(f"/stations/{sid}/documents/{doc}/import-survey", headers=des)
        assert r.status_code == 200 and any("R-862" in w for w in r.json()["warnings"]), r.text
        assert s24d()["location_m"] == physical + 61
    tags = client.get(f"/stations/{sid}/tags", headers=des).json()
    after = sorted(t["location_m"] for t in tags if t["tag_type"] == "N" and t["track_id"] == up and 260900 < t["location_m"] < 261083)
    assert after == [260994, 261069]                                # 75 m apart from ABS-2
    wp = next(a for a in client.get(f"/stations/{sid}/adjacent-stations", headers=des).json() if a["short_code"] == "WP")
    assert next(b for b in wp["borders"] if b["line_label"] == "UP line")["border_m"] == physical + 61


def test_a_distant_signal_may_have_a_foot_tag():
    from app.domain import requires_signal_foot_tag, suitable_link
    assert suitable_link("S", "Distant Signal") and suitable_link("S", "Gate-cum-Inner Distant Signal")
    assert not requires_signal_foot_tag("Distant Signal")                # allowed, not demanded
    assert not suitable_link("S", "LC Gate")
