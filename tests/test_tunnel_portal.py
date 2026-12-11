"""터널 갱구 빔 — 진입·진출구 바로 앞 전주 1개를 정거장 빔과 같은 빔 지지로 (core/station/tunnel_portal.py)"""
import contextlib
import io
import os

import pytest

from bve.bvecsv import BVECSV
from bve.station_csv import station_bundles, write_station_bundles
from core.model_rebuilder import alignment_for, rebuild
from core.station.station_edit import StationRange, station_ranges
from core.station.tunnel_portal import (TUNNEL_BUNDLE, apply_tunnel_beams, find_tunnel_portals,
                                        remove_tunnel_beams, tunnel_beam_positions)
from core.tracks import MAIN, SUB, rail_index, track_keys
from tools import headless

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOUBLE = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_double_rail_150', 'case.json')
SINGLE = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_single_250', 'case.json')


def _run(case):
    runner = headless.build_runner(headless.load_config(case))
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    return runner


def _rebuild(runner):
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)


def _csv(runner):
    out = {}
    for track in track_keys(runner):
        saver = BVECSV(runner.poledata[track], runner.wire_data[track], track_index=rail_index(runner, track))
        with contextlib.redirect_stdout(io.StringIO()):
            out[track] = (saver.create_pole_csv(), saver.create_wire_csv())
    return out


def _pole(runner, track, pos):
    return next(p for p in runner.poledata[track] if p.pos == pos)


def test_find_portals_before_and_after_tunnel():
    runner = _run(DOUBLE)
    portals = find_tunnel_portals(runner)
    assert [kind for _, kind, _, _ in portals] == ['진입', '진출']
    (entry, _, start, end), (exit_, *_) = portals
    poles = sorted(runner.poledata[MAIN], key=lambda p: p.pos)
    tunnel = [p.pos for p in poles if p.structure == '터널']
    assert (start, end) == (tunnel[0], tunnel[-1])
    assert entry == max(p.pos for p in poles if p.pos < start)        # 갱구 바로 앞 전주
    assert exit_ == min(p.pos for p in poles if p.pos > end)


def test_apply_double_track_beam_and_remove_restores_output():
    runner = _run(DOUBLE)
    before = _csv(runner)
    positions = [pos for pos, *_ in find_tunnel_portals(runner)]
    gauges = {(t, pos): _pole(runner, t, pos).gauge for t in (MAIN, SUB) for pos in positions}
    added, notes = apply_tunnel_beams(runner, alignment_for)
    _rebuild(runner)
    assert len(added) == 2 and not notes
    assert tunnel_beam_positions(runner) == set(positions)
    for pos in positions:
        for track in (MAIN, SUB):                      # 상선도 같은 빔
            assert _pole(runner, track, pos).support == 'beam'
    portals = {p.pos: p for p in runner.station_portals}
    assert sorted(portals) == positions
    for portal in portals.values():
        assert sorted(portal.rails) == [0, 1] and portal.beams and not portal.problems
    assert not runner.pole_errors and not runner.wire_errors and not runner.assembly_errors
    # 다시 적용해도 그대로
    assert apply_tunnel_beams(runner, alignment_for) == ([], [])

    assert remove_tunnel_beams(runner, alignment_for) == 2
    _rebuild(runner)
    assert not runner.station_portals and not runner.tunnel_beams
    for (track, pos), gauge in gauges.items():
        pole = _pole(runner, track, pos)
        assert pole.support == 'mast' and pole.gauge == gauge
    assert _csv(runner) == before                      # 해제하면 BVE CSV 가 적용 전과 같다


def test_single_track_beam():
    runner = _run(SINGLE)
    added, notes = apply_tunnel_beams(runner, alignment_for)
    _rebuild(runner)
    assert len(added) == 2 and not notes
    for portal in runner.station_portals:
        assert portal.rails == {0: 0.0}
        assert [c.x for c in portal.columns] == pytest.approx([-3.5, 3.5])
        assert len(portal.beams) == 1


def test_skip_inside_station_and_partial_remove():
    runner = _run(SINGLE)
    entry, exit_ = [pos for pos, *_ in find_tunnel_portals(runner)]
    station_ranges(runner).append(StationRange(entry - 10, entry + 10, positions=[entry]))
    added, notes = apply_tunnel_beams(runner, alignment_for)
    assert [r.positions for r in added] == [[exit_]]
    assert len(notes) == 1 and '정거장 범위 안' in notes[0]
    station_ranges(runner).clear()
    assert remove_tunnel_beams(runner, alignment_for, entry - 1, entry + 1) == 0
    assert remove_tunnel_beams(runner, alignment_for, exit_ - 1, exit_ + 1) == 1
    assert _pole(runner, MAIN, exit_).support == 'mast'


def test_outputs_separate_from_stations(tmp_path):
    from core.quantities import bill_of_quantities
    runner = _run(DOUBLE)
    apply_tunnel_beams(runner, alignment_for)
    _rebuild(runner)
    bundles = station_bundles(runner)
    assert len(bundles) == 1
    name, rng, portals, tracks = bundles[0]
    assert name == TUNNEL_BUNDLE and rng.kind == 'tunnel' and len(portals) == 2 and tracks == {}
    info = write_station_bundles(runner, str(tmp_path), 'station_objects.txt', str(tmp_path / 'mesh'))
    assert info['files'] == [f'{TUNNEL_BUNDLE}.txt'] and not info['problems']
    text = (tmp_path / f'{TUNNEL_BUNDLE}.txt').read_text(encoding='utf-8')
    assert text.startswith(',;터널 갱구 빔') and '.freeobj' in text.lower()
    rows = [r for r in bill_of_quantities(runner) if r.track == '터널 갱구 빔']
    beams = sum(len(p.beams) for p in portals)
    columns = sum(len(p.columns) for p in portals)
    assert {r.category for r in rows} == {'정거장'}
    assert sum(r.count for r in rows) == beams + columns
    assert not any(r.track.startswith('정거장') for r in bill_of_quantities(runner))


def test_tunnel_drawing(tmp_path):
    pytest.importorskip('ezdxf')
    from core.drawing.export import export_drawings
    from core.drawing.settings import DrawingSettings
    runner = _run(SINGLE)
    apply_tunnel_beams(runner, alignment_for)
    _rebuild(runner)
    files = export_drawings(runner, str(tmp_path), DrawingSettings())
    assert any(os.path.basename(f) == '터널갱구빔단면도.dxf' for f in files)
    assert not any('정거장단면도' in f for f in files)


def test_headless_option(tmp_path):
    cfg = headless.load_config(SINGLE)
    cfg['tunnel_portal_beam'] = True
    summary = headless.run(cfg, str(tmp_path))
    assert summary['stations']['tunnel_notes'][0] == '갱구 빔 2개'
    assert summary['stations']['files'] == [f'{TUNNEL_BUNDLE}.txt']
    assert (tmp_path / 'stations' / f'{TUNNEL_BUNDLE}.txt').exists()
