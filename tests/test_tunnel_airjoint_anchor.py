"""터널 에어조인트 1·5호주 인류(장력장치) (core/airjoint/tunnel_anchor.py): 복선은 터널 측면에 (브래킷은 가운데 그대로),
150·250급은 단선·복선 모두 브래킷 전주에서 에어조인트 바깥쪽으로 5m"""
import contextlib
import io
import os

import pytest

import core.section_edit as se
from bve.bvecsv import BVECSV
from core.airjoint.tunnel_anchor import TUNNEL_ANCHOR_SPEC
from core.model_rebuilder import alignment_for, rebuild
from core.tracks import MAIN, SUB, rail_index, track_keys
from core.wire.section_wire_base import anchor_gauge
from dataset.dataset_getter import DatasetGetter
from enums.component_role import ComponentRole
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


def _hangers(pole):
    return [e for e in pole.equipments if e.type == '인류하수강']


def test_double_track_tunnel_anchor_on_side_wall():
    runner = run(350, 'double')
    for track in (MAIN, SUB):
        aj = add_airjoint_in_tunnel(runner, track)
        assert [section_role(p.section) for p in aj][0] == SectionType.AJ_START
        for p in aj:
            assert p.side == runner.tunnel_direction[track]                 # 전주·브래킷은 가운데 그대로
            if section_role(p.section) in ENDS:
                (anchor,) = _anchors(p)
                x = 1.0 * runner.track_direction[track]                      # 측면 쪽으로 선로중심에서 1m
                assert anchor.offset[0] == x and anchor.spec == TUNNEL_ANCHOR_SPEC
                assert anchor_gauge(p) == x                                  # 무효선 끝도 그 자리
                (hanger,) = _hangers(p)                                      # 공중에 뜨지 않게 하수강
                assert hanger.offset[0] == x and hanger.index == p.mast.index == 798
                assert hanger.role == ComponentRole.HANGER and hanger.rotation == p.mast.rotation  # 350급: 전주 방향
            else:
                assert not _anchors(p) and not _hangers(p) and p.anchor_gauge is None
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
    assert [len(_anchors(aj[0])), len(_hangers(aj[0])), len(_anchors(aj[-1])), len(_hangers(aj[-1]))] == [1] * 4
    inst = next(i for i in se.find_sections(runner, MAIN) if any(p is aj[0] for p in i.poles))
    se.remove(runner, inst, alignment_for)
    _rebuild(runner)
    for p in aj:
        assert not _anchors(p) and not _hangers(p) and p.anchor_gauge is None


def test_dataset_offset_and_hanger():
    runner = run(350, 'double')
    runner.dataprocessor.dataset['airjoint']['tunnel_anchor'] = {'offset': 1.5, 'hanger': 1400}
    aj = add_airjoint_in_tunnel(runner, MAIN)
    assert _anchors(aj[0])[0].offset[0] == -1.5 and _hangers(aj[0])[0].index == 1400
    for bad in ({'offset': 0}, {'hanger': 1.5}, {'hanger_rotation': 'x'}, {'along': -5}, {'along': 2.5}):
        runner.dataprocessor.dataset['airjoint']['tunnel_anchor'] = bad
        with pytest.raises(ValueError):
            runner.dataprocessor.get_tunnel_airjoint_anchor()
    assert DatasetGetter({}).get_tunnel_airjoint_anchor() == {'offset': 1.0, 'along': 0, 'hanger': None,
                                                                    'hanger_rotation': 'mast'}
    assert DatasetGetter({'mast': {'index': {'일반개소': {'터널': 5}}}}).get_tunnel_airjoint_anchor()['hanger'] == 5


@pytest.mark.parametrize('speed', [150, 250])
def test_150_250_use_drawing_hanger_turned_with_anchor(speed):
    """150·250급: KR DR E-03210-22 터널용 하수강 지지금구 메시(1127)를 장력장치와 같은 회전으로"""
    runner = run(speed, 'double')
    aj = add_airjoint_in_tunnel(runner, MAIN)
    for p in (aj[0], aj[-1]):
        (hanger,), (anchor,) = _hangers(p), _anchors(p)
        assert hanger.index == 1127 and hanger.rotation == anchor.rotation and hanger.offset == anchor.offset
    assert abs(_anchors(aj[0])[0].rotation) < 90 and abs(_anchors(aj[-1])[0].rotation - 180) < 90  # 앞으로 / 뒤로


def test_anchor_hanger_mesh_matches_tension_device():
    """메시: 하수강이 장력장치 밸런서 금구(원점) 높이를 덮고, 매달기 봉이 장력장치 행거 고리에 닿음"""
    from core.parts.mesh import read_vertices
    base = os.path.join(ROOT, 'assets', 'preview', '전철전력', '공통')
    hanger = read_vertices(os.path.join(base, '하수강', '터널인류하수강.csv'))
    device = read_vertices(os.path.join(base, '장력장치', '스프링식자동장력조절장치.csv'))
    mount = [v for v in device if abs(v[2]) < 0.3]
    assert min(v[1] for v in hanger) <= min(v[1] for v in mount) and max(v[1] for v in hanger) >= max(v[1] for v in mount)
    lug = [v for v in device if 1.3 < v[2] < 1.5]
    rod = [v for v in hanger if 1.3 < v[2] < 1.5]
    assert min(v[1] for v in rod) == pytest.approx(max(v[1] for v in lug), abs=0.01)
    assert max(v[2] for v in hanger if v[2] < 0) < 0 and min(v[2] for v in hanger) < -0.8   # 경사재는 전선 반대쪽


def test_350_anchor_stays_at_pole_station():
    runner = run(350, 'double')
    aj = add_airjoint_in_tunnel(runner, MAIN)
    for p in (aj[0], aj[-1]):
        assert p.anchor_dpos == 0 and all(e.dpos == 0 for e in _anchors(p) + _hangers(p))


def test_single_track_350_tunnel_anchor_unchanged():
    runner = run(350, 'single')
    aj = add_airjoint_in_tunnel(runner, MAIN)
    for p in aj:
        if section_role(p.section) in ENDS and p.structure == '터널':
            (anchor,) = _anchors(p)
            assert anchor.offset[0] == p.gauge and anchor.spec != TUNNEL_ANCHOR_SPEC and p.anchor_gauge is None
            assert not _hangers(p) and anchor.dpos == 0


def _wire_stations(runner, track, pole):
    """그 전주에서 나가는 무효선 [(측점, 라벨)]"""
    poles = runner.poledata[track]
    wires = runner.wire_data[track][poles.index(pole)]
    return [(getattr(w, 'station', None), w.label) for w in wires.wires if '무효' in w.label]


@pytest.mark.parametrize('speed,mode', [(150, 'double'), (250, 'double'), (150, 'single'), (250, 'single')])
def test_150_250_anchor_5m_outside_airjoint(speed, mode):
    """150·250급: 인류점(장력장치·하수강)은 브래킷 전주에서 에어조인트 바깥쪽으로 5m (1호주 −5, 5호주 +5), 무효선도 그 측점"""
    runner = run(speed, mode)
    tracks = (MAIN, SUB) if mode == 'double' else (MAIN,)
    for track in tracks:
        aj = add_airjoint_in_tunnel(runner, track)
        for p, dpos in ((aj[0], -5.0), (aj[-1], 5.0)):
            assert p.anchor_dpos == dpos
            (anchor,), (hanger,) = _anchors(p), _hangers(p)
            assert anchor.dpos == hanger.dpos == dpos and hanger.index == 1127
            x = 1.0 * runner.track_direction[track] if mode == 'double' else p.gauge
            assert anchor.offset[0] == x
        assert abs(_anchors(aj[0])[0].rotation) < 90 and abs(_anchors(aj[-1])[0].rotation - 180) < 90
        # 1호주 무효선은 장력장치(전주 −5m) 근처에서 출발
        rising = [st for st, label in _wire_stations(runner, track, aj[0]) if st is not None]
        assert rising and all(aj[0].pos - 5 - 1 < st < aj[0].pos - 5 + 7 for st in rising)
        for p in aj[1:4]:
            assert p.anchor_dpos == 0 and not _anchors(p)
    assert not runner.pole_errors and not runner.wire_errors
    for track in tracks:
        saver = BVECSV(runner.poledata[track], runner.wire_data[track], track_index=rail_index(runner, track))
        with contextlib.redirect_stdout(io.StringIO()):
            saver.create_pole_csv()
            pole_lines = list(saver.lines)
            saver.create_wire_csv()
        assert not saver.errors
        aj0 = next(p for p in runner.poledata[track] if p.anchor_dpos < 0)
        assert any(line.startswith(f'{round(aj0.pos - 5.0, 6)},.freeobj') and ';1127;' in line for line in pole_lines)


def test_remove_airjoint_clears_anchor_dpos():
    runner = run(150, 'single')
    aj = add_airjoint_in_tunnel(runner, MAIN)
    inst = next(i for i in se.find_sections(runner, MAIN) if any(p is aj[0] for p in i.poles))
    se.remove(runner, inst, alignment_for)
    _rebuild(runner)
    for p in aj:
        assert p.anchor_dpos == 0 and not _anchors(p) and not _hangers(p)
