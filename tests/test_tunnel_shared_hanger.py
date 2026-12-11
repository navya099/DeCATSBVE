"""복선 터널 (일반개소·에어조인트·에어섹션): 선로 사이 가운데 하수강 하나에 두 선로 브래킷
(core/pole/tunnel_shared_hanger.py). 편위는 그대로 — 곡선당김금구 훅(F형은 조가선 지지금구)이 브래킷 파이프 범위
안일 때만 합치고, 아니면 선로마다 하수강"""
import contextlib
import io
import os

import pandas as pd
import pytest

from bve.bvecsv import BVECSV
from core.model_rebuilder import alignment_for, rebuild
from core.parts.brackets import arm_misfits, hook, messenger_misfits, tube, tunnel_misfits
from core.parts.catalog import load_catalog
from core.parts.checks import TOLERANCE
from core import section_edit
from core.pole.pole_edit import regenerate
from core.pole.tunnel_shared_hanger import _hangers, _is_hanger
from core.tracks import MAIN, SUB, rail_index, track_keys
from dataset.dataset_getter import DatasetGetter
from tools import headless
from xref_module.index_libmgr import IndexLibrary

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROUTE = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_route')
NAMES = {633: 'I-TN-곡선용', 634: 'O-TN-곡선용', 1400: '터널하수강', 1293: '일반철도I곡선당김금구L',
         1294: '일반철도I곡선당김금구R', 599: '일반철도O곡선당김금구L', 609: '일반철도O곡선당김금구R',
         1325: 'CAKO250-Tn-AJ-I', 1326: 'CAKO250-Tn-AJ-O', 1280: '곡선당김금구', 1283: '곡선당김금구R',
         303: '일반철도F형곡선당김금구L', 1292: '일반철도F형곡선당김금구R', 1290: 'CAKO250-Tn-F(S)',
         1291: 'CAKO250-Tn-F(L)', 1279: '조가선지지금구-에어조인트용', 1281: '조가선지지금구-무효인상용'}


def run(speed, track_distance, idxlib=True):
    cfg = {'coord': os.path.join(ROUTE, 'bve_coordinates.txt'), 'curve': os.path.join(ROUTE, 'curve_info.txt'),
           'pitch': os.path.join(ROUTE, 'pitch_info.txt'), 'structure': os.path.join(ROUTE, 'structure.xlsx'),
           'speed': speed, 'mode': 'double', 'main_direction': 'L', 'tunnel_direction': 'L',
           'track_distance': track_distance, 'start': 0, 'end': 3000}
    runner = headless.build_runner(cfg)
    if idxlib:
        runner.idxlib = IndexLibrary(pd.DataFrame([{'인덱스': i, '파일명': n, '경로': n + '.csv'}
                                                   for i, n in NAMES.items()]))
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    return runner


def _rebuild(runner):
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)


def tunnel_pairs(runner):
    subs = {p.pos: p for p in runner.poledata[SUB]}
    return [(m, subs[m.pos]) for m in runner.poledata[MAIN]
            if m.structure == '터널' and m.section is None and m.pos in subs]


def csv_lines(runner):
    out = []
    for track in track_keys(runner):
        saver = BVECSV(runner.poledata[track], runner.wire_data[track], track_index=rail_index(runner, track))
        with contextlib.redirect_stdout(io.StringIO()):
            saver.create_pole_csv()
            out += saver.lines
            saver.create_wire_csv()
            out += saver.lines
        assert not saver.errors
    return out


@pytest.mark.parametrize('speed,distance', [(150, 4.0), (150, 4.8), (250, 4.0), (250, 4.3)])
def test_one_center_hanger_keeps_stagger(speed, distance):
    before = {(p.track, p.pos): p.brackets[0].stagger for m, s in tunnel_pairs(run(speed, distance, idxlib=False))
              for p in (m, s)}
    runner = run(speed, distance)
    catalog = load_catalog()
    pairs = tunnel_pairs(runner)
    assert pairs
    for main, sub in pairs:
        assert sub.mast is None and len(sub.removed_hangers) == 1               # 하수강은 본선 전주에만
        assert main.mast.offset[0] == pytest.approx(distance / 2)                # 선로 사이 가운데
        assert sub.removed_hangers[0][1].offset[0] == sub.gauge                  # 보관은 원래 자리
        for pole in (main, sub):
            bracket = pole.brackets[0]
            assert bracket.stagger == before[(pole.track, pole.pos)]             # 편위 그대로
            lo, hi, _ = tube(bracket, runner.idxlib, catalog)
            assert lo - TOLERANCE <= hook(bracket, runner.idxlib, catalog)[0] <= hi + TOLERANCE  # 훅이 파이프 위 (조립 허용 2cm)
        assert not arm_misfits(main, runner.idxlib, catalog, TOLERANCE)
        assert not tunnel_misfits(main, runner.idxlib, catalog, TOLERANCE)
        assert any(e.type == '급전선설비' for e in sub.equipments)              # 상선 급전선설비는 그대로
    assert not runner.pole_errors and not runner.wire_errors and not runner.assembly_errors
    csv_lines(runner)


def test_hook_off_tube_keeps_hanger_per_track():
    runner = run(250, 4.8)          # 250급 I형 파이프가 짧아 가운데(2.4m)로 옮기면 훅이 파이프 밖
    pairs = tunnel_pairs(runner)
    assert pairs
    for main, sub in pairs:
        assert main.mast is not None and sub.mast is not None and main.mast_shift == 0
        assert main.mast.offset[0] == main.gauge
    assert not runner.assembly_errors


def test_without_catalog_names_no_merge():
    runner = run(150, 4.4, idxlib=False)          # 라이브러리가 없으면 판정할 수 없음 → 그대로
    assert all(s.mast is not None for _, s in tunnel_pairs(runner))


def test_350_unchanged():
    runner = run(350, 4.3)
    for track in (MAIN, SUB):
        for pole in runner.poledata[track]:
            assert pole.mast_shift == 0 and pole.removed_hangers is None


def test_rebuild_is_idempotent_and_regenerate_resets():
    runner = run(150, 4.4)
    before = csv_lines(runner)
    _rebuild(runner)
    _rebuild(runner)
    assert csv_lines(runner) == before
    main, sub = tunnel_pairs(runner)[0]
    regenerate(runner, sub, alignment_for(runner, SUB))       # 자동 구성으로 되돌리기 → 다시 합쳐짐
    assert sub.removed_hangers is None and sub.mast is not None
    _rebuild(runner)
    assert sub.mast is None
    assert csv_lines(runner) == before


def test_dataset_switch():
    assert DatasetGetter({}).get_tunnel_poles()['shared_hanger'] is False
    assert DatasetGetter({'tunnel_poles': {'shared_hanger': True}}).get_tunnel_poles()['shared_hanger'] is True
    for bad in (1, 'yes', {'max_stagger': 0.3}):
        with pytest.raises(ValueError):
            DatasetGetter({'tunnel_poles': {'shared_hanger': bad}}).get_tunnel_poles()
    runner = run(150, 4.4)
    runner.dataprocessor.dataset['tunnel_poles']['shared_hanger'] = False
    _rebuild(runner)
    for main, sub in tunnel_pairs(runner):
        assert sub.mast is not None and main.mast.offset[0] == main.gauge


# ── 에어조인트·에어섹션 ─────────────────────────────────
def add_sections(runner, kind):
    """두 선로 같은 측점 터널 안에 구간 추가 (터널 1900m~ — 직전 일반개소 전주는 이미 합쳐진 상태)"""
    for track in (MAIN, SUB):
        start = next(p for p in runner.poledata[track] if p.pos > 1900 and p.section is None)
        section_edit.apply_add(runner, section_edit.plan_add(runner, track, start.pos, kind), alignment_for)
    _rebuild(runner)
    subs = {p.pos: p for p in runner.poledata[SUB]}
    return [(m, subs[m.pos]) for m in runner.poledata[MAIN] if m.section and m.pos > 1900]


def _wire_points(pole):
    return [(f.index, f.offset) for b in pole.brackets for f in b.fittings if not _is_hanger(f)]


@pytest.mark.parametrize('speed,distance', [(150, 4.4), (250, 4.3)])
def test_airjoint_one_center_hanger(speed, distance):
    plain = run(speed, distance, idxlib=False)
    expected = {(p.track, p.pos): _wire_points(p) for m, s in add_sections(plain, 'airjoint_2span') for p in (m, s)}
    runner = run(speed, distance)
    catalog = load_catalog()
    pairs = add_sections(runner, 'airjoint_2span')
    assert len(pairs) == 5
    for main, sub in pairs:
        assert sub.removed_hangers and not _hangers(sub)                         # 상선 전주는 하수강 없음
        assert _hangers(main) and all(h.offset[0] == pytest.approx(distance / 2) for _, h in _hangers(main))
        assert main.mast_shift == pytest.approx(distance / 2 - main.gauge)
        for pole in (main, sub):
            assert _wire_points(pole) == expected[(pole.track, pole.pos)]       # 전선 지지점(편위) 그대로
            assert not arm_misfits(pole, runner.idxlib, catalog, TOLERANCE)
            assert not messenger_misfits(pole, runner.idxlib, catalog, TOLERANCE)
        assert not tunnel_misfits(main, runner.idxlib, catalog, TOLERANCE)
    assert not runner.assembly_errors and not runner.pole_errors and not runner.wire_errors
    before = csv_lines(runner)
    _rebuild(runner)
    assert csv_lines(runner) == before                                          # 되돌린 뒤 다시 판정 — 같은 결과


def test_airsection_misfit_pole_keeps_hanger_per_track():
    runner = run(150, 4.4)
    pairs = add_sections(runner, 'airsection_single')
    merged = [s.removed_hangers is not None for _, s in pairs]
    assert merged == [True, True, False, True, True]     # 3호주는 원래부터 훅이 파이프 밖 (조립 점검 오류) → 그대로
    main, sub = pairs[2]
    assert main.mast_shift == 0 and all(h.offset[0] == main.gauge for _, h in _hangers(main))
    assert all(h.offset[0] == sub.gauge for _, h in _hangers(sub))
    assert any('F형' in str(f.label) for b in pairs[1][0].brackets for f in b.fittings)  # F형 브래킷 전주도 합침


def test_section_added_on_merged_poles_rebuilds_from_scratch():
    """합쳐진 일반개소 전주에 구간을 추가(구성품 새로 만듦) → 옛 기록으로 하수강을 되살리거나 거꾸로 옮기지 않는다"""
    runner = run(150, 4.4)
    pairs = add_sections(runner, 'airjoint_2span')
    for main, sub in pairs:
        assert sub.mast is None and not _hangers(sub)
        assert all(h.offset[0] == pytest.approx(2.2) for _, h in _hangers(main))
    runner.dataprocessor.dataset['tunnel_poles']['shared_hanger'] = False
    _rebuild(runner)                                    # 끄면 모두 선로마다 원래 자리
    for main, sub in pairs:
        for pole in (main, sub):
            assert _hangers(pole) and all(h.offset[0] == pole.gauge for _, h in _hangers(pole))
