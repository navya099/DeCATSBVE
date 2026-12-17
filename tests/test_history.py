"""편집 되돌리기·다시 실행 (core.history) 테스트"""
import pytest

from core import history
from core.model_rebuilder import alignment_for
from core.pole import pole_edit as pe
from tests.test_pole_edit import outputs, quiet_rebuild, run_case

MAIN = 'main'


def _edit_move(runner, k, delta=1):
    pole = runner.poledata[MAIN][k]
    pe.move_pole(runner, pole, pole.pos + delta, alignment_for(runner, MAIN))
    quiet_rebuild(runner)
    runner.log(f'전주 {pole.post_number} 이동')


def _positions(runner):
    return [p.pos for p in runner.poledata[MAIN]]


def test_undo_redo_restores_state_in_same_runner():
    runner = run_case()
    h = history.EditHistory()
    h.reset(runner)
    start = _positions(runner)
    _edit_move(runner, 5)
    assert h.record(runner, history.take_label(runner))
    moved = _positions(runner)
    assert h.undo_label == f'전주 {runner.poledata[MAIN][5].post_number} 이동'
    same = runner
    assert h.undo(runner).endswith('이동')
    assert runner is same and _positions(runner) == start and not h.can_undo and h.can_redo
    h.redo(runner)
    assert _positions(runner) == moved and h.can_undo and not h.can_redo
    # 되돌린 객체로도 편집·재계산이 그대로 됨
    h.undo(runner)
    _edit_move(runner, 7)
    assert h.record(runner) and not h.can_redo                 # 되돌린 뒤 새 편집 → 다시 실행 목록 버림
    assert not runner.pole_errors and not runner.wire_errors


def test_undo_gives_identical_output(tmp_path):
    runner = run_case()
    h = history.EditHistory()
    h.reset(runner)
    before = outputs(runner, tmp_path, 'before')
    _edit_move(runner, 5)
    h.record(runner)
    h.undo(runner)                                             # 되살린 뒤 rebuild 까지 (전주 연결 다시 이음)
    assert outputs(runner, tmp_path, 'after') == before
    assert all(a.next_pole is b for a, b in zip(runner.poledata[MAIN], runner.poledata[MAIN][1:])
               if a.next_pos == b.pos)


def test_unchanged_state_not_recorded_and_limit():
    runner = run_case()
    h = history.EditHistory(limit=3)
    h.reset(runner)
    assert not h.record(runner)                               # 바뀐 것 없음 (선택 갱신 등)
    for k in range(5):
        _edit_move(runner, 3 + k)
        h.record(runner)
    assert h.undo_count == 3
    for _ in range(3):
        h.undo(runner)
    with pytest.raises(ValueError):
        h.undo(runner)


def test_transient_attributes_kept():
    runner = run_case()
    class Widget:
        def insert(self, *a):
            pass

        def see(self, *a):
            pass
    widget = Widget()
    runner.log_widget = widget
    runner.log('x')
    h = history.EditHistory()
    h.reset(runner)
    _edit_move(runner, 5)
    h.record(runner)
    h.undo(runner)
    assert runner.log_widget is widget
    runner.log_widget = None


def test_take_label_skips_warnings():
    runner = run_case()
    runner.recent_logs = ['⚠️ 경고', '경간 재배치 A~B', '안내']
    assert history.take_label(runner) == '경간 재배치 A~B'
    assert history.take_label(runner) == '편집'
