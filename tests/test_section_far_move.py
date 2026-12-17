"""구간 멀리 옮기기 (core.section_edit.plan_far_move / far_move_section) 테스트

구간 전주를 앞뒤 일반 전주를 넘어 옮기고, 앞뒤 고정 전주 사이의 일반 전주를 최대 경간으로 다시 나눈다.
"""
import pytest

from core import section_edit as se
from core.model_rebuilder import alignment_for
from core.pole import pole_edit as pe
from enums.section_type import SectionType, section_role
from tests.test_pole_edit import quiet_rebuild, run_case
from tests.test_section_pole_move import _add_section, _fresh_anchor_rotations, _rotations

MAIN = 'main'


def _setup():
    runner = run_case()
    group = _add_section(runner, 'airjoint_2span', 7)
    return runner, group, se.section_of(runner, group[0])


def _region(runner, plan):
    poles = runner.poledata[MAIN]
    return poles[poles.index(plan.lo):poles.index(plan.hi) + 1]


def _far(runner, inst, shift):
    return se.plan_far_move(runner, inst, se.shifted_positions(inst, inst.poles[0], inst.poles[0].pos + shift),
                            alignment_for)


@pytest.mark.parametrize('shift', [330, 3])
def test_far_move_forward_respans_both_sides(shift):
    runner, group, inst = _setup()
    inner = [b.pos - a.pos for a, b in zip(group, group[1:])]
    target = [p.pos + shift for p in group]
    plan = _far(runner, inst, shift)
    assert plan.ok, plan.problems
    lo, hi = plan.lo, plan.hi
    se.far_move_section(runner, plan, alignment_for)
    quiet_rebuild(runner)
    assert not runner.pole_errors and not runner.wire_errors
    assert [p.pos for p in group] == target                                    # 구간 경간 유지
    assert [b.pos - a.pos for a, b in zip(group, group[1:])] == inner
    assert [p.section for p in group] == [p.section for p in se.section_of(runner, group[0]).poles]
    region = _region(runner, plan)
    assert region[0] is lo and region[-1] is hi
    assert [p.pos for p in region] == sorted(p.pos for p in region)
    i, j = region.index(group[0]), region.index(group[-1])
    assert [p.pos for p in region[1:i]] == plan.left and [p.pos for p in region[j + 1:-1]] == plan.right
    assert all(p.section is None for p in region[1:i] + region[j + 1:-1])


def test_far_move_backward():
    runner, group, inst = _setup()
    poles = runner.poledata[MAIN]
    # 먼저 앞으로 멀리 보낸 뒤 처음 자리 근처로 되돌림
    origin = [p.pos for p in group]
    se.far_move_section(runner, _far(runner, inst, 330), alignment_for)
    quiet_rebuild(runner)
    inst = se.section_of(runner, group[0])
    plan = se.plan_far_move(runner, inst, origin, alignment_for)
    assert plan.ok, plan.problems
    n_before = len(poles)
    se.far_move_section(runner, plan, alignment_for)
    quiet_rebuild(runner)
    assert not runner.pole_errors and not runner.wire_errors
    assert [p.pos for p in group] == origin
    assert len(poles) == n_before + plan.added - len(plan.removed)


def test_cannot_pass_fixed_poles():
    runner, group, inst = _setup()
    plan = _far(runner, inst, 1000)
    assert not plan.ok and any('넘어갈 수 없습니다' in m for m in plan.problems)
    plan = _far(runner, inst, -group[0].pos - 50)
    assert not plan.ok
    with pytest.raises(ValueError):
        se.far_move_section(runner, plan, alignment_for)


def test_each_positions_change_inner_spans():
    runner, group, inst = _setup()
    positions = [p.pos + 240 for p in group]
    positions[2] -= 2
    plan = se.plan_far_move(runner, inst, positions, alignment_for)
    assert plan.ok, plan.problems
    se.far_move_section(runner, plan, alignment_for)
    quiet_rebuild(runner)
    assert [p.pos for p in group] == positions
    assert not runner.pole_errors and not runner.wire_errors


def test_end_anchor_follows_new_next_pole():
    runner, group, inst = _setup()
    end = group[-1]
    assert section_role(end.section) == SectionType.AJ_END and pe._anchors(end)
    before = _rotations(end)
    se.far_move_section(runner, _far(runner, inst, 300), alignment_for)
    assert _rotations(end) != before
    assert _rotations(end) == pytest.approx(_fresh_anchor_rotations(runner, end))


def test_stale_plan_refused():
    runner, group, inst = _setup()
    plan = _far(runner, inst, 300)
    normal = plan.normals[1]
    pe.add_pole(runner, MAIN, (normal.pos + normal.next_pos) / 2, 'NEW', normal.gauge, 'I',
                alignment_for(runner, MAIN))
    with pytest.raises(ValueError, match='다시 미리보기'):
        se.far_move_section(runner, plan, alignment_for)
