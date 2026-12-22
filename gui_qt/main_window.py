"""새 메인 창 (Qt): 가운데 뷰포트, 오른쪽 속성창, 아래 전주 테이블·로그 (떼거나 접을 수 있음)

전주·전선·구간·정거장을 보고 고칠 수 있다. 실행 설정·데이터셋과 CSV·도면·물량표 저장은 아직 기존 화면(main.py)에서 하고
.dat 로 주고받는다. 계획: docs/qt_ui_plan.md
"""
import os
import sys

import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from core.tracks import track_keys, track_label
from core.pole import pole_edit
from gui_qt import commands, theme
from gui_qt.dialogs import AddPoleDialog
from gui_qt.document import Document
from gui_qt.panels import PoleTable, PropertyPanel
from gui_qt.pole_dialogs import BulkEditDialog, RenumberDialog, RespanDialog
from gui_qt.sections import SectionPanel
from gui_qt.stations import StationPanel
from gui_qt.view3d import SpaceViewport
from gui_qt.viewports import PlanViewport, ProfileViewport, SectionViewport, ViewportArea
from gui_qt.wires import WirePanel

Qt = QtCore.Qt
APP_NAME = 'DeCATSBVE'
FILE_FILTER = 'DeCATSBVE 데이터 (*.dat);;모든 파일 (*)'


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
        self.wires = WirePanel(self.document)
        self.sections = SectionPanel(self.document)
        self.stations = StationPanel(self.document)
        self.log = QtWidgets.QPlainTextEdit(readOnly=True, maximumBlockCount=5000)
        self.properties_dock = self._dock('속성', self.properties, Qt.DockWidgetArea.RightDockWidgetArea)
        self.table_dock = self._dock('전주 테이블', self.table, Qt.DockWidgetArea.BottomDockWidgetArea)
        self.wire_dock = self._dock('전선', self.wires, Qt.DockWidgetArea.BottomDockWidgetArea)
        self.section_dock = self._dock('구간', self.sections, Qt.DockWidgetArea.BottomDockWidgetArea)
        self.station_dock = self._dock('정거장', self.stations, Qt.DockWidgetArea.BottomDockWidgetArea)
        self.log_dock = self._dock('로그', self.log, Qt.DockWidgetArea.BottomDockWidgetArea)
        for dock in (self.wire_dock, self.section_dock, self.station_dock, self.log_dock):
            self.tabifyDockWidget(self.table_dock, dock)
        self.table_dock.raise_()
        self.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)
        self.resizeDocks([self.properties_dock], [330], Qt.Orientation.Horizontal)
        self.resizeDocks([self.table_dock], [220], Qt.Orientation.Vertical)

        self._build_menu()
        self.hover = QtWidgets.QLabel()
        self.statusBar().addPermanentWidget(self.hover)
        self.document.logged.connect(self.log.appendPlainText)
        self.document.state_changed.connect(self._update_state)
        self.document.selection_changed.connect(lambda _source: self._update_actions())
        self.document.failed.connect(self._show_failure)
        self.document.noticed.connect(self._show_notices)
        self._update_state()

    def _dock(self, title, widget, area):
        dock = QtWidgets.QDockWidget(title, self)
        dock.setObjectName(title)
        dock.setWidget(widget)
        self.addDockWidget(area, dock)
        return dock

    def _build_menu(self):
        keys = QtGui.QKeySequence.StandardKey
        doc = self.document

        def action(menu, text, handler, *shortcuts):
            item = menu.addAction(text)
            item.setShortcuts([QtGui.QKeySequence(k) for k in shortcuts])
            item.triggered.connect(lambda _checked=False: handler())
            return item
        file_menu = self.menuBar().addMenu('파일')
        self.act_open = action(file_menu, '열기…', self.ask_open, keys.Open)
        self.act_save = action(file_menu, '저장', self.save, keys.Save)
        self.act_save_as = action(file_menu, '다른 이름으로 저장…', self.save_as, 'Ctrl+Shift+S')
        file_menu.addSeparator()
        action(file_menu, '닫기', self.close)
        edit_menu = self.menuBar().addMenu('편집')
        self.act_undo = action(edit_menu, '되돌리기', doc.undo, 'Ctrl+Z')
        self.act_redo = action(edit_menu, '다시 실행', doc.redo, 'Ctrl+Y', 'Ctrl+Shift+Z')
        edit_menu.addSeparator()
        self.act_add = action(edit_menu, '전주 추가…', self.ask_add_pole)
        self.act_delete = action(edit_menu, '전주 삭제', self.delete_pole)
        self.act_back = action(edit_menu, '전주 −1m', lambda: self.nudge(-1), 'Ctrl+Left')
        self.act_forward = action(edit_menu, '전주 +1m', lambda: self.nudge(1), 'Ctrl+Right')
        edit_menu.addSeparator()
        self.act_bulk = action(edit_menu, '고른 전주 일괄 편집…', self.open_bulk)
        self.act_respan = action(edit_menu, '경간 재배치…', self.open_respan)
        self.act_renumber = action(edit_menu, '전주번호 정리…', self.open_renumber)
        self.act_load_table = action(edit_menu, '전주 배치표(엑셀) 불러오기…', self.ask_pole_table)
        edit_menu.addSeparator()
        self.act_section = action(edit_menu, '구간 추가…', self.sections.open_add)
        self.act_station = action(edit_menu, '정거장 추가…', self.stations.open_add)
        self.table_menu = QtWidgets.QMenu(self)
        self.table_menu.addActions([self.act_bulk, self.act_respan, self.act_section])
        self.table_menu.addSeparator()
        self.table_menu.addActions([self.act_add, self.act_delete])
        self.table.menu_requested.connect(self.table_menu.popup)
        toolbar = self.addToolBar('도구')
        toolbar.setObjectName('도구')
        toolbar.addActions([self.act_open, self.act_save])
        toolbar.addSeparator()
        toolbar.addActions([self.act_undo, self.act_redo])
        toolbar.addSeparator()
        toolbar.addActions([self.act_add, self.act_delete, self.act_back, self.act_forward])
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
        for dock in (self.properties_dock, self.table_dock, self.wire_dock, self.section_dock, self.station_dock,
                     self.log_dock):
            view_menu.addAction(dock.toggleViewAction())

    # ── 노선 ─────────────────────────────────────────
    def confirm_discard(self):
        """저장하지 않은 편집이 있으면 묻는다. 반환: 계속해도 되면 True"""
        if not self.document.dirty:
            return True
        buttons = QtWidgets.QMessageBox.StandardButton
        answer = QtWidgets.QMessageBox.question(
            self, '저장하지 않은 편집', '편집한 내용을 저장할까요?', buttons.Save | buttons.Discard | buttons.Cancel,
            buttons.Save)
        if answer == buttons.Save:
            return self.save()
        return answer == buttons.Discard

    def closeEvent(self, event):
        if self.confirm_discard():
            super().closeEvent(event)
        else:
            event.ignore()

    def save(self):
        """연 파일에 저장 (파일이 없으면 이름을 묻는다). 반환: 저장했으면 True"""
        if self.document.runner is None:
            return False
        return self._save_to(self.document.path) if self.document.path else self.save_as()

    def save_as(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, '다른 이름으로 저장', self.document.path or 'decatsbve.dat', FILE_FILTER)
        return self._save_to(path) if path else False

    def _save_to(self, path):
        try:
            self.document.save(path)
        except Exception as e:  # noqa: BLE001 - 권한·디스크·pickle 오류
            self.log.appendPlainText(f'저장 오류: {path}: {e}')
            QtWidgets.QMessageBox.critical(self, '저장 오류', f'저장하지 못했습니다.\n{path}\n\n{e}')
            return False
        self.log.appendPlainText(f'저장 완료: {path}')
        self.statusBar().showMessage(f'저장 완료: {path}')
        return True

    def ask_open(self):
        if not self.confirm_discard():
            return
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, '노선 열기', os.path.dirname(self.document.path or ''), FILE_FILTER)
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

    # ── 편집 ─────────────────────────────────────────
    def _update_actions(self):
        doc = self.document
        for act, name, label in ((self.act_undo, '되돌리기', doc.history.undo_label),
                                 (self.act_redo, '다시 실행', doc.history.redo_label)):
            act.setEnabled(label is not None)
            act.setToolTip(f'{name}: {label}' if label else name)
        self.act_save.setEnabled(doc.dirty)
        self.act_save_as.setEnabled(doc.runner is not None)
        for act in (self.act_add, self.act_bulk, self.act_respan, self.act_renumber, self.act_load_table,
                    self.act_section, self.act_station):
            act.setEnabled(doc.runner is not None)
        for act in (self.act_delete, self.act_back, self.act_forward):
            act.setEnabled(doc.unit is not None)

    def ask_add_pole(self):
        """고른 전주 뒤에 (없으면 지금 표의 트랙 끝에) 추가"""
        doc = self.document
        track = doc.track if doc.unit is not None else self.table.current_track
        poles = doc.runner.poledata[track]
        after = doc.unit.pole if doc.unit is not None else (poles[-1] if poles else None)
        try:
            defaults = pole_edit.suggest_new_pole(doc.runner, track, after=after)
        except Exception:  # noqa: BLE001 - 기본값을 못 정해도 입력창은 연다
            defaults = {}
        dialog = AddPoleDialog(defaults, self)
        if dialog.exec_() if hasattr(dialog, 'exec_') else dialog.exec():
            commands.add_pole(doc, track, dialog.values())

    def delete_pole(self):
        if self.document.unit is not None:
            commands.delete_pole(self.document, self.document.track, self.document.key)

    def open_bulk(self):
        """표에서 고른 전주들 (Shift·Ctrl 클릭으로 여러 개)"""
        poles = self.table.selected_poles()
        if not poles:
            self.statusBar().showMessage('전주 테이블에서 편집할 전주를 고르세요 (Shift·Ctrl 클릭으로 여러 개)')
            return
        self.dialog = BulkEditDialog(self.document, poles, self)
        self.dialog.show()

    def open_respan(self):
        """전주를 둘 이상 고르면 그 첫·끝 사이, 하나면 그 전주를 둘러싼 고정 전주 사이가 처음 범위"""
        runner, track = self.document.runner, self.table.current_track
        poles, chosen = runner.poledata[track], self.table.selected_poles()
        if len(poles) < 2:
            self.statusBar().showMessage('전주가 두 개 이상 있어야 합니다')
            return
        if len(chosen) >= 2:
            start, end = chosen[0], chosen[-1]
        else:
            start, end = pole_edit.respan_range(runner, chosen[0] if chosen else poles[0])
            if start is end:
                start = poles[-2]                       # 트랙 마지막 전주
        self.dialog = RespanDialog(self.document, track, start, end, self)
        self.dialog.show()

    def open_renumber(self):
        self.dialog = RenumberDialog(self.document, self)
        self.dialog.show()

    def ask_pole_table(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, '전주 배치표 불러오기 (시트 main/sub 의 전주를 통째로 바꿈)', '', '엑셀 (*.xlsx *.xls);;모든 파일 (*)')
        if path:
            commands.load_pole_table(self.document, path)

    def nudge(self, delta):
        unit = self.document.unit
        if unit is not None:
            commands.move_pole(self.document, self.document.track, self.document.key, unit.pole.pos + delta)

    def _show_failure(self, label, reason):
        self.log.appendPlainText(f'거부: {label}: {reason}')
        QtWidgets.QMessageBox.warning(self, '편집할 수 없습니다', f'{label}\n\n{reason}')

    def _show_notices(self, label, notices):
        """알릴 것은 창을 띄우지 않고 상태줄에 (내용은 로그에 있음). 전선이 빠졌으면 경고창"""
        warnings = [n for n in notices if n.startswith('⚠')]
        if warnings:
            QtWidgets.QMessageBox.warning(self, '전선 생성 오류', '편집은 했지만 다음 전선이 만들어지지 않았습니다.\n\n'
                                          + '\n'.join(warnings[:15]))
        self.statusBar().showMessage(f'{label} — {notices[0]}' + (f' 외 {len(notices) - 1}건 (로그)'
                                                                  if len(notices) > 1 else ''))

    def _update_state(self):
        self._update_actions()
        self._update_title()

    def _update_title(self):
        runner, path = self.document.runner, self.document.path
        name = os.path.basename(path) if path else '노선 없음 — 파일 > 열기'
        self.setWindowTitle(f'{"● " if self.document.dirty else ""}{name} - {APP_NAME} (새 화면)')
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
