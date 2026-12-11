"""경간 재배치 (core.pole.pole_edit.plan_respan / respan) 테스트

고정 전주 두 개 사이의 일반 전주를 최대 경간으로 채우거나 정한 수로 고르게 다시 나눈다.
기존 사이 전주는 앞에서부터 새 측점으로 옮겨 다시 쓰고(편집 유지), 남으면 삭제, 모자라면 추가한다.
"""
import pytest

from core.model_rebuilder import alignment_for
from core.pole import pole_edit as pe
from enums.section_type import SectionType, section_role
from tests.test_pole_edit import quiet_rebuild, run_case
from tests.test_section_pole_move import _add_section, _fresh_anchor_rotations, _rotations

MAIN = 'main'


def _normal_run(runner, n):
    """일반개소 전주 n 개가 끊김 없이 이어진 첫 범위 (목록 인덱스)"""
    poles = runner.poledata[MAIN]
    return next(i for i in range(len(poles) - n)
                if all(p.section is None and p.structure == '토공' for p in poles[i:i + n])
                and all(a.next_pole is b for a, b in zip(poles[i:i + n], poles[i + 1:i + n])))


def _between(runner, a, b):
    poles = runner.poledata[MAIN]
    return poles[poles.index(a) + 1:poles.index(b)]


def _clean(runner):
    quiet_rebuild(runner)
    assert not runner.pole_errors and not runner.wire_errors


def test_max_restores_regular_spans():
    runner = run_case()
    poles = runner.poledata[MAIN]
    i = _normal_run(runner, 8)
    a, b = poles[i], poles[i + 7]
    expected = [p.pos for p in poles[i + 1:i + 7]]
    al = alignment_for(runner, MAIN)
    pe.move_pole(runner, poles[i + 3], poles[i + 3].pos - 2, al)        # 불규칙하게 만든 뒤
    plan = pe.plan_respan(runner, a, b)
    assert plan.ok and plan.positions == expected and not plan.removed and plan.added == 0
    pe.respan(runner, plan, al)
    _clean(runner)
    assert [p.pos for p in _between(runner, a, b)] == expected


def test_count_adds_poles_and_alternates():
    runner = run_case()
    poles = runner.poledata[MAIN]
    i = _normal_run(runner, 8)
    a, b = poles[i], poles[i + 7]
    old = _between(runner, a, b)
    plan = pe.plan_respan(runner, a, b, pe.RESPAN_COUNT, 8)
    assert plan.ok and plan.added == 2 and plan.kept == old
    notices = pe.respan(runner, plan, alignment_for(runner, MAIN))
    _clean(runner)
    inner = _between(runner, a, b)
    assert len(inner) == 8 and inner[:6] == old                          # 기존 전주를 다시 씀
    assert [p.post_number for p in inner[6:]] == [f'{old[-1].post_number}-1', f'{old[-1].post_number}-2']
    assert any('추가한 전주' in n for n in notices)
    chain = [a, *inner]
    assert all(x.base_type != y.base_type for x, y in zip(chain, chain[1:]))   # I/O 번갈아
    spans = [y.pos - x.pos for x, y in zip([a, *inner], [*inner, b])]
    assert max(spans) - min(spans) < 0.2


def test_count_removes_trailing_poles_and_keeps_edits():
    runner = run_case()
    poles = runner.poledata[MAIN]
    i = _normal_run(runner, 8)
    a, b = poles[i], poles[i + 7]
    al = alignment_for(runner, MAIN)
    pe.respan(runner, pe.plan_respan(runner, a, b, pe.RESPAN_COUNT, 8), al)     # 사이 6 → 8 개
    _clean(runner)
    old = _between(runner, a, b)
    old[0].mast.name = 'EDITED'                                          # 다시 쓰는 전주의 편집은 유지
    plan = pe.plan_respan(runner, a, b)                                  # 최대 경간(60m) → 6 개
    assert plan.ok and plan.removed == old[6:] and plan.added == 0
    notices = pe.respan(runner, plan, al)
    _clean(runner)
    inner = _between(runner, a, b)
    assert inner == old[:6] and all(p not in runner.poledata[MAIN] for p in old[6:])
    assert inner[0].mast.name == 'EDITED'
    assert [p.pos for p in inner] == [a.pos + 60 * (k + 1) for k in range(6)]
    assert any('삭제한 전주' in n for n in notices)


def test_reversed_selection_and_span_table_problem():
    runner = run_case()
    poles = runner.poledata[MAIN]
    i = _normal_run(runner, 8)
    a, b = poles[i], poles[i + 7]
    plan = pe.plan_respan(runner, b, a)                                  # 뒤 전주를 먼저 골라도 됨
    assert plan.start is a and plan.end is b and plan.ok
    bad = pe.plan_respan(runner, a, b, pe.RESPAN_COUNT, 0)               # 420m 한 경간
    assert not bad.ok and '경간표에 없습니다' in bad.problems[0]
    with pytest.raises(ValueError):
        pe.respan(runner, bad, alignment_for(runner, MAIN))


def test_section_pole_between_refused():
    runner = run_case()
    poles = runner.poledata[MAIN]
    start = next(p for p in poles if section_role(p.section) == SectionType.AJ_START)
    k = poles.index(start)
    plan = pe.plan_respan(runner, poles[k - 1], poles[k + 5])
    assert not plan.ok and any('구간 전주는 고정점' in m for m in plan.problems)


def test_stale_plan_refused():
    runner = run_case()
    poles = runner.poledata[MAIN]
    i = _normal_run(runner, 8)
    a, b = poles[i], poles[i + 7]
    plan = pe.plan_respan(runner, a, b, pe.RESPAN_COUNT, 8)
    pe.add_pole(runner, MAIN, a.pos + 30, 'NEW', a.gauge, 'I', alignment_for(runner, MAIN))
    with pytest.raises(ValueError, match='다시 미리보기'):
        pe.respan(runner, plan, alignment_for(runner, MAIN))


def test_section_end_anchor_follows_new_next_pole():
    """구간 끝 전주(5호주)부터 재배치 — 다음 전주가 옮겨지므로 장력장치 회전각을 새 자리에 맞춘다"""
    runner = run_case()
    group = _add_section(runner, 'airjoint_2span', 7)
    end = group[-1]
    assert section_role(end.section) == SectionType.AJ_END and pe._anchors(end)
    poles = runner.poledata[MAIN]
    e = poles.index(end)
    last = next(poles[j] for j in range(e + 4, e + 1, -1)
                if all(p.section is None and p.twin is None for p in poles[e + 1:j]))
    before = _rotations(end)
    n = len(_between(runner, end, last))
    plan = pe.plan_respan(runner, end, last, pe.RESPAN_COUNT, n + 1)
    assert plan.ok, plan.problems
    pe.respan(runner, plan, alignment_for(runner, MAIN))
    assert _rotations(end) != before
    assert _rotations(end) == pytest.approx(_fresh_anchor_rotations(runner, end))
    _clean(runner)


def test_respan_range_defaults_to_surrounding_fixed_poles():
    runner = run_case()
    poles = runner.poledata[MAIN]
    start = next(p for p in poles if section_role(p.section) == SectionType.AJ_START)
    k = poles.index(start)
    assert pe.respan_range(runner, poles[k - 2])[1] is start              # 뒤로는 구간 시작 전주까지
    lo, hi = pe.respan_range(runner, poles[k + 4])                        # 구간 끝 전주 → 다음 고정 전주까지
    assert lo is poles[k + 4] and hi is not lo
    assert all(not pe._respan_fixed(p) for p in _between(runner, lo, hi))
    assert pe.plan_respan(runner, *pe.respan_range(runner, poles[k - 2])).ok
