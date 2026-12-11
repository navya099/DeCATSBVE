"""구간 전주(에어조인트·에어섹션) 이동 (core.pole.pole_edit.move_pole) 테스트

구간 소속은 전주 순서라 그대로이고, 무효선 방향 장력장치 회전각은 이 전주·앞 전주 것을 새 자리에 맞춘다.
"""
import copy

import pytest

from core.model_rebuilder import alignment_for
from core.pole import pole_edit as pe
from enums.section_type import SectionType, section_role
from tests.test_pole_edit import quiet_rebuild, run_case

MAIN = 'main'


def _aj(runner, role):
    return next(p for p in runner.poledata[MAIN] if section_role(p.section) == role)


def _fresh_anchor_rotations(runner, pole):
    """지금 자리로 새로 만들면 나올 장력장치 회전각"""
    return [e.rotation for e in pe._auto_anchors(runner, pole, alignment_for(runner, MAIN))]


def _rotations(pole):
    return [e.rotation for e in pe._anchors(pole)]


def test_move_aj_second_pole_updates_start_anchor():
    runner = run_case()
    start, second = _aj(runner, SectionType.AJ_START), _aj(runner, SectionType.AJ_2)
    sections = [p.section for p in runner.poledata[MAIN]]
    before = _rotations(start)
    assert before
    pe.move_pole(runner, second, second.pos + 2, alignment_for(runner, MAIN))
    quiet_rebuild(runner)
    assert [p.section for p in runner.poledata[MAIN]] == sections               # 구간 소속 그대로
    assert _rotations(start) != before
    assert _rotations(start) == pytest.approx(_fresh_anchor_rotations(runner, start))
    assert not runner.pole_errors and not runner.wire_errors


def test_move_aj_start_pole_updates_own_anchor():
    runner = run_case()
    start = _aj(runner, SectionType.AJ_START)
    before = _rotations(start)
    pe.move_pole(runner, start, start.pos - 2, alignment_for(runner, MAIN))
    quiet_rebuild(runner)
    assert _rotations(start) != before
    assert _rotations(start) == pytest.approx(_fresh_anchor_rotations(runner, start))
    assert not runner.pole_errors and not runner.wire_errors


def test_move_after_aj_end_updates_end_anchor():
    """5호주 장력장치는 다음 전주(일반개소) 쪽 — 그 전주를 옮겨도 맞춘다 (예전: 일반 전주 이동 때 그대로였음)"""
    from core import section_edit
    runner = run_case()
    poles = runner.poledata[MAIN]
    # 토공 일반개소 7개가 이어진 곳에 에어조인트 추가 (합성 노선의 5호주는 터널 — rebuild 가 측면 인류로 다시 만듦)
    i = next(i for i in range(1, len(poles) - 7) if all(p.section is None and p.structure == '토공' for p in poles[i:i + 7])
             and all(a.next_pole is b for a, b in zip(poles[i:i + 7], poles[i + 1:i + 7])))
    section_edit.apply_add(runner, section_edit.plan_add(runner, MAIN, poles[i].pos, 'airjoint_2span'), alignment_for)
    quiet_rebuild(runner)
    end, after = poles[i + 4], poles[i + 5]
    assert section_role(end.section) == SectionType.AJ_END and pe._anchors(end)
    assert after.section is None
    before = _rotations(end)
    pe.move_pole(runner, after, after.pos - 2, alignment_for(runner, MAIN))
    assert _rotations(end) != before
    assert _rotations(end) == pytest.approx(_fresh_anchor_rotations(runner, end))


def test_edited_anchor_rotation_kept():
    runner = run_case()
    start, second = _aj(runner, SectionType.AJ_START), _aj(runner, SectionType.AJ_2)
    anchor = pe._anchors(start)[0]
    anchor.rotation = 12.5                                                     # 사용자가 고친 각
    notices = pe.move_pole(runner, second, second.pos + 2, alignment_for(runner, MAIN))
    assert anchor.rotation == 12.5
    assert any('직접 고친 장력장치' in n for n in notices)


def test_move_middle_pole_keeps_brackets_and_validates_order():
    runner = run_case()
    poles = runner.poledata[MAIN]
    middle = _aj(runner, SectionType.AJ_MIDDLE)
    brackets = copy.deepcopy(middle.brackets)
    pe.move_pole(runner, middle, middle.pos + 1, alignment_for(runner, MAIN))
    assert pe._bracket_signature(middle.brackets) == pe._bracket_signature(brackets)
    i = poles.index(middle)
    with pytest.raises(ValueError):                                            # 순서를 넘으면 거부 (구간 소속 유지)
        pe.move_pole(runner, middle, poles[i + 1].pos + 1, alignment_for(runner, MAIN))
    quiet_rebuild(runner)
    assert not runner.pole_errors and not runner.wire_errors


def _add_section(runner, kind_id, n):
    from core import section_edit
    poles = runner.poledata[MAIN]
    i = next(i for i in range(1, len(poles) - n - 2)
             if all(p.section is None and p.structure == '토공' for p in poles[i:i + n + 2])
             and all(a.next_pole is b for a, b in zip(poles[i:i + n + 2], poles[i + 1:i + n + 2])))
    section_edit.apply_add(runner, section_edit.plan_add(runner, MAIN, poles[i].pos, kind_id), alignment_for)
    quiet_rebuild(runner)
    return poles[i:i + section_edit.SECTION_KINDS[kind_id].n_poles]


@pytest.mark.parametrize('kind_id', ['airsection_single', 'airjoint_2span_double_pole'])
def test_move_every_pole_of_other_kinds(kind_id):
    from core import section_edit
    runner = run_case()
    group = _add_section(runner, kind_id, section_edit.SECTION_KINDS[kind_id].n_poles)
    tags = [p.section for p in group]
    for p in group:
        pe.move_pole(runner, p, p.pos + 1, alignment_for(runner, MAIN))
        quiet_rebuild(runner)
        assert not runner.pole_errors and not runner.wire_errors, p.post_number
    assert [p.section for p in group] == tags


def test_double_pole_overlap_refused():
    runner = run_case()
    group = _add_section(runner, 'airjoint_2span_double_pole', 5)
    a, b = next((a, b) for a, b in zip(group, group[1:]) if a.twin is not None and b.twin is not None)
    gap = b.pos - a.pos
    reach = (a.twin.spacing + b.twin.spacing) / 2
    with pytest.raises(ValueError, match='복주'):
        pe.move_pole(runner, a, b.pos - reach + 0.5, alignment_for(runner, MAIN))
    assert b.pos - a.pos == gap
