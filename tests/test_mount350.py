"""350급 가동브래킷 지지금구·가동고리 (core/parts/mount350.py) — 기둥 면과 브래킷 고리 사이를 잇는 금구"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core.parts import mount350  # noqa: E402
from dataset.dataset_getter import DatasetGetter  # noqa: E402
from tests.test_cantilever350_poles import run_350  # noqa: E402


def _settings(**mount):
    return DatasetGetter({'bracket': {'parametric': {'mount': mount}}}).get_bracket_parametric()


def _bounds(lines):
    pts = [tuple(map(float, line.split(',')[1:4])) for line in lines if line.startswith('AddVertex')]
    return [(min(p[k] for p in pts), max(p[k] for p in pts)) for k in range(3)]


def _near(bounds, expected):
    for got, want in zip(bounds, expected):
        assert got == pytest.approx(want, abs=1.5e-3)


def test_shape_matches_3d_models():
    """외형 = 3D 모델 (TF-3 + HT-3, BST-180/260 + HS-3) 을 고리 핀 기준으로 놓은 것"""
    settings = _settings()
    for flange, half in ((0.202, 0.1425), (0.255, 0.1825), (0.305, 0.1825)):
        upper, lower = mount350.segments(0.2, 1.86, flange, settings)
        _near(_bounds(mount350.mesh_lines(upper, settings)), [(-0.2, 0.018), (1.814, 1.906), (-0.06, 0.06)])
        _near(_bounds(mount350.mesh_lines(lower, settings)), [(-0.2, 0.0175), (-0.183, 0.0175), (-half, half)])


def test_reaches_mast_face_for_other_gaps():
    """전주면 ~ 고리 거리가 표준 0.2 가 아니어도 판은 전주면에. 가동고리가 들어갈 틈이 없으면 만들지 않음"""
    settings = _settings()
    for segment in mount350.segments(0.25, 1.8, 0.202, settings):
        assert _bounds(mount350.mesh_lines(segment, settings))[0][0] == pytest.approx(-0.25)
    assert mount350.segments(0.0, 1.8, 0.202, settings) == ()
    assert mount350.segments(0.2, 1.8, None, settings) == ()


def test_route_brackets_touch_mast_face():
    """일반 개소 브래킷마다 상·하부 하나씩, 판이 H형강 전주면에 닿는다. 평행틀·터널에 다는 브래킷에는 없음"""
    checked = set()
    for pole in run_350().poledata['main']:
        for b in pole.brackets:
            mounts = [s for s in b.mesh if mount350.is_mount(s[0])]
            if pole.structure == '터널' or b.dpos:
                assert mounts == []
                continue
            if len(pole.brackets) > 1:       # 평행틀에 둘
                assert mounts == []
                continue
            assert [s[0] for s in mounts] == ['지지금구상부', {'토공': '지지금구하부285', '교량': '지지금구하부365'}[pole.structure]]
            face = abs(pole.mast.offset[0]) - pole.mast.mesh[0] / 2
            for s in mounts:
                assert abs(b.offset[0]) - s[1] == pytest.approx(face, abs=1e-6)
            top = next(s for s in b.mesh if s[0] == 'top')
            assert mounts[0][4] == top[2] and mounts[1][3:] == (0.0, 0.0)     # 고리 핀 = 파이프 시작
            checked.add(pole.structure)
    assert checked == {'토공', '교량'}


def test_frame_pole_without_pair_has_no_mount():
    """구버전 .dat: F형 브래킷 형식이 비어 짝이 없어도, 평행틀이 있는 전주에는 지지금구를 만들지 않음"""
    from core.parts.cantilever350_poles import assemble_cantilevers
    from core.parts.frames import frames
    runner = run_350()
    pole = next(p for p in runner.poledata['main'] if frames(p) and p.structure != '터널' and len(p.brackets) == 2)
    pole.brackets = pole.brackets[:1]
    pole.brackets[0].dpos = 0.0
    assemble_cantilevers(runner)
    assert pole.brackets[0].mesh and not any(mount350.is_mount(s[0]) for s in pole.brackets[0].mesh)


def test_mount_settings_validated():
    assert _settings(pin=0.15)['mount']['pin'] == 0.15
    assert DatasetGetter({}).get_bracket_parametric()['mount']['lower_widths'] == [[0.228, 0.285], [0.308, 0.365]]
    for bad in ({'pin': 0}, {'lower_widths': []}, {'lower_widths': [[0.2]]}, {'color': [1, 2]}):
        with pytest.raises(ValueError):
            _settings(**bad)
