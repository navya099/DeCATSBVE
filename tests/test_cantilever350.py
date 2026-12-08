"""350급 가동브래킷 기하 — test 저장소 스크립트(고속철도가동브래킷피팅계산도구.py) 기본값 결과 재현"""
import math

import pytest

from core.parts.cantilever350 import solve
from dataset.dataset_getter import DatasetGetter

# 스크립트 기본 입력: 건식게이지 2880, 편위 −230, 가고 1400, 전차선 5080 (mm) → 결과 (mm)
SCRIPT = {
    'hinge_lower': (-2680.0, 5080.0), 'hinge_upper': (-2680.0, 6880.0),
    'slope_end': (-290.18402719302685, 6642.075419471372), 'top_end': (-317.5404031898573, 6683.92788286745),
    'arm_start': (-1661.53622245597, 5680.0),
    'rigid_start': (-597.6473583648198, 6381.371948100651),
    'strut': ((-2086.1130093033617, 6780.538495439523), (-1512.4483895933438, 5902.890173131764)),
    'theta': 0.5789286998676527,
    'arm_end': {'I': -555.0, 'O': 1145.0},   # I 는 스크립트 −730 → 보조파이프(−630) + 75 (조립도)
    'rigid_end': {'O': (645.0, 5730.0)},     # I 보조파이프는 조립도대로 (아래 시험)
}


def _mm(p):
    return pytest.approx((p[0] / 1000, p[1] / 1000), abs=1e-9)


@pytest.mark.parametrize('bracket_type', ['I', 'O'])
def test_matches_reference_script(bracket_type):
    c = solve(2.88, -0.23, 5.08, 1.4, bracket_type, DatasetGetter({}).get_cantilever_settings())
    assert c.hinge_lower == _mm(SCRIPT['hinge_lower']) and c.hinge_upper == _mm(SCRIPT['hinge_upper'])
    assert c.slope[1] == _mm(SCRIPT['slope_end']) and c.top[1] == _mm(SCRIPT['top_end'])
    assert c.arm[0] == _mm(SCRIPT['arm_start'])
    assert c.arm[1] == _mm((SCRIPT['arm_end'][bracket_type], 5680.0))
    if bracket_type == 'O':
        assert c.rigid[0] == _mm(SCRIPT['rigid_start']) and c.rigid[1] == _mm(SCRIPT['rigid_end']['O'])
    assert c.strut[0] == _mm(SCRIPT['strut'][0]) and c.strut[1] == _mm(SCRIPT['strut'][1])
    assert c.theta == pytest.approx(SCRIPT['theta'])
    lengths = c.lengths()
    assert lengths['slope'] == pytest.approx(math.dist(*c.slope)) and all(v > 0 for v in lengths.values())


def test_hinges_follow_inputs():
    """고리는 전주면·전차선 높이로 정해지고 (편위·가고와 무관), 경사파이프 끝은 조가선 근처"""
    s = DatasetGetter({}).get_cantilever_settings()
    a = solve(2.88, -0.23, 5.08, 1.4, 'I', s)
    b = solve(2.88, 0.23, 5.08, 1.2, 'O', s)
    assert a.hinge_lower == b.hinge_lower == pytest.approx((-2.68, 5.08))
    assert a.hinge_upper == pytest.approx((-2.68, 6.88))
    assert abs(a.slope[1][1] - a.mw[1]) < 0.2 and abs(a.slope[1][0] - a.mw[0]) < 0.1


def test_settings_from_dataset():
    """350 표준 데이터셋에 상수가 있고, 없는 키는 기본값 (구버전 호환), 숫자가 아니면 오류"""
    import json
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, 'config', 'railway_350.JSON'), encoding='utf-8') as f:
        ds = json.load(f)
    assert DatasetGetter(ds).get_cantilever_settings() == {**DatasetGetter.CANTILEVER_DEFAULTS, 'i_arm': True}
    assert DatasetGetter(ds).get_cantilever_settings('토공')['i_arm'] is True
    assert DatasetGetter(ds).get_cantilever_settings('터널')['i_arm'] is False       # 터널 I 는 메시 형상
    with pytest.raises(ValueError):
        DatasetGetter({'bracket': {'cantilever': {'구조물': {'터널': {'i_arm': 1}}}}}).get_cantilever_settings('터널')
    assert DatasetGetter({'bracket': {'cantilever': {'spacing': 1.96}}}).get_cantilever_settings()['spacing'] == 1.96
    with pytest.raises(ValueError):
        DatasetGetter({'bracket': {'cantilever': {'spacing': 'x'}}}).get_cantilever_settings()


def test_fitting_height_from_contact_wire():
    """하부 피팅 = 전차선 + m (A04B01: X1 ≤ 2.8 → 0, X1 > 2.8 → 0.11), 고정금구 = 피팅 − f.
    스크립트 기본 (X1 2.68) 은 4.97 이 나오고, 경사파이프 끝은 m 과 관계없이 조가선 + 0.07 근처"""
    s = DatasetGetter({}).get_cantilever_settings()
    near = solve(2.88, -0.23, 5.08, 1.4, 'I', s)
    far = solve(3.145, -0.23, 5.08, 1.4, 'I', s)          # X1 2.945
    assert near.m == 0 and near.band_lower == pytest.approx(4.97) and near.band_upper == pytest.approx(6.88)
    assert far.m == pytest.approx(0.11) and far.hinge_lower[1] == pytest.approx(5.19)
    assert far.band_lower == pytest.approx(5.08) and far.hinge_upper[1] == pytest.approx(6.99)
    assert solve(2.88, -0.23, 5.2, 1.4, 'I', s).band_lower == pytest.approx(5.09)    # 전차선을 따라감
    for c in (near, far):
        tip = _at_top(c)
        assert abs(tip - (c.mw[1] + 0.07)) < 0.1


def _at_top(c):
    """경사파이프 축 끝 높이 (축 오프셋 0.11 만큼 기울어진 끝점이라 조가선+0.07 근처)"""
    return c.slope[1][1]


def test_face_gauge_from_mast_catalog():
    """전주면 g = 데이터셋 게이지 − 기둥 face (H형강 H/2: 208 → 0.104, 250 → 0.125, 터널 하수강 웨브 0.15 — KRS PW 1806 부도 10)"""
    import json
    import os
    from core.parts.cantilever350 import face_gauge, solve_for
    from core.parts.catalog import load_catalog
    catalog = load_catalog()
    assert face_gauge(3.267, catalog.get('H형주-208X202')) == pytest.approx(3.163)
    assert face_gauge(-3.5156, catalog.get('H형주-250X255')) == pytest.approx(3.3906)
    assert face_gauge(2.295, catalog.get('고속철도용터널하수강')) == pytest.approx(2.145)
    assert face_gauge(3.267, None) is None

    class Lib:
        names = {619: 'H형주-208X202', 620: 'H형주-250X255', 798: '고속철도용터널하수강'}

        def get_name(self, index):
            return self.names[index]
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, 'config', 'railway_350.JSON'), encoding='utf-8') as f:
        ds = DatasetGetter(json.load(f))
    earth = solve_for(ds, Lib(), catalog, '토공', 619, -0.2, 'I')      # X1 2.963 → m 0.11
    assert earth.hinge_lower == pytest.approx((-2.963, 5.19)) and earth.hinge_upper == pytest.approx((-2.963, 7.05))  # 전주 D 상단 9.05 − 2.0
    tunnel = solve_for(ds, Lib(), catalog, '터널', 798, -0.2, 'I')     # 하수강에 바로 (X1 2.145 → m 0), 인장형
    assert tunnel.hinge_lower == pytest.approx((-2.145, 5.08)) and tunnel.arm is None


def test_tension_rigid_suspension_is_vertical():
    """I(인장) 보조파이프 = A04B01: 전차선에서 0.4 전주 쪽, 수평파이프(+0.05)에서 경사파이프 아래 면까지 수직
    (스크립트는 O 식 대각선을 I 에도 써서 조립도와 달랐음)"""
    s = DatasetGetter({}).get_cantilever_settings()
    for g, st in ((2.88, -0.23), (3.163, -0.2), (2.245, -0.2)):
        c = solve(g, st, 5.08, 1.4, 'I', s)
        (x0, y0), (x1, y1) = c.rigid
        assert x0 == pytest.approx(st - 0.4) and x1 == pytest.approx(st - 0.4)
        assert y1 == pytest.approx(c.arm[0][1] + 0.05) and y0 > y1
        lo = c.hinge_lower                                        # 위 끝은 경사파이프 축에서 0.05 아래
        axis_y = lo[1] + (x0 - lo[0]) * math.tan(c.theta)
        assert (axis_y - y0) * math.cos(c.theta) == pytest.approx(0.05)
        assert c.arm[0][0] < x0 == pytest.approx(c.arm[1][0] - 0.075)  # 수평파이프가 보조파이프 + 캡 75 까지


def test_tunnel_i_without_arm():
    """터널 인장형 (De-CAT350 교재 터널구간 형태2, 터널-I 메시): 수평·보조·사각파이프 없이 경사파이프에서
    곡선당김금구용 수직파이프 (경사파이프 축이 전차선 + 0.55 인 곳 ~ 전차선 + 0.22). 메시 (−1.475, 5.561 ~ 5.30) 와 비교"""
    s = {**DatasetGetter({}).get_cantilever_settings(), 'i_arm': False, 'mast_to_fitting': 0.0}
    old = solve.__globals__['fitting_m']
    solve.__globals__['fitting_m'] = lambda x1: -0.126        # 메시 하부 고리 높이 재현용
    try:
        c = solve(2.323, -0.2, 5.08, 1.4, 'I', s)
    finally:
        solve.__globals__['fitting_m'] = old
    assert c.arm is None and c.rigid is None and c.strut is None and set(c.lengths()) == {'slope', 'top', 'drop'}
    (x0, y0), (x1, y1) = c.drop
    assert x0 == x1 and abs(x0 - (-1.475)) < 0.03 and abs(y0 - 5.561) < 0.03 and y1 == pytest.approx(5.30)
    assert c.steady == c.drop[1]
    o = solve(2.88, 0.2, 5.08, 1.4, 'O', s)                     # O 는 i_arm 과 무관
    assert o.arm is not None and o.strut is not None and o.steady == pytest.approx((1.4, 5.30))
    assert o.drop[0] == pytest.approx((1.4, o.arm[0][1]))
    i = solve(2.88, -0.2, 5.08, 1.4, 'I', DatasetGetter({}).get_cantilever_settings())
    assert i.arm is not None and i.steady == pytest.approx((-0.7, 5.30))


def test_tunnel_settings():
    """350 표준 데이터셋 터널: 피팅이 하수강에 바로 (mast_to_fitting 0), I 는 인장형(수평파이프 없음)"""
    import json
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, 'config', 'railway_350.JSON'), encoding='utf-8') as f:
        ds = DatasetGetter(json.load(f))
    t = ds.get_cantilever_settings('터널')
    assert t['mast_to_fitting'] == 0.0 and t['i_arm'] is False
    assert ds.get_cantilever_settings('토공')['mast_to_fitting'] == 0.2
    c = solve(2.245, -0.2, 5.08, 1.4, 'I', t)
    assert c.hinge_lower == pytest.approx((-2.245, 5.08))      # X1 2.245 → m 0


def test_section_poles_heights():
    """에어조인트·에어섹션 (A04B01 8-5·8-6, De-CAT350 교재 80쪽): 평행틀 브래킷 2개는 고리 높이가 같고
    중간주 = 작용 1.40 + 비작용(전차선 + 데이터셋 들림 0.55, 조가선 1.80, 수평파이프에 바로),
    중앙주 = 조가선 2.00 / 1.30 (전차선은 기준 높이). 평행틀 간격 1.0 (에어섹션 중앙주 1.6)"""
    import json
    import os
    from core.parts.cantilever350 import solve_section
    from core.parts.catalog import load_catalog
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, 'config', 'railway_350.JSON'), encoding='utf-8') as f:
        ds = DatasetGetter(json.load(f))

    class Lib:
        def get_name(self, index):
            return {619: 'H형주-208X202', 798: '고속철도용터널하수강'}[index]
    aj = solve_section(ds, Lib(), load_catalog(), '토공', 619, 'airjoint')
    assert list(aj) == ['중간주_시점', '중앙주', '중간주_끝']
    f, run = aj['중간주_시점']
    assert (f.name, f.bracket_type, run.name) == ('F형_시점', 'I', 'AJ형_시점')
    # 고리 거리는 종류에 상관없이 하나 (데이터셋 mast_to_fitting 0.2) — 일반 브래킷과 같은 자리
    assert f.cantilever.hinge_lower == run.cantilever.hinge_lower == pytest.approx((-2.963, 5.19))
    assert f.cantilever.cw == pytest.approx((-0.35, 5.63)) and f.cantilever.mw[1] == pytest.approx(6.88)
    assert f.cantilever.arm[0][1] == pytest.approx(5.63) and f.cantilever.drop is None   # 들린 전차선은 수평파이프에
    assert run.cantilever.cw == pytest.approx((-0.15, 5.08)) and run.cantilever.mw[1] == pytest.approx(6.48)
    assert (f.z, run.z) == (-0.5, 0.5)
    high, low = aj['중앙주']
    assert (high.cantilever.mw[1], low.cantilever.mw[1]) == pytest.approx((7.08, 6.38))
    assert high.cantilever.cw == pytest.approx((-0.1, 5.08)) and low.cantilever.cw == pytest.approx((0.1, 5.08))
    as_ = solve_section(ds, Lib(), load_catalog(), '토공', 619, 'airsection')
    assert [i.z for i in as_['중앙주']] == [-0.8, 0.8] and [i.z for i in as_['중간주_시점']] == [-0.5, 0.5]
    assert as_['중간주_시점'][0].cantilever.cw == pytest.approx((0.7, 5.63))
    tunnel = solve_section(ds, Lib(), load_catalog(), '터널', 798, 'airjoint')
    assert tunnel['중앙주'][0].cantilever.hinge_lower == pytest.approx((-2.145, 5.08))


def test_solve_without_lift_unchanged():
    """들림 0 이면 예전과 같다 (곡선당김금구 고리 = 전차선 + 0.22)"""
    c = solve(3.163, -0.2, 5.08, 1.4, 'I', DatasetGetter({}).get_cantilever_settings())
    assert c.steady == pytest.approx((-0.7, 5.30)) and c.arm[0][1] == pytest.approx(5.68)


def test_select_mast_reproduces_a10a04_tables():
    """전주 길이 = 상부 고리(상단 − 2.0) ≥ 조가선(5.08 + E) + 0.47 인 가장 짧은 것. 조립도 A10A04 길이표를 칸마다 재현
    (교량 foot = A, 토공 foot = 0.10 − A)"""
    from core.parts.cantilever350 import select_mast
    g = DatasetGetter({})
    s = g.get_cantilever_settings()
    earth, bridge = g.get_mast_lengths('토공')['lengths'], g.get_mast_lengths('교량')['lengths']
    earth_table = [(1.45, 'DEE'), (1.65, 'DEF'), (1.85, 'EFF'), (2.05, 'EFG'), (2.25, 'FGG'), (2.45, 'FGG'),
                   (2.65, 'GGJ'), (3.05, 'GJJ'), (3.45, 'JII'), (3.85, 'IKK')]
    for a, marks in earth_table:
        for e, mark in zip((1.4, 1.8, 2.0), marks):
            assert select_mast(0.10 - a, earth, 5.08 + e, s)[0] == mark, (a, e)
    bridge_table = [((0.55, 0.55), 'ED EE EE'), ((0.35, 0.54), 'ED EE EF'), ((0.15, 0.34), 'EE EF EF'),
                    ((-0.05, 0.14), 'EE EF EG'), ((-0.25, -0.06), 'EF EG EG'), ((-0.45, -0.26), 'EF EG EH'),
                    ((-0.65, -0.46), 'EG EH EH'), ((-0.85, -0.66), 'EG EH EI'), ((-1.05, -0.86), 'EH EI EI'),
                    ((-1.25, -1.06), 'EH EI EJ'), ((-1.45, -1.26), 'EI EJ EJ'), ((-1.65, -1.46), 'EI EJ EK'),
                    ((-1.85, -1.66), 'EJ EK EK')]
    for (a0, a1), marks in bridge_table:
        for e, mark in zip((1.4, 1.8, 2.0), marks.split()):
            for a in (a0, a1):
                assert select_mast(a, bridge, 5.08 + e, s)[0] == mark, (a, e)
    assert select_mast(-5.0, bridge, 6.48, s) is None                  # 표에 맞는 길이 없음


def test_upper_hinge_from_mast_top():
    """상부 고리 = 전주 상단 − 2.0 (구멍 B). 토공 기본 A 1.65 → D 10.60, 상단 9.05, 상부 고리 7.05 (간격 1.86).
    에어조인트 중앙주는 높은 조가선(2.00)으로 길이를 골라 두 브래킷이 같은 고리. 터널은 길이표 없음 → 하부 + 1.8"""
    import json
    import os
    from core.parts.cantilever350 import solve_for, solve_section
    from core.parts.catalog import load_catalog
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, 'config', 'railway_350.JSON'), encoding='utf-8') as f:
        ds = DatasetGetter(json.load(f))

    class Lib:
        def get_name(self, index):
            return {619: 'H형주-208X202', 620: 'H형주-250X255', 798: '고속철도용터널하수강'}[index]
    cat = load_catalog()
    c = solve_for(ds, Lib(), cat, '토공', 619, -0.2, 'I')
    assert c.mast == ('D', 10.6, 9.05) and c.hinge_upper[1] == pytest.approx(7.05)
    assert c.hinge_upper[1] >= c.mw[1] + 0.47 - 1e-9 and c.band_upper == pytest.approx(7.05)
    b = solve_for(ds, Lib(), cat, '교량', 620, -0.2, 'I')
    assert b.mast == ('EE', 9.0, 9.0) and b.hinge_upper[1] == pytest.approx(7.0)
    t = solve_for(ds, Lib(), cat, '터널', 798, -0.2, 'I')
    assert t.mast is None and t.hinge_upper[1] == pytest.approx(5.08 + 1.8)
    axis = solve_section(ds, Lib(), cat, '토공', 619, 'airjoint')['중앙주']
    # 조가선 7.08 + 0.47 + 2.0 = 9.55 → F 11.40 (A10A04 토공 A 1.65 · E 2.00 = F), 두 브래킷 같은 고리 7.85
    assert axis[0].cantilever.mast == axis[1].cantilever.mast == ('F', 11.4, 9.85)
    assert axis[0].cantilever.hinge_upper == axis[1].cantilever.hinge_upper == pytest.approx((-2.963, 7.85))
    assert not c.warnings and not b.warnings and not t.warnings and not axis[0].cantilever.warnings
    # 교량 에어조인트 중앙주: 조가선 7.08 → EG 9.80, B 구멍 묶음 가운데 7.20, 가장 높은 7.35 < 7.55 → 경고
    bridge_axis = solve_section(ds, Lib(), cat, '교량', 620, 'airjoint')['중앙주']
    assert bridge_axis[0].cantilever.mast == ('EG', 9.8, 9.8)
    assert bridge_axis[0].cantilever.hinge_upper[1] == pytest.approx(7.35)
    assert len(bridge_axis[0].cantilever.warnings) == 1 and '0.20 부족' in bridge_axis[0].cantilever.warnings[0]


def test_mast_lengths_match_spec():
    """자재사양서 KRS PW 1802 부도 1 (토공 T~O)·부도 5 (좌판식 ET~EN) 길이표"""
    g = DatasetGetter({})
    earth, bridge = g.get_mast_lengths('토공'), g.get_mast_lengths('교량')
    assert earth['lengths'] == {'T': 8.6, 'S': 9.0, 'A': 9.4, 'B': 9.8, 'C': 10.2, 'D': 10.6, 'E': 11.0, 'F': 11.4,
                                'G': 11.9, 'J': 12.5, 'I': 12.9, 'K': 13.5, 'L': 13.9, 'N': 14.9, 'O': 15.9}
    assert bridge['lengths']['ET'] == 6.6 and bridge['lengths']['EN'] == 12.9 and len(bridge['lengths']) == 16
    assert earth['drilling'] == bridge['drilling'] == 'H'
    assert earth['hole_group'] is None and bridge['hole_group'] == {'base': 7.2, 'pitch': 0.05, 'rows': 7}
    with pytest.raises(ValueError):
        DatasetGetter({'mast': {'length': {'토공': {'drilling': 'W'}}}}).get_mast_lengths('토공')
    with pytest.raises(ValueError):
        DatasetGetter({'mast': {'length': {'교량': {'hole_group': {'base': 7.2, 'pitch': 0.05, 'rows': 6.5}}}}}
                      ).get_mast_lengths('교량')


def test_drilling_s_upper_hinge():
    """천공형별 S (부도 4): B 구멍 = 전주 상단 − 0.2 → 같은 조가선에서 전주가 짧아진다"""
    from core.parts.cantilever350 import _mast_upper
    ds = DatasetGetter({'mast': {'length': {'토공': {'drilling': 'S'}}}})
    s = ds.get_cantilever_settings('토공')
    mast, upper, warnings = _mast_upper(ds, '토공', 6.48, s)
    # 필요 상단 6.48 + 0.47 + 0.2 = 7.15: T 8.60 은 상단 7.05 로 모자람 → S 9.00 (상단 7.45, 고리 7.25)
    assert mast == ('S', 9.0, 7.45) and upper == pytest.approx(7.25) and not warnings


def test_bridge_hole_group():
    """교량 B 구멍 묶음 (부도 12~14): 가운데 = min(밑동 + 7.20, 상단 − 2.0), ± 0.15 를 0.05 간격.
    가운데가 여유를 지키면 가운데, 아니면 지키는 가장 낮은 구멍, 없으면 가장 높은 구멍 + 경고"""
    from core.parts.cantilever350 import _mast_upper, hole_group_upper
    group = {'base': 7.2, 'pitch': 0.05, 'rows': 7}
    assert hole_group_upper(0.0, 9.0, 2.0, group, 6.95) == (pytest.approx(7.0), True)     # EE: 가운데 7.00
    assert hole_group_upper(0.0, 9.4, 2.0, group, 7.30) == (pytest.approx(7.3), True)     # EF: 가운데 7.20 → 7.30
    assert hole_group_upper(-0.05, 9.35, 2.0, group, 7.55) == (pytest.approx(7.3), False)
    ds = DatasetGetter({'mast': {'length': {'교량': {'foot': -0.05}}}})
    s = ds.get_cantilever_settings('교량')
    mast, upper, warnings = _mast_upper(ds, '교량', 5.08 + 2.0, s)    # A10A04 A −0.05 · E 2.00 = EG
    assert mast[0] == 'EG' and upper == pytest.approx(7.3) and len(warnings) == 1
    mast, upper, warnings = _mast_upper(ds, '교량', 20.0, s)
    assert mast is None and upper is None and '길이표에 없습니다' in warnings[0]
