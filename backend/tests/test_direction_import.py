"""Directions from the RFID layout: the odd / even tag number at a signal's chainage."""
import io
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from test_phase1_inputs import client, users, _upload  # noqa: F401 (fixtures)
from test_sip_import import ALER_ITEMS, _dxf, _station
from test_survey_import import _csv
from _aler_survey_rows import ALER_SURVEY_ROWS

from app.direction_import import direction_of, tag_chainages


def _layout_pdf(tags) -> bytes:
    """A PDF with a text layer holding each tag's number with its chainage under it, as the CAD layout does."""
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(1600, 600))
    c.setFont("Helvetica", 8)
    for n, km in tags:
        x = (km - 258.0) * 150
        c.drawString(x, 300, f"R-{n}")
        c.drawString(x, 285, f"{km:.3f}")
    c.save()
    return buf.getvalue()


def test_the_tag_label_is_paired_with_its_own_chainage_and_parity_gives_the_direction():
    items = [(0, 0, "R-783"), (0, -15, "261.789"), (300, 0, "R-788"), (300, -15, "263.325"), (600, 0, "R-9"), (900, 500, "264.000")]
    assert tag_chainages(items) == {783: 261789, 788: 263325}               # R-9 has no km text beside it: not guessed
    assert direction_of(783) == "Nominal" and direction_of(788) == "Reverse"


def test_a_layout_sets_the_direction_and_moves_a_guessed_line(client, users):
    des = users["des"]
    sid = _station(client, des, centre=None)
    _upload(client, des, sid, "SIP", "sip.dxf", _dxf(ALER_ITEMS))
    sv = _upload(client, des, sid, "SITE_SURVEY", "survey.csv", _csv(ALER_SURVEY_ROWS)).json()["survey_import"]
    assert sv["read"]
    els = {e["element_ref"]: e for e in client.get(f"/stations/{sid}/elements", headers=des).json()}
    assert els["SH23"]["direction"] is None                                   # the survey does not say which way a shunt runs
    tags = [(783, 261.789), (788, 263.325), (787, 262.221), (802, 261.824), (793, 262.910)]
    r = _upload(client, des, sid, "RFID_ALLOCATION_CHART", "layout.pdf", _layout_pdf(tags))
    d = r.json()["direction_import"]
    assert d["read"] and d["tags_read"] == 5, d
    els = {e["element_ref"]: e for e in client.get(f"/stations/{sid}/elements", headers=des).json()}
    tracks = {t["id"]: t["name"] for t in client.get(f"/stations/{sid}/tracks", headers=des).json()}
    assert (els["S1"]["direction"], tracks[els["S1"]["track_id"]]) == ("Down", "DN MAIN")        # R-783 odd
    assert (els["S29"]["direction"], tracks[els["S29"]["track_id"]]) == ("Up", "UP MAIN")         # R-788 even
    assert els["SH23"]["direction"] == "Down" and tracks[els["SH23"]["track_id"]] == "DN MAIN"    # R-787 odd
    assert (els["S25"]["direction"], tracks[els["S25"]["track_id"]]) == ("Up", "UP MAIN")         # R-802 even
    # a direction the survey already read is kept when the tag says otherwise (a common-loop tag is odd whichever way it runs)
    r2 = _upload(client, des, sid, "RFID_ALLOCATION_CHART", "layout2.pdf", _layout_pdf([(827, 262.215)]))      # S26 runs up
    assert any("S26" in w for w in r2.json()["direction_import"]["warnings"])
    assert next(e for e in client.get(f"/stations/{sid}/elements", headers=des).json() if e["element_ref"] == "S26")["direction"] == "Up"
    assert "R-783" in els["S1"]["remarks"] or els["S1"]["direction"] == "Down"
    again = client.post(f"/stations/{sid}/documents/{r.json()['id']}/import-directions", headers=des).json()
    assert again["read"] and again["elements_updated"] == []                  # nothing changes the second time


def test_a_scanned_layout_with_no_text_says_so(client, users):
    des = users["des"]
    sid = _station(client, des)
    r = _upload(client, des, sid, "RFID_ALLOCATION_CHART", "scan.pdf", b"%PDF-1.4 not really a pdf")
    d = r.json()["direction_import"]
    assert r.status_code == 200 and d["read"] is False and d["reason"] and d["elements_updated"] == []
    r = _upload(client, des, sid, "SITE_SURVEY", "x.xlsx", b"x")
    assert r.json()["direction_import"] is None                               # only the RFID chart / layout is read for directions
