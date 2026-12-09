"""Reading a SIP fills the Lines, Adjacent stations and border lines (only what is missing)."""
import io
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from test_phase1_inputs import client, users, _upload  # noqa: F401 (fixtures)

from app.sip_import import SipUnreadable, parse_sip_items

# what the Aler SIP IPU.1100B-ALT.2 carries as text (x, y, text), as read from the real file
ALER_ITEMS = [
    (6026, 251, "Km.262.75"), (6028, 269, "CH:0.00m"), (6034, 229, "ALER"),
    (2019, 407, "SECUNDERABAD JN(SC)"), (2019, 384, "(WANGAPALLI-10.45Km)(WP)"), (2020, 433, "(WANGAPALLI-10.45Km)(WP)"),
    (8720, 407, "KAZIPET Jn.(KZJ)"), (8709, 384, "(PEMBARTI-8.83Km)(PBP)"), (8710, 433, "(PEMBARTI-8.83Km)(PBP)"),
    (5917, 401, "DN MAIN"), (5917, 418, "UP MAIN"), (5919, 452, "UP LOOP"), (5912, 366, "COMMON  LOOP"),
    (2368, 384, "DN MAIN"), (2368, 417, "UP MAIN"), (5785, 341, "H.  L.  PASSENGER  PLATFORM  (642m)"),
    (10780, 770, "SIP.SCR.SC.ALER.IPU.1100B"),
]


def test_parse_the_aler_sip_text():
    d = parse_sip_items(ALER_ITEMS)
    assert d.centre_m == 262750 and d.drawing_no == "SIP.SCR.SC.ALER.IPU.1100B" and d.zone == "SCR"
    assert [(l.name, l.track_type) for l in d.lines] == [("DN MAIN", "Main"), ("UP MAIN", "Main"), ("UP LOOP", "Loop"),
                                                         ("COMMON LOOP", "Loop")]
    assert [(a.name, a.code, a.distance_m, a.side, a.lines) for a in d.adjacent] == [
        ("Wangapalli", "WP", 10450, "Lower km", 2), ("Pembarti", "PBP", 8830, "Higher km", 2)]
    assert d.warnings == []


def test_a_single_line_neighbour_and_missing_centre():
    d = parse_sip_items([(100, 10, "(ABC-3.5Km)(AB)"), (300, 10, "DN MAIN")])
    assert d.centre_m is None and d.adjacent[0].lines == 1 and d.adjacent[0].side == "Lower km"
    assert any("centre" in w for w in d.warnings) and any("side" in w for w in d.warnings)


def _dxf(items) -> bytes:
    import ezdxf
    doc = ezdxf.new()
    msp = doc.modelspace()
    for x, y, t in items:
        msp.add_text(t, dxfattribs={"insert": (x, y)})
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode()


def _station(client, headers, centre=262750.0, name="Aler"):
    r = client.post("/stations", json={"centre_line_m": centre, "adjacent_stations": [], "name": name,
                    "kavach_station_id": "103", "sip_drawing_number": "SIP.SCR.SC.ALER.IPU.1100B",
                    "kavach_version": "2", "sip_version": "1", "guideline_version": "0"}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_uploading_a_sip_fills_lines_neighbours_and_borders(client, users):
    des = users["des"]
    sid = _station(client, des)
    r = _upload(client, des, sid, "SIP", "sip.dxf", _dxf(ALER_ITEMS))
    assert r.status_code == 200, r.text
    s = r.json()["sip_import"]
    assert s["read"] and s["lines_added"] == ["DN MAIN", "UP MAIN", "UP LOOP", "COMMON LOOP"]
    assert len(s["adjacent_added"]) == 2 and len(s["borders_added"]) == 4

    tracks = {t["name"]: t for t in client.get(f"/stations/{sid}/tracks", headers=des).json()}
    assert tracks["DN MAIN"]["start_m"] == 262750 - 10450 / 2 and tracks["DN MAIN"]["end_m"] == 262750 + 8830 / 2
    assert tracks["DN MAIN"]["line_type"] == "DN MAIN" and tracks["DN MAIN"]["direction"] == "Nominal"
    assert tracks["UP MAIN"]["direction"] == "Reverse" and tracks["COMMON LOOP"]["direction"] is None
    assert tracks["UP LOOP"]["start_m"] == 262250 and "provisional" in tracks["UP LOOP"]["remarks"]

    adj = {a["short_code"]: a for a in client.get(f"/stations/{sid}/adjacent-stations", headers=des).json()}
    assert adj["WP"]["side"] == "Lower km" and adj["WP"]["distance_m"] == 10450 and adj["WP"]["line_config"] == "Double"
    assert adj["PBP"]["side"] == "Higher km"
    borders = {(a, b["line_label"]): b for a, x in adj.items() for b in x["borders"]}
    assert borders[("WP", "DN line")]["border_m"] == 262750 - 10450 / 2 and borders[("PBP", "UP line")]["border_m"] == 262750 + 8830 / 2
    assert borders[("WP", "DN line")]["track_id"] == tracks["DN MAIN"]["id"]

    # a second reading adds nothing, and nothing that was edited is changed
    client.put(f"/stations/{sid}/tracks/{tracks['DN MAIN']['id']}", json={**{k: tracks['DN MAIN'][k] for k in (
        "name", "track_type", "direction", "line_type")}, "start_m": 259740, "end_m": 265279}, headers=des)
    doc_id = client.get(f"/stations/{sid}/documents", headers=des).json()[0]["id"]
    again = client.post(f"/stations/{sid}/documents/{doc_id}/import-sip", headers=des).json()
    assert again["read"] and again["lines_added"] == again["adjacent_added"] == again["borders_added"] == []
    dn = next(t for t in client.get(f"/stations/{sid}/tracks", headers=des).json() if t["name"] == "DN MAIN")
    assert (dn["start_m"], dn["end_m"]) == (259740, 265279)


def test_existing_neighbour_is_matched_not_duplicated(client, users):
    des = users["des"]
    sid = _station(client, des)
    client.post(f"/stations/{sid}/adjacent-stations", json={"name": "Aler-WP-IB", "side": "Lower km", "border_m": 258024,
                "distance_m": 10450, "line_config": "Double"}, headers=des)
    s = _upload(client, des, sid, "SIP", "sip.dxf", _dxf(ALER_ITEMS)).json()["sip_import"]
    assert len(s["adjacent_added"]) == 1 and "Pembarti" in s["adjacent_added"][0]
    assert any("Aler-WP-IB" in x for x in s["already_there"])
    adj = client.get(f"/stations/{sid}/adjacent-stations", headers=des).json()
    assert len(adj) == 2 and next(a for a in adj if a["name"] == "Aler-WP-IB")["border_m"] == 258024


def test_an_unreadable_sip_is_reported_and_still_stored(client, users):
    des = users["des"]
    sid = _station(client, des)
    r = _upload(client, des, sid, "SIP", "sip.pdf", b"%PDF-1.4 not really a pdf")
    assert r.status_code == 200
    s = r.json()["sip_import"]
    assert s["read"] is False and s["reason"] and s["lines_added"] == []
    assert len(client.get(f"/stations/{sid}/documents", headers=des).json()) == 1
    r = _upload(client, des, sid, "SITE_SURVEY", "survey.xlsx", b"x")
    assert r.status_code == 200 and r.json()["sip_import"] is None            # only a SIP is read
    assert issubclass(SipUnreadable, Exception)


def _pdf(items) -> bytes:
    """A real PDF with a text layer (reportlab), the same texts at a tenth of the positions, as a CAD plot would hold."""
    from reportlab.lib.pagesizes import A0
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(1200, 900))
    c.setFont("Helvetica", 9)
    for x, y, t in items:
        c.drawString(x / 10.0, 900 - y, t)
    c.save()
    return buf.getvalue()


def test_a_pdf_sip_is_read_through_pypdf(client, users):
    import pytest
    pytest.importorskip("pypdf")
    des = users["des"]
    sid = _station(client, des, centre=None)                 # no centre yet: it comes from the SIP
    r = _upload(client, des, sid, "SIP", "sip.pdf", _pdf(ALER_ITEMS))
    s = r.json()["sip_import"]
    assert s["read"], s
    assert s["centre_set"] and s["centre_m"] == 262750 and s["lines_added"] == ["DN MAIN", "UP MAIN", "UP LOOP", "COMMON LOOP"]
    assert len(s["adjacent_added"]) == 2 and len(s["borders_added"]) == 4
    assert client.get(f"/stations/{sid}", headers=des).json()["centre_line_m"] == 262750
