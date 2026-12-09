"""Reading a Site Survey (a table of distances) fills the Elements with their chainages."""
import io
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from test_phase1_inputs import client, users, _upload  # noqa: F401 (fixtures)
from test_sip_import import ALER_ITEMS, _dxf, _station
from _aler_survey_rows import ALER_SURVEY_ROWS

from app.survey_import import build_items, canon, solve


def _by_ref(data):
    return {i.ref: i for i in data.items}


def test_the_aler_distances_give_the_register_chainages():
    """Solved from the station centre 262750, against the Aler register (surveyed ABS)."""
    d = build_items(ALER_SURVEY_ROWS, 262750.0, True, 257525, 267165)
    it = _by_ref(d)
    register = {"S1D": 259740, "S1ID": 260759, "S1": 261789, "S25": 261824, "SH10": 261949, "BSLB": 261978, "S26": 262213,
                "SH23": 262221, "S28": 262265, "S27": 262268, "S5": 262907, "S3": 262910, "SH22": 263066, "SH21": 263152,
                "S6": 263275, "S29": 263325, "S7D": 265279, "S30/29ID": 264362, "S30ID/29D": 265370, "S7ID": 266314,
                "S30D": 266417}
    for ref, m in register.items():
        assert abs(it[ref].location_m - m) <= 3, (ref, it[ref].location_m, m)
    # points: A-end / B-end as the register has them (the loop turnouts' fouling marks are measured from the main-line end)
    points = {"P11": (262067, 261978), "P12": (262103, 262197), "P13": (262150, 262254), "P18": (263086, 262992),
              "P19": (263009, 262922), "P20": (263044, 263140)}
    for ref, (a, b) in points.items():
        assert abs(it[ref].location_m - a) <= 3 and abs(it[ref].b_end_m - b) <= 3, (ref, it[ref].location_m, it[ref].b_end_m)
    # fouling marks as the team gave them, and the two stop boards
    for ref, m in {"FM-P12": 262198, "FM-P13": 262254, "FM-P19": 262922, "FM-P18": 262991, "SB-MAIN": 262977, "SB-LOOP": 262982}.items():
        assert abs(it[ref].location_m - m) <= 2, (ref, it[ref].location_m, m)
    # what the table cannot say is said
    assert it["S1"].element_type == "Main Home without Junction Route Indicator" and it["S29"].element_type.startswith("Main Home")
    assert it["S6"].element_type == "Advanced Starter Signal" and it["S3"].element_type == "Various types of Starter Signals"
    assert it["S1A"].element_type if "S1A" in it else True
    assert "LC35" not in it and any("Outside the station" in w for w in d.warnings)        # the neighbour's signals are left out


def test_names_in_the_table_are_read_as_one_object():
    assert canon("S 1 ID") == "S1ID" and canon("P  20A") == "P20A" and canon("S 30 ID / 29 D to") == "S30ID/29D"
    assert canon("UP IB S 24 to") == "S24" and canon("STN CENTER POINT") == canon("STN Center")
    pos, warn = solve([("S1", "STN Center", 100.0), ("S1", "P1A", 40.0)], 1000.0, True)
    assert pos["S1"] == 900.0 and pos["P1A"] == 940.0 and warn == []
    assert solve([("S1", "S2", 10.0)], 1000.0)[1]                      # no row to the centre: nothing can be placed


def _csv(rows) -> bytes:
    out = io.StringIO()
    out.write("From,To,Chainage\n")
    for a, b, d in rows:
        out.write(f"{a},{b},{d}\n")
    return out.getvalue().encode()


def test_uploading_a_survey_fills_the_elements_and_skips_what_exists(client, users):
    des = users["des"]
    sid = _station(client, des)                                 # centre 262750
    # a line for the survey's extent
    client.post(f"/stations/{sid}/tracks", json={"name": "DN MAIN", "track_type": "Main", "start_m": 257525, "end_m": 267165,
                "line_type": "DN MAIN"}, headers=des)
    client.post(f"/stations/{sid}/elements", json={"element_ref": "S 3", "element_type": "Mainline Starter", "location_m": 262910},
                headers=des)
    r = _upload(client, des, sid, "SITE_SURVEY", "survey.csv", _csv(ALER_SURVEY_ROWS))
    assert r.status_code == 200, r.text
    s = r.json()["survey_import"]
    assert s["read"] and s["centre_m"] == 262750 and len(s["elements_added"]) > 25
    assert "S3" in s["already_there"] or "S 3" in " ".join(s["already_there"])          # not duplicated
    els = {e["element_ref"]: e for e in client.get(f"/stations/{sid}/elements", headers=des).json()}
    assert els["S1"]["location_m"] == 261789 and els["P12"]["b_end_m"] == 262197 and els["P12"]["track_id"] is None
    assert "Auto-filled" in els["S1"]["remarks"] and els["S 3"]["element_type"] == "Mainline Starter"      # untouched
    again = client.post(f"/stations/{sid}/documents/{r.json()['id']}/import-survey", headers=des).json()
    assert again["read"] and again["elements_added"] == []


def test_a_survey_waits_for_the_sip_to_give_the_station_centre(client, users):
    des = users["des"]
    sid = _station(client, des, centre=None)
    r = _upload(client, des, sid, "SITE_SURVEY", "survey.csv", _csv(ALER_SURVEY_ROWS))
    s = r.json()["survey_import"]
    assert s["elements_added"] == [] and "centre" in s["reason"]
    # the SIP arrives: the lines come from it, and the waiting survey is read at once
    r = _upload(client, des, sid, "SIP", "sip.dxf", _dxf(ALER_ITEMS))
    assert r.json()["sip_import"]["read"] and r.json()["survey_import"]["elements_added"]
    els = {e["element_ref"] for e in client.get(f"/stations/{sid}/elements", headers=des).json()}
    assert {"S1", "S29", "P12", "FM-P12"} <= els


def test_sip_then_survey_fills_elements_lines_tags_and_tins(client, users):
    """The designer's flow on Aler: allotment chart loaded, SIP uploaded, survey uploaded. The elements, with their lines
    where the survey shows them, and the proposed tags and TINs all appear."""
    from test_allotment import CHART
    des, admin = users["des"], users["admin"]
    r = client.post("/allotment-charts", json=CHART, headers=admin)
    assert r.status_code in (200, 201), r.text
    sid = _station(client, des, centre=None)
    s = _upload(client, des, sid, "SIP", "sip.dxf", _dxf(ALER_ITEMS)).json()["sip_import"]
    assert s["read"] and len(s["lines_added"]) == 4
    adj = {a["short_code"]: a for a in client.get(f"/stations/{sid}/adjacent-stations", headers=des).json()}
    assert adj["WP"]["kavach_station_id"] == "00104" and adj["PBP"]["kavach_station_id"] == "00102"   # the IB rows of the chart
    r = _upload(client, des, sid, "SITE_SURVEY", "survey.csv", _csv(ALER_SURVEY_ROWS))
    sv = r.json()["survey_import"]
    assert sv["read"] and len(sv["elements_added"]) > 25
    els = {e["element_ref"]: e for e in client.get(f"/stations/{sid}/elements", headers=des).json()}
    tracks = {t["id"]: t["name"] for t in client.get(f"/stations/{sid}/tracks", headers=des).json()}
    line = lambda ref: tracks.get(els[ref]["track_id"])
    assert (line("S1"), els["S1"]["direction"]) == ("DN MAIN", "Down") and (line("S29"), els["S29"]["direction"]) == ("UP MAIN", "Up")
    assert line("S28") == "UP MAIN" and line("S27") == "UP LOOP" and line("SB-LOOP") == "UP LOOP"     # the loop line's stop board
    assert line("S3") == "DN MAIN" and els["P12"]["track_id"] is None                                  # points: not in the survey
    assert els["S25"]["element_type"] == "Advanced Starter Signal" and line("S25") == "UP MAIN"
    tags = client.get(f"/stations/{sid}/tags", headers=des).json()
    tins = client.get(f"/stations/{sid}/tins", headers=des).json()
    assert sv["tags_created"] == len(tags) > 20 and sv["tins_created"] == len(tins) > 8
    assert {t["tag_type"] for t in tags} >= {"S", "N"} and all(t["tag_number"] for t in tags)
    assert {t["section_type"] for t in tins} == {"Block", "Station"} and all(t["tin_no"] for t in tins)
    assert next(t for t in tags if t["linked_element_id"] == els["S1"]["id"] and t["tag_type"] == "S")["location_m"] == 261789
