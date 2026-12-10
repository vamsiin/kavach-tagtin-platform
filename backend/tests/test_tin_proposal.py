"""TIN proposal: block and station TINs from Elements with lines, the borders and the allotment chart."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from test_phase1_inputs import client, users  # noqa: F401 (fixtures)

from app.domain import AdjacentStation, Element, Station, StationBorder, TIN, Track
from app.tin_proposal import propose_tins


def _station():
    adj = [AdjacentStation(1, "Aler-WP-IB", "Lower km", borders=[StationBorder("DN line", 259740, track_id=1),
                                                                 StationBorder("UP line", 258024, track_id=2)]),
           AdjacentStation(2, "Aler-PBP-IB", "Higher km", borders=[StationBorder("DN line", 265279, track_id=1),
                                                                   StationBorder("UP line", 266417, track_id=2)])]
    return Station(1, "Aler", "103", 262750, tracks=[
        Track(1, "DN MAIN", "Main", 259740, 265279, line_type="DN MAIN"),
        Track(2, "UP MAIN", "Main", 258024, 266417, line_type="UP MAIN"),
        Track(3, "COMMON LOOP", "Loop", 262175, 263146, line_type="COMMON LOOP")], adjacent=adj)


ELS = [Element(1, "S1", "Main Home without Junction Route Indicator", 261789, track_id=1, direction="Down"),
       Element(2, "BSLB", "BSLB Board", 261978, track_id=1),
       Element(3, "SH23", "Shunt Signal", 262221, track_id=1),
       Element(4, "S3", "Mainline Starter", 262910, track_id=1, direction="Down"),
       Element(5, "S6", "Advanced Starter Signal", 263275, track_id=1, direction="Down"),
       Element(6, "S25", "Advanced Starter Signal", 261824, track_id=2, direction="Up"),
       Element(7, "S28", "Mainline Starter", 262265, track_id=2, direction="Up"),
       Element(8, "S29", "Main Home without Junction Route Indicator", 263325, track_id=2, direction="Up"),
       Element(9, "S26", "Loopline Starter", 262213, track_id=3),
       Element(10, "S5", "Loopline Starter", 262907, track_id=3),
       Element(11, "SH22", "Shunt Signal", 263066, track_id=3),
       Element(12, "P17", "Points / Turnout", 263050, track_id=3)]           # a siding: no line it leads to
OWN = list(range(169, 193))
ADJ = {"Aler-PBP-IB": [217, 218, 219, 220], "Aler-WP-IB": [221, 222, 223, 224]}


def _rows(p, track=None):
    return sorted((x.start_m, x.end_m, x.tin_no, x.section_type) for x in p.tins if track is None or x.track_id == track)


def test_block_and_station_tins_as_on_the_aler_register():
    p = propose_tins(_station(), ELS, [], OWN, ADJ)
    # block TINs: border to the BSLB (arrival) / Advanced Starter (departure); the departing line takes the lower number
    assert (259740, 261978, 222, "Block") in _rows(p, 1) and (263275, 265279, 217, "Block") in _rows(p, 1)
    assert (258024, 261824, 221, "Block") in _rows(p, 2)
    arriving_up = next(x for x in p.tins if x.track_id == 2 and x.section_type == "Block" and x.end_m == 266417)
    assert (arriving_up.start_m, arriving_up.tin_no) == (263325, 218)            # to the Home signal, S29
    # station TINs of the DN MAIN: cut at every signal, shunt signal and board; numbers ascend along the line
    dn = [r for r in _rows(p, 1) if r[3] == "Station"]
    assert dn == [(261978, 262221, 169, "Station"), (262221, 262910, 170, "Station"), (262910, 263275, 171, "Station")]
    up = [r for r in _rows(p, 2) if r[3] == "Station"]
    assert [r[2] for r in sorted(up, key=lambda r: -r[0])] == [177, 178]         # the UP main's own eight (as on the Aler register), ascending in running direction
    # a loop is cut at its signals; what lies beyond the siding's points is outside KAVACH and has no TIN
    loop = _rows(p, 3)
    assert [(r[0], r[1]) for r in loop] == [(262175, 262213), (262213, 262907), (262907, 263066)]
    # neighbours differ in colour
    byline = sorted((x for x in p.tins if x.track_id == 1), key=lambda x: x.start_m)
    assert all(a.color != b.color for a, b in zip(byline, byline[1:]))
    block = {x.tin_no: x.color for x in p.tins if x.section_type == "Block"}
    assert block[217] != block[218] and block[221] != block[222]                  # the two lines of one block section differ


def test_lines_that_already_have_tins_are_left_alone_and_a_missing_chart_is_said():
    have = [TIN(169, "Station", 261978, 262221, track_id=1)]
    p = propose_tins(_station(), ELS, have, OWN, ADJ)
    assert 1 not in {x.track_id for x in p.tins} and any("already have TINs" in w for w in p.warnings)
    q = propose_tins(_station(), ELS, [], None, None)
    assert all(x.tin_no is None for x in q.tins) and any("allotment chart" in w for w in q.warnings)
    no_limit = [e for e in ELS if e.element_ref not in ("S6", "S25")]
    r = propose_tins(_station(), no_limit, [], OWN, ADJ)
    assert any("no Advanced Starter" in w for w in r.warnings)


def test_api_refuses_without_lines_dry_runs_and_adds(client, users):
    des = users["des"]
    sid = client.post("/stations", json={"centre_line_m": 262750, "adjacent_stations": [], "name": "Aler", "kavach_station_id": "103",
                      "sip_drawing_number": "S", "kavach_version": "2", "sip_version": "1", "guideline_version": "0"},
                      headers=des).json()["id"]
    assert client.post(f"/stations/{sid}/tins/propose", headers=des).status_code == 422
    loop = client.post(f"/stations/{sid}/tracks", json={"name": "COMMON LOOP", "track_type": "Loop", "start_m": 262175,
                       "end_m": 263146, "line_type": "COMMON LOOP"}, headers=des).json()["id"]
    for ref, loc in (("S26", 262213), ("S5", 262907)):
        client.post(f"/stations/{sid}/elements", json={"element_ref": ref, "element_type": "Loopline Starter", "location_m": loc,
                    "track_id": loop}, headers=des)
    plan = client.post(f"/stations/{sid}/tins/propose", headers=des).json()
    assert [(t["start_m"], t["end_m"]) for t in plan["tins"]] == [(262175, 262213), (262213, 262907), (262907, 263146)]
    assert client.get(f"/stations/{sid}/tins", headers=des).json() == []         # a dry run adds nothing
    done = client.post(f"/stations/{sid}/tins/propose?apply=true", headers=des).json()
    assert done["created"] == 0 and done["skipped_unnumbered"] == 3 and any("allotment" in w for w in done["warnings"])
