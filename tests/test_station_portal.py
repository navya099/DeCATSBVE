"""정거장 단면 구성 (기둥·빔) — python -m pytest tests"""
import contextlib
import io
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core.alignment.alignment import Alignment  # noqa: E402
from core.alignment.rail_alignment import RailAlignment  # noqa: E402
from core.station.portal import beam_type_for, compose_portal, rail_offset, rails_at  # noqa: E402
from dataset.dataset_getter import DatasetGetter  # noqa: E402
from enums.component_role import ComponentRole  # noqa: E402
from tools import headless  # noqa: E402

CASES = os.path.join(ROOT, 'tests', 'regression_cases')
SETTINGS = DatasetGetter({}).get_station_settings()   # 기본값 (데이터셋에 station 이 없을 때와 같음)


def test_default_settings():
    assert SETTINGS['gauge'] == 3.5
    assert SETTINGS['mast'] == {'type': '강관주', 'spec': 'P12', 'length': 9.0}
    assert SETTINGS['middle_pole_min_spacing'] == 6.0
    assert [b['type'] for b in SETTINGS['beam']] == ['트러스빔', '트러스라멘빔']


def test_standard_datasets_have_station():
    from dataset.dataset_manager import load_dataset
    hanger = {'트러스빔': 1318, '트러스라멘빔': 748, '강관빔': 1318,
              '포탈빔-A10D04': 1318, '포탈빔-A10D03': 1318}   # 포탈빔 하수강은 350급 4단계 전까지 트러스빔 것
    expected = {150: ({'I': 1250, 'O': 1251}, hanger), 250: ({'I': 645, 'O': 646}, hanger),
                350: ({'I': 645, 'O': 646}, hanger)}
    for speed in (150, 250, 350):
        s = DatasetGetter(load_dataset(speed, False, None, None)).get_station_settings()
        assert {k: s[k] for k in ('gauge', 'mast', 'middle_pole_min_spacing', 'beam', 'bracket_gauge')} == \
            {k: SETTINGS[k] for k in ('gauge', 'mast', 'middle_pole_min_spacing', 'beam', 'bracket_gauge')}
        assert (s['bracket'], s['hanger']) == expected[speed]


def test_overrides_and_validation():
    g = DatasetGetter({'station': {'gauge': 3.0}})
    g.station_overrides = {'gauge': 4.0, 'mast': {'length': 10}, 'middle_pole_min_spacing': 7}
    s = g.get_station_settings()
    assert s['gauge'] == 4.0 and s['mast']['length'] == 10.0 and s['mast']['spec'] == 'P12'
    assert s['middle_pole_min_spacing'] == 7.0
    with pytest.raises(ValueError):
        DatasetGetter({'station': {'gauge': 0}}).get_station_settings()
    # 하수강 인덱스 하나(구버전 형식)면 모든 빔 형식에 같은 하수강, 빔 형식이 빠지면 오류
    assert DatasetGetter({'station': {'hanger': 652}}).get_station_settings()['hanger'] == \
        {'트러스빔': 652, '트러스라멘빔': 652, '강관빔': 652, '포탈빔-A10D04': 652, '포탈빔-A10D03': 652}
    with pytest.raises(ValueError):
        DatasetGetter({'station': {'hanger': {'트러스빔': 1318}}}).get_station_settings()
    with pytest.raises(ValueError):
        DatasetGetter({'station': {'beam': [{'type': 'a', 'max_length': 30}, {'type': 'b', 'max_length': 20}]}}) \
            .get_station_settings()


def test_beam_type_table():
    table = SETTINGS['beam']
    assert beam_type_for(14.0, table) == '트러스빔'
    assert beam_type_for(18.0, table) == '트러스빔'
    assert beam_type_for(19.0, table) == '트러스라멘빔'               # 하수강: 18m 초과 → 라멘
    assert beam_type_for(19.0, table, hanger=False) == '트러스빔'      # 하수강 없으면 22m 까지 트러스
    assert beam_type_for(22.5, table, hanger=False) == '트러스라멘빔'
    assert beam_type_for(38.0, table) == '트러스라멘빔'
    assert beam_type_for(38.5, table) is None


def test_two_rails_one_beam():
    p = compose_portal(100.0, {0: 0.0, 1: 4.4}, SETTINGS)
    assert [c.x for c in p.columns] == [-3.5, 7.9]
    assert all(c.position == 'outer' and c.spec == 'P12' and c.length == 9.0 for c in p.columns)
    assert len(p.beams) == 1
    beam = p.beams[0]
    assert beam.length == 11.4 and beam.type == '트러스빔' and beam.x == -3.5 and beam.rails == [0, 1]
    assert beam.role == ComponentRole.BEAM and p.columns[0].role == ComponentRole.MAST
    assert p.problems == [] and p.width == pytest.approx(11.4)


def test_middle_pole_when_spacing_ge_6m():
    # 레일 순서는 x 순 (입력 순서와 무관)
    p = compose_portal(0.0, {12: -10.5, 0: 0.0, 1: 4.4}, SETTINGS)
    assert [round(c.x, 3) for c in p.columns] == [-14.0, -5.25, 7.9]
    assert [c.position for c in p.columns] == ['outer', 'middle', 'outer']
    assert [(b.start, b.end, b.rails) for b in p.beams] == [(0, 1, [12]), (1, 2, [0, 1])]
    assert [b.length for b in p.beams] == [8.75, 13.15]
    # 기준을 넓히면 중간 기둥 없음
    wide = dict(SETTINGS, middle_pole_min_spacing=11.0)
    q = compose_portal(0.0, {12: -10.5, 0: 0.0, 1: 4.4}, wide)
    assert len(q.columns) == 2 and q.beams[0].length == 21.9 and q.beams[0].type == '트러스라멘빔'


def test_too_long_beam_split_with_warning():
    rails = {k: k * 4.5 for k in range(8)}            # 폭 31.5 + 7 = 38.5m > 38m
    p = compose_portal(0.0, rails, SETTINGS)
    assert len(p.columns) == 3 and all(b.length <= 38 for b in p.beams)
    assert [b.length for b in p.beams] == [19.25, 19.25]       # 가운데 사이(레일 3·4)에서 고르게 나눔
    assert p.problems and '중간 기둥' in p.problems[0]


def test_rail_offset_sign_and_interpolation():
    main = Alignment([(i * 25.0, i * 25.0, 0.0, 0.0) for i in range(5)])          # 동쪽(+x) 진행
    # 레일: 0m 에서 오른쪽(-y) 4m, 100m 에서 오른쪽 8m 로 벌어짐
    pts = [(s, x, -(4.0 + s / 25.0), z) for s, x, _, z in main]
    rail = RailAlignment(pts, base=main)
    assert rail_offset(main, rail, 0.0) == pytest.approx(4.0)
    assert rail_offset(main, rail, 37.5) == pytest.approx(5.5)


def test_rails_at_runner():
    runner = headless.build_runner(headless.load_config(os.path.join(CASES, 'synthetic_double_rail_150', 'case.json')))
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    rails = rails_at(runner, 100.0)
    assert sorted(rails) == [0, 1] and rails[0] == 0.0 and abs(rails[1]) == pytest.approx(4.4, abs=0.01)
    assert rails_at(runner, 100.0, rail_keys={1}) == {1: rails[1]}
    p = compose_portal(100.0, rails, runner.dataprocessor.get_station_settings())
    assert len(p.beams) == 1 and p.beams[0].length == pytest.approx(11.4, abs=0.02)


def test_same_position_rails_merged():
    """rail_info 에 같은 위치 레일이 겹쳐 있으면 한 선로로 (한국쾌속철도 54200m: 레일 11·12, 본선·레일 1)"""
    p = compose_portal(54200.0, {11: -11.4, 12: -11.4, 0: 0.0, 1: 0.0}, SETTINGS)
    assert p.rails == {11: -11.4, 0: 0.0}
    assert p.merged == {0: [1], 11: [12]}
    assert [round(c.x, 2) for c in p.columns] == [-14.9, -5.7, 3.5]
    assert [b.rails for b in p.beams] == [[11], [0]]


def test_preview_portal_columns_and_placeholder_beams():
    """미리보기: 기둥은 라이브러리 오브젝트, 길이별 빔 메시가 없으면 길이만큼 임시 상자"""
    from xref_module.preview.preview_sevice import PreviewService, beam_box_lines
    portal = compose_portal(0.0, {12: -10.5, 0: 0.0, 1: 4.4}, SETTINGS)
    result = PreviewService().build_portal(portal)
    assert result.missing == []
    assert len(result.objects) == len(portal.columns) + len(portal.beams)
    xs = [float(line.split(',')[1]) for line in beam_box_lines(8.75) if line.startswith('AddVertex')]
    assert min(xs) == 0 and max(xs) == 8.75


def test_columns_avoid_other_tracks():
    """기둥은 단면에 넣지 않은 선로(건넘선·분기 목에서 합친 레일·이웃 선로) 위에 서지 않는다 (서해선 홍성 1020m —
    레일 15·4 사이 가운데 기둥이 건넘선 레일 19 위에 섰다)"""
    rails = {15: -4.3, 4: 6.8}
    plain = compose_portal(1020, rails, SETTINGS)
    assert [round(c.x, 2) for c in plain.columns] == [-7.8, 1.25, 10.3]       # 간격 11.1m → 가운데 기둥
    crossed = compose_portal(1020, rails, SETTINGS, obstacles=[1.83])
    middle = [c.x for c in crossed.columns if c.position == 'middle']
    assert middle == [pytest.approx(1.83 - 3.0)]           # 가운데(1.25)에 가장 가까우면서 두 선로·건넘선에서 3m 이상
    narrow = compose_portal(0, {0: 0.0, 1: 7.0}, SETTINGS, obstacles=[3.0])
    assert not [c for c in narrow.columns if c.position == 'middle']   # 3m 떨어진 자리가 없음 → 중간 기둥 없음
    shifted = compose_portal(0, {0: 0.0, 1: 14.0}, SETTINGS, obstacles=[5.0])
    middle = [c.x for c in shifted.columns if c.position == 'middle']
    assert middle == [pytest.approx(8.0)]                # 가운데(7.0)에 가장 가까우면서 건넘선에서 3m
    # 분기 목에서 합친 레일(2.07m)과 정거장 선로가 아닌 이웃 선로(+2.95m): 바깥 기둥이 그 선로 바깥으로
    throat = compose_portal(0, {0: 0.0, 4: -2.07, 1: 4.3}, SETTINGS, obstacles=[7.25])
    xs = sorted(c.x for c in throat.columns)
    assert xs[0] == pytest.approx(-2.07 - SETTINGS['gauge']) and xs[-1] == pytest.approx(7.25 + SETTINGS['gauge'])


def test_short_portal_beam_with_one_track_dropped():
    """포탈빔 최소 SPAN 보다 짧고 한 선로만 지지하는 빔은 빼고 그 선로는 가까운 기둥에 바로 (호남고속 공주 44035m —
    중간 기둥 7m: 레일 3·5 사이 9.7m 에 기둥, 레일 5 쪽 빔 8.35m). 단선 단면(빔 하나)은 그대로"""
    from core.station.bracket_rules import assign_mounts
    portal = DatasetGetter({'station': {'beam_family': 'portal', 'middle_pole_min_spacing': 7.0}}).get_station_settings()
    p = compose_portal(44035.0, {2: -6.39, 0: 0.0, 1: 4.8, 3: 11.29, 5: 20.99}, portal)
    assert [round(c.x, 2) for c in p.columns] == [-9.89, 16.14, 24.49]
    assert [(b.type, b.rails, b.start, b.end) for b in p.beams] == [('포탈빔-A10D03', [2, 0, 1, 3], 0, 1)]
    assert p.lone == {5: 2}                                        # 바깥 기둥이 3.5m 로 더 가까움
    mounts, _ = assign_mounts(p, 'outer', 'hanger', 2.1, (), portal['gauge'])
    assert mounts[5].kind == 'column' and mounts[5].x == pytest.approx(24.49, abs=0.01)
    single = compose_portal(0.0, {0: 0.0}, portal)                 # 빔 7m 하나 — 단선은 그대로
    assert len(single.beams) == 1 and single.lone == {}
    truss = compose_portal(0.0, {0: 0.0, 1: 4.4, 3: 12.0}, SETTINGS)  # 포탈빔 아니면 그대로
    assert truss.lone == {} and len(truss.beams) == 2
