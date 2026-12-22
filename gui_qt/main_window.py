"""새 메인 창 (Qt): 가운데 뷰포트, 오른쪽 속성창, 아래 전주 테이블·로그 (떼거나 접을 수 있음)

지금은 보기 전용이다. 실행·편집·저장은 기존 화면(main.py)에서 하고 .dat 로 주고받는다. 계획: docs/qt_ui_plan.md
"""
import os
import sys

import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from core.tracks import track_keys, track_label
from gui_qt import theme
from gui_qt.document import Document
from gui_qt.panels import PoleTable, PropertyPanel
from gui_qt.view3d import SpaceViewport
from gui_qt.viewports import PlanViewport, ProfileViewport, SectionViewport, ViewportArea

Qt = QtCore.Qt
APP_NAME = 'DeCATSBVE'


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, document=None):
        super().__init__()
        self.document = document or Document()
        self.resize(1500, 920)
        self.plan = PlanViewport(self.document)
        self.profile = ProfileViewport(self.document)
        self.section = SectionViewport(self.document)
        self.space = SpaceViewport(self.document)
        self.area = ViewportArea([[self.plan, self.space], [self.profile, self.section]])
        self.setCentralWidget(self.area)
        for viewport in self.area.viewports:
            viewport.hovered.connect(self._show_hover)

        self.properties = PropertyPanel(self.document)
        self.table = PoleTable(self.document)
        self.log = QtWidgets.QPlainTextEdit(readOnly=True, maximumBlockCount=5000)
        self.properties_dock = self._dock('속성', self.properties, Qt.DockWidgetArea.RightDockWidgetArea)
        self.table_dock = self._dock('전주 테이블', self.table, Qt.DockWidgetArea.BottomDockWidgetArea)
        self.log_dock = self._dock('로그', self.log, Qt.DockWidgetArea.BottomDockWidgetArea)
        self.tabifyDockWidget(self.table_dock, self.log_dock)
        self.table_dock.raise_()
        self.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)
        self.resizeDocks([self.properties_dock], [330], Qt.Orientation.Horizontal)
        self.resizeDocks([self.table_dock], [240], Qt.Orientation.Vertical)

        self._build_menu()
        self.hover = QtWidgets.QLabel()
        self.statusBar().addPermanentWidget(self.hover)
        self.document.logged.connect(self.log.appendPlainText)
        self.document.model_changed.connect(self._update_title)
        self._update_title()

    def _dock(self, title, widget, area):
        dock = QtWidgets.QDockWidget(title, self)
        dock.setObjectName(title)
        dock.setWidget(widget)
        self.addDockWidget(area, dock)
        return dock

    def _build_menu(self):
        file_menu = self.menuBar().addMenu('파일')
        opened = file_menu.addAction('열기…')
        opened.setShortcut(QtGui.QKeySequence.StandardKey.Open)
        opened.triggered.connect(lambda: self.ask_open())
        file_menu.addSeparator()
        file_menu.addAction('닫기').triggered.connect(lambda: self.close())
        view_menu = self.menuBar().addMenu('보기')
        for viewport in self.area.viewports:
            view_menu.addAction(f'{viewport.title} 크게 / 원래대로').triggered.connect(
                lambda _checked=False, v=viewport: self.area.toggle(v))
        view_menu.addSeparator()
        for text, key, delta in (('앞 전주', 'Alt+Left', -1), ('다음 전주', 'Alt+Right', 1)):
            action = view_menu.addAction(text)
            action.setShortcut(QtGui.QKeySequence(key))
            action.triggered.connect(lambda _checked=False, d=delta: self.document.step(d))
        view_menu.addSeparator()
        for dock in (self.properties_dock, self.table_dock, self.log_dock):
            view_menu.addAction(dock.toggleViewAction())

    # ── 노선 ─────────────────────────────────────────
    def ask_open(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, '노선 열기', os.path.dirname(self.document.path or ''), 'DeCATSBVE 데이터 (*.dat);;모든 파일 (*)')
        if path:
            self.open(path)

    def open(self, path):
        """노선 열기. 실패하면 알리고 지금 노선을 그대로 둔다. 반환: 열었으면 True"""
        QtWidgets.QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        error = None
        try:
            self.document.open(path)
        except Exception as e:  # noqa: BLE001 - 깨진 파일은 어떤 예외든 날 수 있다 (pickle)
            error = e
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if error is not None:
            self.log.appendPlainText(f'열기 오류: {path}: {error}')
            QtWidgets.QMessageBox.critical(self, '열기 오류', f'노선을 열 수 없습니다.\n{path}\n\n{error}')
            return False
        self.log.appendPlainText(f'열기 완료: {path}')
        errors = self.document.runner.processing_errors()
        for text in errors:
            self.log.appendPlainText(f'점검: {text}')
        if errors:
            self.log_dock.raise_()
            self.statusBar().showMessage(f'계산에서 빠졌거나 점검에 걸린 항목 {len(errors)}건 — 로그를 확인하세요')
        return True

    def _update_title(self):
        runner, path = self.document.runner, self.document.path
        name = os.path.basename(path) if path else '노선 없음 — 파일 > 열기'
        self.setWindowTitle(f'{name} - {APP_NAME} (새 화면, 보기 전용)')
        if runner is None:
            self.statusBar().showMessage('파일 > 열기 로 기존 화면에서 저장한 .dat 를 여세요')
            return
        counts = ', '.join(f'{track_label(t)} {len(runner.poledata[t])}본' for t in track_keys(runner))
        self.statusBar().showMessage(f'전주 {counts}')

    def _show_hover(self, text):
        self.hover.setText(text)


def run(argv=None):
    argv = sys.argv if argv is None else argv
    app = pg.mkQApp(APP_NAME)
    theme.apply(app)
    window = MainWindow()
    window.show()
    if len(argv) > 1:
        window.open(argv[1])
    return app.exec() if hasattr(app, 'exec') else app.exec_()
