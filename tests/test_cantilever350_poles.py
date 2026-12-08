"""350급 가동브래킷 계산을 배치된 전주에 연결 (core/parts/cantilever350_poles.py): 물량표·경고·도면,
평행틀 상부·하부(1784~1787)를 계산된 고리 높이에 배치"""
import contextlib
import io
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ROUTE = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_route')
NAMES = [(619, 'H형주-208X202'), (620, 'H형주-250X255'), (798, '고속철도용터널하수강'),
         (1784, '평행틀상부-1M'), (1785, '평행틀하부-1M'), (1786, '평행틀상부-1.6M'), (1787, '평행틀하부-1.6M')]


def run_350(**dataset_override):
    """합성 노선 350km/h (토공·교량·터널, 에어조인트) — 기둥 이름만 있는 인덱스 라이브러리"""
    import pandas as pd
    from tools import headless
    from xref_module.index_libmgr import IndexLibrary
    cfg = {'coord': os.path.join(ROUTE, 'bve_coordinates.txt'), 'curve': os.path.join(ROUTE, 'curve_info.txt'),
           'pitch': os.path.join(ROUTE, 'pitch_info.txt'), 'structure': os.path.join(ROUTE, 'structure.xlsx'),
           'speed': 350, 'mode': 'single', 'main_direction': 'L', 'tunnel_direction': 'L', 'start': 0, 'end': 3000}
    runner = headless.build_runner(cfg)
    runner.idxlib = IndexLibrary(pd.DataFrame([{'인덱스': i, '파일명': n, '경로': n + '.csv'} for i, n in NAMES]))
    for key, value in dataset_override.items():
        runner.dataprocessor.dataset['mast']['length'][key].update(value)
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    return runner


def test_pole_cantilevers_on_route():
    from core.parts.cantilever350_poles import pole_cantilevers
    runner = run_350()
    results = pole_cantilevers(runner)
    assert len(results) == len(runner.poledata['main'])           # 모든 전주가 기둥 지지
    by_post = {r.pole.post_number: r for r in results}
    general = next(r for r in results if r.pole.structure == '토공' and r.pole.section is None)
    assert general.mast == ('D', 10.6, 9.05) and general.items[0].cantilever.hinge_upper[1] == pytest.approx(7.05)
    bridge = next(r for r in results if r.pole.structure == '교량')
    assert bridge.mast == ('EE', 9.0, 9.0)
    tunnel = next(r for r in results if r.pole.structure == '터널')
    assert tunnel.mast is None and tunnel.items[0].cantilever.hinge_upper[1] == pytest.approx(6.88)
    axis = next(r for r in by_post.values() if r.pole.section is not None and r.pole.section.name == 'AJ_MIDDLE')
    assert [(i.name, i.role) for i in axis.items] == [('AJ형_중간1', 'high'), ('AJ형_중간2', 'low')]
    assert axis.mast == ('F', 11.4, 9.85)
    second = next(r for r in results if r.pole.section is not None and r.pole.section.name == 'AJ_2')
    assert [(i.name, i.role) for i in second.items] == [('F형_시점', 'f'), ('AJ형_시점', 'run')]
    assert runner.cantilever_warnings == []


def test_bridge_warning_reaches_processing_errors():
    """교량 B 구멍 묶음을 낮게 두면 (밑동 −0.05, base 6.5 → EE 가운데 6.45, 최고 6.60 < 조가선 + 0.47 = 6.95)
    교량 전주마다 경고 → runner.cantilever_warnings → processing_errors (실행·재계산 모두)"""
    from core.model_rebuilder import rebuild
    runner = run_350(교량={'foot': -0.05, 'hole_group': {'base': 6.5, 'pitch': 0.05, 'rows': 7}})
    assert runner.cantilever_warnings and all('350급 가동브래킷' in w and '부족' in w for w in runner.cantilever_warnings)
    assert set(runner.cantilever_warnings) <= set(runner.processing_errors())
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert runner.cantilever_warnings and set(runner.cantilever_warnings) <= set(runner.processing_errors())


def test_quantities_include_mast_lengths_and_pipes():
    from core.quantities import bill_of_quantities
    runner = run_350()
    rows = bill_of_quantities(runner, include_wires=False)
    masts = {r.spec: r for r in rows if r.role == '전주길이'}
    assert masts['D 10.60m'].count > 0 and masts['EE 9.00m'].count == 5
    assert masts['D 10.60m'].length == pytest.approx(masts['D 10.60m'].count * 10.6)
    pipes = {r.name: r for r in rows if r.role == '가동브래킷파이프'}
    assert set(pipes) >= {'경사파이프', '상부파이프', '수평파이프', '보조파이프', '사각파이프'}
    assert pipes['경사파이프'].count == sum(len(p.brackets) for p in runner.poledata['main'])
    assert all(r.index is None for r in list(masts.values()) + list(pipes.values()))


def test_not_350_has_no_rows():
    from core.parts.cantilever350_poles import pole_cantilevers
    from tools import headless
    cfg = headless.load_config(os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_single_250', 'case.json'))
    runner = headless.build_runner(cfg)
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    assert pole_cantilevers(runner) == [] and runner.cantilever_warnings == []


def test_cantilever_drawing(tmp_path):
    pytest.importorskip('ezdxf')
    from core.drawing import export_drawings
    runner = run_350()
    files = export_drawings(runner, str(tmp_path))
    path = next(f for f in files if os.path.basename(f) == '가동브래킷단면도_본선.dxf')
    import ezdxf
    msp = ezdxf.readfile(path).modelspace()
    layers = {e.dxf.layer for e in msp}
    assert {'전주', '브래킷', '브래킷2', '고리'} <= layers
    assert len(msp.query('CIRCLE')) == 2 * sum(len(p.brackets) for p in runner.poledata['main'])


def test_split_frames_on_hinges():
    """에어조인트 전주의 평행틀은 상부·하부 두 오브젝트 — 계산된 상·하부 고리 높이 − 메시 귀 높이(0)"""
    from core.parts.cantilever350_poles import pole_cantilevers
    runner = run_350()
    results = {r.pole.post_number: r for r in pole_cantilevers(runner) if not r.on_twin}
    checked = 0
    for pole in runner.poledata['main']:
        if pole.section is None or pole.section.name not in ('AJ_2', 'AJ_MIDDLE', 'AJ_4'):
            continue
        frames = [e for e in pole.equipments if e.type == '평행틀']
        assert [(e.index, e.spec) for e in frames] == [(1784, '상부'), (1785, '하부')]   # 중앙주도 1m
        assert frames[0].name == '평행틀상부-1M'
        cantilever = results[pole.post_number].items[0].cantilever
        assert frames[0].offset[1] == pytest.approx(cantilever.hinge_upper[1])
        assert frames[1].offset[1] == pytest.approx(cantilever.hinge_lower[1])
        assert frames[0].offset[1] > frames[1].offset[1]
        checked += 1
    assert checked >= 3


def test_frame_ear_sets_bracket_stations():
    """1m 평행틀 귀 ±0.5 (카탈로그) → 에어조인트 2·3·4호주 브래킷 두 개가 전주 ±0.5 m (예전 대체값 0.528 / 0.8 대신)"""
    from core.pole.pole_units import bracket_stations
    runner = run_350()
    poles = [p for p in runner.poledata['main']
             if p.section is not None and p.section.name in ('AJ_2', 'AJ_MIDDLE', 'AJ_4')]
    assert len(poles) >= 3
    for pole in poles:
        assert [d for _, d in bracket_stations(pole)] == [pytest.approx(-0.5), pytest.approx(0.5)]


def test_spreader_parts_dataset():
    """spreader_parts·airjoint.middle_spreader — 350 데이터셋 값, 잘못된 값은 검사에서 걸림, 250 은 없음(기존 한 덩어리 틀)"""
    from core.dataset_edit import DatasetDocument
    from dataset.dataset_getter import DatasetGetter
    g350 = DatasetGetter(DatasetDocument.from_standard(350).to_dataset())
    assert g350.get_spreader_parts('1m') == {'upper': 1784, 'lower': 1785}
    assert g350.get_spreader_parts('1.6m') == {'upper': 1786, 'lower': 1787}
    assert g350.get_airjoint_middle_spreader() == '1m'
    g250 = DatasetGetter(DatasetDocument.from_standard(250).to_dataset())
    assert g250.get_spreader_parts('1m') is None and g250.get_airjoint_middle_spreader() == '1.6m'
    doc = DatasetDocument.from_standard(350)
    doc.data['airjoint']['middle_spreader'] = '2m'
    doc.data['spreader_parts']['1m'] = {'upper': 'x'}
    where = ' '.join(p.where for p in doc.errors())
    assert 'middle_spreader' in where and 'spreader_parts' in where
