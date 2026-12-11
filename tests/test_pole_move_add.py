"""본선 전주 이동·추가 (core/pole/pole_edit.py): 곡선 안팎으로 옮기면 자동 브래킷·편위를 새 자리에 맞추고
(직접 편집한 브래킷은 그대로 + 안내), 추가 창 기본값(측점·건식게이지·기본 타입·전주번호)을 제안한다"""
import contextlib
import io

import pytest

from core.model_rebuilder import alignment_for, rebuild
from core.pole import pole_edit
from core.tracks import MAIN
from tests.test_parametric_wire import run


def _rebuild(runner):
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)


def _straight_before_curve(runner):
    """곡선(500m~) 바로 앞 직선 일반개소 전주"""
    poles = runner.poledata[MAIN]
    i = next(k for k, p in enumerate(poles) if p.radius)
    return poles[i - 1]


def _auto_stagger(runner, pole):
    import copy
    probe = copy.deepcopy(pole)
    pole_edit.regenerate(runner, probe, alignment_for(runner, MAIN))
    return probe.brackets[0].stagger


def test_move_into_curve_follows_new_stagger():
    runner = run()
    pole = _straight_before_curve(runner)
    assert pole.radius == 0 and abs(pole.brackets[0].stagger) == pytest.approx(0.2)
    pole_edit.set_component(runner, pole, 'mast', rotation=pole.mast.rotation + 1)   # 기둥 편집은 유지
    rotation = pole.mast.rotation
    notices = pole_edit.move_pole(runner, pole, pole.pos + 10, alignment_for(runner, MAIN))
    assert pole.radius != 0
    assert pole.brackets[0].stagger == pytest.approx(_auto_stagger(runner, pole))
    assert abs(pole.brackets[0].stagger) != pytest.approx(0.2)
    assert any('브래킷·편위를 새 자리에' in n for n in notices)
    assert pole.mast.rotation == rotation
    _rebuild(runner)
    wire = next(w for w in runner.wire_data[MAIN] if w.pos == pole.pos)
    cw = next(w for w in wire.wires if w.label == '전차선')
    assert cw.offset[0] == pytest.approx(pole.brackets[0].stagger)                # 전선도 새 편위에서
    assert not runner.wire_errors


def test_move_keeps_user_edited_bracket():
    runner = run()
    pole = _straight_before_curve(runner)
    fit = next(k for k in (r.key for r in pole_edit.components(pole)) if k.startswith('br:0/fit:'))
    x, y = pole.brackets[0].fittings[0].offset
    pole_edit.set_component(runner, pole, fit, offset=(x + 0.05, y))
    stagger = pole.brackets[0].stagger
    notices = pole_edit.move_pole(runner, pole, pole.pos + 10, alignment_for(runner, MAIN))
    assert pole.brackets[0].stagger == stagger and pole.brackets[0].fittings[0].offset == (x + 0.05, y)
    assert any('직접 편집한 전주' in n for n in notices)


def test_move_on_same_straight_changes_nothing():
    runner = run()
    poles = runner.poledata[MAIN]
    pole = next(p for p in poles if p.section is None and not p.radius and p.pos > 100)
    before = pole_edit._bracket_signature(pole.brackets)
    notices = pole_edit.move_pole(runner, pole, pole.pos + 1, alignment_for(runner, MAIN))
    assert pole_edit._bracket_signature(pole.brackets) == before
    assert not any('브래킷' in n for n in notices)


def test_suggest_new_pole_defaults():
    runner = run()
    poles = runner.poledata[MAIN]
    after = next(p for p in poles if p.section is None and p.structure == '토공' and p.pos > 100)
    nxt = poles[poles.index(after) + 1]
    s = pole_edit.suggest_new_pole(runner, MAIN, after=after)
    assert s['pos'] == pytest.approx(round((after.pos + nxt.pos) / 2, 1))
    assert s['gauge'] == pytest.approx(after.gauge)                    # 같은 구조물·같은 전주 방향
    assert s['base_type'] == {'I': 'O', 'O': 'I'}[after.base_type]     # 앞 전주와 반대
    assert s['post_number'] == f'{after.post_number}-1'
    pole, notices = pole_edit.add_pole(runner, MAIN, s['pos'], s['post_number'], s['gauge'], s['base_type'],
                                       alignment_for(runner, MAIN))
    assert pole_edit.suggest_new_pole(runner, MAIN, after=after)['post_number'] == f'{after.post_number}-2'
    _rebuild(runner)
    assert not runner.wire_errors and not runner.pole_errors


def test_add_same_type_as_neighbors_warns():
    runner = run()
    poles = runner.poledata[MAIN]
    after = next(p for p in poles if p.section is None and not p.radius and p.pos > 100)
    nxt = poles[poles.index(after) + 1]
    assert not nxt.radius
    s = pole_edit.suggest_new_pole(runner, MAIN, after=after)
    _, notices = pole_edit.add_pole(runner, MAIN, s['pos'], s['post_number'], s['gauge'], after.base_type,
                                    alignment_for(runner, MAIN))
    assert any('지그재그' in n for n in notices)
