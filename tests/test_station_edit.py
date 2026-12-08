"""정거장 범위 적용·삭제, 빔 지지 전주, 다선 선로 트랙, 정거장 CSV — python -m pytest tests

합성 복선 노선(상선 rail_info 레일 1)에 측선 2개를 더한 rail_info 를 만든다:
    레일 3: 본선 왼쪽 5m, 500~900m
    레일 4: 상선 오른쪽(본선 +12m 쯤), 650~800m  (상선과 간격 6m 이상 → 중간 기둥)
"""
import contextlib
import json
import io
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from bve.station_csv import StationCSV, write_station_files  # noqa: E402
from core.model_rebuilder import alignment_for, rebuild  # noqa: E402
from core.station.station_edit import apply_station, plan_station, remove_station, set_station_rules  # noqa: E402
from enums.component_role import ComponentRole  # noqa: E402
from tools import headless  # noqa: E402

CASE = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_double_rail_150', 'case.json')
SIDINGS = {3: (-5.0, 500, 900), 4: (12.5, 650, 800)}


# 건넘선 (crossovers=True): 레일 5 = 정거장 밖 본선(0)→상선 (1200~1300m), 레일 6 = 정거장 안 레일 3(−5)→본선 (700~775m)
CROSSOVERS = {5: (1200, 1300), 6: (700, 775)}


def _station_route(tmp_path, crossovers=False):
    """합성 노선 rail_info + 측선 (+ 건넘선) → case 설정"""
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
    if crossovers:
        sub = {float(c[0]): (float(c[2]), float(c[3])) for c in (line.split(',') for line in lines) if c[1] == '1'}
        for key, (start, end) in CROSSOVERS.items():
            for sta, *_ in main:
                f = min(1.0, max(0.0, (sta - start) / (end - start)))
                if key == 5:
                    (ax, ay), (bx, by) = main.offset_point(sta, 0.0), sub[float(sta)]
                    px, py = ax + (bx - ax) * f, ay + (by - ay) * f
                else:
                    px, py = main.offset_point(sta, -5.0 * (1 - f))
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
    plan = plan_station(runner, 450, 950, pairing='nearest')
    rng = apply_station(runner, plan, alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    settings = runner.dataprocessor.get_station_settings()
    first, last = rng.positions[0], rng.positions[-1]
    # 가까운 쌍부터: 본선(0)·상선(+4.4) 이 짝 → 가운데 하수강 하나를 본선 지지점이 내고 상선은 브래킷만
    for track, gauge, mount in (('main', 2.2, 'hanger'), ('sub', -2.2, 'shared')):
        for pole in runner.poledata[track]:
            if first <= pole.pos <= last:
                assert pole.support == 'beam' and pole.beam_mount == mount
                assert pole.gauge == pytest.approx(gauge, abs=0.01) and pole.side == (1 if gauge > 0 else -1)
                if mount == 'hanger':
                    assert pole.mast.role == ComponentRole.HANGER and pole.mast.index in settings['hanger'].values()
                else:
                    assert pole.mast is None
                assert pole.brackets[0].index in settings['bracket'].values()
            else:
                assert pole.support == 'mast'
    assert sorted(t for t in runner.poledata if t.startswith('rail')) == ['rail3', 'rail4']
    rail3 = runner.poledata['rail3']
    assert len(rail3) == len(rng.positions) and all(p.support == 'beam' for p in rail3)
    assert [p.base_type for p in rail3[:3]] == ['I', 'O', 'I']
    # 레일 3(−5m) 은 짝이 남아 자기 하수강 — 가까운 바깥 기둥 쪽 bracket_gauge
    assert all(p.beam_mount == 'hanger' and p.gauge == pytest.approx(-settings['bracket_gauge'], abs=0.01)
               for p in rail3)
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
    written = json.loads((tmp_path / 'run' / 'summary.json').read_text(encoding='utf-8'))
    assert written['stations']['portals'] == summary['stations']['portals']    # 파일에도 정거장 결과


def test_hanger_follows_beam_type(cfg):
    """하수강은 그 선로를 지지하는 빔 형식의 하수강 (트러스빔 H하수강 / 트러스라멘빔 H하수강-트러스라멘빔용).
    사용자가 바꾼 하수강은 rebuild 해도 유지"""
    runner = _run(cfg)
    apply_station(runner, plan_station(runner, 450, 950, pairing='nearest'), alignment_for)
    runner.dataprocessor.station_overrides = {'middle_pole_min_spacing': 30}   # 중간 기둥 없음 → 긴 빔은 라멘
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    settings = runner.dataprocessor.get_station_settings()
    checked = set()
    for portal in runner.station_portals:
        beam_type = portal.beams[0].type
        for track in ('main', 'sub', 'rail3'):
            pole = next(p for p in runner.poledata[track] if p.pos == portal.pos)
            if pole.beam_mount == 'shared':          # 짝 선로의 하수강에 브래킷만
                assert pole.mast is None
                continue
            assert pole.mast.index == settings['hanger'][beam_type]
            # 높이: 트러스라멘빔용 모델은 0~3.5m 로 그려져 빔 윗면에 맞춰 올림 (레일면에 닿던 문제, 서해선 663m)
            assert pole.mast.offset[1] == pytest.approx(settings['hanger_y'].get(beam_type, 0.0))
            checked.add(beam_type)
    assert checked == {'트러스빔', '트러스라멘빔'}
    assert settings['hanger_y']['트러스라멘빔'] == pytest.approx(7.315 + 1.0 - 3.5)
    custom = next(p for p in runner.poledata['main'] if p.support == 'beam')
    custom.mast.index = 12345
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert custom.mast.index == 12345


def _beam_pole(runner, track, pos):
    return next(p for p in runner.poledata[track] if p.pos == pos)


def test_bracket_rules_left_pairing_and_column(cfg):
    """왼쪽부터 둘씩 + 남는 선로는 기둥에 직접: 레일 3(−5)·본선(0) 짝, 상선(+4.4) 은 오른쪽 기둥에"""
    runner = _run(cfg)
    plan = plan_station(runner, 450, 950, pairing='left', single='column')
    assert plan.ok and '3+0 하수강(-2.50)' in plan.mounts[plan.positions[0]]
    rng = apply_station(runner, plan, alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    settings = runner.dataprocessor.get_station_settings()
    pos = rng.positions[0]                       # 레일 3·본선·상선 (레일 4 없음)
    rail3, main, sub = (_beam_pole(runner, t, pos) for t in ('rail3', 'main', 'sub'))
    assert (rail3.beam_mount, main.beam_mount) == ('hanger', 'shared')
    assert rail3.gauge == pytest.approx(2.5, abs=0.01) and main.gauge == pytest.approx(-2.5, abs=0.01)
    assert sub.beam_mount == 'column' and sub.gauge == pytest.approx(settings['gauge'], abs=0.01)
    assert sub.mast is None and sub.brackets and sub.brackets[0].index not in settings['bracket'].values()
    # 레일 4 가 있는 곳: 중간 기둥 오른쪽 빔에 레일 4 혼자 → 더 가까운 오른쪽 바깥 기둥(+3.5)에
    wide = next(p.pos for p in runner.station_portals if 4 in p.rails)
    rail4 = _beam_pole(runner, 'rail4', wide)
    assert rail4.beam_mount == 'column' and rail4.gauge == pytest.approx(settings['gauge'], abs=0.01)
    # 기둥에 직접 단 선로는 하수강을 내지 않는다 → CSV 하수강 수 = 하수강 지지점 수
    assert all(p.mast is None for t in ('sub', 'rail4') for p in runner.poledata[t] if p.support == 'beam')


def test_set_station_rules_reassigns(cfg):
    runner = _run(cfg)
    rng = apply_station(runner, plan_station(runner, 450, 950, pairing='nearest'), alignment_for)
    pos = rng.positions[0]
    assert _beam_pole(runner, 'sub', pos).beam_mount == 'shared'
    _, notes = set_station_rules(runner, rng.uid, 'left', 'hanger', alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert (rng.pairing, rng.single) == ('left', 'hanger')
    sub = _beam_pole(runner, 'sub', pos)
    assert sub.beam_mount == 'hanger' and sub.gauge == pytest.approx(2.1, abs=0.01)   # 오른쪽 기둥 쪽
    assert sub.mast is not None and sub.mast.role == ComponentRole.HANGER
    assert any('3·0' in n for n in notes)            # 레일 3·본선 간격 5m → 하수강까지 2.5m 알림
    with pytest.raises(ValueError):
        set_station_rules(runner, rng.uid, 'bogus', 'hanger', alignment_for)
    # 삭제하면 원래 기둥 지지·방향으로
    remove_station(runner, rng.uid, alignment_for)
    sub = _beam_pole(runner, 'sub', pos)
    assert sub.support == 'mast' and sub.beam_mount == 'hanger' and sub.side == (1 if sub.gauge > 0 else -1)


def test_station_feeder_frame_and_wires(cfg):
    """본선·상선 빔 지지점: 원래 전주 쪽 빔 위 전주대용물 + AF, 그쪽 바깥 기둥에 FPW (참고도면 03080 "B")"""
    from core.station.station_edit import FEEDER_FRAME_SPEC
    runner = _run(cfg)
    rng = apply_station(runner, plan_station(runner, 450, 950), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    settings = runner.dataprocessor.get_station_settings()
    feeder = settings['feeder']
    fpw_y = runner.dataprocessor.get_fpw_offset('토공')['y']
    pos = rng.positions[0]                       # 레일 3(−5)·본선(0)·상선(+4.4), 기둥 −8.5 / +7.9
    main, sub = _beam_pole(runner, 'main', pos), _beam_pole(runner, 'sub', pos)
    for pole, side, fpw_x in ((main, -1, -8.5), (sub, 1, 3.5)):
        frames = [e for e in pole.equipments if e.spec == FEEDER_FRAME_SPEC]
        assert len(frames) == 1 and frames[0].index == feeder['frame']['트러스빔']
        assert frames[0].offset == (side * feeder['offset'], 0.0)
        assert pole.wire_offsets['AF'] == (side * feeder['offset'], feeder['af_height'])
        assert pole.wire_offsets['FPW'][0] == pytest.approx(fpw_x, abs=0.01) and pole.wire_offsets['FPW'][1] == fpw_y
    # 전선: 빔 지지점에서 시작하는 AF·FPW 는 지정 위치에서
    span = next(w for w in runner.wire_data['main'] if w.pos == pos)
    af = next(w for w in span.wires if w.label == 'AF')
    fpw = next(w for w in span.wires if w.label == 'FPW')
    assert af.offset == (pytest.approx(-feeder['offset']), pytest.approx(feeder['af_height']))
    assert fpw.offset[0] == pytest.approx(-8.5, abs=0.01)
    # rebuild 해도 전주대용물이 쌓이지 않음, 사용자가 단 설비는 유지
    from core.equipment.equipment_data import EquipmentDATA
    main.equipments.append(EquipmentDATA(name='사용자', index=999))
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert [e.index for e in main.equipments].count(feeder['frame']['트러스빔']) == 1 and \
        any(e.index == 999 for e in main.equipments)
    # 트러스라멘빔(중간 기둥 없음 → 긴 빔)은 빔 윗면만큼 전주대용물·AF 를 올린다
    runner.dataprocessor.station_overrides = {'middle_pole_min_spacing': 30}
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    rahmen = next(p for p in runner.station_portals if p.beams[0].type == '트러스라멘빔')
    pole = _beam_pole(runner, 'main', rahmen.pos)
    frame = next(e for e in pole.equipments if e.spec == FEEDER_FRAME_SPEC)
    assert frame.offset[1] == pytest.approx(8.315 - feeder['frame_base'])
    assert pole.wire_offsets['AF'][1] == pytest.approx(feeder['af_height'] + 8.315 - feeder['frame_base'])
    # 삭제하면 데이터셋 위치로
    remove_station(runner, rng.uid, alignment_for)
    assert main.wire_offsets is None


def test_station_feeder_double_frame(cfg):
    """급전선 전주대용물 2선용 옵션: 같은 빔의 본선·상선 가운데 하나, AF 는 가운데 ± af_spacing/2"""
    from core.station.station_edit import FEEDER_FRAME_SPEC
    runner = _run(cfg)
    rng = apply_station(runner, plan_station(runner, 450, 950, feeder='double'), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    feeder = runner.dataprocessor.get_station_settings()['feeder']
    pos = rng.positions[0]                       # 본선 0, 상선 +4.4 → 가운데 2.2
    main, sub = _beam_pole(runner, 'main', pos), _beam_pole(runner, 'sub', pos)
    frames = [e for e in main.equipments if e.spec == FEEDER_FRAME_SPEC]
    assert len(frames) == 1 and frames[0].index == feeder['frame_double']['트러스빔']
    assert frames[0].offset[0] == pytest.approx(2.2, abs=0.01)
    assert not [e for e in sub.equipments if e.spec == FEEDER_FRAME_SPEC]
    assert main.wire_offsets['AF'] == (pytest.approx(1.6, abs=0.01), feeder['af_height_double'])
    assert sub.wire_offsets['AF'] == (pytest.approx(-1.6, abs=0.01), feeder['af_height_double'])
    assert main.wire_offsets['FPW'][0] == pytest.approx(-8.5, abs=0.01)     # 보호선은 그대로 원래 쪽 기둥
    assert '2선용' in rng.rules_label
    # 1선용으로 바꾸면 선로마다
    set_station_rules(runner, rng.uid, 'nearest', 'hanger', alignment_for, feeder='single')
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert [e.index for e in main.equipments if e.spec == FEEDER_FRAME_SPEC] == [feeder['frame']['트러스빔']]
    assert [e.index for e in sub.equipments if e.spec == FEEDER_FRAME_SPEC] == [feeder['frame']['트러스빔']]
    assert main.wire_offsets['AF'] == (-feeder['offset'], feeder['af_height'])
    with pytest.raises(ValueError):
        plan_station(runner, 450, 950, feeder='bogus')


def test_station_feeder_double_falls_back_across_beams(cfg):
    """본선·상선 사이에 중간 기둥이 있으면(다른 빔) 2선용이어도 1선용"""
    runner = _run(cfg)
    runner.dataprocessor.station_overrides = {'middle_pole_min_spacing': 4.0}   # 본선·상선 간격 4.4 → 중간 기둥
    rng = apply_station(runner, plan_station(runner, 450, 950, feeder='double'), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    feeder = runner.dataprocessor.get_station_settings()['feeder']
    pos = rng.positions[0]
    for track in ('main', 'sub'):
        pole = _beam_pole(runner, track, pos)
        assert [e.index for e in pole.equipments if e.spec == '전주대용물'] == [feeder['frame']['트러스빔']]


def test_station_middle_spacing_per_station(cfg):
    """정거장별 중간 기둥 간격 (0 = 데이터셋 middle_pole_min_spacing): 본선·상선 4.4m — 4.0 이면 그 사이 중간 기둥,
    다른 정거장은 데이터셋 값 그대로. set_station_rules 로 바꾸거나 0 으로 되돌림 (공주역: 본선·부본선 사이 기둥 없음)"""
    from core.station.station_edit import detect_stations
    runner = _run(cfg)
    plan = plan_station(runner, 450, 950, middle_spacing=4.0)
    assert plan.ok and plan.middle_spacing == 4.0
    with pytest.raises(ValueError):
        plan_station(runner, 450, 950, middle_spacing=-1)
    rng = apply_station(runner, plan, alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)

    def middles():
        return [len([c for c in p.columns if c.position == 'middle']) for p in runner.station_portals
                if rng.bounds[0] <= p.pos <= rng.bounds[1]]
    narrow = middles()
    assert '중간 기둥 4m 이상' in rng.rules_label
    set_station_rules(runner, rng.uid, 'nearest', 'hanger', alignment_for, middle_spacing=0)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    default = runner.dataprocessor.get_station_settings()['middle_pole_min_spacing']
    assert default > 5.0 and all(a == b + 2 for a, b in zip(narrow, middles()))     # 간격 5.0·4.4 사이 기둥이 빠짐
    assert rng.middle_spacing == 0 and '중간 기둥 기본값' in rng.rules_label
    # 자동 판정도 넘김
    assert all(p.middle_spacing == 9.0 for p in detect_stations(_run(cfg), middle_spacing=9.0).plans)


def test_detect_stations_matches_manual(cfg):
    """자동 판정: 노선 전체에서 레일 3 이 그려지는 동안 → 수동 450~950 과 같은 빔 측점"""
    from core.station.station_edit import detect_stations
    runner = _run(cfg)
    manual = plan_station(runner, 450, 950)
    found = detect_stations(runner)
    assert len(found.plans) == 1 and found.plans[0].ok
    assert found.plans[0].positions == manual.positions
    # 최소 빔 측점 수보다 짧으면 후보가 아니라 short
    found = detect_stations(runner, min_positions=len(manual.positions) + 1)
    assert not found.plans and found.short == [(manual.positions[0], manual.positions[-1], len(manual.positions))]
    # 이미 지정한 범위는 건너뜀
    apply_station(runner, manual, alignment_for)
    assert not detect_stations(runner).plans
    with pytest.raises(ValueError):
        detect_stations(runner, min_positions=0)


def test_detect_merge_gap(cfg, tmp_path):
    """조건이 안 되는 전주가 merge_gap 개 이하로 끼어 있으면 한 정거장"""
    from core.station.station_edit import detect_stations
    runner = _run(cfg)
    rail3 = runner.rail_alignments[3]
    poles = [p.pos for p in runner.poledata['main'] if 540 <= p.pos <= 855]
    hole = poles[1]                     # 두 번째 전주(레일 4 없는 곳)에서 레일 3 이 안 그려지게
    rail3.visible_blocks = {b for b in rail3.visible_blocks if not (hole - 25 < b <= hole)}
    merged = detect_stations(runner, min_positions=1, merge_gap=1).plans
    assert len(merged) == 1 and merged[0].start == poles[0] and merged[0].end == poles[-1]
    # merge_gap=0 이면 두 묶음이지만, 사이가 join_distance(100m) 안이라 한 정거장으로 합침
    split = detect_stations(runner, min_positions=1, merge_gap=0).plans
    assert len(split) == 1 and split[0].positions == merged[0].positions


def test_detect_merge_within_anchor_spans(cfg):
    """두 후보 사이 본선 전주가 건넘선 인류 경간 수(crossover.anchor_spans) 이하면 join_distance 를 넘어도 한 정거장
    (앞 정거장 인류 3경간이 뒤 정거장 전주를 바꾸지 않게 — 호남고속 공주)"""
    from core.station.station_edit import detect_stations
    runner = _run(cfg)
    rail3 = runner.rail_alignments[3]
    poles = [p.pos for p in runner.poledata['main'] if 540 <= p.pos <= 855]
    hole = poles[1:3]                   # 전주 2개 동안 레일 3 이 안 그려지게
    rail3.visible_blocks = {b for b in rail3.visible_blocks if not any(h - 25 < b <= h for h in hole)}
    station = runner.dataprocessor.dataset.setdefault('station', {})
    station['crossover'] = {**(station.get('crossover') or {}), 'join_distance': 1}
    split = detect_stations(runner, min_positions=1, merge_gap=0).plans
    station['crossover']['anchor_spans'] = 0
    apart = detect_stations(runner, min_positions=1, merge_gap=0).plans
    assert len(split) == 1 and split[0].start == poles[0] and split[0].end == poles[-1]
    assert len(apart) == 2


def test_anchor_extents():
    """다른 정거장의 건넘선 인류 구간(D ~ A)은 에어조인트·에어섹션의 새 자리가 될 수 없음"""
    from types import SimpleNamespace
    from core.station.section_relocate import anchor_extents
    ranges = [SimpleNamespace(anchors=[{'D': 1000, 'poles': [(950, 'C'), (900, 'B'), (850, 'A')]},
                                       {'D': 2000, 'poles': [(2050, 'C'), (2100, 'B'), (2150, 'A')]}]),
              SimpleNamespace(anchors=[])]
    assert anchor_extents(ranges) == [(850, 1000), (2000, 2150)]


def test_far_rails_are_not_station_tracks(cfg):
    """본선과 max_track_gap 넘게 떨어진 레일(다른 노선)은 정거장 선로가 아님"""
    from core.station.portal import connected_rails
    assert connected_rails({0: 0.0, 1: 4.4, 3: -5.0, 9: -1500.0, 7: 30.0}, 15) == {3: -5.0, 0: 0.0, 1: 4.4}
    assert connected_rails({0: 0.0, 1: 4.4, 4: 16.0, 5: 25.0}, 15) == {0: 0.0, 1: 4.4, 4: 16.0, 5: 25.0}
    runner = _run(cfg)
    runner.dataprocessor.station_overrides = {'max_track_gap': 4.9}    # 레일 3(−5m) 이 끊김 → 정거장 아님
    plan = plan_station(runner, 450, 950)
    assert not plan.ok


def test_rail_track_not_linked_across_stations(cfg):
    """한 선로가 두 정거장에 걸쳐 그려져도 정거장 사이를 건너는 전선은 없음"""
    runner = _run(cfg)
    poles = [p.pos for p in runner.poledata['main'] if 540 <= p.pos <= 855]
    mid = poles[len(poles) // 2]
    a = apply_station(runner, plan_station(runner, 450, mid - 1), alignment_for)
    b = apply_station(runner, plan_station(runner, mid, 950), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    rail3 = runner.poledata['rail3']
    n_a = sum(a.positions[0] <= p.pos <= a.positions[-1] for p in rail3)
    n_b = sum(b.positions[0] <= p.pos <= b.positions[-1] for p in rail3)
    assert len(runner.wire_data['rail3']) == (n_a - 1) + (n_b - 1)
    assert not runner.wire_errors


def test_headless_auto_stations(cfg):
    runner = _run(cfg)
    assert headless.apply_stations(runner, 'auto') == []
    assert len(runner.station_ranges) == 1 and runner.station_portals
    runner = _run(cfg)
    headless.apply_stations(runner, {'auto': {'min_positions': 99}})
    assert not runner.station_ranges


def test_verify_compares_rail_tracks_with_own_rail(cfg, tmp_path):
    """tools.verify: 정거장 다선 선로(railN)는 자기 레일과 비교 (예전에는 상선 레일과 비교)"""
    from tools.verify import verify
    runner = _run(cfg)
    headless.apply_stations(runner, [[450, 950]])
    out = tmp_path / 'out'
    headless.write_outputs(runner, str(out), '')
    result = verify(str(out), cfg['coord'] or cfg['alignment'], cfg['rail_info'], 1)
    assert {'rail3', 'rail4'} <= set(result)
    for track in ('sub', 'rail3', 'rail4'):
        assert result[track]['wires'] > 0 and result[track]['max_cm'] < 1.0, (track, result[track])


def test_airjoint_moved_out_of_station(cfg):
    """station.airjoint_in_station = false (예전 결정 A, 정거장 최우선): 범위와 겹치는 에어조인트는 적용할 때 정거장 밖
    (원래 위치에 가까운 쪽)으로 옮긴다"""
    from core.section_edit import apply_add, find_sections, plan_add
    runner = _run(cfg)
    runner.dataprocessor.station_overrides = {'airjoint_in_station': False}
    for track in ('main', 'sub'):
        start = next(p.pos for p in runner.poledata[track] if p.pos >= 600)
        apply_add(runner, plan_add(runner, track, start, 'airjoint_2span'), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    plan = plan_station(runner, 450, 950)
    assert plan.ok and len(plan.moves) == 2 and not plan.problems
    rng = apply_station(runner, plan, alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert len(rng.moved) == 2
    first, last = rng.positions[0], rng.positions[-1]
    for track in ('main', 'sub'):
        joints = [s for s in find_sections(runner, track) if s.kind and s.kind.id == 'airjoint_2span'
                  and s.start_pos < 1500]
        assert len(joints) == 1
        assert all(not (first <= p.pos <= last) for p in joints[0].poles)        # 정거장 밖
        assert joints[0].end_pos < first                                          # 600m 은 앞쪽이 더 가까움
        assert not [p for p in runner.poledata[track] if p.support == 'beam' and (p.section or p.flowstop)]
    assert not runner.wire_errors


def test_airjoint_kept_in_station_on_beams(cfg):
    """정거장 안 에어조인트 (기본, 사용자 결정 2026-12 — 호남고속 익산 병행 구간): 빔 지지 에어조인트로 그 자리에.
    2·4호주 F형 + AJ형, 3호주 AJ형 둘 (하수강이면 정거장 브래킷 + 하수강 평행틀), 1·5호주 장력장치·지선은 그 빔의 기둥,
    무효선도 기둥 쪽 장력장치로. 전선 오류 없음"""
    from core.section_edit import apply_add, find_sections, plan_add
    from core.station.station_airjoint import AJ_ANCHOR_SPEC
    from enums.component_role import ComponentRole
    from enums.section_type import SectionType, section_role
    runner = _run(cfg)
    starts = {}
    for track in ('main', 'sub'):
        starts[track] = next(p.pos for p in runner.poledata[track] if p.pos >= 600)
        apply_add(runner, plan_add(runner, track, starts[track], 'airjoint_2span'), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    plan = plan_station(runner, 450, 950)
    assert plan.ok and plan.moves == [] and not plan.problems
    rng = apply_station(runner, plan, alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert rng.moved == ()
    settings = runner.dataprocessor.get_station_settings()
    portals = {p.pos: p for p in runner.station_portals}
    for track in ('main', 'sub'):
        joints = [s for s in find_sections(runner, track) if s.kind and s.kind.id == 'airjoint_2span'
                  and s.start_pos < 1500]
        assert len(joints) == 1 and joints[0].start_pos == starts[track]
        poles = joints[0].poles
        assert all(p.support == 'beam' for p in poles)
        for pole in poles:
            role = section_role(pole.section)
            types = sorted(b.bracket_type for b in pole.brackets)
            if role in (SectionType.AJ_2, SectionType.AJ_4):
                assert types == ['AJ', 'F'], (pole.pos, types)
            elif role == SectionType.AJ_MIDDLE:
                assert types == ['AJ', 'AJ'], (pole.pos, types)
            else:
                anchors = [e for e in pole.equipments if e.spec == AJ_ANCHOR_SPEC]
                assert {str(e.role) for e in anchors} == {ComponentRole.TENSION, ComponentRole.GUY}, pole.pos
                at = anchors[0].offset[0]
                if pole.beam_mount in ('hanger', 'shared'):          # 하수강 → 그 빔의 가까운 기둥
                    from core.station.crossover_anchor import _x_of
                    x = _x_of(runner, track, pole.pos)
                    assert any(abs(c.x - (x + at)) < 1e-6 for c in portals[pole.pos].columns), pole.pos
                    assert pole.anchor_gauge == at
            if role in (SectionType.AJ_2, SectionType.AJ_MIDDLE, SectionType.AJ_4) and pole.beam_mount == 'hanger':
                aj = [b for b in pole.brackets if b.bracket_type == 'AJ']
                assert all(b.index == settings['bracket'][b.spec] for b in aj)
                assert any(e.type == '평행틀' for e in pole.equipments)
    assert not runner.wire_errors


def test_flowstop_avoids_beam_poles():
    from core.equipment.anticreepingdevice.anticreeping_device_processor import AnticreepingDeviceProcessor
    from types import SimpleNamespace as P
    poles = [P(support='mast') for _ in range(3)] + [P(support='beam') for _ in range(5)] + [P(support='mast')] * 4
    mid = AnticreepingDeviceProcessor._middle_index(poles)          # 가운데(6)는 빔 → 가장 가까운 기둥 묶음 가운데
    assert mid == 9
    assert AnticreepingDeviceProcessor._middle_index([P(support='mast')] * 7) == 3          # 정거장 없으면 그대로
    assert AnticreepingDeviceProcessor._middle_index([P(support='mast')] + [P(support='beam')] * 5) is None


@pytest.fixture
def cfg_xo(tmp_path):
    return _station_route(tmp_path, crossovers=True)


def test_find_crossovers(cfg_xo):
    from core.station.crossover import find_crossovers
    runner = _run(cfg_xo)
    found = {c.rail: c for c in find_crossovers(runner)}
    assert set(found) == {5, 6}                       # 측선 3·4 는 건넘선이 아님 (양 끝이 다른 선로 위가 아님)
    c5, c6 = found[5], found[6]
    assert (c5.start, c5.end, c5.from_rail, c5.to_rail, c5.mid) == (1200, 1300, 0, 1, 1250)
    assert (c6.from_rail, c6.to_rail) == (3, 0) and 735 <= c6.mid <= 740
    runner.dataprocessor.station_overrides = {}
    assert not find_crossovers(runner, settings={**runner.dataprocessor.get_station_settings(),
                                                 'crossover': {'max_length': 50, 'match_tolerance': 0.6,
                                                               'join_distance': 100, 'insulator': 677,
                                                               'fitting': None}})


def test_crossover_station_beam_and_supports(cfg_xo):
    """정거장 밖 건넘선 = 정거장 구내: 한가운데 빔, 건넘선 선로는 애자·지지금구 + 전선 끝점, 본선·상선은 하수강 따로"""
    from core.station.station_edit import CROSSOVER_SPEC, detect_stations
    from enums.component_role import ComponentRole
    runner = _run(cfg_xo)
    found = detect_stations(runner)
    xo = next(p for p in found.plans if not p.positions)
    assert (xo.start, xo.end, xo.crossover_beams) == (1200, 1300, [1250]) and xo.ok
    assert xo.mounts[1250] == '0 기둥(-3.50) | 1 기둥(+7.90)'               # 바깥 선로는 기둥에 직접 (기본 'outer')
    for plan in found.plans:
        apply_station(runner, plan, alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert not runner.wire_errors and not runner.pole_errors
    for track in ('main', 'sub'):
        pole = _beam_pole(runner, track, 1250)
        assert pole.support == 'beam' and pole.beam_mount == 'column'     # 바깥 선로 → 기둥 (건넘선 쪽 하수강 없음)
    portal = next(p for p in runner.station_portals if p.pos == 1250)
    assert sorted(portal.rails) == [0, 1] and len(portal.columns) == 2
    rail5 = runner.poledata['rail5']
    kinds = [(p.pos, p.beam_mount) for p in rail5]
    # 양 끝 = 분기주축전주(이론교점): 건넘선 전차선도 모선 지지점에 두 번째 브래킷 (KR DR E-03190-02), 가운데 빔은 애자
    assert [p.pos for p in rail5][0] == 1200 and [p.pos for p in rail5][-1] == 1300 and (1250, 'crossover') in kinds
    assert all(p.support == 'beam' and p.beam_mount in ('column', 'shared') and p.brackets
               for p in rail5 if p.pos in (1200, 1300))
    beam = next(p for p in rail5 if p.beam_mount == 'crossover')
    roles = {e.role for e in beam.equipments if e.spec == CROSSOVER_SPEC}
    assert roles == {ComponentRole.INSULATOR, ComponentRole.FIT_MW} and not beam.brackets and beam.mast is None
    insulator = next(e for e in beam.equipments if e.role == ComponentRole.INSULATOR)
    assert insulator.offset == (0.0, pytest.approx(7.36 - 0.082))       # 트러스빔 아랫면에 매담
    assert all(not p.equipments and not p.brackets for p in rail5 if p.beam_mount in ('end', 'track'))
    # 전선: 지지점 사이 모두, 편위 0
    assert len(runner.wire_data['rail5']) == len(rail5) - 1
    # 건넘선 가운데(애자 지지)는 편위 0, 분기주축전주는 두 번째 브래킷 편위 (편위 ±0.2 안)
    assert all(w.offset[0] == 0.0 for span in runner.wire_data['rail5'] if span.pos == 1250 for w in span.wires)
    assert all(abs(w.offset[0]) <= 0.2 + 1e-9 for span in runner.wire_data['rail5'] for w in span.wires)
    # 정거장 안 건넘선(레일 6): 양 끝 분기주축(700·775) 빔과 그 사이 고르게 다시 놓은 빔(738)
    rail6 = runner.poledata['rail6']
    assert [p.pos for p in rail6] == [700, 738, 775] and rail6[1].beam_mount == 'crossover'
    assert all(p.support == 'beam' and p.brackets for p in (rail6[0], rail6[2]))    # 분기주축전주 두 번째 브래킷
    station = next(r for r in runner.station_ranges if r.positions[0] == 540)
    assert 1250 not in station.positions and {700, 738, 775} <= set(station.positions)
    # 삭제하면 건넘선 지지점도 지움
    xo_range = next(r for r in runner.station_ranges if 1250 in r.positions)
    assert xo_range.positions == [1200, 1250, 1300]          # 양 끝 분기주축(이론교점) + 가운데
    remove_station(runner, xo_range.uid, alignment_for)
    assert 'rail5' not in runner.poledata


def test_crossover_wires_verify(cfg_xo, tmp_path):
    from tools.verify import verify
    runner = _run(cfg_xo)
    assert headless.apply_stations(runner, 'auto') == []
    out = tmp_path / 'out'
    headless.write_outputs(runner, str(out), '')
    result = verify(str(out), cfg_xo['coord'] or cfg_xo['alignment'], cfg_xo['rail_info'], 1)
    for track in ('rail5', 'rail6'):
        assert result[track]['wires'] > 0 and result[track]['max_cm'] < 1.0, (track, result[track])


def test_slope_rails_are_not_tracks(tmp_path):
    """사면·지형을 레일로 그린 것(본선과 높이가 다른 레일, 서해선 레일 200·201)은 정거장 선로·건넘선이 아님"""
    from core.station.portal import rails_at, track_blocks
    cfg = _station_route(tmp_path)
    with open(cfg['rail_info'], encoding='utf-8') as f:
        lines = [line.rstrip('\n') for line in f if line.strip()]
    rows = [c for c in (line.split(',') for line in lines) if c[1] == '3']
    for c in rows:              # 레일 3 과 같은 평면 위치, 8m 아래 → 레일 9 (사면)
        lines.append(','.join([c[0], '9', c[2], c[3], str(float(c[4]) - 8.0), c[5]]))
    path = tmp_path / 'rail_info_slope.txt'
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    runner = _run({**cfg, 'rail_info': str(path)})
    main = runner.polyline_with_sta
    assert track_blocks(main, runner.rail_alignments[3], 0.3) and not track_blocks(main, runner.rail_alignments[9], 0.3)
    assert 9 not in rails_at(runner, 600) and 3 in rails_at(runner, 600)


class _FakeAlignment:
    """track_blocks 용 가짜 선형: 블록(25m)별 높이"""
    block = 25

    def __init__(self, heights):
        self.heights = heights
        self.visible_blocks = sorted(heights)

    def elevation(self, b):
        return self.heights[b]


def test_slope_rail_crossing_main_level_is_not_track():
    """사면 레일이 절·성토 경계에서 본선 높이를 비스듬히 지나가는 100~150m (호남고속 74.3km 레일 200·201) 는 선로가
    아님. 같은 높이 앞뒤 높이 차 부호가 같은(내려왔다 다시 내려가는) 구간은 100m 이상이면 선로 그대로"""
    from core.station.portal import TRACK_CROSS_RUN, track_blocks
    blocks = [i * 25.0 for i in range(40)]
    main = _FakeAlignment({b: 0.0 for b in blocks})
    crossing = _FakeAlignment({b: -2.0 + 0.1 * i for i, b in enumerate(blocks)})     # -2.0 → +1.9, 0.3 안은 7블록
    assert not track_blocks(main, crossing, 0.3)
    dip = _FakeAlignment({b: (0.0 if 10 <= i < 16 else -2.0) for i, b in enumerate(blocks)})   # 아래-같은 높이 150m-아래
    assert track_blocks(main, dip, 0.3) == {blocks[i] for i in range(10, 16)}
    long_cross = _FakeAlignment({b: (-2.0 if i < 5 else 2.0 if i >= 5 + TRACK_CROSS_RUN / 25 else 0.0)
                                 for i, b in enumerate(blocks)})
    assert len(track_blocks(main, long_cross, 0.3)) == TRACK_CROSS_RUN / 25


def test_apply_station_rolls_back_on_failure(cfg_xo, monkeypatch):
    """적용 중 실패하면 전주 데이터를 적용 전으로 되돌린다"""
    from core.station import station_edit
    runner = _run(cfg_xo)
    plan = next(p for p in station_edit.detect_stations(runner).plans if p.crossover_beams)
    before = {t: [(p.pos, p.support, p.gauge) for p in ps] for t, ps in runner.poledata.items()}
    poledata = runner.poledata

    def fail(*a, **k):
        raise ValueError('테스트 실패')
    monkeypatch.setattr(station_edit, '_crossover_supports', fail)
    with pytest.raises(ValueError):
        apply_station(runner, plan, alignment_for)
    assert runner.poledata is poledata
    assert {t: [(p.pos, p.support, p.gauge) for p in ps] for t, ps in runner.poledata.items()} == before
    assert not station_edit.station_ranges(runner)



def test_find_turnouts(cfg_xo):
    """이론교점: 분기선 직선부를 모선까지 늘인 점, tg = 기울기, 허용오차 = 0.2/tg (KR DR E-03190-02)"""
    from core.station.turnout import find_turnouts, turnout_positions
    runner = _run(cfg_xo)
    found = {(t.rail, t.parent): t for t in find_turnouts(runner)}
    assert set(found) == {(5, 0), (5, 1), (6, 3), (6, 0)}          # 건넘선 양 끝 (측선 3·4 는 분기 아님)
    t = found[(5, 0)]
    assert t.center == 1200 and t.tan == pytest.approx(0.044, abs=0.002) and t.number == 23
    assert t.tolerance == pytest.approx(0.2 / t.tan)
    assert found[(5, 1)].center == 1300 and found[(6, 3)].center == 700 and found[(6, 0)].center == 775
    assert [pos for pos, _ in turnout_positions(found.values())] == [700, 775, 1200, 1300]


def test_turnout_pole_at_center(cfg_xo):
    """정거장 적용: 이론교점 ± 허용오차 안에 전주가 없으면 가까운 전주를 옮기거나 세워 빔 (본선·상선 같은 측점)"""
    runner = _run(cfg_xo)
    before = [p.pos for p in runner.poledata['main'] if 1150 <= p.pos <= 1350]
    assert 1200 not in before and 1300 not in before
    plan = plan_station(runner, 1200, 1300)
    assert [(pos, round(tol, 1)) for pos, tol, _ in plan.turnout_beams] == [(1200, 4.5), (1300, 4.5)]
    rng = apply_station(runner, plan, alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    for track in ('main', 'sub'):
        for pos in (1200, 1300):
            pole = _beam_pole(runner, track, pos)
            assert pole.support == 'beam'
    assert any('분기주축' in m for m in rng.moved)
    assert {p.pos for p in runner.station_portals} >= {1200, 1250, 1300}
    assert not runner.wire_errors and not runner.pole_errors
    # 분기주축 사이·앞뒤 전주는 고르게 다시 놓아 20m 보다 짧은 경간이 없음, 상선은 본선과 같은 측점
    main = [p.pos for p in runner.poledata['main'] if 1100 <= p.pos <= 1400]
    assert min(b - a for a, b in zip(main, main[1:])) >= 20
    assert [p.pos for p in runner.poledata['sub'] if 1150 <= p.pos <= 1350] == [p for p in main if 1150 <= p <= 1350]
def test_close_rails_share_neighbor_bracket(tmp_path):
    """분기 목처럼 이웃 선로에 붙은 레일(same_track_gap 2.5m 안)은 한 선로 — 단면·짝짓기에서 빼고, 대표 선로 지지점(하수강·기둥)에
    두 번째 브래킷 (KR DR E-03190-02 평면교차). 서해선 홍성 480m: 본선 옆 1.3m 레일과 하수강을 같이 쓰는 짧은 브래킷이
    빔 가운데 매달리던 문제"""
    cfg = _station_route(tmp_path)
    runner0 = headless.build_runner(cfg)
    with contextlib.redirect_stdout(io.StringIO()):
        runner0.base_info_load()
    main = runner0.alignment
    lines = [line.rstrip('\n') for line in open(cfg['rail_info'], encoding='utf-8') if line.strip()]
    for sta, *_ in main:                       # 레일 8: 본선 오른쪽 1.3m, 500~900m
        px, py = main.offset_point(sta, 1.3)
        lines.append(f'{sta},8,{px},{py},{main.elevation(sta)},{1 if 500 <= sta < 900 else 0}')
    path = tmp_path / 'rail_info_close.txt'
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    runner = _run({**cfg, 'rail_info': str(path)})
    plan = plan_station(runner, 450, 950)
    assert plan.ok and all(8 not in rails for rails in plan.rails.values())     # 단면·빔 측점 판정에서 합침
    rng = apply_station(runner, plan, alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    settings = runner.dataprocessor.get_station_settings()
    for pos in rng.positions:
        rail8 = next((p for p in runner.poledata['rail8'] if p.pos == pos), None)
        if rail8 is None:
            continue
        main_pole = _beam_pole(runner, 'main', pos)
        assert main_pole.beam_mount == 'hanger' and main_pole.mast is not None     # 하수강은 본선(대표) 것 하나
        assert rail8.support == 'beam' and rail8.beam_mount == 'shared' and rail8.mast is None
        assert rail8.brackets and rail8.brackets[0].index in settings['bracket'].values()
        # 두 번째 브래킷은 대표 선로 하수강 자리에 (본선 x + 본선 건식게이지 = 레일 8 x + 레일 8 건식게이지)
        assert rail8.gauge + 1.3 == pytest.approx(main_pole.gauge, abs=0.05)
    assert all(8 not in portal.rails for portal in runner.station_portals)
    assert len(runner.wire_data['rail8']) == len(runner.poledata['rail8']) - 1 and not runner.wire_errors


def test_turnout_staggers_between_tracks():
    """직선 분기 목: 두 전차선 편위가 두 궤도 중심 사이 (대표는 붙은 선로 쪽, 붙은 선로는 대표 쪽) — set_turnout_staggers"""
    import pathlib
    import tempfile
    from core.station.station_edit import set_turnout_staggers
    tmp = pathlib.Path(tempfile.mkdtemp())
    cfg = headless.load_config(os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_single_250', 'case.json'))
    runner0 = headless.build_runner(cfg)
    with contextlib.redirect_stdout(io.StringIO()):
        runner0.base_info_load()
    main = runner0.alignment
    curves = [c for c in runner0.curvelist if c[1] != 0] if runner0.curvelist else []
    lines = []
    for key, x in ((3, -5.0), (8, 1.3)):
        for sta, *_ in main:
            px, py = main.offset_point(sta, x)
            lines.append(f'{sta},{key},{px},{py},{main.elevation(sta)},{1 if 100 <= sta < 400 else 0}')
    path = tmp / 'rail_info.txt'
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    runner = _run({**cfg, 'rail_info': str(path)})
    rng = apply_station(runner, plan_station(runner, 100, 400), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    checked = 0
    for pos in rng.positions:
        rail8 = next((p for p in runner.poledata.get('rail8', []) if p.pos == pos), None)
        main_pole = _beam_pole(runner, 'main', pos)
        if rail8 is None or main_pole.radius != 0 or rail8.radius != 0:
            continue
        assert main_pole.brackets[0].stagger > 0 and rail8.brackets[0].stagger < 0     # 서로 마주 보게
        assert 1.3 + rail8.brackets[0].stagger - main_pole.brackets[0].stagger >= 0.1   # 100mm 이상
        checked += 1
    assert checked or curves
    assert set_turnout_staggers(runner, rng, alignment_for) >= 0

def test_crossover_second_bracket_on_mast(cfg_xo):
    """빔이 아닌 일반 전주 측점의 건넘선: 가장 가까운 선로 전주 기둥에 두 번째 브래킷 (support='bracket', 기둥 없음)"""
    from core.model_rebuilder import alignment_for as af
    from core.pole.manual_pole_processor import ManualPoleProcessor
    from core.station.station_edit import _second_bracket_on_mast
    runner = _run(cfg_xo)
    main_pole = next(p for p in runner.poledata['main'] if 1200 < p.pos < 1300)
    al = runner.rail_alignments[5]
    runner.alignment_by_track['rail5'] = al
    pole = ManualPoleProcessor.create_pole(al, runner.dataprocessor, runner.idxlib, runner.curvelist, runner.pitchlist,
                                           runner.structure_list, main_pole.pos, 'x', 0.0, None, 'I', 'rail5', -1)
    _second_bracket_on_mast(runner, pole, main_pole.pos, al)
    assert pole.support == 'bracket' and pole.brackets and pole.mast is None and not pole.equipments
    # 브래킷이 붙는 기둥 = 본선 x + 본선 건식게이지
    from core.station.portal import track_offset
    x = track_offset(runner, 'rail5', main_pole.pos)
    assert x + pole.gauge == pytest.approx(main_pole.gauge, abs=0.05)
    assert pole.base_type == main_pole.base_type
    del af


def _virtual_main_route(tmp_path):
    """본선 레일 0 이 0~1000m 빈 레일(null, 보이지 않는 기준선)이고 실제 선로는 오른쪽 1.3m 레일 8 인 노선
    (서해선 홍성: route.csv 가 .railtype 0;4(null.csv) 로 시작, 1825m '본선시작'). 1500~1550m 는 짧은 null (분기기 오브젝트)"""
    cfg = _station_route(tmp_path)
    runner0 = headless.build_runner(cfg)
    with contextlib.redirect_stdout(io.StringIO()):
        runner0.base_info_load()
    main = runner0.alignment
    lines = [line.rstrip('\n') + ',1' for line in open(cfg['rail_info'], encoding='utf-8') if line.strip()]
    for sta, *_ in main:
        px, py = main.offset_point(sta, 0.0)
        drawn = 0 if sta < 1000 or 1500 <= sta < 1550 else 1
        lines.append(f'{sta},0,{px},{py},{main.elevation(sta)},1,{drawn}')
        px, py = main.offset_point(sta, 1.3)
        lines.append(f'{sta},8,{px},{py},{main.elevation(sta)},{1 if 300 <= sta < 1000 else 0},1')
    path = tmp_path / 'rail_info_virtual.txt'
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return {**cfg, 'rail_info': str(path)}


def test_virtual_main_blocks(tmp_path):
    from core.alignment.rail_alignment import virtual_main_blocks
    cfg = _virtual_main_route(tmp_path)
    blocks = virtual_main_blocks(cfg['rail_info'])
    assert min(blocks) == 0 and max(blocks) == 975 and 1500 not in blocks     # 짧은 null(50m)은 선로 (분기기)
    assert virtual_main_blocks(_station_route(tmp_path)['rail_info']) == set()  # drawn 열 없는 구버전 파서


def test_virtual_main_has_no_catenary(tmp_path):
    """본선이 보이지 않는 기준선인 구간: 본선 전주는 자리만(오브젝트·전선 없음), 정거장 단면에서 본선을 빼고 레일 8 을
    자기 선로로 (본선과 합쳐 두 번째 브래킷을 달지 않음)"""
    runner = _run(_virtual_main_route(tmp_path))
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    hidden = [p for p in runner.poledata['main'] if p.pos < 1000]
    assert hidden and all(p.support == 'wire' and p.mast is None and not p.brackets for p in hidden)
    assert all(p.support == 'mast' for p in runner.poledata['main'] if p.pos >= 1000)
    assert all(w.pos >= 1000 for w in runner.wire_data['main']) and not runner.wire_errors
    plan = plan_station(runner, 450, 950)
    assert plan.ok and all(0 not in rails and 8 in rails for rails in plan.rails.values())
    rng = apply_station(runner, plan, alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert all(p.support == 'wire' for p in runner.poledata['main'] if p.pos < 1000)
    rail8 = [p for p in runner.poledata['rail8'] if p.pos in rng.positions]
    assert rail8 and all(p.support == 'beam' and p.beam_mount in ('hanger', 'shared', 'column') for p in rail8)
    assert all(0 not in portal.rails for portal in runner.station_portals)
    assert len(runner.wire_data['rail8']) == len(runner.poledata['rail8']) - 1 and not runner.wire_errors


def test_outer_tracks_on_columns(cfg):
    """기본 규칙 'outer': 기둥 옆(건식게이지 안) 바깥 선로는 기둥에 직접, 안쪽 선로끼리 하수강 짝 (사용자 결정)"""
    from core.station.bracket_rules import assign_mounts
    from core.station.portal import compose_portal
    settings = _station_settings()
    portal = compose_portal(0, {3: -5.0, 0: 0.0, 1: 4.4, 4: 12.5}, settings)
    mounts, _ = assign_mounts(portal, 'outer', 'hanger', settings['bracket_gauge'], (), settings['gauge'])
    kinds = {k: m.kind for k, m in mounts.items()}
    assert kinds[3] == 'column' and kinds[4] == 'column'          # 양 끝 바깥 선로
    assert {kinds[0], kinds[1]} == {'hanger', 'shared'}           # 안쪽 두 선로는 하수강 하나를 같이
    assert mounts[3].x == pytest.approx(-5.0 - settings['gauge'])
    # 기둥과 선로 사이로 건넘선이 지나면 그 선로는 하수강
    mounts, _ = assign_mounts(portal, 'outer', 'hanger', settings['bracket_gauge'], [-7.0], settings['gauge'])
    assert mounts[3].kind == 'hanger'
    # 기둥이 건식게이지보다 멀면(다른 선로를 피해 바깥으로 옮긴 기둥) 하수강
    far = compose_portal(0, {0: 0.0, 1: 4.4}, settings, obstacles=[7.3])
    mounts, _ = assign_mounts(far, 'outer', 'hanger', settings['bracket_gauge'], (), settings['gauge'])
    assert mounts[0].kind == 'column' and mounts[1].kind == 'hanger'
    runner = _run(cfg)
    rng = apply_station(runner, plan_station(runner, 450, 950), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert rng.rules(runner.dataprocessor.get_station_settings())[0] == 'outer'
    col = [p for t in runner.poledata for p in runner.poledata[t] if p.support == 'beam' and p.beam_mount == 'column']
    assert col and all(p.mast is None and p.brackets for p in col) and not runner.wire_errors


def _station_settings():
    from dataset.dataset_getter import DatasetGetter
    return DatasetGetter({}).get_station_settings()


def test_column_bracket_matches_column_gauge(cfg):
    """기둥에 직접 단 브래킷은 기둥 거리에 맞는 브래킷 — 토공이라도 3.5m 정거장 기둥이면 3.5m(교량 표) 브래킷"""
    runner = _run(cfg)
    apply_station(runner, plan_station(runner, 450, 950), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    dp = runner.dataprocessor
    table = dp.dataset['mast']['gauge']
    col = [p for t in runner.poledata for p in runner.poledata[t] if p.support == 'beam' and p.beam_mount == 'column']
    assert col
    for pole in col:
        want = min((k for k, g in table.items() if k != '터널' and g >= abs(pole.gauge) - 0.1),
                   key=lambda k: table[k], default=max((k for k in table if k != '터널'), key=lambda k: table[k]))
        for bracket in pole.brackets:
            assert bracket.index == dp.get_bracket_codes('일반개소', want, bracket.bracket_type)
    assert any(abs(abs(p.gauge) - 3.5) < 0.01 and p.structure == '토공' for p in col)   # 토공 위 3.5m 기둥이 있음


def test_crossover_anchor(cfg_xo):
    """건넘선 전차선 인류 (KR DR E-03190-02 평면교차): 분기주축전주(D)에서 분기기 앞쪽으로 모선을 따라 C(편위 0)·B(F형 무효선)
    ·A(장력장치·지선) — 모선 전주에 붙이고 건넘선 전선은 모선 경간에 (건넘선 레일이 아직 없는 곳)"""
    from core.station.crossover_anchor import XO_SPEC
    from core.station.station_edit import detect_stations
    runner = _run(cfg_xo)
    for plan in detect_stations(runner).plans:
        apply_station(runner, plan, alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert not runner.wire_errors
    anchors = [a for r in runner.station_ranges for a in r.anchors]
    assert {(a['rail'], a['end']) for a in anchors} == {(5, 1200.0), (5, 1300.0), (6, 700.0), (6, 775.0)}
    f = runner.dataprocessor.get_airjoint_offset('F형_시점')
    for a in anchors:
        by_pos = {p.pos: p for p in runner.poledata[a['parent']]}
        key = f"XO{a['rail']}{'+' if a['dir'] > 0 else '-'}"
        roles = [r for _, r in a['poles']]
        assert roles == ['C', 'B', 'A']
        assert [(p - a['D']) * a['dir'] > 0 for p, _ in a['poles']] == [True] * 3      # 분기기 앞쪽으로
        c, b, anchor = (by_pos[p] for p, _ in a['poles'])
        # 에어조인트 규칙 (사용자 결정): C = 3호주처럼 모선·건넘선 ±AJ형_중간, B = 2·4호주처럼 모선 AJ형·건넘선 F형
        mid = runner.dataprocessor.get_airjoint_offset('AJ형_중간1')
        start = runner.dataprocessor.get_airjoint_offset('AJ형_시점')
        f_h = runner.dataprocessor.get_airjoint_f_bracket_height() or 0
        assert abs(c.wire_offsets[key][0]) == pytest.approx(mid['x']) and c.wire_offsets[key][1] == 0.0
        assert c.wire_offsets['CW'][0] == pytest.approx(-c.wire_offsets[key][0])        # 모선은 반대쪽
        assert abs(b.wire_offsets[key][0]) == pytest.approx(f['x']) and b.wire_offsets[key][1] == pytest.approx(f['y'])
        assert b.wire_offsets['CW'][0] == pytest.approx(start['x'] * (1 if b.wire_offsets[key][0] > 0 else -1))
        assert [x.role for x in c.brackets] == [ComponentRole.BRACKET_AJ] * 2
        assert [x.role for x in b.brackets] == [ComponentRole.BRACKET_AJ, ComponentRole.BRACKET_F]
        assert b.brackets[1].offset == (0, f_h) and c.brackets[1].offset == (0, mid.get('y', 0))
        # F형은 무효선 편위 방향으로 (에어조인트 규칙): 브래킷 로컬 −x(기둥 쪽) F(S)=I, +x F(L)=O
        from core.station.crossover_anchor import _bracket_index
        local = -b.wire_offsets[key][0] if b.side == 1 else b.wire_offsets[key][0]
        assert b.brackets[1].index == _bracket_index(runner, b, 'I' if local < 0 else 'O', 'F')
        assert all(x.fittings for x in c.brackets + b.brackets)                       # 에어조인트 금구
        # 브래킷 측점도 에어조인트처럼 (기둥 전주): C ±0.8, B ±0.528 — 건넘선 브래킷이 인류(A) 쪽, 평행틀 1.6m·1m
        from core.pole import pole_units
        for pole, d in ((c, 0.8), (b, 0.528)):
            stations = {x.spec == XO_SPEC: dpos for x, dpos in pole_units.bracket_stations(pole)}
            if pole.support == 'mast':
                assert stations == {True: pytest.approx(d * a['dir']), False: pytest.approx(-d * a['dir'])}
                assert any(e.type == '평행틀' and e.spec == XO_SPEC for e in pole.equipments)
            else:                                  # 빔 지지(하수강·빔 기둥)도 평행틀 (bracket_frames)
                assert stations == {True: pytest.approx(d * a['dir']), False: pytest.approx(-d * a['dir'])}
                assert any(e.type == '평행틀' for e in pole.equipments)
        kinds = sorted(e.role for e in anchor.equipments if e.spec == XO_SPEC)
        assert kinds == sorted([ComponentRole.TENSION, ComponentRole.GUY])
        assert key in by_pos[a['D']].wire_offsets
        labels = [w.label for s in runner.wire_data[a['parent']] if (s.pos - a['D']) * a['dir'] >= 0
                  and abs(s.pos - a['D']) <= 200 for w in s.wires if '건넘선' in (w.label or '')]
        assert '건넘선 무효전차선' in labels and '건넘선 전차선' in labels
    # 인류하는 끝의 건넘선 레일 끝점(분기주축 바깥)은 없음 — 분기주축과 같은 측점이면 그 지지점이 이음점
    rail6 = runner.poledata['rail6']
    assert [p.pos for p in rail6] == [700, 738, 775] and rail6[1].beam_mount == 'crossover'
    assert all(p.support == 'beam' and p.brackets for p in (rail6[0], rail6[2]))    # 분기주축전주 두 번째 브래킷
    # 정거장을 지우면 rebuild 때 인류 구성품도 사라짐
    for rng in list(runner.station_ranges):
        remove_station(runner, rng.uid, alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert not any(x.spec == XO_SPEC for ps in runner.poledata.values() for p in ps for x in p.brackets + p.equipments)
    assert not any(k.startswith('XO') for ps in runner.poledata.values() for p in ps for k in (p.wire_offsets or {}))
    # C·B 모선 전주는 원래 브래킷(AJ형 아님)과 편위로 되돌아감
    assert not any('CW_XO' in (p.wire_offsets or {}) for ps in runner.poledata.values() for p in ps)
    assert not any(x.role == ComponentRole.BRACKET_AJ for p in runner.poledata['main'] for x in p.brackets
                   if 1000 <= p.pos <= 1200)


def test_shared_support_brackets_get_frame(tmp_path):
    """한 지지점(빔 기둥·하수강)에 같은 방향 브래킷 둘 — 분기 목의 대표 + 붙은 선로 — 은 에어조인트처럼 측점 ±0.528 에
    나누고 평행틀 (서해선 34468m 브래킷이 겹쳐 공중에 뜬 것처럼 보임). 등을 맞댄 하수강 짝은 그대로"""
    from core.pole import pole_units
    from core.station.bracket_frames import FRAME_SPEC
    cfg = _station_route(tmp_path)
    runner0 = headless.build_runner(cfg)
    with contextlib.redirect_stdout(io.StringIO()):
        runner0.base_info_load()
    main = runner0.alignment
    lines = [line.rstrip('\n') for line in open(cfg['rail_info'], encoding='utf-8') if line.strip()]
    for sta, *_ in main:                       # 레일 8: 본선 오른쪽 1.3m, 500~900m (분기 목)
        px, py = main.offset_point(sta, 1.3)
        lines.append(f'{sta},8,{px},{py},{main.elevation(sta)},{1 if 500 <= sta < 900 else 0}')
    path = tmp_path / 'rail_info_close.txt'
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    runner = _run({**cfg, 'rail_info': str(path)})
    rng = apply_station(runner, plan_station(runner, 450, 950), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    checked = 0
    for pos in rng.positions:
        rail8 = next((p for p in runner.poledata['rail8'] if p.pos == pos), None)
        main_pole = _beam_pole(runner, 'main', pos)
        if rail8 is None or not rail8.brackets:
            continue
        own = [d for _, d in pole_units.bracket_stations(main_pole)]
        follower = [d for _, d in pole_units.bracket_stations(rail8)]
        assert sorted(own + follower) == [pytest.approx(-0.528), pytest.approx(0.528)]
        frames = [e for p in (main_pole, rail8) for e in p.equipments if e.spec == FRAME_SPEC]
        assert len(frames) == 1 and frames[0].type == '평행틀'
        checked += 1
    assert checked and not runner.wire_errors
    # 등을 맞댄 하수강 짝(상선·레일 4 등)은 측점 그대로
    assert all(d == 0 for p in runner.poledata['sub'] if p.pos in rng.positions
               for _, d in pole_units.bracket_stations(p))


def test_platform_columns(cfg, tmp_path):
    """승강장(form_info.txt — 노선 .Form) 위 기둥·전주 = 홈겸용주 (VE 14): 섬식 승강장이면 간격이 좁아도 그 위에 중간
    기둥, 승강장 위 전주는 기초 없이 '홈겸용주'"""
    import shutil
    from bve.bvecsv import BVECSV
    from core.station.platform import load_platforms
    info = tmp_path / 'info'
    info.mkdir()
    shutil.copy(cfg['rail_info'], info / 'rail_info.txt')
    rows = [f'{b},3,0,0,1' for b in range(650, 800, 25)]          # 레일 3(−5m)·본선 사이 섬식 (간격 5m < 6m)
    rows += [f'{b},0,-1,0,1' for b in range(1500, 1600, 25)]        # 본선 왼쪽 상대식 (openBVE −1 = L)
    (info / 'form_info.txt').write_text('\n'.join(rows) + '\n', encoding='utf-8')
    assert load_platforms(str(info / 'form_info.txt'))[1500.0] == [(0, 'L')]
    runner = _run({**cfg, 'rail_info': str(info / 'rail_info.txt')})
    rng = apply_station(runner, plan_station(runner, 450, 950), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    edge = runner.dataprocessor.get_station_settings()['platform']['edge']
    island = [p for p in runner.station_portals if 650 <= p.pos < 800]
    assert island and all(any(c.on_platform and c.x == pytest.approx(-2.5, abs=0.05) and c.position == 'middle'
                               for c in p.columns) for p in island)          # 승강장 가운데 (−5+1.7 ~ −1.7)
    others = [p for p in runner.station_portals if p.pos in rng.positions and not 650 <= p.pos < 800]
    assert not any(c.on_platform for p in others for c in p.columns)
    masts = [p for p in runner.poledata['main'] if 1500 <= p.pos < 1600]
    assert masts and all(p.on_platform and p.mast.base is None and '홈겸용주' in p.mast.spec for p in masts)
    assert -edge > masts[0].gauge                                    # 본선 왼쪽 전주가 승강장(−1.7 ~ −7.7) 위
    other = next(p for p in runner.poledata['main'] if p.pos > 1700 and p.support == 'mast')
    assert not other.on_platform and other.mast.base is not None
    csv = BVECSV(runner.poledata['main'], runner.wire_data['main'], 0)
    with contextlib.redirect_stdout(io.StringIO()):
        lines = csv.create_pole_csv()
    assert any(f',;{masts[0].post_number} (홈겸용주)' in line for line in lines)


def test_station_column_bands(cfg):
    """정거장 기둥에 직접 단 브래킷 → 기둥마다 가동브래킷용밴드 상·하부 한 벌 (station.mast.spec, mast.band 높이)"""
    from core.station.column_bands import BAND_SPEC
    from core.station.crossover_anchor import _x_of
    runner = _run(cfg)
    apply_station(runner, plan_station(runner, 450, 950), alignment_for)
    for _ in range(2):                         # rebuild 를 거듭해도 한 벌
        with contextlib.redirect_stdout(io.StringIO()):
            rebuild(runner)
    dp = runner.dataprocessor
    size = dp.get_station_settings()['mast']['spec']
    want = set(dp.get_mast_band_index(band_type='가동브래킷용', size=size).values())
    assert want and None not in want
    columns = {}
    for track, poles in runner.poledata.items():
        for p in poles:
            if p.support == 'beam' and p.beam_mount == 'column' and p.brackets:
                key = (p.pos, round(_x_of(runner, track, p.pos) + p.gauge, 1))
                columns.setdefault(key, []).extend(e for e in p.equipments if e.spec == BAND_SPEC)
    assert columns
    for bands in columns.values():
        assert {e.index for e in bands} == want and len(bands) == len(want)
        assert all(e.role == ComponentRole.BAND_BRACKET for e in bands)
    # 하부 밴드 높이 = 기둥 브래킷을 고른 구조물 표 (토공 위 3.5m 기둥 → 교량 OPG3.5 → 하부 4.9)
    from core.station.station_processor import column_bracket_structure
    for track, poles in runner.poledata.items():
        for p in poles:
            bands = [e for e in p.equipments if e.spec == BAND_SPEC]
            if bands:
                table = dp.get_mast_band_offset(band_type='가동브래킷용',
                                                current_structure=column_bracket_structure(dp, p.gauge, p.structure))
                assert sorted(e.offset[1] for e in bands) == sorted(table.values())
    # 하수강 지지(기둥 아님)에는 없음
    assert not any(e.spec == BAND_SPEC for ps in runner.poledata.values() for p in ps
                   if p.beam_mount in ('hanger', 'shared') for e in p.equipments)


def test_station_350_beam_airjoint(tmp_path):
    """350급 빔 지지 에어조인트: 2·3·4호주 F형·AJ형도 350급 계산 (하수강 면 0.05, 상부 고리 7.28), 메시 이름은 가동브래킷350.
    상부 고리 검사는 역구간 장주도 규칙 — 3호주 위 조가선 7.08 + 여유 0.47 보다 낮아도 장주도 하한(min_upper 7.28) 이상이면
    경고 없음, 하한을 올리면 경고"""
    import pandas as pd
    from core.parts.cantilever350_poles import pole_cantilevers
    from core.section_edit import apply_add, plan_add
    from enums.section_type import SectionType, section_role
    from tests.test_cantilever350_poles import NAMES
    from xref_module.index_libmgr import IndexLibrary
    runner = headless.build_runner({**_station_route(tmp_path), 'speed': 350})
    runner.dataprocessor.station_overrides = {'beams_at_turnouts_only': False}   # 빔 단면을 시험 (mast_zone 은 따로)
    runner.idxlib = IndexLibrary(pd.DataFrame([{'인덱스': i, '파일명': n, '경로': n + '.csv'} for i, n in NAMES]))
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    start = next(p.pos for p in runner.poledata['main'] if p.pos >= 600)
    apply_add(runner, plan_add(runner, 'main', start, 'airjoint_2span'), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    apply_station(runner, plan_station(runner, 450, 950), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    results = {r.pole.uid: r for r in pole_cantilevers(runner)}
    joint = [p for p in runner.poledata['main'] if p.section is not None and p.support == 'beam']
    assert len(joint) == 5
    for pole in joint:
        role = section_role(pole.section)
        items = results[pole.uid].items
        assert len(items) == (1 if role in (SectionType.AJ_START, SectionType.AJ_END) else 2), pole.pos
        assert all(i.bracket is not None and i.cantilever.hinge_upper[1] == pytest.approx(7.28) for i in items)
        if pole.beam_mount == 'hanger':
            assert all(i.cantilever.gauge == pytest.approx(abs(pole.gauge) - 0.05) for i in items)
        if role == SectionType.AJ_MIDDLE:
            assert {i.name for i in items} == {'AJ형_중간1', 'AJ형_중간2'}
        assert not results[pole.uid].warnings, (pole.pos, results[pole.uid].warnings)
        for b in pole.brackets:
            assert b.bracket_name.startswith('가동브래킷350-'), (pole.pos, b.bracket_name)
    assert not runner.wire_errors
    station = runner.dataprocessor.dataset.setdefault('station', {})
    station['portal_beam'] = {**(station.get('portal_beam') or {}), 'min_upper': 7.6}
    results = {r.pole.uid: r for r in pole_cantilevers(runner)}
    middle = [p for p in joint if section_role(p.section) == SectionType.AJ_MIDDLE]
    assert middle and all(any('상부 고리' in w for w in results[p.uid].warnings) for p in middle)


def test_station_350_crossover_anchor_brackets(tmp_path):
    """350급 건넘선 인류 C·B 브래킷도 계산 (C = 3호주처럼 AJ형 I·O 작용 높이, B = 모선 AJ형 + 들린 F형) — 기둥·빔 지지 모두.
    계산 못 한 브래킷(라이브러리 오브젝트 그대로) 경고 없음"""
    import pandas as pd
    from core.parts.cantilever350_poles import pole_cantilevers, unsolved
    from core.station.crossover_anchor import XO_SPEC
    from core.station.station_edit import detect_stations
    from tests.test_cantilever350_poles import NAMES
    from xref_module.index_libmgr import IndexLibrary
    runner = headless.build_runner({**_station_route(tmp_path, crossovers=True), 'speed': 350})
    runner.idxlib = IndexLibrary(pd.DataFrame([{'인덱스': i, '파일명': n, '경로': n + '.csv'} for i, n in NAMES]))
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    for plan in detect_stations(runner).plans:
        apply_station(runner, plan, alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    results = pole_cantilevers(runner)
    by_bracket = {id(i.bracket): i for r in results for i in r.items if i.bracket is not None}
    anchors = [a for r in runner.station_ranges for a in r.anchors]
    assert anchors
    lift = runner.dataprocessor.get_airjoint_offset('F형_시점')['y']
    for a in anchors:
        by_pos = {p.pos: p for p in runner.poledata[a['parent']]}
        for pos, role in a['poles']:
            pole = by_pos[pos]
            if role not in ('C', 'B'):
                continue
            xo = next(b for b in pole.brackets if b.spec == XO_SPEC)
            item = by_bracket.get(id(xo))
            assert item is not None, (pole.pos, pole.support)
            own = [by_bracket[id(b)] for b in pole.brackets if b is not xo]
            assert len(own) == 1 and own[0].role == 'run'
            if role == 'C':
                assert item.name == '건넘선인류_C' and item.role == 'run'
                assert {item.bracket_type, own[0].bracket_type} == {'I', 'O'}
            else:
                assert item.name == '건넘선인류_B' and item.role == 'f'
                assert item.cantilever.cw[1] - own[0].cantilever.cw[1] == pytest.approx(abs(lift))
    assert not unsolved(runner, results)


def test_station_350_portal_hanger_and_brackets(tmp_path):
    """350급 정거장 4단계: 포탈빔 하수강 = 파라메트릭 A12D01 (위끝 빔 윗면, 아래끝 ≤ 하부 밴드 − 0.05 인 가장 짧은 길이),
    하수강·짝·기둥 브래킷 모두 350급 계산 메시 — 전주면 = 하수강 면(0.05)·H형강 면(0.15), 상부 고리 7.28 (장주도)"""
    import pandas as pd
    from bve.bracket350_files import write_mast350_files
    from core.parts.cantilever350_poles import pole_cantilevers, quantity_rows
    from tests.test_cantilever350_poles import NAMES
    from xref_module.index_libmgr import IndexLibrary
    runner = headless.build_runner({**_station_route(tmp_path), 'speed': 350})
    runner.dataprocessor.station_overrides = {'beams_at_turnouts_only': False}   # 빔 단면을 시험 (mast_zone 은 따로)
    runner.idxlib = IndexLibrary(pd.DataFrame([{'인덱스': i, '파일명': n, '경로': n + '.csv'} for i, n in NAMES]))
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    apply_station(runner, plan_station(runner, 450, 950), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    portal = next(p for p in runner.station_portals if 4 in p.rails)
    poles = {t: next(p for p in ps if p.pos == portal.pos) for t, ps in runner.poledata.items()}
    main, sub = poles['main'], poles['sub']
    assert (main.beam_mount, sub.beam_mount, poles['rail3'].beam_mount) == ('hanger', 'shared', 'column')
    # 하수강: A10D04 윗면 8.07, 하부 고리 5.08 (X1 = 2.15 − 0.2 ≤ 2.8 → m 0) − f 0.11 − 0.05 = 4.92 → 3.25 (MARK 103)
    assert main.mast.mesh[0] == '하수강350' and main.mast.mesh[3:5] == (3.25, '103')
    assert main.mast.offset[1] == pytest.approx(4.82) and main.mast.name == '하수강350-A12D01-103-100-3.25m'
    results = {r.pole.uid: r for r in pole_cantilevers(runner)}
    hanger_c = results[main.uid].items[0].cantilever
    column_c = results[poles['rail3'].uid].items[0].cantilever
    assert hanger_c.gauge == pytest.approx(2.15) and hanger_c.hinge_upper[1] == pytest.approx(7.28)
    assert hanger_c.hinge_lower[1] == pytest.approx(5.08)
    assert column_c.gauge == pytest.approx(3.35) and column_c.hinge_lower[1] == pytest.approx(5.19)   # X1 3.15 → m 0.11
    assert results[sub.uid].items[0].cantilever.gauge == pytest.approx(2.15)
    for pole in (main, sub, poles['rail3'], poles['rail4']):
        assert pole.brackets[0].bracket_name.startswith('가동브래킷350-')
    hangers = [r for r in quantity_rows(list(results.values())) if r[0] == '하수강']
    assert hangers and hangers[0][2] == 'A12D01 MARK 103 3.25m' and hangers[0][3] == '사각파이프 100x100x6'
    # 재계산해도 같은 하수강·인덱스, 목록·메시에 하수강
    index = main.mast.index
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert main.mast.index == index and main.mast.mesh[3] == 3.25
    written = write_mast350_files(runner, str(tmp_path))
    listing = open(written['list'], encoding='utf-8').read()
    assert f'.freeobj({index})' in listing and '하수강350-A12D01-103-100-3.25m' in listing
    mesh = open(os.path.join(written['mesh_dir'], '하수강350-A12D01-103-100-3.25m.csv'), encoding='utf-8').read()
    assert 'MARK 103' in mesh and mesh.count('CreateMeshBuilder') == 4          # 사각파이프 네 벽


def test_station_350_portal_feeder_and_fpw(tmp_path):
    """350급 정거장 5단계 (호남고속 역구내 표준장주도): 본선·상선마다 원래 전주 쪽 선로 + 0.39 에 전주대용물(고정 하수강
    A04D49 + 팔 1.213 + 현수애자 0.76) — 팔 = 빔 아랫면 7.52 + 2.55, 급전선 (±1.603, 9.31). 보호선은 그쪽 바깥 기둥
    지지크램프 (H형강 면 0.15 + 0.049, 높이 5.505), 기둥 메시에 크램프 (이름 -FPWL/-FPWR)"""
    import pandas as pd
    from bve.bracket350_files import write_mast350_files
    from bve.station_csv import column_name
    from core.parts.cantilever350_poles import pole_cantilevers, quantity_rows
    from core.station import mesh
    from tests.test_cantilever350_poles import NAMES
    from xref_module.index_libmgr import IndexLibrary
    runner = headless.build_runner({**_station_route(tmp_path), 'speed': 350})
    runner.dataprocessor.station_overrides = {'beams_at_turnouts_only': False}   # 빔 단면을 시험 (mast_zone 은 따로)
    runner.idxlib = IndexLibrary(pd.DataFrame([{'인덱스': i, '파일명': n, '경로': n + '.csv'} for i, n in NAMES]))
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    apply_station(runner, plan_station(runner, 450, 950), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    portal = next(p for p in runner.station_portals if 4 in p.rails)
    main = next(p for p in runner.poledata['main'] if p.pos == portal.pos)
    sub = next(p for p in runner.poledata['sub'] if p.pos == portal.pos)
    for pole, side in ((main, -1), (sub, 1)):
        frame = next(e for e in pole.equipments if e.mesh)
        assert frame.mesh[0] == '전주대용물350' and frame.mesh[3] == pytest.approx(2.69)
        assert frame.offset == (pytest.approx(side * 0.39), pytest.approx(7.38))
        assert frame.rotation == (180 if side > 0 else 0) and frame.name.startswith('전주대용물350-A04D49')
        assert pole.wire_offsets['AF'] == (pytest.approx(side * 1.603), pytest.approx(9.31))
        column = portal.columns[0] if side < 0 else portal.columns[-1]
        x = portal.rails[0 if pole is main else 1]
        assert pole.wire_offsets['FPW'] == (pytest.approx(column.x - x + side * 0.199), pytest.approx(5.505))
        assert column.fpw == side and column_name(column).endswith('-FPWL' if side < 0 else '-FPWR')
    # 기둥 메시: 크램프는 바깥 (왼쪽 기둥 −x, 오른쪽 기둥은 돌려 +x)
    left = mesh.column_mesh(portal.columns[0], runner.dataprocessor.get_station_settings()).lines
    right = mesh.column_mesh(portal.columns[-1], runner.dataprocessor.get_station_settings()).lines
    assert any('보호선 지지크램프' in ln for ln in left) and 'RotateAll, 0, 1, 0, 180,' in right
    assert not any('RotateAll' in ln for ln in left)
    # AF 전선이 전주대용물 현수점에서 시작, 물량표·목록
    rows = quantity_rows(pole_cantilevers(runner))
    frames = [r for r in rows if r[1] == '전주대용물']
    assert frames and frames[0][2] == '고정 하수강 A04D49 2.69m' and frames[0][4] >= 2
    listing = open(write_mast350_files(runner, str(tmp_path))['list'], encoding='utf-8').read()
    assert '전주대용물350-A04D49-125-2.69m' in listing
    assert runner.wire_errors == [] if hasattr(runner, 'wire_errors') else True


def test_mast_zone_helpers():
    """빔은 분기구간만: 다른 선로 개별 전주 측점 = 평행 측점에 닿는 경간 가운데, 방향 = 본선·상선 쪽 (승강장이면 반대)"""
    from core.station.mast_zone import beams_at_turnouts_only, check_beam_mode, mast_side, side_mast_positions
    assert side_mast_positions([0, 50, 100, 150, 200], {100, 150}) == [75, 125, 175]
    assert mast_side(-6.5, [0.0, 4.8], [], 3.27) == 1 and mast_side(11.3, [0.0, 4.8], [], 3.27) == -1
    assert mast_side(-6.5, [0.0, 4.8], [(-4.0, -2.0)], 3.27) == -1          # 안쪽 자리가 승강장이면 바깥
    assert mast_side(-5.0, [0.0, 4.4], [], 3.27, [0.0, 4.4]) == -1         # 안쪽은 본선에서 1.73m — 바깥
    assert mast_side(-5.0, [0.0], [(-9.0, -7.0)], 3.27, [0.0]) is None    # 둘 다 안 됨
    assert beams_at_turnouts_only('', {'beams_at_turnouts_only': True})
    assert not beams_at_turnouts_only('all', {'beams_at_turnouts_only': True})
    assert beams_at_turnouts_only('turnout', {})
    with pytest.raises(ValueError):
        check_beam_mode('bogus')


def test_station_350_parallel_tracks_on_masts(tmp_path):
    """350급 정거장 (railway_350 station.beams_at_turnouts_only): 선로가 평행한 측점은 빔 없이 본선·상선 원래 전주,
    다른 선로는 본선 전주와 엇갈린 측점에 개별 전주 (사용자 결정 2026-12, 호남고속 공주 승강장)"""
    from core.station.mast_zone import MAST_CLEARANCE
    from core.station.portal import rails_at
    runner = headless.build_runner({**_station_route(tmp_path), 'speed': 350})
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    plan = plan_station(runner, 450, 950)
    assert any('빔은 분기구간만' in n for n in plan.notes)
    rng = apply_station(runner, plan, alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert rng.mast_positions and not set(rng.mast_positions) & set(rng.positions)
    assert not {p.pos for p in runner.station_portals} & set(rng.mast_positions)
    main = {p.pos: p for p in runner.poledata['main']}
    assert all(getattr(main[pos], 'support', 'mast') == 'mast' for pos in rng.mast_positions)
    side = [(t, p) for t, ps in runner.poledata.items() if t.startswith('rail') for p in ps
            if getattr(p, 'support', 'mast') == 'mast']
    assert side
    for track, pole in side:
        assert pole.pos not in main                                     # 본선 전주와 엇갈림
        key = int(track.removeprefix('rail'))
        rails = rails_at(runner, pole.pos)
        at = rails[key] + pole.gauge
        assert all(abs(x - at) >= MAST_CLEARANCE for k, x in rails.items() if k != key)
        assert pole.brackets and not [e for e in pole.equipments if e.type == '급전선설비']
    assert not runner.wire_errors and not runner.pole_errors
    # 정거장별로 빔 전 구간
    runner2 = headless.build_runner({**_station_route(tmp_path), 'speed': 350})
    with contextlib.redirect_stdout(io.StringIO()):
        runner2.run()
    rng2 = apply_station(runner2, plan_station(runner2, 450, 950, beams='all'), alignment_for)
    assert rng2.mast_positions == [] and '빔 전 구간' in rng2.rules_label
