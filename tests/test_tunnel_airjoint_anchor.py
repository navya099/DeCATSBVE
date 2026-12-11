"""복선 터널 에어조인트 1·5호주 인류(장력장치)를 터널 측면에 (core/airjoint/tunnel_anchor.py). 브래킷은 가운데 그대로,
단선은 그대로"""
import contextlib
import io
import os

import core.section_edit as se
from bve.bvecsv import BVECSV
from core.airjoint.tunnel_anchor import TUNNEL_ANCHOR_SPEC
from core.model_rebuilder import alignment_for, rebuild
from core.tracks import MAIN, SUB, rail_index, track_keys
from core.wire.section_wire_base import anchor_gauge
from enums.section_type import SectionType, section_role
from tools import headless

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROUTE = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_route')
TUNNEL = (1800, 2300)
ENDS = (SectionType.AJ_START, SectionType.AJ_END)


def run(speed, mode, idxlib=None):
    cfg = {'coord': os.path.join(ROUTE, 'bve_coordinates.txt'), 'curve': os.path.join(ROUTE, 'curve_info.txt'),
           'pitch': os.path.join(ROUTE, 'pitch_info.txt'), 'structure': os.path.join(ROUTE, 'structure.xlsx'),
           'speed': speed, 'mode': mode, 'main_direction': 'L', 'tunnel_direction': 'L', 'track_distance': 4.8,
           'start': 0, 'end': 3000}
    if idxlib:
        cfg['idxlib'] = idxlib
    runner = headless.build_runner(cfg)
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    return runner


def _rebuild(runner):
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)


def add_airjoint_in_tunnel(runner, track):
    """터널 안 일반개소 전주부터 에어조인트(5개) 추가 → rebuild. 반환: 구간 전주"""
    start = next(p for p in runner.poledata[track] if p.pos > TUNNEL[0] + 100 and p.section is None)
    se.apply_add(runner, se.plan_add(runner, track, start.pos, 'airjoint_2span'), alignment_for)
    _rebuild(runner)
    i = next(k for k, p in enumerate(runner.poledata[track]) if p.pos == start.pos)
    return runner.poledata[track][i:i + 5]


def _anchors(pole):
    return [e for e in pole.equipments if e.type == '장력장치']


def test_double_track_tunnel_anchor_on_side_wall():
    runner = run(350, 'double')
    for track in (MAIN, SUB):
        aj = add_airjoint_in_tunnel(runner, track)
        assert [section_role(p.section) for p in aj][0] == SectionType.AJ_START
        for p in aj:
            assert p.side == runner.tunnel_direction[track]                 # 전주·브래킷은 가운데 그대로
            if section_role(p.section) in ENDS:
                (anchor,) = _anchors(p)
                assert anchor.offset[0] == -p.gauge and anchor.spec == TUNNEL_ANCHOR_SPEC
                assert anchor_gauge(p) == -p.gauge                           # 무효선 끝도 측면
                assert anchor.offset[0] * runner.track_direction[track] > 0  # 트랙 바깥쪽 = 측면
            else:
                assert not _anchors(p) and p.anchor_gauge is None
    assert not runner.pole_errors and not runner.wire_errors
    for track in track_keys(runner):
        saver = BVECSV(runner.poledata[track], runner.wire_data[track], track_index=rail_index(runner, track))
        with contextlib.redirect_stdout(io.StringIO()):
            saver.create_pole_csv(), saver.create_wire_csv()
        assert not saver.errors


def test_rebuild_keeps_one_anchor_and_remove_clears():
    runner = run(350, 'double')
    aj = add_airjoint_in_tunnel(runner, MAIN)
    _rebuild(runner)
    assert len(_anchors(aj[0])) == 1 and len(_anchors(aj[-1])) == 1
    inst = next(i for i in se.find_sections(runner, MAIN) if any(p is aj[0] for p in i.poles))
    se.remove(runner, inst, alignment_for)
    _rebuild(runner)
    for p in aj:
        assert not _anchors(p) and p.anchor_gauge is None


def test_single_track_tunnel_anchor_unchanged():
    runner = run(250, 'single')
    aj = add_airjoint_in_tunnel(runner, MAIN)
    for p in aj:
        if section_role(p.section) in ENDS and p.structure == '터널':
            (anchor,) = _anchors(p)
            assert anchor.offset[0] == p.gauge and anchor.spec != TUNNEL_ANCHOR_SPEC and p.anchor_gauge is None
