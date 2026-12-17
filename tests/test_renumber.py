"""전주번호 정리 (core.pole.pole_edit.plan_renumber / renumber) 테스트"""
from core import section_edit as se
from core.model_rebuilder import alignment_for
from core.pole import pole_edit as pe
from tests.test_pole_edit import quiet_rebuild, run_case
from tests.test_section_pole_move import _add_section

MAIN = 'main'


def test_fresh_layout_already_follows_rule():
    runner = run_case()
    assert pe.plan_renumber(runner, list(runner.poledata)) == {t: [] for t in runner.poledata}


def test_renumber_after_far_move_and_add():
    runner = run_case()
    group = _add_section(runner, 'airjoint_2span', 7)
    inst = se.section_of(runner, group[0])
    se.far_move_section(runner, se.plan_far_move(
        runner, inst, se.shifted_positions(inst, group[0], group[0].pos + 330), alignment_for), alignment_for)
    poles = runner.poledata[MAIN]
    pe.add_pole(runner, MAIN, (poles[3].pos + poles[4].pos) / 2, 'X', poles[3].gauge, 'I',
                alignment_for(runner, MAIN))
    quiet_rebuild(runner)
    plan = pe.plan_renumber(runner, [MAIN])
    assert plan[MAIN] and any(old == 'X' for _, old, _ in plan[MAIN])
    sections = [p.section for p in poles]
    count = pe.renumber(runner, [MAIN])
    quiet_rebuild(runner)
    assert count == len(plan[MAIN])
    assert [p.post_number for p in poles] == pe.numbering_rule(poles)
    assert len({p.post_number for p in poles}) == len(poles)
    assert [p.section for p in poles] == sections                    # 구간 소속 그대로
    assert not runner.pole_errors and not runner.wire_errors
    assert pe.plan_renumber(runner, [MAIN]) == {MAIN: []}


def test_rule_km_and_side():
    class P:
        def __init__(self, pos, gauge):
            self.pos, self.gauge = pos, gauge
    assert pe.numbering_rule([P(940, -3), P(999.5, 3), P(1000, -3), P(1060.2, -3), P(2010, 3)]) == \
        ['0-1D', '0-2U', '1-1D', '1-2D', '2-1U']


def test_rail_tracks_follow_main_and_station_keeps_side(tmp_path):
    from core.station.station_edit import apply_station, plan_station
    from tests.test_station_edit import _run, _station_route
    runner = _run(_station_route(tmp_path))
    apply_station(runner, plan_station(runner, 450, 950, pairing='nearest'), alignment_for)
    quiet_rebuild(runner)
    tracks = list(runner.poledata)
    assert 'rail3' in tracks
    assert pe.plan_renumber(runner, tracks) == {t: [] for t in tracks}       # 정거장 빔 전주도 처음 번호 그대로
    main = runner.poledata[MAIN]
    pe.add_pole(runner, MAIN, (main[1].pos + main[2].pos) / 2, 'X', main[1].gauge, 'I', alignment_for(runner, MAIN))
    plan = pe.plan_renumber(runner, tracks)
    assert plan[MAIN] and plan['rail3']                                       # 본선 번호가 밀리면 다선 선로도
    pe.renumber(runner, tracks)
    by_pos = {p.pos: p.post_number for p in main}
    assert all(p.post_number == f'{by_pos[p.pos]}-3' for p in runner.poledata['rail3'] if p.pos in by_pos)
