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
    # 보호선 지지크램프·아머테이프 (KR DR E-03270-02 일반개소(철주) 재료표) — 크램프가 있는 전주마다 1개, 테이프 1.0m
    clamped = sum(1 for p in runner.poledata['main'] if p.mast is not None and len(getattr(p.mast, 'mesh', ()) or ()) == 8
                  and p.mast.mesh[7] is not None)
    fpw = {r.role: r for r in rows if r.role.startswith('보호선') and r.index is None}
    assert clamped > 0 and fpw['보호선지지크램프'].count == clamped and fpw['보호선지지크램프'].category == '금구'
    assert fpw['보호선아머테이프'].count == clamped and fpw['보호선아머테이프'].length == pytest.approx(clamped * 1.0)
    runner.dataprocessor.dataset['mast']['parametric']['fpw_clamp'] = None          # 크램프 없음 → 행 없음
    with contextlib.redirect_stdout(io.StringIO()):
        from core.model_rebuilder import rebuild
        rebuild(runner)
    assert not [r for r in bill_of_quantities(runner, include_wires=False) if r.role.startswith('보호선') and r.index is None]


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
        # x: 귀(0.328) = 계산 고리, 등판(0.128) = 전주면 (고리 − 0.2) — 평행틀이 기둥에 묻히지 않음
        for frame in frames:
            assert frame.offset[0] + 0.328 == pytest.approx(cantilever.hinge_lower[0])
            assert frame.offset[0] + 0.128 == pytest.approx(cantilever.hinge_lower[0] - 0.2)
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


def test_parametric_brackets_replace_library():
    """350급 가동브래킷은 모두 계산 제원 파라메트릭 메시 (인덱스 12000~, 위치 = 하부 고리) — 같은 제원(1cm)은 같은 오브젝트"""
    from core.parts.cantilever350_mesh import clamps, collect, mesh_lines, pipes
    from core.parts.cantilever350_poles import pole_cantilevers
    from core.parts.mount350 import is_mount
    runner = run_350()
    brackets = [b for p in runner.poledata['main'] for b in p.brackets]
    assert brackets and all(b.index >= 12000 and b.mesh and b.bracket_name.startswith('가동브래킷350-') for b in brackets)
    assert runner.cantilever_warnings == []
    for r in pole_cantilevers(runner):
        for item in r.items:
            b = item.bracket
            assert b.offset == (pytest.approx(item.cantilever.hinge_lower[0]), pytest.approx(item.cantilever.hinge_lower[1]))
            assert tuple(s for s in b.mesh if not is_mount(s[0])) == pipes(item.cantilever, 0.01)
    objects = collect(runner)
    assert list(objects) == list(range(12000, 12000 + len(objects)))
    assert len({b.bracket_name for b in brackets}) == len(objects) < len(brackets)    # 묶임
    settings = runner.dataprocessor.get_bracket_parametric()
    name, segments = objects[12000]
    lines = mesh_lines(segments, settings, name)
    pipe_lines = [line for line in lines if line.startswith('CreateMeshBuilder') and '클램프' not in line
                  and '클레비스' not in line and '장간애자' not in line and '지지금구' not in line and '가동고리' not in line]
    assert len(pipe_lines) == len([s for s in segments if not is_mount(s[0])])
    assert sum(line.startswith('CreateMeshBuilder, ;클램프') for line in lines) == len(
        clamps(segments, settings['diameter']))
    assert {s[0] for s in segments} >= {'slope', 'top', 'strut'}
    assert segments[0][1:3] == (0.0, 0.0)        # 경사파이프는 하부 고리(원점)에서


def test_parametric_bracket_right_side_flips_x():
    """오른쪽 전주(브래킷 180° 회전)는 하부 고리 x 부호를 바꿔 놓는다"""
    from core.parts.cantilever350 import solve
    from core.parts.cantilever350_mesh import place
    from dataset.dataset_getter import DatasetGetter
    c = solve(3.163, -0.2, 5.08, 1.4, 'I', DatasetGetter({}).get_cantilever_settings())
    assert place(c, 0) == (pytest.approx(-2.963), pytest.approx(5.19))
    assert place(c, 180) == (pytest.approx(2.963), pytest.approx(5.19))


def test_parametric_bracket_files(tmp_path):
    """오브젝트 목록(.freeobj(N) DeCATSBVE\\브래킷\\이름.csv) + 메시 파일. 350급이 아니면 아무것도 쓰지 않음"""
    from bve.bracket350_files import write_bracket350_files, write_mast350_files
    from tools import headless
    runner = run_350()
    result = write_bracket350_files(runner, str(tmp_path))
    listing = (tmp_path / 'bracket350_objects.txt').read_text(encoding='utf-8').splitlines()
    assert listing[1].startswith('.freeobj(12000) DeCATSBVE\\브래킷\\가동브래킷350-')
    assert len(listing) - 1 == result['objects'] == len(list((tmp_path / 'DeCATSBVE' / '브래킷').glob('*.csv')))
    result = write_mast350_files(runner, str(tmp_path))
    listing = (tmp_path / 'mast350_objects.txt').read_text(encoding='utf-8').splitlines()
    assert listing[1] == '.freeobj(11900) DeCATSBVE\\전주\\H형강주350-208X202-D-10.60m-기초-FPW7.05.csv'
    assert len(listing) - 1 == result['objects'] == len(list((tmp_path / 'DeCATSBVE' / '전주').glob('*.csv')))
    runner250 = headless.build_runner(headless.load_config(
        os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_single_250', 'case.json')))
    with contextlib.redirect_stdout(io.StringIO()):
        runner250.run()
    assert write_bracket350_files(runner250, str(tmp_path / '250')) is None
    assert write_mast350_files(runner250, str(tmp_path / '250')) is None
    assert not any(getattr(b, 'mesh', ()) for p in runner250.poledata['main'] for b in p.brackets)


def test_parametric_dataset_validation():
    from core.dataset_edit import DatasetDocument
    from dataset.dataset_getter import DatasetGetter
    assert DatasetGetter({}).get_bracket_parametric()['index_start'] == 12000      # 구버전 데이터셋: 기본값
    doc = DatasetDocument.from_standard(350)
    doc.data['bracket']['parametric']['diameter']['slope'] = 0
    doc.data['bracket']['parametric']['sides'] = 2
    doc.data['mast']['parametric']['index_start'] = -1
    assert any('bracket.parametric' in p.where or 'bracket.parametric' in p.message for p in doc.errors())
    assert any('mast.parametric' in p.where or 'mast.parametric' in p.message for p in doc.errors())


def test_tunnel_section_hanger_is_support():
    """터널 평행 개소(에어조인트·에어섹션)는 기둥 대신 하수강을 브래킷 금구(HANGER)로 단다 — 그 하수강으로 계산.
    계산하지 못한 AJ·F형 브래킷도 경고 (예전엔 I/O 형만 보아 터널 AJ 가 조용히 라이브러리로 남음)"""
    from types import SimpleNamespace

    from core.parts.cantilever350_poles import _support_index, unsolved
    from enums.component_role import ComponentRole
    hanger = SimpleNamespace(role=ComponentRole.HANGER, index=798)
    aj = SimpleNamespace(role=ComponentRole.BRACKET_AJ, bracket_type='AJ', fittings=[hanger], index=639)
    assert _support_index(None, [aj]) == 798
    assert _support_index(SimpleNamespace(index=619), [aj]) == 619
    assert _support_index(None, [SimpleNamespace(fittings=[])]) is None
    pole = SimpleNamespace(support='mast', brackets=[aj], pos=100, post_number='1-1')
    runner = SimpleNamespace(poledata={'main': [pole]})
    warnings = unsolved(runner, [])
    assert len(warnings) == 1 and '639' in warnings[0]


def test_split_frame_mesh_ear_x():
    """분할 평행틀 메시: 등판 0.128 ~ 귀 핀 0.2 (tools/split_spreader350.remap_x) — 채널은 그대로, 핀 블록은 통째로"""
    from tools.split_spreader350 import BACK_X, CHANNEL_X, EAR_X, MAST_TO_FITTING, remap_x
    for ear in EAR_X.values():
        assert remap_x(ear, ear) == pytest.approx(BACK_X + MAST_TO_FITTING)
        assert remap_x(BACK_X, ear) == BACK_X and remap_x(CHANNEL_X, ear) == CHANNEL_X
        xs = [CHANNEL_X + i * 0.005 for i in range(60)]
        assert all(remap_x(a, ear) < remap_x(b, ear) for a, b in zip(xs, xs[1:]))     # 단조 (면이 뒤집히지 않음)


def test_split_frame_names_without_library():
    """라이브러리에 1784~1787 이 없어도 생성 메시 이름으로 카탈로그 귀를 찾는다 (평행틀 x·브래킷 측점 ±0.5)"""
    from core.parts.frames import split_frame_parts
    from xref_module.index_libmgr import IndexLibrary
    import pandas as pd
    empty = IndexLibrary(pd.DataFrame(columns=['인덱스', '파일명', '경로']))
    assert split_frame_parts(empty, {'upper': 1786, 'lower': 1787}, '1.6m') == \
        {'upper': (1786, '평행틀상부-1.6M'), 'lower': (1787, '평행틀하부-1.6M')}
    assert split_frame_parts(None, None, '1m') is None


def test_clamps_at_pipe_joints():
    """클램프(A05D13): 파이프끼리 붙는 곳마다 — 붙는 파이프 끝(핀)이 상대 파이프 축에서 50mm (수평 시작 55mm).
    I·O 6곳 (상부·수평·보조 둘·사각 둘), 터널 I(수평파이프 없음) 2곳 (상부, 곡선당김금구용 수직)"""
    from core.parts.cantilever350 import solve
    from core.parts.cantilever350_mesh import clamps, pipes
    from dataset.dataset_getter import DatasetGetter
    g = DatasetGetter({})
    dia = g.get_bracket_parametric()['diameter']
    settings = g.get_cantilever_settings()
    for bracket_type, stagger in (('I', -0.2), ('O', 0.2)):
        joints = clamps(pipes(solve(3.163, stagger, 5.08, 1.4, bracket_type, settings), 0.001), dia)
        assert sorted(j[0] for j in joints) == ['arm', 'slope', 'slope', 'slope', 'slope', 'top']
        assert all(0.049 <= j[4] <= 0.056 for j in joints)
    tunnel = {**settings, 'mast_to_fitting': 0.0, 'i_arm': False}
    joints = clamps(pipes(solve(2.145, -0.2, 5.08, 1.4, 'I', tunnel), 0.001), dia)
    assert [j[0] for j in joints] == ['slope', 'slope']


def test_insulators_on_slope_and_top_pipes():
    """장간애자(KRS PW 0055): 경사·상부파이프 고리 쪽에 하나씩 — 갓 13장(대 Φ155·소 Φ125 번갈아), 파이프는 캡 안
    (고리 + 625 + 100 − 86)에서 시작"""
    import math
    from core.parts.cantilever350 import solve
    from core.parts.cantilever350_mesh import mesh_lines, pipe_start, pipes
    from dataset.dataset_getter import DatasetGetter
    g = DatasetGetter({})
    settings = g.get_bracket_parametric()
    assert pipe_start(settings) == pytest.approx(0.639)
    segments = pipes(solve(3.163, 0.2, 5.08, 1.4, 'O', g.get_cantilever_settings()), 0.01)
    lines = mesh_lines(segments, settings)
    assert sum(line == 'CreateMeshBuilder, ;장간애자 몸체' for line in lines) == 2
    assert sum(line == 'CreateMeshBuilder, ;장간애자 갓' for line in lines) == 26
    # 경사파이프 메시 첫 꼭짓점들(시작 단면 중심)이 고리에서 0.639
    start = lines.index('CreateMeshBuilder, ;경사파이프')
    ring = [tuple(map(float, line.split(',')[1:3])) for line in lines[start + 1:start + 1 + settings['sides']]]
    cx, cy = sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
    assert math.hypot(cx, cy) == pytest.approx(0.639, abs=1e-4)
    # 갓 지름: 첫 갓 대, 둘째 소
    sheds = [i for i, line in enumerate(lines) if line == 'CreateMeshBuilder, ;장간애자 갓'][:2]
    sides = settings['insulator']['sides']
    for i, diameter in zip(sheds, (0.155, 0.125)):
        pts = [tuple(map(float, line.split(',')[1:4])) for line in lines[i + 1:i + 1 + sides]]
        mx, my, mz = (sum(p[k] for p in pts) / sides for k in range(3))
        assert math.dist(pts[0], (mx, my, mz)) == pytest.approx(diameter / 2, abs=1e-5)


def test_insulator_settings_validated():
    from dataset.dataset_getter import DatasetGetter
    bad = {'bracket': {'parametric': {'insulator': {'insertion': 0.2}}}}
    with pytest.raises(ValueError):
        DatasetGetter(bad).get_bracket_parametric()
    ok = DatasetGetter({'bracket': {'parametric': {'insulator': {'sheds': 9}}}}).get_bracket_parametric()
    assert ok['insulator']['sheds'] == 9 and ok['insulator']['length'] == 0.625


def test_parametric_masts_follow_selected_length():
    """350급 H형강주는 계산이 고른 길이로 만든 파라메트릭 메시 (인덱스 11900~, 원점 = 밑동, 교량은 베이스판).
    터널 하수강은 그대로, 재계산해도 같은 결과 (원래 라이브러리 인덱스로 전주면을 계속 찾음)"""
    from core.model_rebuilder import rebuild
    from core.parts.cantilever350_poles import pole_cantilevers
    from core.parts.mast350_mesh import collect
    runner = run_350()
    results = {id(r.pole): r for r in pole_cantilevers(runner) if not r.on_twin}
    dp = runner.dataprocessor
    seen = set()
    for pole in runner.poledata['main']:
        if pole.structure == '터널':
            assert not getattr(pole.mast, 'mesh', ()) if pole.mast else True
            continue
        r = results[id(pole)]
        mark, length, top = r.mast
        m = pole.mast
        assert m.index >= 11900 and f'-{mark}-{length:.2f}m' + ('-좌판' if pole.structure == '교량' else '-기초') + '-FPW' in m.name
        assert m.offset[1] == pytest.approx(dp.get_mast_lengths(pole.structure)['foot'])
        assert m.offset[1] + m.mesh[4] == pytest.approx(top)          # 밑동 + 길이 = 상단
        assert (m.mesh[5] is not None) == (pole.structure == '교량')            # 베이스판
        assert (m.mesh[6] is not None) == (pole.structure == '토공')            # 묻힘식 콘크리트 기초
        seen.add(pole.structure)
    assert seen == {'토공', '교량'}
    objects = collect(runner)
    assert list(objects) == list(range(11900, 11900 + len(objects)))
    before = [(p.mast.index, p.mast.offset, p.mast.name) for p in runner.poledata['main']]
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert [(p.mast.index, p.mast.offset, p.mast.name) for p in runner.poledata['main']] == before
    assert runner.cantilever_warnings == []


def test_mast_mesh_geometry():
    """H형강: 플랜지 둘(선로 쪽 x = H/2) + 웨브, 베이스판 620×670×30 은 선로 쪽 면에서 135 · 바깥 285 (KRS PW 1802 부도 9)"""
    from core.parts.mast350_mesh import geometry, mesh_lines, mesh_name
    from dataset.dataset_getter import DatasetGetter
    settings = DatasetGetter({}).get_mast_parametric()
    geom = geometry(settings['sections']['H형주-250X255'], 9.8, settings['base_plate']['교량'])
    assert mesh_name(geom, 'EG') == 'H형강주350-250X255-EG-9.80m-좌판'
    lines = mesh_lines(geom, settings)
    verts = [tuple(map(float, line.split(',')[1:4])) for line in lines if line.startswith('AddVertex')]
    xs, ys, zs = zip(*verts)
    assert (min(xs), max(xs)) == (pytest.approx(-0.41), pytest.approx(0.26))
    assert (min(zs), max(zs)) == (pytest.approx(-0.31), pytest.approx(0.31))
    assert (min(ys), max(ys)) == (0.0, 9.8)
    start = lines.index('CreateMeshBuilder, ;플랜지(선로 쪽)')
    flange = [tuple(map(float, line.split(',')[1:4])) for line in lines[start + 1:start + 9]]
    assert {round(v[0], 6) for v in flange} == {0.111, 0.125} and min(v[1] for v in flange) == 0.03
    plain = mesh_lines(geometry(settings['sections']['H형주-208X202'], 10.6, None), settings)
    assert not any('베이스판' in line for line in plain)


def test_mast_parametric_settings_validated():
    from dataset.dataset_getter import DatasetGetter
    for bad in ({'sections': {'x': [0.2, 0.2, 0.01]}}, {'base_plate': {'교량': {'depth': 0.6}}},
                {'index_start': -1}, {'sections': {'x': [0.2, 0.2, 0.01, 0.12]}},
                {'foundation': {'토공': {'width': 0.75}}}, {'concrete': [1, 2]}):
        with pytest.raises(ValueError):
            DatasetGetter({'mast': {'parametric': bad}}).get_mast_parametric()
    assert DatasetGetter({'mast': {'parametric': {'base_plate': {'교량': None}}}}).get_mast_parametric()['base_plate'] == {}


def test_mast_sections_match_catalog_face():
    """데이터셋 단면 H/2 = 카탈로그 기둥 face 포트 (가동브래킷 전주면 계산과 메시가 같은 면)"""
    from core.parts.catalog import load_catalog
    from dataset.dataset_getter import DatasetGetter
    catalog = load_catalog()
    checked = 0
    for name, (h, *_rest) in DatasetGetter({}).get_mast_parametric()['sections'].items():
        if catalog.get(name) is None:          # 300·310 은 라이브러리 기둥이 아님 — 크기 규칙이 H/2 로 전주면 계산
            continue
        assert catalog.get(name).port('face')[0] == pytest.approx(h / 2)
        checked += 1
    assert checked == 2


def test_parametric_mast_preview():
    """미리보기: 파라메트릭 전주는 Mast.mesh 로 메시를 만든다 (교량 = 베이스판 + 플랜지 둘 + 웨브 + 보호선 크램프)"""
    from xref_module.preview.preview_sevice import PreviewService
    runner = run_350()
    pole = next(p for p in runner.poledata['main'] if p.structure == '교량')
    result = PreviewService().build(pole, 0, idxlib=runner.idxlib)
    poles = [o for o in result.objects if str(o.category).upper().endswith('POLE')]
    assert poles and len(poles[0].mesh.meshes) == 5 and result.missing == []


def test_mast_concrete_foundation():
    """토공 묻힘식 콘크리트 기초 (조립도 A10A04 토공개소): 0.75 각, 상단 = 기초 상단(RL −0.381), 바닥 = 밑동 − 0.2.
    교량은 받침 콘크리트 없음, 기초 상단이 밑동보다 낮으면 기초 없음"""
    from core.parts.mast350_mesh import foundation_box, geometry, mesh_lines, mesh_name
    from dataset.dataset_getter import DatasetGetter
    g = DatasetGetter({})
    settings = g.get_mast_parametric()
    assert settings['foundation'] == {'토공': {'width': 0.75, 'below': 0.2}} and '교량' not in settings['foundation']
    found = foundation_box(settings['foundation']['토공'], -1.55, g.get_foundation_level('토공'))
    assert found == (0.75, -0.2, pytest.approx(1.169))
    assert foundation_box(settings['foundation']['토공'], 0.5, 0.0) is None
    geom = geometry(settings['sections']['H형주-208X202'], 10.6, None, found)
    assert mesh_name(geom, 'D') == 'H형강주350-208X202-D-10.60m-기초'
    lines = mesh_lines(geom, settings)
    start = lines.index('CreateMeshBuilder, ;콘크리트 기초')
    block = [tuple(map(float, line.split(',')[1:4])) for line in lines[start + 1:start + 9]]
    assert {v[1] for v in block} == {-0.2, 1.169} and {abs(v[0]) for v in block} == {0.375}
    assert 'SetColor, 190, 190, 185, 255,' in lines[start:start + 16]
    assert mesh_name(geom[:6], 'D') == 'H형강주350-208X202-D-10.60m'          # 구버전 제원 (기초 없음)
    assert not any('콘크리트' in line for line in mesh_lines(geom[:6], settings))


def test_mast_size_rule():
    """H형강 크기 규칙 (KRS PW 1802 부도 1·5, 기본 유지·넘으면 올림, 300 계열은 300×305):
    토공 200 T~I → K 250 → L·N·O 300, 교량 250 ET~EK → EL·EM·EN 300"""
    from core.parts.cantilever350 import mast_section
    from dataset.dataset_getter import DatasetGetter
    g = DatasetGetter({})
    earth = [('D', 10.6, 'H형주-208X202'), ('I', 12.9, 'H형주-208X202'), ('K', 13.5, 'H형주-250X255'),
             ('L', 13.9, 'H형주-300X305'), ('O', 15.9, 'H형주-300X305')]
    for mark, length, expected in earth:
        assert mast_section(g, '토공', 'H형주-208X202', (mark, length, 0))[0] == expected
    for mark, length, expected in (('EG', 9.8, 'H형주-250X255'), ('EK', 11.4, 'H형주-250X255'),
                                   ('EL', 11.9, 'H형주-300X305'), ('EN', 12.9, 'H형주-300X305')):
        assert mast_section(g, '교량', 'H형주-250X255', (mark, length, 0))[0] == expected
    assert mast_section(g, '교량', 'H형주-250X255', None)[0] == 'H형주-250X255'
    assert mast_section(g, '터널', '고속철도용터널하수강', ('x', 5.0, 0)) == ('고속철도용터널하수강', None, [])
    name, _, warnings = mast_section(g, '토공', 'H형주-208X202', ('Z', 17.0, 0))
    assert name == 'H형주-208X202' and len(warnings) == 1


def test_mast_size_rule_moves_face():
    """크기가 바뀌면 전주면 g = 게이지 − H/2 (300 → 0.15) 로 브래킷을 계산하고, 메시도 그 단면"""
    from core.parts.cantilever350_poles import pole_cantilevers
    runner = run_350(토공={'foot': -5.0})            # 깊은 밑동 → 긴 전주 (조가선 6.48 + 0.47 + 2.0 + 5.0 → N 14.90)
    results = [r for r in pole_cantilevers(runner) if r.pole.structure == '토공' and not r.on_twin]
    assert results
    for r in results:
        c = r.items[0].cantilever
        assert c.mast[0] in ('L', 'N', 'O') and c.section == 'H형주-300X305'
        assert c.gauge == pytest.approx(abs(r.pole.gauge) - 0.15) == r.face_gauge
        assert c.hinge_lower[0] == pytest.approx(-c.gauge + 0.2)
        assert r.pole.mast.name.startswith('H형강주350-300X305-') and r.pole.mast.mesh[0] == 0.3


def test_mast_spec_is_section():
    """350급 기둥 규격 표기 = 실제 단면 (물량표 형식) — 밴드 규격 H250/H300 이 아님, 홈겸용주 표시는 유지"""
    from core.parts.mast350_mesh import spec_label
    runner = run_350()
    specs = {(p.structure, p.mast.spec) for p in runner.poledata['main'] if p.mast and p.structure != '터널'}
    assert specs == {('토공', 'H208X202'), ('교량', 'H250X255')}
    assert spec_label((0.3, 0.305), 'H250 홈겸용주') == 'H300X305 홈겸용주'


def test_mast_fpw_clamp():
    """보호선 지지크램프 (KR DR E-03270-02 일반개소(철주)): 바깥 플랜지 뒤 clearance, 레일면 + height.
    208 단면 토공 표준 게이지에서 데이터셋 wire.offset.FPW 와 같은 점, 250 단면은 플랜지를 따라 뒤로. null 이면 크램프 없음"""
    from types import SimpleNamespace

    from core.parts.feeders import fpw_port
    from core.parts.mast350_mesh import clamp_spec, fpw_point, geometry, mesh_lines
    from core.wire.feeder_offset import _dataset_offset, wire_offsets
    runner = run_350()
    data = runner.dataprocessor
    settings = data.get_mast_parametric()
    assert settings['fpw_clamp'] == {'height': 5.505, 'clearance': 0.049, 'edge': 0.035}
    checked = set()
    for pole in runner.poledata['main']:
        if pole.structure == '터널' or not getattr(pole.mast, 'mesh', ()):
            assert fpw_port(pole) is None if pole.structure == '터널' else True
            continue
        port = fpw_port(pole)
        assert port == fpw_point(pole.mast) and port[1] == 5.505
        assert port[0] == pytest.approx(pole.mast.offset[0] + pole.side * (pole.mast.mesh[0] / 2 + 0.049))
        if pole.mast.mesh[0] == 0.208 and abs(abs(pole.mast.offset[0]) - 3.267) < 1e-9:
            assert port == pytest.approx(_dataset_offset(data.get_fpw_offset, pole.structure, pole.side))
        checked.add((pole.structure, pole.mast.mesh[0]))
        if pole.next_pole is not None and getattr(pole.next_pole.mast, 'mesh', ()):
            assert wire_offsets(pole, 'FPW', data.get_fpw_offset)[0] == port
    assert checked == {('토공', 0.208), ('교량', 0.25)}     # 교량 250: 3.5156 + 0.125 + 0.049 = 3.6896 (데이터셋 3.671)
    mast = SimpleNamespace(mesh=geometry([0.25, 0.255, 0.014, 0.014], 10.0, None, None, (7.0, 0.049, 0.035)),
                           offset=(3.3, -1.55), rotation=180)
    assert fpw_point(mast) == (3.474, 5.45)                                    # 오른쪽: 3.3 + 0.125 + 0.049
    assert ';보호선 지지크램프' in ' '.join(mesh_lines(mast.mesh, settings))
    assert clamp_spec(None, -1.55, 10.0) is None and clamp_spec(settings['fpw_clamp'], -1.55, 5.0) is None
    assert fpw_point(SimpleNamespace(mesh=geometry([0.208, 0.202, 0.01, 0.016], 10.6, None), offset=(0, 0))) is None
    from dataset.dataset_getter import DatasetGetter
    assert DatasetGetter({'mast': {'parametric': {'fpw_clamp': None}}}).get_mast_parametric()['fpw_clamp'] is None
    with pytest.raises(ValueError, match='fpw_clamp'):
        DatasetGetter({'mast': {'parametric': {'fpw_clamp': {'height': 5.5}}}}).get_mast_parametric()
