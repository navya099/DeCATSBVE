"""새 화면(Qt, 보기 전용): 열기, 화면 사이 선택 연동, 크게 보기 — 화면 없이(offscreen) 실행"""
import contextlib
import io
import os

import pytest

if os.name != 'nt':
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pg = pytest.importorskip('pyqtgraph', exc_type=ImportError)

from file_io.filemanager import save_runner  # noqa: E402
from gui_qt.main_window import MainWindow  # noqa: E402
from pyqtgraph.Qt import QtCore, QtTest, QtWidgets  # noqa: E402
from tools import headless  # noqa: E402

CASE = 'tests/regression_cases/synthetic_double_rail_150/case.json'


@pytest.fixture(scope='module')
def dat(tmp_path_factory):
    with contextlib.redirect_stdout(io.StringIO()):
        r = headless.build_runner(headless.load_config(CASE))
        r.run()
    path = str(tmp_path_factory.mktemp('qt') / 'route.dat')
    save_runner(r, path)
    return path


@pytest.fixture
def window(dat):
    app = pg.mkQApp()
    w = MainWindow()
    w.show()
    assert w.open(dat)
    app.processEvents()
    yield w
    w.close()
    w.deleteLater()
    app.processEvents()


def table_selection(w):
    table = w.table.currentWidget()
    return table.model().units[table.currentIndex().row()].key


def marker_xy(viewport):
    x, y = viewport.marker.getData()
    return list(zip(x, y))


def test_open_fills_every_view(window):
    runner = window.document.runner
    assert window.table.count() == 2
    assert sum(t.model().rowCount() for t in window.table.tables.values()) == len(window.plan.scene.units)
    assert window.profile.track == 'main'
    assert '본선' in window.statusBar().currentMessage()
    assert len(window.profile.scene.units) == window.table.tables['main'].model().rowCount()
    runner.log('기록 확인')
    assert '기록 확인' in window.log.toPlainText()


def test_pick_in_plan_updates_table_profile_properties(window):
    track, unit = next((t, u) for t, u in window.plan.scene.units if t == 'sub' and u.pole.pos > 2000)
    i = window.plan.scene.index_of(track, unit.key)
    x, y = window.plan.scene.coords[i]
    window.plan.focus(x, y)
    assert window.plan.pick(x, y)
    assert (window.document.track, window.document.key) == (track, unit.key)
    assert window.table.currentWidget() is window.table.tables['sub']
    assert table_selection(window) == unit.key
    assert window.profile.track == 'sub' and window.profile.track_combo.currentData() == 'sub'
    assert marker_xy(window.profile)[0][0] == pytest.approx(unit.station)
    (x0, x1), _ = window.profile.plot.vb.viewRange()
    assert x0 < unit.station < x1
    basic = window.properties.topLevelItem(0)
    assert {basic.child(k).text(0): basic.child(k).text(1) for k in range(basic.childCount())}['전주번호'] == unit.label
    assert window.properties.topLevelItem(1).childCount() > 0


def test_mouse_click_selects_pole(window):
    track, unit = window.plan.scene.units[20]
    x, y = window.plan.scene.coords[20]
    window.plan.focus(x, y)
    pg.mkQApp().processEvents()
    view = window.plan.view
    pos = view.mapFromScene(window.plan.plot.vb.mapViewToScene(pg.Point(x, y)))
    QtTest.QTest.mouseClick(view.viewport(), QtCore.Qt.MouseButton.LeftButton,
                            QtCore.Qt.KeyboardModifier.NoModifier, pos)
    pg.mkQApp().processEvents()
    assert (window.document.track, window.document.key) == (track, unit.key)


def test_pick_far_from_poles_keeps_selection(window):
    window.document.select(*[(t, u.key) for t, u in window.plan.scene.units][3])
    before = window.document.key
    assert not window.plan.pick(1e7, 1e7)
    assert window.document.key == before


def test_table_row_moves_views(window):
    table = window.table.tables['main']
    table.setCurrentIndex(table.model().index(10, 0))
    unit = table.model().units[10]
    assert window.document.key == unit.key
    i = window.plan.scene.index_of('main', unit.key)
    assert marker_xy(window.plan)[0] == pytest.approx(tuple(window.plan.scene.coords[i]))


def test_labels_only_when_zoomed(window):
    window.plan.fit()
    window.plan.plot.vb.setRange(xRange=(-1e5, 1e5))
    assert not window.plan._labels
    x, y = window.plan.scene.coords[4]
    window.plan.plot.vb.setRange(xRange=(x - 60, x + 60), yRange=(y - 30, y + 30))
    assert window.plan._labels


def test_maximize_and_restore(window):
    window.plan.btn_max.click()
    assert window.plan.isVisible() and not window.profile.isVisible()
    window.plan.btn_max.click()
    assert window.plan.isVisible() and window.profile.isVisible()


def test_broken_file_keeps_current_route(window, tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, 'critical', lambda *a: shown.append(a))
    path = tmp_path / 'broken.dat'
    path.write_bytes(b'not a route')
    runner = window.document.runner
    assert not window.open(str(path))
    assert shown and window.document.runner is runner


def test_reopen_clears_selection(window, dat):
    window.document.select(*[(t, u.key) for t, u in window.plan.scene.units][3])
    assert window.open(dat)
    assert window.document.unit is None and not marker_xy(window.plan)
