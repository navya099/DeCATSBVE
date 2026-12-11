"""복선 터널 일반개소: 선로 사이 가운데 하수강 하나에 두 브래킷 (core/pole/tunnel_shared_hanger.py).
옮긴 전차선 편위가 tunnel_poles.shared_hanger.max_stagger(150·250급 0.3m) 이내일 때만 합치고, 넘으면 선로마다 하수강"""
import contextlib
import io
import os

import pytest

from bve.bvecsv import BVECSV
from core.model_rebuilder import rebuild
from core.pole.pole_edit import regenerate
from core.model_rebuilder import alignment_for
from core.tracks import MAIN, SUB, rail_index, track_keys
from dataset.dataset_getter import DatasetGetter
from tools import headless

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROUTE = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_route')


def run(speed, track_distance):
    cfg = {'coord': os.path.join(ROUTE, 'bve_coordinates.txt'), 'curve': os.path.join(ROUTE, 'curve_info.txt'),
           'pitch': os.path.join(ROUTE, 'pitch_info.txt'), 'structure': os.path.join(ROUTE, 'structure.xlsx'),
           'speed': speed, 'mode': 'double', 'main_direction': 'L', 'tunnel_direction': 'L',
           'track_distance': track_distance, 'start': 0, 'end': 3000}
    runner = headless.build_runner(cfg)
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    return runner


def _rebuild(runner):
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)


def tunnel_pairs(runner):
    subs = {p.pos: p for p in runner.poledata[SUB]}
    return [(m, subs[m.pos]) for m in runner.poledata[MAIN]
            if m.structure == '터널' and m.section is None and m.pos in subs]


def csv_lines(runner):
    out = []
    for track in track_keys(runner):
        saver = BVECSV(runner.poledata[track], runner.wire_data[track], track_index=rail_index(runner, track))
        with contextlib.redirect_stdout(io.StringIO()):
            saver.create_pole_csv()
            out += saver.lines
            saver.create_wire_csv()
            out += saver.lines
        assert not saver.errors
    return out


@pytest.mark.parametrize('speed,distance,shift', [(150, 4.5, 0.1), (250, 4.3, 0.0)])
def test_one_center_hanger_within_stagger_limit(speed, distance, shift):
    runner = run(speed, distance)
    pairs = tunnel_pairs(runner)
    assert pairs
    for main, sub in pairs:
        assert sub.mast is None and sub.removed_mast is not None                 # 하수강은 본선 전주에만
        assert main.mast.offset[0] == pytest.approx(distance / 2)                # 선로 사이 가운데
        assert main.hanger_shift == pytest.approx(shift) and sub.hanger_shift == pytest.approx(-shift)
        for pole in (main, sub):
            bracket = pole.brackets[0]
            assert bracket.offset[0] == pytest.approx(pole.hanger_shift)
            assert abs(bracket.stagger) <= 0.3 + 1e-9
            assert all(f.offset[0] == pytest.approx(bracket.stagger) for f in bracket.fittings)
        assert any(e.type == '급전선설비' for e in sub.equipments)              # 상선 급전선설비는 그대로
    assert not runner.pole_errors and not runner.wire_errors
    csv_lines(runner)


def test_over_limit_keeps_hanger_per_track():
    runner = run(150, 4.8)          # 곡선 편위 -0.2 → 상선 -0.45 > 0.3
    for main, sub in tunnel_pairs(runner):
        assert main.mast is not None and sub.mast is not None
        assert main.hanger_shift == sub.hanger_shift == 0
        assert main.mast.offset[0] == main.gauge


def test_350_unchanged():
    runner = run(350, 4.3)
    for track in (MAIN, SUB):
        for pole in runner.poledata[track]:
            assert pole.mast is not None or pole.structure != '터널' or pole.section is not None
            assert pole.hanger_shift == 0


def test_rebuild_is_idempotent_and_regenerate_resets():
    runner = run(150, 4.5)
    before = csv_lines(runner)
    _rebuild(runner)
    _rebuild(runner)
    assert csv_lines(runner) == before
    main, sub = tunnel_pairs(runner)[0]
    regenerate(runner, sub, alignment_for(runner, SUB))       # 자동 구성으로 되돌리기 → 다시 합쳐짐
    assert sub.hanger_shift == 0 and sub.mast is not None
    _rebuild(runner)
    assert sub.mast is None and sub.hanger_shift == pytest.approx(-0.1)
    assert csv_lines(runner) == before


def test_dataset_shared_hanger():
    assert DatasetGetter({}).get_tunnel_poles()['shared_hanger_max_stagger'] is None
    assert DatasetGetter({'tunnel_poles': {'shared_hanger': {'max_stagger': 0.25}}}) \
        .get_tunnel_poles()['shared_hanger_max_stagger'] == 0.25
    for bad in ({'max_stagger': 0}, {'max_stagger': True}, 1):
        with pytest.raises(ValueError):
            DatasetGetter({'tunnel_poles': {'shared_hanger': bad}}).get_tunnel_poles()
    runner = run(150, 4.5)
    runner.dataprocessor.dataset['tunnel_poles']['shared_hanger'] = {'max_stagger': 0.25}   # 0.2+0.1 > 0.25 → 분리
    _rebuild(runner)
    assert all(sub.mast is not None for _, sub in tunnel_pairs(runner))
