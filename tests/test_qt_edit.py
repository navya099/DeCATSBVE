"""새 화면(Qt) 편집: 속성·표·끌기 → 코어 함수, 되돌리기, 저장 (offscreen)"""
import contextlib
import io
import os

import pytest

if os.name != 'nt':
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pg = pytest.importorskip('pyqtgraph', exc_type=ImportError)

from core.alignment.alignment import as_alignment  # noqa: E402
from core.model_rebuilder import alignment_for  # noqa: E402
from core.pole import pole_edit  # noqa: E402
from file_io.filemanager import load_runner, save_runner  # noqa: E402
from gui_qt import commands  # noqa: E402
from gui_qt.dialogs import AddComponentDialog, AddPoleDialog  # noqa: E402
from gui_qt.main_window import MainWindow  # noqa: E402
from pyqtgraph.Qt import QtCore, QtTest, QtWidgets  # noqa: E402
from tools import headless  # noqa: E402

CASE = 'tests/regression_cases/synthetic_double_rail_150/case.json'
Buttons = QtWidgets.QMessageBox.StandardButton


@pytest.fixture(scope='module')
def saved(tmp_path_factory):
    from xref_module.index_libmgr import IndexLibrary
    import pandas as pd
    with contextlib.redirect_stdout(io.StringIO()):
        r = headless.build_runner(headless.load_config(CASE))
        r.idxlib = IndexLibrary(pd.DataFrame([{'인덱스': i, '파일명': f'obj{i}', '경로': f'obj{i}.csv'}
                                              for i in range(1, 2000)]))
        r.run()
    path = str(tmp_path_factory.mktemp('qt') / 'route.dat')
    save_runner(r, path)
    return path


@pytest.fixture
def messages(monkeypatch):
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, 'warning', lambda _p, title, text, *a: shown.append((title, text)))
    monkeypatch.setattr(QtWidgets.QMessageBox, 'critical', lambda _p, title, text, *a: shown.append((title, text)))
    return shown


@pytest.fixture
def window(saved, tmp_path, messages):
    path = tmp_path / 'route.dat'
    path.write_bytes(open(saved, 'rb').read())
    app = pg.mkQApp()
    w = MainWindow()
    w.show()
    assert w.open(str(path))
    app.processEvents()
    yield w
    w.document._saved = w.document.history.current
    w.close()
    w.deleteLater()
    app.processEvents()


def main_poles(w):
    return w.document.runner.poledata['main']


def choose(w, i, track='main'):
    pole = w.document.runner.poledata[track][i]
    w.document.select(track, f'{pole.uid}|')
    pg.mkQApp().processEvents()
    return pole


def value_item(panel, *path):
    """속성 줄 찾기: ('전주', 항목) 또는 ('구성품', 구성품 키, 항목)"""
    tree = panel.tree
    group = next(tree.topLevelItem(i) for i in range(tree.topLevelItemCount()) if tree.topLevelItem(i).text(0) == path[0])
    if len(path) == 3:
        group = next(group.child(i) for i in range(group.childCount())
                     if group.child(i).data(0, QtCore.Qt.ItemDataRole.UserRole) == path[1])
    return next(group.child(i) for i in range(group.childCount()) if group.child(i).text(0) == path[-1])


def set_value(w, text, *path):
    value_item(w.properties, *path).setText(1, text)
    pg.mkQApp().processEvents()


def movable(w):
    """앞뒤로 1m 옮길 수 있는 일반개소 전주 번호"""
    poles = main_poles(w)
    al = alignment_for(w.document.runner, 'main')
    for i in range(4, len(poles) - 1):
        if poles[i].section is None and poles[i].structure == '토공':
            try:
                pole_edit.check_moves(w.document.runner, [(poles[i], poles[i].pos - 5)], al)
                return i
            except ValueError:
                continue
    raise AssertionError('옮길 수 있는 전주 없음')


def test_property_edits_reach_every_view(window):
    i = movable(window)
    pole = choose(window, i)
    old = pole.pos
    view = window.plan.plot.vb.viewRange()
    set_value(window, str(old - 5), '전주', '측점')
    assert pole.pos == old - 5
    assert window.table.tables['main'].model().units[i].station == old - 5
    assert window.section._shown == old - 5
    assert window.plan.plot.vb.viewRange() == view                    # 편집해도 보던 자리 유지
    assert window.document.key == f'{pole.uid}|'
    set_value(window, '새번호', '전주', '전주번호')
    assert pole.post_number == '새번호'
    assert window.windowTitle().startswith('●')


def test_refused_edit_changes_nothing_and_restores_text(window, messages):
    pole = choose(window, 5)
    state = window.document.history.current
    set_value(window, str(main_poles(window)[7].pos), '전주', '측점')
    assert messages and '뒤 전주' in messages[0][1]
    assert window.document.history.current is state and not window.document.dirty
    assert value_item(window.properties, '전주', '측점').text(1) == str(pole.pos)
    set_value(window, '글자', '전주', '건식게이지')
    assert '숫자' in messages[-1][1]


def test_component_edit_add_remove(window):
    choose(window, 5)
    set_value(window, '1.25', '구성품', 'mast', '회전')
    pole = main_poles(window)[5]
    assert pole.mast.rotation == 1.25
    set_value(window, '77', '구성품', 'mast', '인덱스')
    assert (pole.mast.index, pole.mast.name) == (77, 'obj77')
    before = len(pole.equipments)
    values = {'name': 'obj88', 'index': '', 'x': '-3', 'y': '2', 'rotation': '0', 'equipment_type': ''}
    assert window.properties.add_part('eq', values)
    assert len(pole.equipments) == before + 1 and pole.equipments[-1].index == 88
    tree = window.properties.tree
    tree.setCurrentItem(value_item(window.properties, '구성품', f'eq:{before}', 'x'))
    assert window.properties.current_part() == f'eq:{before}' and window.properties.btn_remove.isEnabled()
    window.properties.remove_current()
    assert len(pole.equipments) == before


def test_bracket_type_and_regenerate(window):
    pole = choose(window, 5)
    other = 'O' if pole.brackets[0].bracket_type == 'I' else 'I'
    set_value(window, other, '구성품', 'br:0', '형식')
    pole = main_poles(window)[5]
    assert pole.brackets[0].bracket_type == other and pole.base_type == other
    commands.set_component_field(window.document, 'main', window.document.key, 'mast', '회전', '33')
    window.properties.regenerate()
    assert main_poles(window)[5].mast.rotation != 33


def test_table_cell_edit(window):
    i = movable(window)
    pole = choose(window, i)
    model = window.table.tables['main'].model()
    column = [c[0] for c in model.COLUMNS].index('측점')
    assert model.flags(model.index(i, column)) & QtCore.Qt.ItemFlag.ItemIsEditable
    assert not model.flags(model.index(i, column + 1)) & QtCore.Qt.ItemFlag.ItemIsEditable
    old = pole.pos
    model.setData(model.index(i, column), str(old - 5))
    pg.mkQApp().processEvents()
    assert main_poles(window)[i].pos == old - 5


def test_undo_redo_keeps_selection_and_dirty_state(window):
    i = movable(window)
    pole = choose(window, i)
    old, uid = pole.pos, pole.uid
    window.act_forward.trigger()
    moved = main_poles(window)[i].pos != old
    window.act_back.trigger()
    if not moved:
        assert main_poles(window)[i].pos == old - 1
    window.document.undo()
    if moved:
        window.document.undo()
    assert main_poles(window)[i].pos == old and not window.document.dirty
    assert window.document.key == f'{uid}|' and window.document.unit.pole is main_poles(window)[i]
    assert not window.act_undo.isEnabled() and window.act_redo.isEnabled()
    window.act_redo.trigger()
    assert main_poles(window)[i].pos != old and window.document.dirty


def test_add_and_delete_pole(window, messages):
    pole = choose(window, movable(window))
    count = len(main_poles(window))
    window.delete_pole()
    if messages:                                   # 지우면 경간이 경간표를 넘는 노선: 거부되고 그대로
        assert '경간' in messages[0][1] and len(main_poles(window)) == count
    defaults = pole_edit.suggest_new_pole(window.document.runner, 'main', after=main_poles(window)[-2])
    dialog = AddPoleDialog(defaults)
    values = dialog.values()
    assert values['base_type'] in pole_edit.BASE_TYPES
    messages.clear()
    now = len(main_poles(window))
    if commands.add_pole(window.document, 'main', values):
        assert len(main_poles(window)) == now + 1
        assert window.document.unit.pole.post_number == values['post_number']
        window.delete_pole()
        assert len(main_poles(window)) == now and window.document.unit is None
        assert window.section.scene.coords.size == 0 and not window.act_delete.isEnabled()
    else:
        assert messages
    assert pole.uid


def drag(viewport, start, end, escape=False):
    """그래프 좌표 start → end 로 실제 마우스 끌기"""
    app, view = pg.mkQApp(), viewport.view
    left, none = QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier
    a, b = (view.mapFromScene(viewport.plot.vb.mapViewToScene(pg.Point(*p))) for p in (start, end))
    port = view.viewport()
    QtTest.QTest.mousePress(port, left, none, a)
    for k in range(1, 9):
        at = QtCore.QPointF(a.x() + (b.x() - a.x()) * k / 8, a.y() + (b.y() - a.y()) * k / 8)
        from pyqtgraph.Qt import QtGui
        app.sendEvent(port, QtGui.QMouseEvent(QtCore.QEvent.Type.MouseMove, at, view.mapToGlobal(at.toPoint()),
                                              QtCore.Qt.MouseButton.NoButton, left, none))
        app.processEvents()
        QtTest.QTest.qWait(15)
    if escape:
        viewport.drag.cancel()
    QtTest.QTest.mouseRelease(port, left, none, b)
    app.processEvents()


@pytest.mark.parametrize('name', ['plan', 'profile'])
def test_drag_moves_pole(window, name):
    i = movable(window)
    pole = choose(window, i)
    old = pole.pos
    viewport = getattr(window, name)
    al = as_alignment(alignment_for(window.document.runner, 'main'))
    start = tuple(viewport.scene.coords[viewport.scene.index_of('main', window.document.key)])
    end = al.offset_point(old - 5, pole.gauge) if name == 'plan' else (old - 5, start[1])
    if name == 'plan':
        viewport.plot.vb.setRange(xRange=(start[0] - 40, start[0] + 40), yRange=(start[1] - 20, start[1] + 20))
    else:
        viewport.plot.vb.setRange(xRange=(old - 40, old + 40))
    pg.mkQApp().processEvents()
    drag(viewport, start, end, escape=True)
    assert pole.pos == old                           # Esc 로 취소
    view = viewport.plot.vb.viewRange()
    drag(viewport, start, end)
    assert main_poles(window)[i].pos == pytest.approx(old - 5, abs=1)
    assert main_poles(window)[i].pos != old and window.document.history.undo_count == 1
    assert viewport.plot.vb.viewRange() == view      # 화면은 움직이지 않음


def test_drag_elsewhere_pans(window):
    pole = choose(window, 6)
    old, view = pole.pos, window.plan.plot.vb.viewRange()
    (x0, x1), (y0, y1) = view
    drag(window.plan, (x0 + (x1 - x0) * .1, y0 + (y1 - y0) * .9), (x0 + (x1 - x0) * .3, y0 + (y1 - y0) * .9))
    assert main_poles(window)[6].pos == old and window.plan.plot.vb.viewRange() != view


def test_save_and_reopen(window, tmp_path):
    i = movable(window)
    pole = choose(window, i)
    target = pole.pos - 5
    set_value(window, str(target), '전주', '측점')
    assert window.act_save.isEnabled() and window.save()
    assert not window.document.dirty and not window.act_save.isEnabled()
    assert load_runner(window.document.path).poledata['main'][i].pos == target
    assert [p.name for p in tmp_path.iterdir()] == ['route.dat']


def test_failed_save_keeps_file(window, monkeypatch, messages, tmp_path):
    choose(window, 5)
    set_value(window, '새번호', '전주', '전주번호')
    before = (tmp_path / 'route.dat').read_bytes()

    def broken(runner, path):
        open(path, 'wb').write(b'half')
        raise OSError('디스크 가득 참')
    monkeypatch.setattr('gui_qt.document.save_runner', broken)
    assert not window.save() and messages
    assert (tmp_path / 'route.dat').read_bytes() == before and window.document.dirty
    assert [p.name for p in tmp_path.iterdir()] == ['route.dat']


def test_unsaved_changes_are_asked(window, monkeypatch):
    choose(window, 5)
    set_value(window, '새번호', '전주', '전주번호')
    monkeypatch.setattr(QtWidgets.QMessageBox, 'question', lambda *a: Buttons.Cancel)
    assert not window.close() and window.isVisible()
    monkeypatch.setattr(QtWidgets.QMessageBox, 'question', lambda *a: Buttons.Discard)
    assert window.confirm_discard()


def test_unexpected_error_rolls_back(window, messages):
    pole = choose(window, 5)
    number = pole.post_number

    def action(runner):
        runner.poledata['main'][5].post_number = '반쯤'
        raise RuntimeError('고장')
    assert not window.document.edit('시험', action)
    assert main_poles(window)[5].post_number == number and '고장' in messages[0][1]
    assert window.document.unit.pole is main_poles(window)[5]


def test_component_dialog_values(window):
    dialog = AddComponentDialog(window.document.runner)
    assert dialog.kind_key == 'eq' and set(dialog.values()) >= {'name', 'index', 'x', 'y', 'rotation', 'equipment_type'}


def test_nearest_station(window):
    al = as_alignment(alignment_for(window.document.runner, 'main'))
    for station in (12.0, 730.0, 1840.5):
        x, y = al.offset_point(station, -3.0)
        assert al.nearest_station(x, y, station - 60, station + 60) == pytest.approx(station, abs=0.05)
    x, y = al.offset_point(500, 0)
    assert al.nearest_station(x, y, 510, 560) == 510
    with pytest.raises(ValueError):
        al.nearest_station(0, 0, 1e6, 2e6)
