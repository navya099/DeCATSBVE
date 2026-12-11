"""복선 터널 에어조인트 지지물 — 가운데가 아니라 터널 측면 (core/pole/pole_side.py). 단선은 그대로"""
import contextlib
import io
import os

import core.section_edit as se
from bve.bvecsv import BVECSV
from core.model_rebuilder import alignment_for, rebuild
from core.pole.pole_side import pole_direction, tunnel_wire_side
from core.tracks import MAIN, SUB, rail_index, track_keys
from enums.section_type import SectionType
from tools import headless

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROUTE = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_route')
TUNNEL = (1800, 2300)


def _run(speed, mode):
    cfg = {'coord': os.path.join(ROUTE, 'bve_coordinates.txt'), 'curve': os.path.join(ROUTE, 'curve_info.txt'),
           'pitch': os.path.join(ROUTE, 'pitch_info.txt'), 'structure': os.path.join(ROUTE, 'structure.xlsx'),
           'speed': speed, 'mode': mode, 'main_direction': 'L', 'tunnel_direction': 'L', 'track_distance': 4.8,
           'start': 0, 'end': 3000}
    runner = headless.build_runner(cfg)
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    return runner


def _rebuild(runner):
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)


def _feeder_x(pole):
    return next(e.offset[0] for e in pole.equipments if e.type == '급전선설비')


def _add_airjoint_in_tunnel(runner, track):
    poles = runner.poledata[track]
    start = next(p for p in poles if p.pos > TUNNEL[0] + 100 and p.section is None)
    se.apply_add(runner, se.plan_add(runner, track, start.pos, 'airjoint_2span'), alignment_for)
    _rebuild(runner)
    return [p for p in runner.poledata[track] if SectionType.parse(p.section) is not None
            and TUNNEL[0] <= p.pos <= TUNNEL[1]]


def test_rule():
    aj = SectionType.AJ_MIDDLE
    assert pole_direction(-1, 1, '터널', aj, double=True) == -1      # 복선 에어조인트: 트랙 방향(측면)
    assert pole_direction(-1, 1, '터널', None, double=True) == 1     # 일반개소: 가운데
    assert pole_direction(-1, 1, '터널', aj, double=False) == 1      # 단선: 그대로
    assert pole_direction(-1, 1, '토공', aj, double=True) == -1


def test_double_track_tunnel_airjoint_on_side_wall():
    runner = _run(350, 'double')
    for track in (MAIN, SUB):
        wall = runner.track_direction[track]
        normal = [p for p in runner.poledata[track] if p.structure == '터널' and p.section is None]
        assert all(p.side == -wall for p in normal)
        feeder_wall = {round(_feeder_x(p) * wall, 3) > 0 for p in normal}
        aj = _add_airjoint_in_tunnel(runner, track)
        assert len(aj) == 5
        for p in aj:
            assert p.side == wall and p.side_wall and p.gauge * wall > 0
            assert tunnel_wire_side(p) == wall
            assert _feeder_x(p) * wall > 0                             # 급전선설비는 평소처럼 측면
        assert feeder_wall == {True}
    assert not runner.pole_errors and not runner.wire_errors
    for track in track_keys(runner):
        saver = BVECSV(runner.poledata[track], runner.wire_data[track], track_index=rail_index(runner, track))
        with contextlib.redirect_stdout(io.StringIO()):
            saver.create_pole_csv(), saver.create_wire_csv()
        assert not saver.errors


def test_remove_returns_to_center():
    runner = _run(350, 'double')
    aj = _add_airjoint_in_tunnel(runner, MAIN)
    inst = next(i for i in se.find_sections(runner, MAIN) if any(p is aj[0] for p in i.poles))
    se.remove(runner, inst, alignment_for)
    _rebuild(runner)
    for p in aj:
        if p.structure == '터널':
            assert p.side == runner.tunnel_direction[MAIN] and not p.side_wall


def test_single_track_tunnel_airjoint_unchanged():
    runner = _run(250, 'single')
    aj = _add_airjoint_in_tunnel(runner, MAIN)
    assert all(p.side == runner.tunnel_direction[MAIN] and not p.side_wall for p in aj)
    assert all(_feeder_x(p) * p.side < 0 for p in aj)
