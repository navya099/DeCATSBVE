"""터널 전주 배치 — 갱구 안쪽 고정 전주 (모든 급) + 350급 복선 터널 엇갈림 (utils/comom_util.py, core/runner.py)"""
import contextlib
import io
import json
import os

import pytest

from core.tracks import MAIN, SUB
from dataset.dataset_getter import DatasetGetter
from tools import headless
from utils.comom_util import (distribute_pole_spacing_flexible, get_max_span_between, shift_airjoints,
                              shift_positions, tunnel_pole_ranges)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROUTE = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_route')
STRAIGHT = {'bridge': [], 'tunnel': [('T1', 1000.4, 1503.2)]}


def test_ranges_portal_inside_and_skips():
    assert tunnel_pole_ranges(STRAIGHT, 0, 3000, 5) == [(1006, 1498)]
    # 범위에 걸친 터널·갱구가 범위 끝 5m 안이면 고정하지 않음
    assert tunnel_pole_ranges(STRAIGHT, 1200, 3000, 5) == []
    assert tunnel_pole_ranges(STRAIGHT, 0, 1505, 5) == []
    # 짧은 터널: 10m 미만은 고정 없음, 고정 전주 사이가 10m 미만이면 가운데 1개
    short = {'bridge': [], 'tunnel': [('a', 100, 108), ('b', 500, 518)]}
    assert tunnel_pole_ranges(short, 0, 3000, 5) == [(509, 509)]
    # 간격 20m 미만 터널은 한 터널로
    close = {'bridge': [], 'tunnel': [('a', 100, 300), ('b', 310, 600)]}
    assert tunnel_pole_ranges(close, 0, 3000, 5) == [(105, 595)]


@pytest.mark.parametrize('speed', [150, 250, 350])
def test_layout_hits_fixed_poles_within_max_span(speed):
    ranges = tunnel_pole_ranges(STRAIGHT, 0, 3000, 5)
    positions = distribute_pole_spacing_flexible(0, 3000, [], STRAIGHT, speed, fixed_ranges=ranges)
    assert positions[0] == 0 and 1006 in positions and 1498 in positions
    assert all(isinstance(p, int) for p in positions)
    for a, b in zip(positions, positions[1:]):
        assert 10 <= b - a <= get_max_span_between(a, b, speed, [], STRAIGHT)
    assert 3000 - positions[-1] < get_max_span_between(positions[-1], 3000, speed, [], STRAIGHT)


def test_no_fixed_ranges_keeps_greedy_layout():
    assert distribute_pole_spacing_flexible(0, 3000, [], STRAIGHT, 250) == \
        distribute_pole_spacing_flexible(0, 3000, [], STRAIGHT, 250, fixed_ranges=[])


def test_stagger_margin_keeps_shifted_tracks_within_max_span():
    ranges = tunnel_pole_ranges(STRAIGHT, 0, 3000, 5)
    ref = distribute_pole_spacing_flexible(0, 3000, [], STRAIGHT, 350, fixed_ranges=ranges,
                                           stagger_lead=5, stagger_trail=5)
    for offset in (-5, 5):
        track = shift_positions(ref, ranges, offset)
        assert track == sorted(track)
        for a, b in zip(track, track[1:]):
            assert b - a <= get_max_span_between(a, b, 350, [], STRAIGHT), (offset, a, b)
    main, sub = shift_positions(ref, ranges, -5), shift_positions(ref, ranges, 5)
    assert 1001 in main and 1011 in sub and 1493 in main and 1503 in sub      # 고정 전주도 ±5
    assert [p for p in main if p < 1000] == [p for p in sub if p < 1000]      # 터널 밖은 같은 측점


def test_airjoint_follows_shifted_poles():
    ref = [950, 1000, 1050, 1100]
    sub = shift_positions(ref, [(1000, 1100)], 5)
    assert sub == [950, 1005, 1055, 1105]
    assert shift_airjoints([(950, 'a'), (1050, 'b')], ref, sub) == [(950, 'a'), (1055, 'b')]


def test_dataset_tunnel_poles_defaults_and_validation():
    for speed in (150, 250):
        with open(os.path.join(ROOT, 'config', f'railway_{speed}.JSON'), encoding='utf-8') as f:
            assert DatasetGetter(json.load(f)).get_tunnel_poles() == {'portal_distance': 5.0, 'stagger': {},
                                                                'shared_hanger_max_stagger': 0.3}
    with open(os.path.join(ROOT, 'config', 'railway_350.JSON'), encoding='utf-8') as f:
        assert DatasetGetter(json.load(f)).get_tunnel_poles()['stagger'] == {'main': -5, 'sub': 5}
    for bad in ({'stagger': {'sub': 2.5}}, {'stagger': {'sub': 6}}, {'portal_distance': -1}, {'stagger': [5]}):
        with pytest.raises(ValueError):
            DatasetGetter({'tunnel_poles': bad}).get_tunnel_poles()


def _run(speed, mode='double'):
    cfg = {'coord': os.path.join(ROUTE, 'bve_coordinates.txt'), 'curve': os.path.join(ROUTE, 'curve_info.txt'),
           'pitch': os.path.join(ROUTE, 'pitch_info.txt'), 'structure': os.path.join(ROUTE, 'structure.xlsx'),
           'speed': speed, 'mode': mode, 'main_direction': 'L', 'track_distance': 4.8, 'start': 0, 'end': 3000}
    runner = headless.build_runner(cfg)
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    return runner


def _tunnel_poles(runner, track):
    return [p.pos for p in runner.poledata[track] if p.structure == '터널']


def test_350_double_track_tunnel_poles_staggered():
    runner = _run(350)
    (a, b), = runner.tunnel_pole_ranges
    s, e = next((s, e) for _n, s, e in runner.structure_list['tunnel'])
    assert (a, b) == (s + 5, e - 5)
    main, sub = _tunnel_poles(runner, MAIN), _tunnel_poles(runner, SUB)
    assert main[0] == s and sub[0] == s + 10                  # 본선(하선) -5, 상선 +5
    assert [q - p for p, q in zip(main, sub)] == [10] * len(main)
    assert runner.pole_positions == shift_positions(runner.positions_by_track[MAIN], [(a - 5, b - 5)], 5)
    for track in (MAIN, SUB):
        pos = runner.positions_by_track[track]
        for p, q in zip(pos, pos[1:]):
            assert q - p <= get_max_span_between(p, q, 350, runner.curvelist, runner.structure_list)
    assert not runner.pole_errors and not runner.wire_errors


@pytest.mark.parametrize('speed', [150, 250])
def test_other_grades_fixed_but_not_staggered(speed):
    runner = _run(speed)
    (a, b), = runner.tunnel_pole_ranges
    assert runner.positions_by_track[MAIN] == runner.positions_by_track[SUB] == runner.pole_positions
    assert a in runner.pole_positions and b in runner.pole_positions
