"""Borders from the RF field survey: BORDER POINT rows, the border signal, the border tag and the communication entry / exit."""
import io
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from test_phase1_inputs import client, users, _upload  # noqa: F401 (fixtures)
from test_sip_import import ALER_ITEMS, _dxf, _station
from test_survey_import import _csv
from _aler_survey_rows import ALER_SURVEY_ROWS

from app.rf_survey_import import Row, reading_location, _sound, border_points, comm_for, is_ib_section, parse_report

REPORT = """Section GT ALER-KHAZIPET
TOWER LOCATION 17.645769,79.049853
1 Tower -60.96
2 263/3 -62.4
3 264/31 -77.1
4 265/3 -73.1
5 265/7 -63
6 STD -63.4 BODER POINT
7 265/11 -79.3 S301D/29D 17.656632,79.070654
8 265/15 -66.6
Section GT ALER-SECUNDRABAD
1 259/29 -67.5
2 259/25 -65.7
3 STD -75.4 S1D BODER POINT
4 259/24 -71.9
5 259/17 -79.2
Section GT PAMBERTHI-ALER IB
1 269/27 -76
2 STD -67.1 S101/24D BODER POINT
3 LC 39 -66.4
"""


def test_the_report_is_read_into_sections_masts_and_border_points():
    secs = parse_report(REPORT)
    assert [s.name for s in secs] == ["GT ALER-KHAZIPET", "GT ALER-SECUNDRABAD", "GT PAMBERTHI-ALER IB"]
    row = {r.label: r for r in secs[0].rows}
    assert row["265/7"].chainage_m == 265175 and row["265/7"].rssi == -63          # km 265, mast 7 of 40 = 265 000 + 7 x 25
    pts = border_points(secs)
    assert [(p["section"], p["signal"]) for p in pts] == [("GT ALER-KHAZIPET", None), ("GT ALER-SECUNDRABAD", "S1D"),
                                                         ("GT PAMBERTHI-ALER IB", "S101/24D")]
    assert pts[0]["chainage_m"] == 265225                                           # half way between masts 265/7 and 265/11


def test_communication_entry_and_exit_by_line_and_side():
    assert comm_for("DN MAIN", "Lower km") == ("ENTRY", "Nominal")        # a down train comes in at the lower-km border
    assert comm_for("DN MAIN", "Higher km") == ("EXIT", "Nominal")
    assert comm_for("UP MAIN", "Higher km") == ("ENTRY", "Reverse")       # an up train comes in at the higher-km border
    assert comm_for("UP MAIN", "Lower km") == ("EXIT", "Reverse")
    assert comm_for("DN MAIN", "Higher km", "Reverse") == ("ENTRY", "Reverse")      # ECR: DN is the reverse direction


def _report_pdf(text) -> bytes:
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(600, 900))
    y = 880
    for line in text.splitlines():
        c.drawString(30, y, line)
        y -= 12
    c.save()
    return buf.getvalue()


def test_borders_border_tags_and_communication_from_the_survey(client, users):
    des = users["des"]
    sid = _station(client, des, centre=None)
    _upload(client, des, sid, "SIP", "sip.dxf", _dxf(ALER_ITEMS))
    _upload(client, des, sid, "SITE_SURVEY", "survey.csv", _csv(ALER_SURVEY_ROWS))
    els = {e["element_ref"]: e for e in client.get(f"/stations/{sid}/elements", headers=des).json()}
    for ref in ("S1D", "S7D"):                                               # the foot tags of the border signals
        assert client.post(f"/stations/{sid}/tags", json={"tag_ref": "R-775" if ref == "S1D" else "R-903", "tag_type": "S",
                           "location_m": els[ref]["location_m"], "linked_element_id": els[ref]["id"],
                           "track_id": els[ref]["track_id"], "direction": "Nominal"}, headers=des).status_code == 200
    was = next(b for a in client.get(f"/stations/{sid}/adjacent-stations", headers=des).json() if a["short_code"] == "PBP"
               for b in a["borders"] if b["line_label"] == "UP line")["border_m"]
    r = _upload(client, des, sid, "RSSI_REPORT", "rf.pdf", _report_pdf(REPORT))
    d = r.json()["rf_survey_import"]
    assert r.status_code == 200 and d["read"] and d["borders_found"] == 2, d                # the IB section's border is not ours
    adj = {a["short_code"]: a for a in client.get(f"/stations/{sid}/adjacent-stations", headers=des).json()}
    dn_hi = next(b for b in adj["PBP"]["borders"] if b["line_label"] == "DN line")
    dn_lo = next(b for b in adj["WP"]["borders"] if b["line_label"] == "DN line")
    up_hi = next(b for b in adj["PBP"]["borders"] if b["line_label"] == "UP line")
    assert (dn_hi["border_m"], dn_hi["border_tag_ref"]) == (265279, "S7D")                 # snapped to the border signal
    assert (dn_lo["border_m"], dn_lo["border_tag_ref"]) == (259740, "S1D")
    assert up_hi["border_m"] == was                                                        # a border the report does not mark: as it was
    tags = {t["tag_ref"]: t for t in client.get(f"/stations/{sid}/tags", headers=des).json()}
    assert tags["R-775"]["is_border_tag"] and tags["R-903"]["is_border_tag"]
    assert "COMM. ENTRY" in tags["R-775"]["remarks"] and "COMM. EXIT" in tags["R-903"]["remarks"]
    assert sorted(d["border_tags"]) == ["R-775", "R-903"]
    again = client.post(f"/stations/{sid}/documents/{r.json()['id']}/import-borders", headers=des).json()
    assert again["read"] and again["borders_found"] == 2


def test_a_section_belongs_to_the_tower_it_is_measured_from():
    ib = ["GT WANGAPALLI IB", "GT ALER-PAMBARTI (IB- ALER)", "GT IB-PAMBERTHI 17.681095,79.1032266"]
    assert all(is_ib_section(s) for s in ib)
    assert not any(is_ib_section(s) for s in ["GT ALER-KHAZIPET", "GT PAMBERTHI-ALER IB", "GT PAMBERTI-JHANGAM"])
    assert _sound("Pembarti") == _sound("PAMBERTHI") == _sound("PAMBARTI")      # the report's spellings


def test_a_tower_rows_mast_is_not_taken_for_its_reading():
    row = parse_report("""Section GT ALER-PAMBARTI
  Tower 267/14 -39   17.668516,71.086358
1 267/8 -30.7
""")[0].rows[0]
    assert (row.label, row.rssi, row.chainage_m) == ("Tower 267/14", -39.0, 267350)


def test_a_reading_at_a_named_signal_or_border_point_is_placed_at_the_signal():
    from types import SimpleNamespace as E
    els = [E(element_ref="S30D", element_type="Distant Signal", location_m=266417),
           E(element_ref="S7D", element_type="Distant Signal", location_m=265279)]
    assert reading_location(Row("266/14", -55.0, "S30D 17.65,79.07", 266350), els) == 266417     # named
    assert reading_location(Row("STD", -63.4, "BODER POINT", 265225), els) == 265279             # the border's signal
    assert reading_location(Row("266/16", -59.9, "", 266400), els) == 266400                     # a plain mast
    assert reading_location(Row("S30D", -50.0, "", 250000), els) == 250000                       # the name, far away
