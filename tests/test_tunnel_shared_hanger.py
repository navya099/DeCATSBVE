"""복선 터널 일반개소: 선로 사이 가운데 하수강 하나에 두 브래킷 (core/pole/tunnel_shared_hanger.py).
편위는 그대로 — 곡선당김금구 훅이 브래킷 곡선당김 파이프 범위 안일 때만 합치고, 아니면 선로마다 하수강"""
import contextlib
import io
import os

import pandas as pd
import pytest

from bve.bvecsv import BVECSV
from core.model_rebuilder import alignment_for, rebuild
from core.parts.brackets import arm_misfits, hook, tube, tunnel_misfits
from core.parts.catalog import load_catalog
from core.parts.checks import TOLERANCE
from core.pole.pole_edit import regenerate
from core.tracks import MAIN, SUB, rail_index, track_keys
from dataset.dataset_getter import DatasetGetter
from tools import headless
from xref_module.index_libmgr import IndexLibrary

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROUTE = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_route')
NAMES = {633: 'I-TN-곡선용', 634: 'O-TN-곡선용', 1400: '터널하수강', 1293: '일반철도I곡선당김금구L',
         1294: '일반철도I곡선당김금구R', 599: '일반철도O곡선당김금구L', 609: '일반철도O곡선당김금구R',
         1325: 'CAKO250-Tn-AJ-I', 1326: 'CAKO250-Tn-AJ-O', 1280: '곡선당김금구', 1283: '곡선당김금구R'}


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
        assert sub.mast is None and sub.removed_mast is not None                 # 하수강은 본선 전주에만
        assert main.mast.offset[0] == pytest.approx(distance / 2)                # 선로 사이 가운데
        assert sub.removed_mast.offset[0] == sub.gauge                           # 보관은 원래 자리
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
            assert pole.mast_shift == 0 and pole.removed_mast is None


def test_rebuild_is_idempotent_and_regenerate_resets():
    runner = run(150, 4.4)
    before = csv_lines(runner)
    _rebuild(runner)
    _rebuild(runner)
    assert csv_lines(runner) == before
    main, sub = tunnel_pairs(runner)[0]
    regenerate(runner, sub, alignment_for(runner, SUB))       # 자동 구성으로 되돌리기 → 다시 합쳐짐
    assert sub.removed_mast is None and sub.mast is not None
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
