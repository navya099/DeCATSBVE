"""정거장 범위 적용·삭제, 빔 지지 전주, 다선 선로 트랙, 정거장 CSV — python -m pytest tests

합성 복선 노선(상선 rail_info 레일 1)에 측선 2개를 더한 rail_info 를 만든다:
    레일 3: 본선 왼쪽 5m, 500~900m
    레일 4: 상선 오른쪽(본선 +12m 쯤), 650~800m  (상선과 간격 6m 이상 → 중간 기둥)
"""
import contextlib
import io
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from bve.station_csv import StationCSV, write_station_files  # noqa: E402
from core.model_rebuilder import alignment_for, rebuild  # noqa: E402
from core.station.station_edit import apply_station, plan_station, remove_station  # noqa: E402
from enums.component_role import ComponentRole  # noqa: E402
from tools import headless  # noqa: E402

CASE = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_double_rail_150', 'case.json')
SIDINGS = {3: (-5.0, 500, 900), 4: (12.5, 650, 800)}


def _station_route(tmp_path):
    """합성 노선 rail_info + 측선 → case 설정"""
    cfg = headless.load_config(CASE)
    runner = headless.build_runner(cfg)
    with contextlib.redirect_stdout(io.StringIO()):
        runner.base_info_load()
    main = runner.alignment
    with open(cfg['rail_info'], encoding='utf-8') as f:
        lines = [line.rstrip('\n') for line in f if line.strip()]
    for key, (x, start, end) in SIDINGS.items():
        for sta, *_ in main:
            px, py = main.offset_point(sta, x)
            visible = 1 if start <= sta < end else 0
            lines.append(f'{sta},{key},{px},{py},{main.elevation(sta)},{visible}')
    path = tmp_path / 'rail_info.txt'
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return {**cfg, 'rail_info': str(path)}


def _run(cfg):
    runner = headless.build_runner(cfg)
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    return runner


@pytest.fixture
def cfg(tmp_path):
    return _station_route(tmp_path)


def test_plan_positions_and_rails(cfg):
    runner = _run(cfg)
    plan = plan_station(runner, 450, 950)
    assert plan.ok, plan.problems
    # 첫 빔 = 레일 3 이 시작한 뒤 첫 본선 전주, 마지막 = 레일 3 이 그려지는 마지막 본선 전주
    assert 500 <= plan.positions[0] < 560 and 840 < plan.positions[-1] < 900
    first = plan.rails[plan.positions[0]]
    assert sorted(first) == [0, 1, 3] and first[3] == pytest.approx(-5.0, abs=0.01)
    inside = next(p for p in plan.positions if 650 <= p < 800)
    assert sorted(plan.rails[inside]) == [0, 1, 3, 4]


def test_plan_rejects_without_sidings(cfg):
    runner = _run(cfg)
    plan = plan_station(runner, 1000, 1500)       # 본선·상선만 → 복선은 상선 빼고 2개 미만
    assert not plan.ok and '빔을 세울 측점이 없습니다' in plan.problems[0]


def test_apply_converts_poles_and_creates_tracks(cfg):
    runner = _run(cfg)
    plan = plan_station(runner, 450, 950)
    rng = apply_station(runner, plan, alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    settings = runner.dataprocessor.get_station_settings()
    first, last = rng.positions[0], rng.positions[-1]
    for track in ('main', 'sub'):
        for pole in runner.poledata[track]:
            if first <= pole.pos <= last:
                assert pole.support == 'beam' and abs(pole.gauge) == settings['bracket_gauge']
                assert pole.mast.role == ComponentRole.HANGER and pole.mast.index in settings['hanger'].values()
                assert pole.brackets[0].index in settings['bracket'].values()
                assert not pole.equipments
            else:
                assert pole.support == 'mast'
    assert sorted(t for t in runner.poledata if t.startswith('rail')) == ['rail3', 'rail4']
    rail3 = runner.poledata['rail3']
    assert len(rail3) == len(rng.positions) and all(p.support == 'beam' for p in rail3)
    assert [p.base_type for p in rail3[:3]] == ['I', 'O', 'I']
    assert len(runner.wire_data['rail3']) == len(rail3) - 1                   # 빔 측점 사이 전선
    assert all(w.label not in ('AF', 'FPW') for span in runner.wire_data['rail3'] for w in span.wires)
    assert 1 <= len(runner.poledata['rail4']) < len(rail3)                     # 650~800m 만
    # 단면: 레일 4 가 있는 곳은 상선과 간격 6m 이상 → 중간 기둥
    portals = runner.station_portals
    assert [p.pos for p in portals] == rng.positions
    wide = next(p for p in portals if 4 in p.rails)
    assert len(wide.columns) == 3 and wide.columns[1].position == 'middle'
    assert all(p.problems == [] for p in portals)


def test_station_csv_and_object_list(cfg, tmp_path):
    runner = _run(cfg)
    apply_station(runner, plan_station(runner, 450, 950), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    out = tmp_path / 'out'
    out.mkdir()
    info = write_station_files(runner, str(out))
    assert info['portals'] == len(runner.station_portals) and info['beams'] >= info['portals']
    text = (out / 'station.txt').read_text(encoding='utf-8')
    rows = re.findall(r'^([\d.]+),\.freeobj 0;(\d+);([-\d.]+);0;0;,;(.+)$', text, re.M)
    assert len(rows) == info['columns'] + info['beams']
    start = runner.dataprocessor.get_station_settings()['custom_index_start']
    objects = (out / 'station_objects.txt').read_text(encoding='utf-8')
    listed = dict((int(i), n) for i, n in re.findall(r'\.freeobj\((\d+)\) .+\\(.+)\.csv', objects))
    assert min(listed) == start and len(listed) == info['new_objects']
    for _, index, _, name in rows:                 # 새로 붙인 인덱스는 목록과 이름이 같다
        if int(index) >= start:
            assert listed[int(index)] == name


def test_name_lookup_uses_library(cfg):
    from core.station.portal import compose_portal
    from xref_module.index_libmgr import IndexLibrary
    import pandas as pd
    lib = IndexLibrary(pd.DataFrame([{'인덱스': 1375, '파일명': '강관주-P12-9m', '경로': 'x'}]))
    settings = _run(cfg).dataprocessor.get_station_settings()
    csv = StationCSV([compose_portal(0, {0: 0.0, 1: 4.4}, settings)], settings, lib)
    lines = csv.create_csv()
    assert any(';1375;' in line for line in lines)                      # 라이브러리 기둥
    assert csv.custom == {'트러스빔-11.4m': settings['custom_index_start']}


def test_remove_restores_output(cfg, tmp_path):
    base = _run(cfg)
    before = tmp_path / 'before'
    headless.write_outputs(base, str(before), '')
    runner = _run(cfg)
    rng = apply_station(runner, plan_station(runner, 450, 950), alignment_for)
    remove_station(runner, rng.uid, alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert sorted(runner.poledata) == ['main', 'sub'] and runner.station_portals == []
    after = tmp_path / 'after'
    headless.write_outputs(runner, str(after), '')
    for name in ('main_pole.txt', 'main_wire.txt', 'sub_pole.txt', 'sub_wire.txt'):
        assert (before / name).read_text(encoding='utf-8') == (after / name).read_text(encoding='utf-8'), name


def test_headless_stations_key(cfg, tmp_path):
    summary = headless.run({**cfg, 'stations': [[450, 950], [1000, 1500]]}, str(tmp_path / 'run'))
    assert summary['stations']['portals'] > 0
    assert len(summary['stations']['plan_problems']) == 1                # 두 번째 범위는 측선 없음
    assert 'rail3' in summary['tracks'] and (tmp_path / 'run' / 'rail3_pole.txt').exists()


def test_hanger_follows_beam_type(cfg):
    """하수강은 그 선로를 지지하는 빔 형식의 하수강 (트러스빔 H하수강 / 트러스라멘빔 H하수강-트러스라멘빔용).
    사용자가 바꾼 하수강은 rebuild 해도 유지"""
    runner = _run(cfg)
    apply_station(runner, plan_station(runner, 450, 950), alignment_for)
    runner.dataprocessor.station_overrides = {'middle_pole_min_spacing': 30}   # 중간 기둥 없음 → 긴 빔은 라멘
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    settings = runner.dataprocessor.get_station_settings()
    checked = set()
    for portal in runner.station_portals:
        beam_type = portal.beams[0].type
        for track in ('main', 'sub', 'rail3'):
            pole = next(p for p in runner.poledata[track] if p.pos == portal.pos)
            assert pole.mast.index == settings['hanger'][beam_type]
            checked.add(beam_type)
    assert checked == {'트러스빔', '트러스라멘빔'}
    custom = next(p for p in runner.poledata['main'] if p.support == 'beam')
    custom.mast.index = 12345
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert custom.mast.index == 12345
