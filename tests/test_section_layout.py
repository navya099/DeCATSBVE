"""자동 배치 구간 위치 지정 (core.section_layout, AutoRunner.plan_fixed_sections) 테스트

실행 설정에 에어조인트·에어섹션 위치(중앙 측점)를 넣으면 그 구간 전주를 먼저 고정하고 나머지를 채운다.
구간 안 경간: 측점별 최대 경간(기본) / 경간 하나 / 전주 측점 전부.
"""
import contextlib
import io
import os

import pytest

from core import section_edit, section_layout
from tools import headless

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES = os.path.join(ROOT, 'tests', 'regression_cases')


def run(sections, case='synthetic_single_250', **extra):
    cfg = headless.load_config(os.path.join(CASES, case, 'case.json'))
    cfg.update(sections=sections, **extra)
    runner = headless.build_runner(cfg)
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    return runner


def _found(runner, track='main'):
    return {(inst.kind.id, inst.poles[0].pos): [p.pos for p in inst.poles]
            for inst in section_edit.find_sections(runner, track) if inst.kind is not None
            and inst.kind.category != 'flowstop'}


def _spans(positions):
    return [round(b - a, 6) for a, b in zip(positions, positions[1:])]


def test_normalize_defaults_and_errors():
    entries = section_layout.normalize([{'pos': '700'}, {'kind': 'airsection_single', 'pos': 300, 'span': 50}])
    assert [(e['kind'], e['pos'], e['span']) for e in entries] == [('airsection_single', 300, 50),
                                                                    ('airjoint_2span', 700, None)]   # 측점 순
    assert section_layout.normalize([{'pos': 1}], 'double_pole')[0]['kind'] == 'airjoint_2span_double_pole'
    assert section_layout.normalize([{'positions': [1, 2, 3, 4, 5]}])[0]['pos'] == 3
    for bad in ([{'kind': 'flowstop', 'pos': 1}], [{'positions': [1, 2, 3]}], [{'positions': [1, 3, 2, 4, 5]}],
                [{}], [{'pos': 'abc'}], [{'pos': 1, 'span': -5}], ['700']):
        with pytest.raises(ValueError, match='구간 위치'):
            section_layout.normalize(bad)


def test_section_positions_modes():
    flat = (250, [], {'bridge': [], 'tunnel': []})                                   # 직선·토공만
    odd = section_layout.section_positions({'pos': 1000, 'span': 50}, 5, *flat)
    assert odd == [900, 950, 1000, 1050, 1100]                                        # 중앙주(3호주) = 1000
    even = section_layout.section_positions({'pos': 1000, 'span': 40}, 8, *flat)
    assert even[3] + even[4] == 2000 and set(_spans(even)) == {40}                   # 가운데 경간의 중점 = 1000
    straight = section_layout.section_positions({'pos': 1000}, 5, *flat)             # 직선 최대 경간 (250급 60)
    assert straight == [880, 940, 1000, 1060, 1120]
    even_max = section_layout.section_positions({'pos': 1000}, 8, *flat)
    assert even_max[3] + even_max[4] == 2000 and set(_spans(even_max)) == {60}
    assert section_layout.section_positions({'positions': [1, 2, 3, 5, 8]}, 5, *flat) == [1, 2, 3, 5, 8]


@pytest.mark.parametrize('entry,kind', [({'pos': 700}, 'airjoint_2span'),
                                        ({'kind': 'airsection_single', 'pos': 1300, 'span': 50}, 'airsection_single'),
                                        ({'kind': 'airsection_double', 'pos': 2000}, 'airsection_double'),
                                        ({'positions': [2600, 2650, 2700, 2750, 2800]}, 'airjoint_2span'),
                                        ({'kind': 'airjoint_2span_double_pole', 'pos': 2600},
                                         'airjoint_2span_double_pole')])
def test_runner_places_section_at_given_position(entry, kind):
    runner = run([entry])
    found = _found(runner)
    assert len(found) == 1, found                                                     # 1600m 자동 에어조인트 없음
    (got_kind, _), positions = next(iter(found.items()))
    assert got_kind == kind
    n = len(positions)
    center = positions[n // 2] if n % 2 else (positions[n // 2 - 1] + positions[n // 2]) / 2
    assert center == (entry.get('pos') or 2700)
    if entry.get('span'):
        assert set(_spans(positions)) == {entry['span']}
    if entry.get('positions'):
        assert positions == entry['positions']
    assert not runner.pole_errors and not runner.wire_errors


def test_no_sections_keeps_auto_airjoints():
    found = _found(run([]))
    assert found and all(kind == 'airjoint_2span' for kind, _ in found)


def test_section_drops_tunnel_portal_pole():
    """터널 갱구 고정 전주(1805m)와 겹치는 구간은 구간 전주가 우선 — 갱구 고정 전주를 빼고 알림"""
    runner = run([{'pos': 1800, 'span': 40}])
    positions = next(iter(_found(runner).values()))
    assert positions == [1720, 1760, 1800, 1840, 1880]
    assert all(a != 1805 for a, _ in runner.tunnel_pole_ranges)
    poles = [p.pos for p in runner.poledata['main']]
    assert 1805 not in poles and not runner.pole_errors and not runner.wire_errors


def test_plan_problems():
    with pytest.raises(ValueError, match='배치 범위'):
        run([{'pos': 2950}])
    with pytest.raises(ValueError, match='겹칩니다'):
        run([{'pos': 700}, {'pos': 760}])
    with pytest.raises(ValueError, match='경간표'):
        run([{'pos': 700, 'span': 90}])


def test_double_track_both_tracks():
    runner = run([{'pos': 600, 'span': 40}], case='synthetic_double_rail_150')
    for track in ('main', 'sub'):
        assert list(_found(runner, track).values()) == [[520, 560, 600, 640, 680]], track
    assert not runner.pole_errors
