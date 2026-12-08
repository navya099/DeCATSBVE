"""350급 가동브래킷 계산을 배치된 전주에 연결 (core/parts/cantilever350_poles.py): 물량표·경고·도면, BVE CSV 는 그대로"""
import contextlib
import io
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ROUTE = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_route')
NAMES = [(619, 'H형주-208X202'), (620, 'H형주-250X255'), (798, '고속철도용터널하수강')]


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
