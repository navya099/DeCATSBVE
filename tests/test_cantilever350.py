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
    'arm_end': {'I': -730.0, 'O': 1145.0}, 'rigid_end': {'I': (-1230.0, 5730.0), 'O': (645.0, 5730.0)},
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
    assert c.rigid[0] == _mm(SCRIPT['rigid_start']) and c.rigid[1] == _mm(SCRIPT['rigid_end'][bracket_type])
    assert c.strut[0] == _mm(SCRIPT['strut'][0]) and c.strut[1] == _mm(SCRIPT['strut'][1])
    assert c.theta == pytest.approx(SCRIPT['theta'])
    lengths = c.lengths()
    assert lengths['slope'] == pytest.approx(math.dist(*c.slope)) and all(v > 0 for v in lengths.values())


def test_hinges_follow_inputs():
    """고리는 전주면·브래킷높이로 정해지고 (편위·가고와 무관), 경사파이프 끝은 조가선 근처"""
    s = DatasetGetter({}).get_cantilever_settings()
    a = solve(3.145, -0.23, 5.08, 1.4, 'I', s)
    b = solve(3.145, 0.23, 5.2, 1.2, 'O', s)
    assert a.hinge_lower == b.hinge_lower == pytest.approx((-2.945, 5.08))
    assert a.hinge_upper == pytest.approx((-2.945, 6.88))
    assert abs(a.slope[1][1] - a.mw[1]) < 0.2 and abs(a.slope[1][0] - a.mw[0]) < 0.1


def test_settings_from_dataset():
    """350 표준 데이터셋에 상수가 있고, 없는 키는 기본값 (구버전 호환), 숫자가 아니면 오류"""
    import json
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, 'config', 'railway_350.JSON'), encoding='utf-8') as f:
        ds = json.load(f)
    assert DatasetGetter(ds).get_cantilever_settings() == DatasetGetter.CANTILEVER_DEFAULTS
    assert DatasetGetter({'bracket': {'cantilever': {'spacing': 1.96}}}).get_cantilever_settings()['spacing'] == 1.96
    with pytest.raises(ValueError):
        DatasetGetter({'bracket': {'cantilever': {'spacing': 'x'}}}).get_cantilever_settings()
