"""Qt 화면 4단계: 전선·구간·정거장 패널, 일괄 편집·경간 재배치·전주번호 정리·배치표 (offscreen)"""
import pytest

pytest.importorskip('pyqtgraph', exc_type=ImportError)

from core import section_edit  # noqa: E402
from core.pole import pole_edit  # noqa: E402
from core.station.station_edit import station_ranges  # noqa: E402
from core.wire import wire_overrides  # noqa: E402
from gui_qt import commands  # noqa: E402
from gui_qt.wires import AddWireDialog  # noqa: E402
from pyqtgraph.Qt import QtWidgets  # noqa: E402
from tests.test_qt_edit import choose, main_poles, messages, pg, saved, window  # noqa: E402, F401


def settle():
    app = pg.mkQApp()
    for _ in range(3):
        app.processEvents()


def select_rows(w, rows, track='main'):
    table = w.table.tables[track]
    choose(w, rows[0], track)
    w.table._select_keys(table, [table.model().units[r].key for r in rows])


def normal_run(w, length=4):
    """이어진 일반개소 전주 (앞에서부터 length 개)의 첫 번호"""
    poles = main_poles(w)
    return next(i for i in range(2, len(poles) - length)
                if all(p.section is None and p.flowstop is None and p.structure == '토공' and p.support == 'mast'
                       for p in poles[i:i + length]))


# ── 여러 전주 ────────────────────────────────────────
def test_bulk_edit_keeps_rows_and_is_one_undo_step(window):  # noqa: F811
    i = normal_run(window)
    select_rows(window, range(i, i + 4))
    poles = window.table.selected_poles()
    assert poles == main_poles(window)[i:i + 4]
    old = [p.gauge for p in poles]
    window.act_bulk.trigger()
    dialog = window.dialog
    dialog.set_op('gauge', '3.333')
    assert dialog.btn_apply.isEnabled() and '적용 4개' in dialog.message.text()
    dialog.set_op('gauge', '글자')
    assert not dialog.btn_apply.isEnabled()
    dialog.set_op('gauge', '3.333')
    dialog.btn_apply.click()
    settle()
    assert [abs(p.gauge) for p in main_poles(window)[i:i + 4]] == [3.333] * 4
    assert len(window.table.selected_poles()) == 4                    # 이어서 다른 일괄 편집을 할 수 있게
    window.act_undo.trigger()
    assert [p.gauge for p in main_poles(window)[i:i + 4]] == old
    assert window.document.history.undo_count == 0


def test_bulk_edit_all_skipped_is_refused(window, messages):  # noqa: F811
    inst = section_edit.find_sections(window.document.runner, 'main')[0]
    assert not commands.bulk_edit(window.document, inst.poles, 'base_type', 'I')
    assert '적용할 수 있는 전주가 없습니다' in messages[0][1] and not window.document.dirty


def test_picking_in_view_collapses_table_selection(window):  # noqa: F811
    i = normal_run(window)
    select_rows(window, range(i, i + 4))
    choose(window, i + 6)
    assert window.table.selected_poles() == [main_poles(window)[i + 6]]


def test_respan(window):  # noqa: F811
    i = normal_run(window, 5)
    poles = main_poles(window)
    select_rows(window, [i, i + 4])
    window.act_respan.trigger()
    dialog = window.dialog
    assert dialog.plan is not None and (dialog.plan.start, dialog.plan.end) == (poles[i], poles[i + 4])
    ends = poles[i].pos, poles[i + 4].pos
    dialog.fill_count.setChecked(True)
    dialog.count.setValue(5)
    assert dialog.plan.added == 2, dialog.message.text()
    if not dialog.btn_apply.isEnabled():
        pytest.fail(dialog.message.text())
    dialog.btn_apply.click()
    settle()
    inside = [p for p in main_poles(window) if ends[0] < p.pos < ends[1]]
    assert len(inside) == 5


def test_renumber(window):  # noqa: F811
    pole = choose(window, 5)
    number = pole.post_number
    commands.set_pole_field(window.document, 'main', window.document.key, '전주번호', '엉뚱한번호')
    window.act_renumber.trigger()
    dialog = window.dialog
    assert dialog.table.rowCount() >= 1
    for box in dialog.boxes.values():
        box.setChecked(False)
    assert not dialog.btn_apply.isEnabled()
    dialog.boxes['main'].setChecked(True)
    dialog.btn_apply.click()
    settle()
    assert main_poles(window)[5].post_number == number


def test_pole_table_file(window, tmp_path, messages):  # noqa: F811
    import pandas as pd
    good = pd.DataFrame([{'전주번호': f'n{k}', '측점': 100 + 50 * k, '기본타입': 'IO'[k % 2], '구간': ''} for k in range(6)])
    path = str(tmp_path / 'poles.xlsx')
    good.to_excel(path, sheet_name='main', index=False)
    count = len(main_poles(window))
    assert commands.load_pole_table(window.document, path)
    assert [p.post_number for p in main_poles(window)] == [f'n{k}' for k in range(6)]
    window.act_undo.trigger()
    assert len(main_poles(window)) == count
    messages.clear()
    good.assign(측점=100).to_excel(path, sheet_name='main', index=False)
    assert not commands.load_pole_table(window.document, path) and '중복' in messages[0][1]
    assert not commands.load_pole_table(window.document, str(tmp_path / '없음.xlsx'))
    assert len(main_poles(window)) == count


# ── 전선 ─────────────────────────────────────────────
def wire_cell(w, wire, field):
    table = w.wires.table
    row = next(r for r in range(table.rowCount()) if table.item_of(r).key == wire)
    return table.item(row, table.columns.index(field))


def test_wire_panel_edits_support_point(window, messages):  # noqa: F811
    i = normal_run(window)
    pole = choose(window, i)
    wire = next(r.key for r in window.wires.info.wires if r.editable)
    window.wires.table.select_item(lambda r: r.key == wire)
    wire_cell(window, wire, '끝 높이').setText('6.5')
    settle()
    doc = window.document
    row = next(r for r in window.wires.info.wires if r.key == wire)
    assert (row.end_point[1], row.status) == (6.5, 'edited') and window.wires.current.key == wire
    after = wire_overrides.span_info(doc.runner, 'main', main_poles(window)[i + 1].pos)
    assert next(r for r in after.wires if r.key == wire).offset[1] == 6.5      # 뒤 경간도 이어짐
    wire_cell(window, wire, '시작 x').setText('글자')
    settle()
    assert '숫자' in messages[-1][1] and wire_cell(window, wire, '시작 x').text() != '글자'
    assert window.wires.btn_reset.isEnabled()
    window.wires.reset()
    assert next(r for r in window.wires.info.wires if r.key == wire).status == 'auto'
    assert pole.pos == window.wires.info.pos


def test_wire_add_remove_and_reset_span(window):  # noqa: F811
    choose(window, normal_run(window))
    panel = window.wires
    first = next(r for r in panel.info.wires if r.editable)
    count = len(panel.info.wires)
    values = {**AddWireDialog(window.document.runner, first).values(), 'label': '시험선', 'name': 'obj88'}
    assert float(values['ex']) == pytest.approx(first.end_point[0], abs=1e-4)
    assert panel.add(values)
    added = panel.info.wires[-1]
    assert (added.label, added.index, added.status) == ('시험선', 88, 'added')
    panel.table.select_item(lambda r: r.key == first.key)
    panel.remove()
    assert next(r for r in panel.info.wires if r.key == first.key).status == 'removed'
    panel.reset_all()
    assert len(panel.info.wires) == count and all(r.status == 'auto' for r in panel.info.wires)
    assert not panel.btn_reset_all.isEnabled()


def test_wire_panel_without_span(window):  # noqa: F811
    choose(window, len(main_poles(window)) - 1)
    assert window.wires.info is None and not window.wires.btn_add.isEnabled()


# ── 구간 ─────────────────────────────────────────────
def sections(w, track='main'):
    return section_edit.find_sections(w.document.runner, track)


def test_section_list_follows_selection_both_ways(window):  # noqa: F811
    inst = sections(window)[0]
    panel = window.sections
    panel.table.select_item(lambda s: s.track == 'main' and s.start_pos == inst.start_pos)
    assert window.document.unit.pole is inst.poles[0]
    window.document.select('main', f'{inst.poles[2].uid}|')
    assert panel.current.start_pos == inst.start_pos
    choose(window, normal_run(window))
    assert panel.current is None and not panel.btn_remove.isEnabled()


def test_section_remove_and_add_again(window):  # noqa: F811
    inst = next(s for s in sections(window) if s.kind is not None and s.kind.category == 'airjoint')
    start, before = inst.start_pos, len(sections(window))
    window.document.select('main', f'{inst.poles[0].uid}|')
    window.sections.remove()
    assert len(sections(window)) == before - 1
    window.act_section.trigger()
    dialog = window.sections.add_dialog
    dialog.kind.setCurrentIndex(dialog.kind.findData(inst.kind.id))
    dialog.tracks.setCurrentIndex(dialog.tracks.findText('본선'))
    assert dialog.btn_apply.isEnabled(), dialog.message.text()
    dialog.btn_apply.click()
    settle()
    assert [s.start_pos for s in sections(window) if s.kind is inst.kind and s.start_pos == start] == [start]
    assert not dialog.btn_apply.isEnabled() and '이미 다른 구간' in dialog.message.text()   # 열린 채로 새 상태를 봄
    dialog.close()
    settle()
    window.act_undo.trigger()                    # 닫은 창이 신호를 받지 않음
    assert len(sections(window)) == before - 1


def test_section_move(window):  # noqa: F811
    inst = next(s for s in sections(window) if s.kind is not None and s.kind.category == 'airjoint')
    old = [p.pos for p in inst.poles]
    window.document.select('main', f'{inst.poles[2].uid}|')
    window.sections.open_move()
    dialog = window.sections.move_dialog
    assert dialog.base.currentIndex() == 2 and not dialog.btn_apply.isEnabled()
    dialog.new_pos.setText('글자')
    assert not dialog.btn_apply.isEnabled()
    dialog.far.setChecked(True)
    dialog.new_pos.setText(str(old[2] - 100))
    assert dialog.positions() == [p - 100 for p in old]
    assert dialog.table.item(0, 4).text() == ''             # 앞 전주도 다시 나뉘므로 경간을 보이지 않음
    assert dialog.btn_apply.isEnabled(), dialog.message.text()
    dialog.btn_apply.click()
    settle()
    assert [p - 100 for p in old] in [[p.pos for p in s.poles] for s in sections(window)]


def test_section_move_each_pole(window):  # noqa: F811
    inst = next(s for s in sections(window) if s.kind is not None and s.kind.category == 'airjoint')
    window.document.select('main', f'{inst.poles[0].uid}|')
    window.sections.open_move()
    dialog = window.sections.move_dialog
    dialog.each.setChecked(True)
    dialog.table.item(2, 3).setText(str(inst.poles[2].pos - 5))
    want = [p.pos - (5 if k == 2 else 0) for k, p in enumerate(inst.poles)]
    assert dialog.positions() == want
    assert dialog.table.item(2, 4).text() == f'{want[2] - want[1]:g}m'
    dialog.close()


# ── 정거장 ───────────────────────────────────────────
def test_station_detect_add_rules_remove(window, tmp_path):  # noqa: F811
    from tests.test_station_edit import _run, _station_route
    doc, panel = window.document, window.stations
    doc.set_runner(_run(_station_route(tmp_path, crossovers=True)))
    doc._saved = doc.history.current      # 저장한 노선처럼
    count, wired = len(main_poles(window)), set(doc.runner.poledata)
    window.act_station.trigger()
    dialog = panel.add_dialog
    assert not dialog.btn_apply.isEnabled()
    dialog.detect()
    assert dialog.table.rowCount() >= 1 and not dialog.btn_apply.isEnabled()
    dialog.table.select_item(lambda p: p.ok)
    assert dialog.btn_apply.isEnabled() and '빔 측점' in dialog.text.toPlainText()
    dialog.btn_apply.click()
    settle()
    assert len(station_ranges(doc.runner)) == 1 == panel.table.rowCount()
    assert dialog.table.rowCount() == 0 and not dialog.btn_apply.isEnabled()      # 옛 후보는 버림
    dialog.close()
    panel.table.selectRow(0)
    assert doc.unit.pole.pos == station_ranges(doc.runner)[0].positions[0]
    panel.open_rules()
    rules = panel.rules_dialog
    rules.rules.spacing.setText('-1')
    assert not rules.btn_apply.isEnabled()
    rules.rules.spacing.setText('7')
    rules.btn_apply.click()
    settle()
    assert station_ranges(doc.runner)[0].middle_spacing == 7 and panel.current is not None
    panel.remove()
    assert not station_ranges(doc.runner) and set(doc.runner.poledata) == wired
    while window.act_undo.isEnabled():
        window.act_undo.trigger()
    assert not doc.dirty and len(main_poles(window)) == count


def test_station_range_by_hand(window):  # noqa: F811
    window.stations.open_add()
    dialog = window.stations.add_dialog
    dialog.start.setText('10')
    dialog.end.setText('글자')
    dialog.preview()
    assert '숫자' in dialog.message.text() and not dialog.btn_apply.isEnabled()
    dialog.end.setText('60')
    dialog.preview()
    assert dialog.plan is not None and dialog.btn_apply.isEnabled() == dialog.plan.ok
    dialog.close()


def test_refused_partial_edit_rolls_back(window, messages):  # noqa: F811
    """정거장처럼 도중에 거부하는 편집: 이미 바뀐 것을 되돌리고 화면이 새 전주 객체를 본다"""
    choose(window, 5)
    number = main_poles(window)[5].post_number

    def action(runner):
        runner.poledata['main'][5].post_number = '반쯤'
        raise ValueError('자리 없음')
    assert not window.document.edit('시험', action, partial=True)
    assert main_poles(window)[5].post_number == number and '자리 없음' in messages[0][1]
    assert window.plan.scene.units[5][1].pole is main_poles(window)[5]


def test_tunnel_beams(window, messages):  # noqa: F811
    doc = window.document
    before = [p.gauge for p in main_poles(window)]
    window.stations.btn_tunnel.click()
    assert not messages and '갱구 빔' in window.stations.tunnel.text()
    assert window.stations.btn_tunnel_off.isEnabled() and doc.dirty
    window.stations.btn_tunnel_off.click()
    assert [p.gauge for p in main_poles(window)] == before


def test_window_opens_without_route():
    from gui_qt.main_window import MainWindow
    pg.mkQApp()
    w = MainWindow()
    for button in (w.wires.btn_add, w.sections.btn_add, w.stations.btn_add, w.stations.btn_tunnel):
        assert not button.isEnabled()
    assert not w.act_bulk.isEnabled() and isinstance(w.table_menu, QtWidgets.QMenu)
    assert pole_edit.RESPAN_MAX
    w.close()
