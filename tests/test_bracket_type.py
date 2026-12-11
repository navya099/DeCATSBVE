"""브래킷 형식 바꾸기 (core.pole.pole_edit.set_bracket_type / bracket_choices / set_base_type) 테스트

실제 노선에서 자동 배치와 다른 형식(I/O/F)·오브젝트(구조물별)인 브래킷을 바꾸면 곡선당김금구·사양·편위가 따라가고
다른 구성품 편집은 남는지 본다.
"""
import copy

import pytest

from core.model_rebuilder import alignment_for
from core.pole import pole_edit as pe
from enums.component_role import ComponentRole
from tests.test_pole_edit import quiet_rebuild, run_case

MAIN = 'main'


def _steady(bracket):
    return next(f for f in bracket.fittings if f.role == ComponentRole.FIT_STEADY)


def _straight_normal(runner):
    poles = runner.poledata[MAIN]
    return next(p for p in poles[1:-1] if p.section is None and not p.radius and p.structure == '토공'
                and len(p.brackets) == 1)


def test_normal_bracket_type_keeps_other_edits():
    runner = run_case()
    pole = _straight_normal(runner)
    al = alignment_for(runner, MAIN)
    pe.set_component(runner, pole, 'mast', offset=(pole.gauge, 0.3))          # 사용자가 고친 기둥 높이
    old = copy.deepcopy(pole.brackets[0])
    new = 'O' if pole.base_type == 'I' else 'I'
    pe.set_bracket_type(runner, pole, 'br:0', new, alignment=al)
    b = pole.brackets[0]
    ds = runner.dataprocessor
    assert b.index == ds.get_bracket_codes('일반개소', '토공', new) and b.bracket_type == new and b.spec == new
    assert b.stagger == pytest.approx(-old.stagger)                           # 직선 지그재그 반대
    assert _steady(b).offset[0] == pytest.approx(b.stagger) and _steady(b).spec == ('L' if new == 'I' else 'R')
    assert pole.base_type == new                                              # 브래킷 하나뿐 → 전주 기본 타입도
    assert pole.mast.offset[1] == pytest.approx(0.3)                          # 기둥 편집 유지
    probe = copy.deepcopy(pole)
    pe.regenerate(runner, probe, al)                                          # 자동 구성과 같은 브래킷
    assert pe._bracket_signature([b]) == pe._bracket_signature(probe.brackets)
    quiet_rebuild(runner)


def test_set_base_type_keeps_mast_edit():
    runner = run_case()
    pole = _straight_normal(runner)
    al = alignment_for(runner, MAIN)
    pe.set_component(runner, pole, 'mast', offset=(pole.gauge, 0.3))
    pe.set_base_type(runner, pole, 'O' if pole.base_type == 'I' else 'I', al)
    assert pole.mast.offset[1] == pytest.approx(0.3)


def test_normal_bracket_form_uses_other_structure_object():
    runner = run_case()
    pole = _straight_normal(runner)
    choices = pe.bracket_choices(runner, pole, 'br:0')
    assert choices['form'] == '토공' and '교량' in choices['forms'] and 'F' in choices['types']
    pe.set_bracket_type(runner, pole, 'br:0', form='교량', alignment=alignment_for(runner, MAIN))
    assert pole.brackets[0].index == runner.dataprocessor.get_bracket_codes('일반개소', '교량', pole.base_type)
    assert pe.bracket_choices(runner, pole, 'br:0')['form'] == '교량'


def test_section_bracket_swaps_steady_arm_keeps_stagger():
    runner = run_case()
    ds = runner.dataprocessor
    ds.dataset = copy.deepcopy(ds.dataset)
    ds.dataset['bracket']['fitting']['곡선당김금구']['O']['L'] = 9002            # I/O 곡선당김금구가 다른 데이터셋
    pole = next(p for p in runner.poledata[MAIN] if p.section is not None and p.section.is_airjoint
                and any(b.role == ComponentRole.BRACKET_AJ and b.spec == 'I' for b in p.brackets))
    i = next(i for i, b in enumerate(pole.brackets) if b.role == ComponentRole.BRACKET_AJ and b.spec == 'I')
    b = pole.brackets[i]
    stagger, arm_offset = b.stagger, _steady(b).offset
    assert pe.bracket_choices(runner, pole, f'br:{i}')['types'] == ('I', 'O')
    notices = pe.set_bracket_type(runner, pole, f'br:{i}', 'O')
    assert b.index == ds.get_bracket_codes('에어조인트', pole.structure, 'O') and b.spec == 'O'
    assert b.bracket_type == 'AJ' and b.stagger == stagger
    assert _steady(b).index == 9002 and _steady(b).offset == arm_offset
    assert any('구간 배치 그대로' in n for n in notices)
    with pytest.raises(ValueError):
        pe.set_bracket_type(runner, pole, f'br:{i}', 'F')                     # 구간 브래킷은 I/O 만
    quiet_rebuild(runner)


def test_custom_index_bracket_refused():
    runner = run_case()
    pole = next(p for p in runner.poledata[MAIN] if p.section is not None and p.section.is_airjoint)
    pole.brackets[-1].index = 9001                                            # 사용자가 직접 고른 오브젝트
    with pytest.raises(ValueError, match='직접'):
        pe.set_bracket_type(runner, pole, f'br:{len(pole.brackets) - 1}', 'O')
    with pytest.raises(ValueError):
        pe.set_bracket_type(runner, pole, 'mast', 'O')
