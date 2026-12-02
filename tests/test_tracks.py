"""트랙 키·이름·BVE 레일 인덱스 (core/tracks.py) — python -m pytest tests"""
import os
import re
import sys
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core import tracks  # noqa: E402
from tools import headless  # noqa: E402

CASES = os.path.join(ROOT, 'tests', 'regression_cases')


def test_labels_and_order():
    assert tracks.track_label('main') == '본선'
    assert tracks.track_label('sub') == '상선'
    assert tracks.track_label(tracks.rail_track(3)) == '선로 3'
    assert tracks.parse_rail_track('rail12') == 12
    assert tracks.parse_rail_track('sub') is None
    assert tracks.sort_tracks(['rail10', 'sub', 'rail2', 'main']) == ['main', 'sub', 'rail2', 'rail10']
    assert tracks.csv_file_names('main') == ('전주.txt', '전차선.txt')
    assert tracks.csv_file_names('sub') == ('상선전주.txt', '상선전차선.txt')
    assert tracks.csv_file_names('rail3') == ('선로3전주.txt', '선로3전차선.txt')


def test_rail_index():
    runner = SimpleNamespace(sub_rail_key=None)
    assert tracks.rail_index(runner, 'main') == 0
    assert tracks.rail_index(runner, 'sub') == 1          # 오프셋 방식: 레일 1
    runner.sub_rail_key = 4
    assert tracks.rail_index(runner, 'sub') == 4          # rail_info 레일번호
    assert tracks.rail_index(runner, 'rail7') == 7
    with pytest.raises(ValueError):
        tracks.rail_index(runner, 'unknown')


def test_configured_tracks():
    assert tracks.configured_tracks(SimpleNamespace(track_mode='single')) == ['main']
    assert tracks.configured_tracks(SimpleNamespace(track_mode='double')) == ['main', 'sub']


def test_sub_rail_key_is_output_rail(tmp_path):
    """상선 레일번호를 1 이 아닌 값으로 지정하면 상선 CSV 도 그 레일에 놓인다 (이전: 항상 레일 1)"""
    cfg = headless.load_config(os.path.join(CASES, 'synthetic_double_rail_150', 'case.json'))
    rail_info = tmp_path / 'rail_info.txt'
    with open(cfg['rail_info'], encoding='utf-8') as src, open(rail_info, 'w', encoding='utf-8') as dst:
        for line in src:
            cols = line.split(',')
            cols[1] = '3'
            dst.write(','.join(cols))
    base_out, out = str(tmp_path / 'base'), str(tmp_path / 'rail3')
    headless.run(cfg, base_out)
    headless.run({**cfg, 'rail_info': str(rail_info), 'sub_rail': 3}, out)

    for name in ('sub_pole.txt', 'sub_wire.txt'):
        with open(os.path.join(base_out, name), encoding='utf-8') as f:
            base = f.read()
        with open(os.path.join(out, name), encoding='utf-8') as f:
            moved = f.read()
        assert re.findall(r'\.freeobj (\d+);', moved) and set(re.findall(r'\.freeobj (\d+);', moved)) == {'3'}
        assert moved == base.replace('.freeobj 1;', '.freeobj 3;')   # 위치·값은 같고 레일만 다름
    with open(os.path.join(out, 'main_pole.txt'), encoding='utf-8') as f:
        assert set(re.findall(r'\.freeobj (\d+);', f.read())) == {'0'}


def test_extra_rail_track_rebuild_and_output(tmp_path):
    """다선 선로 트랙(railN)도 rebuild·전선·CSV 출력이 따라온다 (정거장구간 준비)"""
    import contextlib
    import copy
    import io

    from core.model_rebuilder import rebuild
    from core.pole.poledata import new_pole_uid

    runner = headless.build_runner(headless.load_config(os.path.join(CASES, 'synthetic_double_rail_150', 'case.json')))
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    poles = copy.deepcopy(runner.poledata['sub'])
    for p in poles:
        p.track, p.uid, p.section = 'rail3', new_pole_uid(), None
    runner.poledata['rail3'] = poles
    runner.alignment_by_track['rail3'] = runner.alignment_by_track['sub']
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert tracks.track_keys(runner) == ['main', 'sub', 'rail3']
    assert len(runner.wire_data['rail3']) == len(runner.wire_data['sub'])
    summary = headless.write_outputs(runner, str(tmp_path), '')
    assert list(summary['tracks']) == ['main', 'sub', 'rail3']
    with open(tmp_path / 'rail3_wire.txt', encoding='utf-8') as f:
        assert set(re.findall(r'\.freeobj (\d+);', f.read())) == {'3'}


def test_index_sheet_xlsx(tmp_path):
    """구글 드라이브 통합 인덱스 xlsx ('freeobj' 시트) 를 헤드리스 인덱스 라이브러리로"""
    import pandas as pd
    from tools.headless import load_index_library
    path = tmp_path / 'index.xlsx'
    with pd.ExcelWriter(path) as w:
        pd.DataFrame({'인덱스': [0]}).to_excel(w, sheet_name='MAIN', index=False)
        pd.DataFrame([
            {'인덱스': 748, '경로': '철도표준라이브러리\\전철전력\\공통\\하수강', '파일명': 'H하수강-트러스라멘빔용',
             '취합': '.freeobj(748) 철도표준라이브러리\\전철전력\\공통\\하수강\\H하수강-트러스라멘빔용.csv'},
            {'인덱스': 1318, '경로': '철도표준라이브러리\\전철전력\\공통\\하수강', '파일명': 'H하수강', '취합': ''},
            {'인덱스': '메모', '경로': 'x', '파일명': 'y', '취합': ''},
        ]).to_excel(w, sheet_name='freeobj', index=False)
    lib = load_index_library(str(path))
    assert lib.get_name(748) == 'H하수강-트러스라멘빔용'
    assert lib.get_name(1318) == 'H하수강'
