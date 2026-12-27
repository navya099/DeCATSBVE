"""선형(core.alignment.alignment.Alignment) 테스트: python -m pytest tests"""
import contextlib
import io
import math
import os
import shutil
import sys

import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core.alignment.alignment import Alignment  # noqa: E402
from core.alignment.define_funtion import iscurve, isslope  # noqa: E402
from tools import headless  # noqa: E402
from tools.verify import verify  # noqa: E402

ROUTE = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_route')


@pytest.fixture(scope='module')
def pair():
    a = Alignment.from_bve_alignment(os.path.join(ROUTE, 'bve_alignment.txt'))
    b = Alignment.from_legacy_files(*(os.path.join(ROUTE, f) for f in
                                      ('bve_coordinates.txt', 'curve_info.txt', 'pitch_info.txt')))
    return a, b


def test_alignment_file_equals_legacy_files(pair):
    a, b = pair
    assert list(a) == list(b) and a.curves == b.curves and a.pitches == b.pitches
    assert (a.start, a.end, a.block) == (0.0, 3000.0, 25.0)


def test_queries(pair):
    a, _ = pair
    assert a.curve(512) == (600.0, 0.08) and a.curve(1650) == (-250.0, 0.12) and a.curve(100) == (0.0, 0.0)
    assert a.pitch(1500) == 0.01 and a.pitch(100) == 0.0
    assert a.point(0)[:2] == (1000.0, 2000.0)
    assert a.elevation(1000) == pytest.approx(10.0) and a.elevation(1500) > 10.0
    right = a.offset_point(0, 4.0)      # +x 진행방향 30° → 우측
    assert right[1] < 2000.0
    assert a.bearing(0) == pytest.approx(30.0)


def test_station_tables_match_list_scan(pair):
    """iscurve/isslope: 블록 조회 결과 = 예전 리스트 훑기 결과"""
    a, _ = pair
    plain_curves, plain_pitches = list(a.curvelist), list(a.pitchlist)
    for s in range(0, 3000, 7):
        assert iscurve(s, a.curvelist) == iscurve(s, plain_curves)
        assert isslope(s, a.pitchlist) == isslope(s, plain_pitches)


def test_header_and_bad_files(tmp_path):
    bad = tmp_path / 'bve_alignment.txt'
    bad.write_text('측점,X,Y\n0,1,2\n', encoding='utf-8')
    with pytest.raises(ValueError):
        Alignment.from_bve_alignment(str(bad))


def test_info_dir_prefers_alignment_file(tmp_path):
    for f in ('bve_coordinates.txt', 'curve_info.txt', 'pitch_info.txt'):
        shutil.copy(os.path.join(ROUTE, f), tmp_path / f)
    assert Alignment.from_info_dir(str(tmp_path)).source.endswith('bve_coordinates.txt')
    shutil.copy(os.path.join(ROUTE, 'bve_alignment.txt'), tmp_path / 'bve_alignment.txt')
    assert Alignment.from_info_dir(str(tmp_path)).source.endswith('bve_alignment.txt')


def _shift_route(src, dst, shift):
    """측점을 shift 만큼 옮긴 bve_alignment.txt·구조물 (노선이 0m 에서 시작하지 않는 경우)"""
    os.makedirs(dst, exist_ok=True)
    with open(os.path.join(src, 'bve_alignment.txt'), encoding='utf-8') as f, \
            open(os.path.join(dst, 'bve_alignment.txt'), 'w', encoding='utf-8') as g:
        for n, line in enumerate(f):
            if n == 0:
                g.write(line)
                continue
            c = line.split(',')
            c[0] = str(float(c[0]) + shift)
            g.write(','.join(c))
    with pd.ExcelWriter(os.path.join(dst, 'structure.xlsx')) as w:
        pd.DataFrame([['교량1', 700 + shift, 900 + shift, 200]]).to_excel(w, sheet_name='교량', header=False, index=False)
        pd.DataFrame([['터널1', 1800 + shift, 2300 + shift, 500]]).to_excel(w, sheet_name='터널', header=False, index=False)


def test_route_not_starting_at_zero(tmp_path):
    """bve_alignment.txt 는 측점이 들어 있어 10km 에서 시작하는 노선도 곡선·좌표가 맞음
    (기존 3개 파일 방식은 좌표 첫 줄을 0m 로 가정해 어긋났음)"""
    base = {'structure': os.path.join(ROUTE, 'structure.xlsx'), 'alignment': os.path.join(ROUTE, 'bve_alignment.txt'),
            'speed': 250, 'mode': 'single', 'start': 0, 'end': 3000}
    shifted_dir = tmp_path / 'shifted'
    _shift_route(ROUTE, str(shifted_dir), 10000)
    shifted = dict(base, alignment=str(shifted_dir / 'bve_alignment.txt'),
                   structure=str(shifted_dir / 'structure.xlsx'), start=10000, end=13000)
    results = {}
    for name, cfg in (('base', base), ('shifted', shifted)):
        out = tmp_path / name
        with contextlib.redirect_stdout(io.StringIO()):
            summary = headless.run(cfg, str(out))
        assert summary['errors'] == []
        geo = verify(str(out), cfg['alignment'])
        assert geo['main']['max_cm'] < 0.001
        r = headless.build_runner(cfg)
        with contextlib.redirect_stdout(io.StringIO()):
            r.run()
        results[name] = [(p.pos - cfg['start'], p.radius, p.cant, p.pitch, p.structure) for p in r.poledata['main']]
        # 에어조인트는 절대 측점 1,600m 배수 부근에 자동 배치 (시작 측점이 다르면 상대 위치는 달라지는 게 정상)
        for pos, _ in r.airjoint_list:
            assert min(pos % 1600, 1600 - pos % 1600) <= 100 + 5 * 60
    assert results['base'] == results['shifted']  # 같은 상대 위치·곡선·캔트·구배·구조물


def test_normalize_converts_legacy_list_alignments(tmp_path):
    """구버전 .dat: 선형이 리스트로 저장돼 있어도 불러오면 Alignment 로 바뀌고 결과가 같음"""
    from core.model_rebuilder import normalize, rebuild
    case = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_double_rail_150', 'case.json')
    r = headless.build_runner(headless.load_config(case))
    with contextlib.redirect_stdout(io.StringIO()):
        r.run()
    expected = {}
    headless.write_outputs(r, str(tmp_path / 'a'), '')
    for f in ('main_pole.txt', 'main_wire.txt', 'sub_pole.txt', 'sub_wire.txt'):
        expected[f] = (tmp_path / 'a' / f).read_text(encoding='utf-8')
    # 구버전 형태로 되돌림: 본선·상선이 리스트, 트랙별 사전이 같은 리스트를 가리킴
    main, sub = list(r.polyline_with_sta), list(r.offset_line_with_25)
    r.polyline_with_sta, r.offset_line_with_25 = main, sub
    r.alignment_by_track = {'main': main, 'sub': sub}
    r.alignment = None
    normalize(r)
    assert isinstance(r.polyline_with_sta, Alignment) and isinstance(r.offset_line_with_25, Alignment)
    assert r.alignment_by_track['main'] is r.polyline_with_sta and r.alignment_by_track['sub'] is r.offset_line_with_25
    assert r.alignment is r.polyline_with_sta and r.polyline_with_sta.curve(512) == (600.0, 0.08)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(r)
    headless.write_outputs(r, str(tmp_path / 'b'), '')
    for f, text in expected.items():
        assert (tmp_path / 'b' / f).read_text(encoding='utf-8') == text


def test_normalize_rebuilds_legacy_sub_without_elevation(tmp_path):
    """아주 오래된 .dat: 상선 선형이 (측점, x, y) 뿐이고 직선부 점이 빠져 측점이 밀려 있다 → 본선에서 다시 만든다.
    전선에 애자 목록이 없어도 열자마자 저장한 CSV 에서 전선이 빠지지 않는다"""
    from core.model_rebuilder import normalize, rebuild
    case = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_double_offset_150', 'case.json')
    r = headless.build_runner(headless.load_config(case))
    with contextlib.redirect_stdout(io.StringIO()):
        r.run()
    files = ('main_pole.txt', 'main_wire.txt', 'sub_pole.txt', 'sub_wire.txt')
    headless.write_outputs(r, str(tmp_path / 'a'), '')
    expected = {f: (tmp_path / 'a' / f).read_text(encoding='utf-8') for f in files}
    points, coords = list(r.offset_line_with_25), [p.coord for p in r.poledata['sub']]
    kept = [p for i, p in enumerate(points) if i == 0 or i % 3]             # 점을 빼고
    legacy = [(i * 25, x, y) for i, (_, x, y, _z) in enumerate(kept)]       # 측점을 새로 매김
    main = list(r.polyline_with_sta)
    r.polyline_with_sta, r.offset_line_with_25, r.alignment = main, legacy, None
    r.alignment_by_track = {'main': main, 'sub': legacy}
    for pole in r.poledata['sub']:
        pole.coord = (0.0, 0.0)
    for wires in r.wire_data.values():
        for wire in wires:
            del wire.insulators
    with contextlib.redirect_stdout(io.StringIO()) as log:
        normalize(r)
        normalize(r)
    assert log.getvalue().count('구버전 노선 파일') == 1
    sub = r.offset_line_with_25
    assert isinstance(sub, Alignment) and sub is r.alignment_by_track['sub'] and len(sub) == len(points)
    assert max(abs(a - b) for p, q in zip(points, sub) for a, b in zip(p, q)) < 1e-6
    assert max(math.dist(p.coord, c) for p, c in zip(r.poledata['sub'], coords)) < 1e-6
    assert all(w.insulators == [] for wires in r.wire_data.values() for w in wires)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(r)
    headless.write_outputs(r, str(tmp_path / 'b'), '')
    for f in files:
        assert (tmp_path / 'b' / f).read_text(encoding='utf-8') == expected[f], f
