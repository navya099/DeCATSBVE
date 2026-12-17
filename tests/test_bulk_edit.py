"""여러 전주 일괄 편집 (core.pole.bulk_edit) 테스트"""
import pytest

from core.model_rebuilder import alignment_for
from core.pole import bulk_edit as be
from core.pole import pole_edit as pe
from tests.test_pole_edit import LIB, quiet_rebuild, run_case

MAIN = 'main'


def _straight_normals(runner, n=4):
    return [p for p in runner.poledata[MAIN] if p.section is None and not p.radius and p.structure == '토공'
            and p.flowstop is None][:n]


def _clean(runner):
    quiet_rebuild(runner)
    assert not runner.pole_errors and not runner.wire_errors


def test_gauge_keeps_each_side():
    runner = run_case()
    poles = _straight_normals(runner)
    result = be.apply(runner, poles, 'gauge', '3.5', alignment_for)
    _clean(runner)
    assert len(result.applied) == len(poles)
    assert all(abs(p.gauge) == 3.5 and (p.gauge < 0) == (p.side == -1) for p in poles)
    assert all(p.mast.offset[0] == pytest.approx(p.gauge) for p in poles)


def test_section_poles_skipped_with_reason():
    runner = run_case()
    section = [p for p in runner.poledata[MAIN] if p.section is not None][:2]
    normal = _straight_normals(runner, 2)
    targets, skipped = be.check(runner, section + normal, 'base_type', 'F')
    assert targets == sorted(normal, key=lambda p: p.pos) and len(skipped) == 2
    assert all('구간 편집' in why for _, why in skipped)
    result = be.apply(runner, section + normal, 'base_type', 'F', alignment_for)
    _clean(runner)
    assert all(p.base_type == 'F' for p in normal) and len(result.skipped) == 2


def test_alternate_follows_previous_pole():
    runner = run_case()
    poles = _straight_normals(runner)
    be.apply(runner, poles, 'base_type', 'I', alignment_for)
    be.apply(runner, poles, 'alternate', None, alignment_for)
    _clean(runner)
    track = runner.poledata[MAIN]
    assert poles[0].base_type == ('I' if track.index(poles[0]) == 0 else
                                  {'I': 'O', 'O': 'I'}[track[track.index(poles[0]) - 1].base_type])
    for p in poles[1:]:
        assert p.base_type != track[track.index(p) - 1].base_type


def test_flip_twice_restores_and_keeps_stagger():
    runner = run_case()
    poles = _straight_normals(runner, 3)
    before = [(p.gauge, p.base_type, pe._bracket_signature(p.brackets), p.mast.offset, p.post_number) for p in poles]
    staggers = [p.brackets[0].stagger for p in poles]
    result = be.apply(runner, poles, 'flip', None, alignment_for)
    _clean(runner)
    assert len(result.applied) == 3 and any('자동 구성' in n for n in result.notices)
    assert all(p.gauge == -g and p.side == (-1 if p.gauge < 0 else 1) for p, (g, *_ ) in zip(poles, before))
    assert [p.brackets[0].stagger for p in poles] == pytest.approx(staggers)     # 편위(지그재그) 그대로
    assert all(p.mast.offset[0] == pytest.approx(p.gauge) for p in poles)
    assert all(p.post_number.endswith('U') for p in poles)                       # 좌(D) → 우(U)
    be.apply(runner, poles, 'flip', None, alignment_for)
    _clean(runner)
    assert [(p.gauge, p.base_type, pe._bracket_signature(p.brackets), p.mast.offset, p.post_number)
            for p in poles] == before


def test_mast_and_foundation_by_name_or_index():
    runner = run_case()
    poles = _straight_normals(runner, 2)
    name = poles[0].mast.name
    index = next(i for i, n in LIB if n == name)
    result = be.apply(runner, poles, 'mast', str(index), alignment_for)
    assert len(result.applied) == 2 and all(p.mast.name == name for p in poles)
    base_name = poles[0].mast.base.name
    result = be.apply(runner, poles, 'foundation', base_name, alignment_for)
    assert len(result.applied) == 2
    with pytest.raises(ValueError):
        be.apply(runner, poles, 'mast', '없는오브젝트이름', alignment_for)       # 바꾸기 전에 거부
    _clean(runner)


def test_regenerate_and_bad_values():
    runner = run_case()
    poles = _straight_normals(runner, 2)
    poles[0].mast.rotation = 33
    be.apply(runner, poles, 'regenerate', None, alignment_for)
    assert poles[0].mast.rotation != 33
    for op, value in (('gauge', '0'), ('gauge', 'x'), ('base_type', 'Z'), ('nope', None)):
        with pytest.raises(ValueError):
            be.check(runner, poles, op, value)
