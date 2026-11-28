"""상선(rail_info 실제 레일)이 본선과 다른 구배로 오르내릴 때 전선 상하각 — python -m pytest tests

BVE 는 레일 j(≥1) 위 오브젝트를 본선 구배 + atan(레일 상대 높이 변화 / 블록) 만큼 기울인다.
전선 상하각이 본선 구배 기준이면 상선이 본선과 다른 구배인 구간에서 전선 끝이 다음 지지점과 어긋난다
(한국쾌속철도 52500~53800: 최대 약 2m).
"""
import contextlib
import io
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core.alignment.alignment import Alignment  # noqa: E402
from core.alignment.rail_alignment import RailAlignment, rail_pitches  # noqa: E402
from core.model_rebuilder import alignment_for, normalize, rebuild  # noqa: E402
from core.pole.pole_geometry import track_lists  # noqa: E402
from tools import headless  # noqa: E402

CASES = os.path.join(ROOT, 'tests', 'regression_cases')


def _main(n=20, pitch=0.01):
    pts = [(25.0 * i, 0.0, 25.0 * i, 10 + 25.0 * i * pitch) for i in range(n)]
    return Alignment(pts, pitches={25.0 * i: pitch for i in range(n)})


def test_parallel_rail_keeps_main_pitch():
    main = _main()
    sub = RailAlignment([(s, x + 4, y, z + 0.3) for s, x, y, z in main], base=main)
    assert sub.pitches == main.pitches


def test_descending_rail_adds_relative_slope():
    main = _main()
    # 100m 부터 상선이 본선보다 블록마다 0.5m 씩 낮아짐 (상대 구배 -20‰)
    pts = [(s, x + 4, y, z - max(0.0, (s - 100) / 25 * 0.5)) for s, x, y, z in main]
    sub = RailAlignment(pts, base=main)
    assert sub.pitches[75.0] == main.pitches[75.0]
    expect = math.tan(math.atan(0.01) + math.atan(-0.02))
    assert abs(sub.pitches[100.0] - expect) < 1e-12
    assert rail_pitches(pts, main)[200.0] == sub.pitches[200.0]


def _sink_sub(runner, start, end, rate):
    """상선을 start~end 에서 블록마다 rate(m) 씩 내렸다가 이후 그 높이 유지"""
    main = alignment_for(runner, 'main')
    old = alignment_for(runner, 'sub')

    def drop(s):
        return min(max(0.0, s - start), end - start) / 25 * rate

    pts = [(s, x, y, z - drop(s)) for s, x, y, z in old]
    sub = RailAlignment(pts, old.visible_blocks, old.rail_key, base=main)
    runner.offset_line_with_25 = sub
    runner.alignment_by_track['sub'] = sub
    return sub


def _vertical_errors(runner, track):
    """BVE 배치(블록 레일 기울기 프레임)로 전차선·조가선 끝 높이 - 다음 지지점 높이"""
    al = alignment_for(runner, track)

    def frame(s):
        b = math.floor(s / 25) * 25
        return (al.elevation(b + 25) - al.elevation(b)) / 25

    poles = {p.pos: p for p in runner.poledata[track]}
    errs = []
    for wd in runner.wire_data[track]:
        p = poles[wd.pos]
        for w in wd.wires:
            if w.label not in ('전차선', '조가선') or getattr(w, 'station', None) is not None:
                continue
            length = p.next_pos - wd.pos
            z_end = al.elevation(wd.pos) + w.offset[1] + length * math.tan(
                math.atan(frame(wd.pos)) + math.radians(w.topdown_angle))
            errs.append(abs(z_end - (al.elevation(p.next_pos) + w.end_point[1])))
    return errs


def test_sub_wires_follow_rail_slope():
    runner = headless.build_runner(headless.load_config(os.path.join(CASES, 'synthetic_double_rail_150', 'case.json')))
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
        _sink_sub(runner, 600, 1100, 0.6)   # 상대 구배 -24‰
        rebuild(runner)
    errs = _vertical_errors(runner, 'sub')
    assert errs and max(errs) < 0.01, max(errs)
    assert max(_vertical_errors(runner, 'main')) < 0.01


def test_old_dat_rail_alignment_upgraded():
    """구버전 .dat: RailAlignment 에 본선 구배가 그대로 저장됨 → normalize 가 상선 구배로"""
    runner = headless.build_runner(headless.load_config(os.path.join(CASES, 'synthetic_double_rail_150', 'case.json')))
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    sub = _sink_sub(runner, 600, 1100, 0.6)
    expected = dict(sub.pitches)
    main = alignment_for(runner, 'main')
    sub.pitches = dict(main.pitches)
    del sub.rail_pitch
    runner.pitchlist_by_track['sub'] = runner.pitchlist
    normalize(runner)
    assert sub.pitches == expected
    _, pitches = track_lists(runner, 'sub')
    assert pitches.lookup(700.0)[1] == expected[700.0]
