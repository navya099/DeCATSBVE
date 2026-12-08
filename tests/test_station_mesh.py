"""정거장 기둥·빔 메시 생성 (core/station/mesh.py) — python -m pytest tests"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core.station import mesh  # noqa: E402
from core.station.portal import compose_portal  # noqa: E402
from core.station.station_data import StationBeam, StationColumn  # noqa: E402
from dataset.dataset_getter import DatasetGetter  # noqa: E402
from xref_module.temp_parser import CSVObjectParser  # noqa: E402

SETTINGS = DatasetGetter({}).get_station_settings()


def bounds(lines):
    obj = CSVObjectParser([line + '\n' for line in lines]).parse()
    pts = [v for m in obj.meshes for v in m.vertices]
    return (min(p.x for p in pts), max(p.x for p in pts), min(p.y for p in pts), max(p.y for p in pts),
            len(obj.meshes))


@pytest.fixture
def no_templates(tmp_path, monkeypatch):
    monkeypatch.setattr(mesh, 'TEMPLATE_DIR', str(tmp_path / 'none'))


def test_plate_width_fixed():
    """원본 cal_ring_width 는 조건이 항상 거짓이라 대부분 None — 의도대로"""
    assert mesh.plate_width(0.2674) == 0.65 and mesh.plate_width(0.3185) == 0.65
    assert mesh.plate_width(0.4064) == 0.85 and mesh.plate_width(0.508) == 1.0


def test_pipe_pole():
    column = StationColumn(x=0.0, spec='P12', length=9.5)
    result = mesh.column_mesh(column, SETTINGS)
    x0, x1, y0, y1, n = bounds(result.lines)
    assert n == 4                                                  # 기둥 옆면·윗면, 강판 옆면·윗면
    assert y0 == pytest.approx(-0.381) and y1 == pytest.approx(9.5 - 0.381)
    assert x1 == pytest.approx(0.65 / 2)                           # 강판이 가장 넓다
    assert result.textures == ['Metal_Corrogated_Shiny.jpg'] and result.problems == []
    assert SETTINGS['pipe_diameter']['P12'] == 0.3185 and SETTINGS['pipe_diameter']['P20'] == 0.508   # 원도 03050-17
    bad = mesh.column_mesh(StationColumn(x=0.0, spec='P99', length=9), SETTINGS)
    assert bad.lines is None and 'P99' in bad.problems[0]


def test_truss_beam_without_template(no_templates):
    result = mesh.beam_mesh(StationBeam(start=0, end=1, type='트러스빔', length=11.4, x=-3.5))
    x0, x1, y0, y1, n = bounds(result.lines)
    assert (x0, x1, y0, y1, n) == (pytest.approx(-0.235), pytest.approx(11.635), 7.36, 7.96, 1)
    assert sum(1 for line in result.lines if line.startswith('AddFace')) == 20
    assert 'gausset_plate' in result.problems[0]


def test_truss_beam_with_template(tmp_path, monkeypatch):
    monkeypatch.setattr(mesh, 'TEMPLATE_DIR', str(tmp_path))
    (tmp_path / 'gausset_plate.csv').write_text(
        'CreateMeshBuilder,\nAddVertex, -0.3, 7.0, 0.1,\nAddVertex, 0.1, 8.0, -0.1,\nAddVertex, 0.1, 7.0, 0.1,\n'
        'AddFace, 0, 1, 2,\n', encoding='utf-8')
    result = mesh.truss_beam(10.0)
    x0, x1, _, _, n = bounds(result.lines)
    assert n == 3 and result.problems == []
    assert x0 == pytest.approx(-0.3) and x1 == pytest.approx(10.3)   # 끝 거셋은 180° 돌려 x + 길이


def test_truss_rahmen(no_templates, tmp_path, monkeypatch):
    result = mesh.beam_mesh(StationBeam(start=0, end=1, type='트러스라멘빔', length=24.0, x=0.0))
    x0, x1, y0, y1, n = bounds(result.lines)
    assert (x0, x1, n) == (0, 24.0, 4) and (y0, y1) == (pytest.approx(7.315), pytest.approx(8.315))
    monkeypatch.setattr(mesh, 'TEMPLATE_DIR', str(tmp_path))
    for side in 'LR':
        (tmp_path / f'truss_rahmen_gausset_plate_{side}.csv').write_text(
            'CreateMeshBuilder,\nAddVertex, 0, 7.3, 0,\nAddVertex, 4.73, 8.3, 0,\nAddVertex, 0, 8.3, 0,\n'
            if side == 'L' else
            'CreateMeshBuilder,\nAddVertex, -4.73, 7.3, 0,\nAddVertex, 0, 8.3, 0,\nAddVertex, 0, 7.3, 0,\n',
            encoding='utf-8')
    knees = mesh.truss_rahmen_beam(24.0)
    assert knees.problems == [] and bounds(knees.lines)[:2] == (0, 24.0)
    body = [line for line in knees.lines if line.startswith('AddVertex')][3:19]
    assert {float(line.split(',')[1]) for line in body} == {4.73, 24.0 - 4.73}


def test_h_beam_and_steel_need_templates(no_templates):
    for kind, spec in (('H형강주', 'H250x250'), ('조립철주', 'L75x450x450')):
        result = mesh.column_mesh(StationColumn(x=0.0, kind=kind, spec=spec, length=9), SETTINGS)
        assert result.lines is None and '템플릿' in result.problems[0]


def test_write_station_files_meshes(tmp_path, no_templates):
    from types import SimpleNamespace

    from bve.station_csv import write_station_files
    settings = dict(SETTINGS, mast=dict(SETTINGS['mast'], length=9.5))
    portals = [compose_portal(0.0, {0: 0.0, 1: 4.4}, settings), compose_portal(50.0, {0: 0.0, 1: 4.4}, settings)]
    runner = SimpleNamespace(station_portals=portals, idxlib=None,
                             dataprocessor=SimpleNamespace(get_station_settings=lambda: settings))
    info = write_station_files(runner, str(tmp_path))
    folder = tmp_path / 'DeCATSBVE' / '정거장'
    assert info['mesh_dir'] == str(folder) and info['new_objects'] == 2 and info['meshes'] == 2
    assert sorted(os.listdir(folder)) == ['4각트러스빔.png', 'Metal_Corrogated_Shiny.jpg',
                                          '강관주-P12-9.5m.csv', '트러스빔-11.4m.csv']
    assert len(info['mesh_problems']) == 1                        # 같은 템플릿 없음은 한 줄


def test_bundled_templates():
    """저장소 템플릿(assets/station_templates): 트러스빔 양끝 거셋, 트러스라멘빔 양끝 무릎(L 시작, R 끝), 조립철주"""
    truss = mesh.truss_beam(12.0)
    x0, x1, y0, y1, n = bounds(truss.lines)
    assert truss.problems == [] and n == 3
    assert (x0, x1) == (pytest.approx(-0.235), pytest.approx(12.235)) and y0 == pytest.approx(7.21)
    assert 'Metal_Corrogated_Shiny.jpg' in truss.textures
    rahmen = mesh.truss_rahmen_beam(24.0)
    x0, x1, y0, y1, n = bounds(rahmen.lines)
    assert rahmen.problems == [] and n == 4 + 2 * 4
    assert (x0, x1) == (pytest.approx(-0.231), pytest.approx(24.231)) and (y0, y1) == (6.715, 8.315)
    assert {'트러스라멘빔M.png', '트러스라멘빔TOP.png', '트러스라멘빔L.png'} <= set(rahmen.textures)

    steel = mesh.column_mesh(StationColumn(x=0.0, kind='조립철주', spec='L75x450x450', length=10.0), SETTINGS)
    x0, x1, y0, y1, n = bounds(steel.lines)
    assert steel.problems == [] and (y0, y1) == (-0.6, 9.6) and n == 3          # 머리 8.6 → 길이 − 0.4
    assert {'조립철주사재.png', 'Aluminum.jpg', 'Metal_Corrogated_Shiny.jpg'} == set(steel.textures)
    assert bounds(mesh.steel_pole(9.0, 'L90x450x450').lines)[3] == 8.6
    # L75x300x400 은 템플릿 없이 원도 치수(KR DR E-03050-09)로 생성: 정면 400, 측면 300
    drawn = mesh.column_mesh(StationColumn(x=0.0, kind='조립철주', spec='L75x300x400', length=9.0), SETTINGS)
    obj = CSVObjectParser([line + '\n' for line in drawn.lines]).parse()
    pts = [v for m in obj.meshes for v in m.vertices]
    assert drawn.problems == [] and len(obj.meshes) == 3
    assert (min(p.x for p in pts), max(p.x for p in pts)) == (-0.2, 0.2)
    assert (min(p.z for p in pts), max(p.z for p in pts)) == (-0.15, 0.15)
    assert (min(p.y for p in pts), max(p.y for p in pts)) == (-0.6, pytest.approx(8.6))
    assert set(drawn.textures) == {'Metal_Corrogated_Shiny.jpg', '조립철주사재.png', 'Aluminum.jpg'}

    for spec, half in (('H250x250', 0.125), ('H300x300', 0.15)):
        h = mesh.column_mesh(StationColumn(x=0.0, kind='H형강주', spec=spec, length=10.0), SETTINGS)
        x0, x1, y0, y1, _ = bounds(h.lines)
        assert h.problems == [] and (y0, y1) == (-0.381, pytest.approx(9.664))     # 머리 8.664 → 길이 − 0.336
        assert h.textures == ['Aluminum.jpg']


def test_pipe_beam_family():
    """강관빔 (원도 KR DR E-03090-06): 빔 계열 pipe → 모든 빔이 강관빔, 길이별 지름·단수"""
    from core.station.portal import beam_table
    assert SETTINGS['beam_family'] == 'truss' and beam_table(SETTINGS) == SETTINGS['beam']
    pipe = dict(SETTINGS, beam_family='pipe')
    assert beam_table(pipe) == [{'type': '강관빔', 'max_length': 34.0}]
    p = compose_portal(0.0, {k: k * 4.5 for k in range(5)}, pipe)          # 폭 18 + 7 = 25m 한 빔
    assert [(b.type, b.length) for b in p.beams] == [('강관빔', 25.0)]
    assert [c.length for c in p.columns] == [10.0, 10.0]                   # 2단(P-12″): 기둥 9 → 10m
    wide = compose_portal(0.0, {k: k * 4.5 for k in range(8)}, pipe)       # 38.5m > 34 → 나눔
    assert all(b.type == '강관빔' and b.length <= 34 for b in wide.beams) and len(wide.beams) == 2
    assert [c.length for c in wide.columns] == [9.0, 9.0, 9.0]             # 19.25m 1단 둘 → 그대로
    assert mesh.pipe_beam_pole_length(pipe['pipe_beam'][-1], 9.0) == 10.5   # 2단 P-14″ (간격 1,070)
    assert mesh.pipe_beam_pole_length(pipe['pipe_beam'][-1], 11.0) == 11.0  # 이미 충분히 길면 그대로

    one = mesh.beam_mesh(StationBeam(start=0, end=1, type='강관빔', length=12.0, x=0.0), pipe)
    x0, x1, y0, y1, n = bounds(one.lines)
    assert one.problems == [] and n == 1 and (x0, x1) == (0, 12.0)
    assert (y0, y1) == (pytest.approx(8.0), pytest.approx(8.2674))          # P-10" 1단
    two = mesh.beam_mesh(StationBeam(start=0, end=1, type='강관빔', length=28.0, x=0.0), pipe)
    x0, x1, y0, y1, n = bounds(two.lines)
    assert two.problems == [] and n == 2                                    # 강관 2개 + 사재
    assert y1 == pytest.approx(8.0 + 0.3185 + 0.87)                         # P-12" 2단, 간격 870
    too_long = mesh.beam_mesh(StationBeam(start=0, end=1, type='강관빔', length=35.0, x=0.0), pipe)
    assert too_long.lines is None and '34m' in too_long.problems[0]


def test_old_dataset_hanger_for_pipe_beam():
    s = DatasetGetter({'station': {'hanger': {'트러스빔': 1318, '트러스라멘빔': 748}}}).get_station_settings()
    assert s['hanger']['강관빔'] == 1318
    with pytest.raises(ValueError):
        DatasetGetter({'station': {'beam_family': 'steel'}}).get_station_settings()


def test_portal_beam_family():
    """350급 문형 조립 빔 (KRS PW 1803): SPAN 으로 형식(A10D04 ≤ 19.8 < A10D03 ≤ 30.3)·빔 길이(0.75 단위 표)·표시,
    윗면 수평·아랫면 헌치(끝 300/440 → 가운데 550/650), 빔은 기둥 밖으로 (L − SPAN)/2 나감"""
    from core.station.portal import beam_table
    from core.station.portal_beam import bottom_profile, portal_row, portal_type
    portal = DatasetGetter({'station': {'beam_family': 'portal'}}).get_station_settings()
    assert beam_table(portal) == [{'type': '포탈빔-A10D04', 'max_length': 19.8},
                                  {'type': '포탈빔-A10D03', 'max_length': 30.3}]
    small, large = (portal_type(t, portal) for t in ('포탈빔-A10D04', '포탈빔-A10D03'))
    assert portal_row(11.0, small) == (12.5, 114) and portal_row(11.8, small) == (13.25, 101)   # 부도 6 표
    assert portal_row(19.8, small) == (20.75, 111) and portal_row(19.05, small) == (20.0, 110)
    assert portal_row(20.4, large) == (21.5, 101) and portal_row(30.3, large) == (31.25, 114)   # 부도 1 표
    assert bottom_profile(large, 21.5) == [(0.0, 0.44), (1.065, 0.44), (3.19, 0.65), (18.31, 0.65),
                                           (20.435, 0.44), (21.5, 0.44)]
    # 호남고속 역구내 표준장주도: 4선 (부본선 4.3 본선 4.8 본선 4.3 부본선), 기둥 건식게이지 3.5 → SPAN 20.4 한 빔
    p = compose_portal(0.0, {3: -6.7, 1: -2.4, 2: 2.4, 4: 6.7}, portal)
    assert [(b.type, b.length) for b in p.beams] == [('포탈빔-A10D03', 20.4)]
    two = compose_portal(0.0, {1: -2.4, 2: 2.4}, portal)                    # 본선 둘 → 11.8 소형
    assert [(b.type, b.length) for b in two.beams] == [('포탈빔-A10D04', 11.8)]
    assert mesh.beam_bottom('포탈빔-A10D03', 20.4, portal) == 7.52
    assert mesh.beam_top('포탈빔-A10D03', 20.4, portal) == pytest.approx(8.17)
    assert mesh.beam_top('포탈빔-A10D04', 11.8, portal) == pytest.approx(8.07)
    result = mesh.beam_mesh(p.beams[0], portal)
    x0, x1, y0, y1, n = bounds(result.lines)
    assert result.problems == [] and n == 1
    assert (x0, x1) == (pytest.approx(-0.55), pytest.approx(20.95))         # (21.5 − 20.4) / 2 내민 길이
    assert (y0, y1) == (pytest.approx(7.52), pytest.approx(8.17))
    assert 'MARK 101' in result.lines[0]
    short = mesh.beam_mesh(StationBeam(start=0, end=1, type='포탈빔-A10D04', length=9.0, x=0.0), portal)
    assert short.lines and '최소 SPAN' in short.problems[0]
    # 하수강·전주대용물: 정해지기 전까지 트러스빔 것 (350급 정거장 4·5단계)
    assert portal['hanger']['포탈빔-A10D03'] == portal['hanger']['트러스빔']
    assert portal['feeder']['frame']['포탈빔-A10D04'] == portal['feeder']['frame']['트러스빔']
    with pytest.raises(ValueError, match='marks'):
        DatasetGetter({'station': {'portal_beam': {'types': [dict(small, marks=[1, 2])]}}}).get_station_settings()


def test_railway_350_uses_portal_beam():
    import json
    with open(os.path.join(ROOT, 'config', 'railway_350.JSON'), encoding='utf-8') as f:
        s = DatasetGetter(json.load(f)).get_station_settings()
    assert s['beam_family'] == 'portal' and s['portal_beam'] == SETTINGS['portal_beam']


def test_portal_columns_are_parametric_h():
    """350급 포탈빔 기둥 (사용자 결정: 모두 H형강주, 호남고속 역구내 표준장주도): 길이 = 길이표에서 밑동(RL − 3.22) + 길이
    ≥ 빔 윗면 + 0.5 인 가장 짧은 것 → 11.9 (상단 RL + 8.68), 기초 상단 = 지면 RL − 0.82, 홈겸용주는 기초 없음"""
    from core.station.portal_beam import column_length
    portal = DatasetGetter({'station': {'beam_family': 'portal'}}).get_station_settings()
    p = compose_portal(0.0, {3: -6.7, 1: -2.4, 2: 2.4, 4: 6.7}, portal)
    assert [(c.kind, c.spec, c.length, c.x) for c in p.columns] == \
        [('H형주', '300X305', 11.9, -10.2), ('H형주', '300X305', 11.9, 10.2)] and p.problems == []
    assert column_length(8.07, portal) == (11.9, True) and column_length(8.5, portal) == (12.5, True)
    assert column_length(20.0, portal) == (15.9, False)
    result = mesh.column_mesh(p.columns[0], portal)
    x0, x1, y0, y1, _ = bounds(result.lines)
    assert result.problems == [] and (x0, x1) == (pytest.approx(-0.375), pytest.approx(0.375))   # 기초 폭 0.75
    assert (y0, y1) == (pytest.approx(-3.42), pytest.approx(8.68))         # 기초 바닥 = 밑동 − 0.2, 기둥 상단
    platform = StationColumn(x=0.0, kind='H형주', spec='300X305', length=11.9, on_platform=True)
    x0, x1, y0, y1, _ = bounds(mesh.column_mesh(platform, portal).lines)
    assert (x0, x1, y0) == (pytest.approx(-0.15), pytest.approx(0.15), pytest.approx(-3.22))
    assert mesh.column_mesh(StationColumn(x=0.0, kind='H형주', spec='1X1'), portal).lines is None
    with pytest.raises(ValueError, match='sections'):
        DatasetGetter({'station': {'portal_beam': {'types': [dict(portal['portal_beam']['types'][0], column='없음')]}}}) \
            .get_station_settings()
    with pytest.raises(ValueError, match='foot'):
        DatasetGetter({'station': {'portal_beam': {'column': {'foot': 0.0}}}}).get_station_settings()


def test_portal_hanger_settings():
    """하수강 A12D01 (KRS PW 1806 부도 5) 길이표·상부 고리 기본값과 검사"""
    from core.station.portal_beam import hanger_lines, hanger_name
    s = DatasetGetter({}).get_station_settings()['portal_beam']
    assert s['hinge_upper'] == 7.28 and s['hanger']['size'] == 0.1 and s['hanger']['lengths']['107'] == 4.45
    geom = ('하수강350', 0.1, 0.006, 3.55, '104', 'A12D01')
    assert hanger_name(geom) == '하수강350-A12D01-104-100-3.55m'
    lines = hanger_lines(geom, [170, 170, 170])
    ys = [float(ln.split(',')[2]) for ln in lines if ln.startswith('AddVertex')]
    xs = [float(ln.split(',')[1]) for ln in lines if ln.startswith('AddVertex')]
    assert (min(ys), max(ys), min(xs), max(xs)) == (0.0, 3.55, -0.05, 0.05)
    with pytest.raises(ValueError, match='hanger'):
        DatasetGetter({'station': {'portal_beam': {'hanger': {'size': 0.01}}}}).get_station_settings()


def test_portal_feeder_frame():
    """급전선 전주대용물 (고정 하수강 A04D49 + 팔 + 현수애자) 제원·메시·검사"""
    from core.station.portal_beam import frame_af, frame_geometry, frame_lines
    portal = DatasetGetter({'station': {'beam_family': 'portal'}}).get_station_settings()
    geom, foot, arm_y = frame_geometry(portal)
    assert (foot, arm_y, geom[3]) == (pytest.approx(7.38), pytest.approx(10.07), pytest.approx(2.69))
    assert frame_af(portal, -0.39, -1) == (pytest.approx(-1.603), pytest.approx(9.31))
    lines = frame_lines(geom, [170, 170, 170])
    xs = [float(ln.split(',')[1]) for ln in lines if ln.startswith('AddVertex')]
    ys = [float(ln.split(',')[2]) for ln in lines if ln.startswith('AddVertex')]
    assert min(xs) == pytest.approx(-1.213 - 0.08) and max(ys) == pytest.approx(2.69) and min(ys) == 0.0
    with pytest.raises(ValueError, match='feeder'):
        DatasetGetter({'station': {'portal_beam': {'feeder': {'drop': 5.0}}}}).get_station_settings()
