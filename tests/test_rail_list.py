"""rail_info 의 모든 레일 읽기 (정거장구간 다선 선로 후보, 배치도 표시) — python -m pytest tests"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core.alignment.alignment import Alignment  # noqa: E402
from core.alignment.rail_alignment import (  # noqa: E402
    build_all_rail_alignments, parse_all_rails, rail_segments, visible_ranges,
)
from tools import headless  # noqa: E402

CASES = os.path.join(ROOT, 'tests', 'regression_cases')
MAIN = Alignment([(i * 25.0, i * 25.0, 0.0, 10.0) for i in range(13)])   # 0~300m


def _write(tmp_path, rows):
    p = tmp_path / 'rail_info.txt'
    p.write_text('\n'.join(','.join(str(c) for c in r) for r in rows) + '\n', encoding='utf-8')
    return str(p)


def _rows():
    rows = []
    for sta, x, y, z in MAIN:
        rows.append([sta, 1, x, y - 4.4, z, 1])                                   # 상선: 전 구간
        rows.append([sta, 3, x, y + 5.0, z, 1 if 100 <= sta < 200 else 0])        # 측선: 100~200m
        rows.append([sta, 7, x, y + 9.0, z, 1 if 250 <= sta < 275 else 0])        # 250~275m 만
    return rows


def test_parse_all_rails(tmp_path):
    rails, has_vis = parse_all_rails(_write(tmp_path, _rows()))
    assert has_vis and sorted(rails) == [1, 3, 7]
    assert rails[3][100.0] == (100.0, 5.0, 10.0, True)
    assert rails[3][50.0][3] is False


def test_build_all_and_range_filter(tmp_path):
    rails, has_vis = parse_all_rails(_write(tmp_path, _rows()))
    every = build_all_rail_alignments(MAIN, rails, has_vis)
    assert sorted(every) == [1, 3, 7]
    assert visible_ranges(every[3]) == [(100.0, 200.0)]
    # 시점~종점 0~200m: 레일 7 (250~275m) 은 빠짐
    inside = build_all_rail_alignments(MAIN, rails, has_vis, 0.0, 200.0)
    assert sorted(inside) == [1, 3]
    # 그려지는 블록의 점은 rail_info 좌표, 나머지는 본선 좌표로 채움
    assert every[3].point(150.0)[:2] == (150.0, 5.0)
    assert every[3].point(25.0)[:2] == (25.0, 0.0)


def test_rail_segments_only_visible_blocks(tmp_path):
    rails, has_vis = parse_all_rails(_write(tmp_path, _rows()))
    segs = rail_segments(build_all_rail_alignments(MAIN, rails, has_vis), skip=(1,))
    assert sorted(segs) == [3, 7]
    assert segs[3][0] == ((100.0, 5.0), (125.0, 5.0)) and len(segs[3]) == 4
    assert len(segs[7]) == 1


def test_runner_loads_rail_alignments():
    runner = headless.build_runner(headless.load_config(os.path.join(CASES, 'synthetic_double_rail_150', 'case.json')))
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    assert sorted(runner.rail_alignments) == [1]
    assert visible_ranges(runner.rail_alignments[1]) == visible_ranges(runner.alignment_by_track['sub'])


def test_no_rail_info_is_empty():
    runner = headless.build_runner(headless.load_config(os.path.join(CASES, 'synthetic_single_250', 'case.json')))
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    assert runner.rail_alignments == {}
