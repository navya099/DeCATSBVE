"""메인 창 (Qt): 가운데 뷰포트, 오른쪽 속성창, 아래 전주 테이블·로그 (떼거나 접을 수 있음)

실행 설정 → 자동 배치 → 편집 → 저장(.dat)·내보내기(BVE CSV·도면·물량표). 설명: docs/qt_ui_plan.md
"""
import os
import sys
import traceback

import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from core import run_settings
from core.pole import pole_edit
from core.tracks import track_keys, track_label
from file_io import user_settings
from gui_qt import commands, theme
from gui_qt.busy import run_busy
from gui_qt.dialogs import AddPoleDialog, DrawingDialog, run_dialog
from gui_qt.document import Document, LogSink
from gui_qt.panels import PoleTable, PropertyPanel
from gui_qt.pole_dialogs import BulkEditDialog, RenumberDialog, RespanDialog
from gui_qt.run_dialog import RunDialog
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
        self.run_window = None                  # 열려 있는 실행 설정 창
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
        self.act_run = action(file_menu, '새로 배치 (실행 설정)…', self.open_run, keys.New)
        self.act_open = action(file_menu, '열기…', self.ask_open, keys.Open)
        self.act_save = action(file_menu, '저장', self.save, keys.Save)
        self.act_save_as = action(file_menu, '다른 이름으로 저장…', self.save_as, 'Ctrl+Shift+S')
        file_menu.addSeparator()
        self.act_csv = action(file_menu, 'BVE CSV 저장…', self.ask_csv, 'Ctrl+E')
        self.act_drawings = action(file_menu, '도면(DXF) 저장…', self.ask_drawings)
        self.act_bom = action(file_menu, '물량표(CSV) 저장…', self.ask_bom)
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
        toolbar.addActions([self.act_run, self.act_open, self.act_save, self.act_csv])
        toolbar.addSeparator()
        toolbar.addActions([self.act_undo, self.act_redo])
        toolbar.addSeparator()
        toolbar.addActions([self.act_add, self.act_delete, self.act_back, self.act_forward])
        tool_menu = self.menuBar().addMenu('도구')
        action(tool_menu, '인덱스 라이브러리 갱신', self.refresh_library)
        action(tool_menu, 'BVE Object 폴더 지정…', self.ask_object_root)
        action(tool_menu, '오브젝트 파일 다시 읽기', self.document.reload_objects)
        tool_menu.addSeparator()
        action(tool_menu, '로그 지우기', self.log.clear)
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
            self, '저장하지 않은 노선', '저장하지 않은 내용이 있습니다. 노선을 저장할까요?', buttons.Save | buttons.Discard | buttons.Cancel,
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
        self._log_errors(self.document.runner.processing_errors())
        return True

    def _log_errors(self, errors):
        for text in errors:
            self.log.appendPlainText(f'점검: {text}')
        if errors:
            self.log_dock.raise_()
            self.statusBar().showMessage(f'계산에서 빠졌거나 점검에 걸린 항목 {len(errors)}건 — 로그를 확인하세요')

    def _warn_errors(self, title, header, errors):
        """오류 목록 경고창 (많으면 앞 15개, 전체는 로그)"""
        self._log_errors(errors)
        rest = f'\n… 외 {len(errors) - 15}건 (전체는 로그)' if len(errors) > 15 else ''
        QtWidgets.QMessageBox.warning(self, title, header + '\n\n' + '\n'.join(errors[:15]) + rest)

    def _busy(self, title, action, failed):
        """오래 걸리는 일. 반환: (성공 여부, 값) — 오류는 failed 문구와 함께 알린다"""
        try:
            return True, run_busy(self, title, action, self.document.logged)
        except Exception as e:  # noqa: BLE001 - 파일·데이터·네트워크 어떤 오류든 화면은 그대로 두고 알린다
            self.log.appendPlainText(f'{failed}: {e}')
            QtWidgets.QMessageBox.critical(self, failed, str(e) or type(e).__name__)
            return False, None

    def _remember(self, key, value):
        try:
            user_settings.set(key, value)
        except OSError as e:
            self.log.appendPlainText(f'사용자 설정을 저장하지 못했습니다: {e}')

    # ── 실행 ─────────────────────────────────────────
    def open_run(self):
        """열린 노선이 있으면 그 노선의 설정, 없으면 마지막으로 실행한 설정으로 시작"""
        runner = self.document.runner
        saved = user_settings.get('run_settings')
        settings = run_settings.from_runner(runner) if runner is not None else saved if isinstance(saved, dict) else {}
        self.run_window = RunDialog(settings, runner is not None, self)
        self.run_window.run_requested.connect(self.run_route)
        self.run_window.options_requested.connect(self.apply_options)
        self.run_window.finished.connect(lambda _result: setattr(self, 'run_window', None))
        self.run_window.show()

    def _close_run_window(self):
        if self.run_window is not None:
            self.run_window.close()

    def run_route(self, settings):
        """설정대로 배치해 새 노선으로. 실패하면 지금 노선과 설정 창을 그대로 둔다. 반환: 배치했으면 True"""
        try:
            cfg = run_settings.prepare(settings)
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, '실행 설정', str(e))
            return False
        if not self.confirm_discard():
            return False
        self._remember('run_settings', settings)
        from xref_module.index_source import latest_library

        def action():
            library, warning = latest_library()
            runner = run_settings.build_runner(cfg, library)
            runner.log_widget = LogSink(self.document.logged.emit)
            if warning:
                runner.log(f'⚠️ {warning}')
            return run_settings.execute(runner), warning
        done, value = self._busy('전주·전선 배치 중…', action, '실행 오류')
        if not done:
            return False
        runner, warning = value
        self._close_run_window()
        self.document.set_runner(runner)
        errors = runner.processing_errors()
        if errors:
            self._warn_errors('처리 오류', '배치는 끝났지만 다음 전주·전선이 빠졌거나 조립·계산 점검에 걸렸습니다.', errors)
        elif warning:
            self.statusBar().showMessage(warning)
        return True

    def apply_options(self, settings):
        """다시 배치하지 않고 데이터셋·복주 설정만 (되돌리기 가능)"""
        if self.document.edit('데이터셋·복주 설정 바꾸기', lambda r: run_settings.apply_options(r, settings)):
            self._close_run_window()

    def refresh_library(self):
        from xref_module.index_source import fetch_library
        done, library = self._busy('인덱스 라이브러리 받는 중…', fetch_library, '인덱스 라이브러리 갱신 오류')
        if not done:
            return
        runner, text = self.document.runner, f'인덱스 라이브러리 {len(library.df)}개'
        old = getattr(getattr(runner, 'idxlib', None), 'df', None)
        if runner is None:
            text += ' — 다음 실행부터 씁니다'
        elif old is not None and old.equals(library.df):
            text += ' — 이 노선에 이미 최신입니다'
        else:
            def action(r):
                r.idxlib = library
            if not self.document.edit('인덱스 라이브러리 갱신', action):
                return
        self.log.appendPlainText(text)
        self.statusBar().showMessage(text)

    def ask_object_root(self):
        now = user_settings.get('bve_object_root') or ''
        path = QtWidgets.QFileDialog.getExistingDirectory(self, 'BVE Object 폴더 (Railway\\Object)',
                                                          now if os.path.isdir(now) else '')
        if path:
            self._remember('bve_object_root', path)
            self.log.appendPlainText(f'BVE Object 폴더: {path}')
            self.document.reload_objects()

    # ── 내보내기 ─────────────────────────────────────
    def _ask_folder(self, title):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, title, user_settings.get('export_dir') or '')
        if path:
            self._remember('export_dir', path)
        return path

    def ask_csv(self):
        folder = self._ask_folder('BVE CSV 저장 폴더')
        return self.save_csv(folder) if folder else False

    def save_csv(self, folder):
        from bve.export import export_csv
        runner = self.document.runner
        done, errors = self._busy('BVE CSV 저장 중…', lambda: export_csv(runner, folder), 'CSV 저장 오류')
        if not done:
            return False
        errors = errors + runner.processing_errors()      # 저장·노선 확인이 먼저 (경고창은 앞부분만 보인다)
        self.log.appendPlainText(f'BVE CSV 저장: {folder}')
        self.statusBar().showMessage(f'BVE CSV 저장: {folder}')
        if errors:
            self._warn_errors('CSV 저장', '저장은 했지만 다음 항목이 출력에서 빠졌거나 확인이 필요합니다 (조립·계산 점검, 번호 겹침, 노선에 없는 오브젝트).', errors)
        return True

    def ask_drawings(self):
        scales = user_settings.get('drawing_scales') or [1000, 100]
        dialog = DrawingDialog(scales, self)
        if not run_dialog(dialog):
            return False
        try:
            scales = [commands.number(dialog.values()[k], '도면 축척') for k in ('plan', 'vertical')]
            if min(scales) <= 0:
                raise ValueError('도면 축척은 0보다 커야 합니다.')
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, '도면(DXF) 저장', str(e))
            return False
        self._remember('drawing_scales', [f'{v:.10g}' for v in scales])
        folder = self._ask_folder('도면(DXF) 저장 폴더')
        return self.save_drawings(folder, scales) if folder else False

    def save_drawings(self, folder, scales):
        from core.drawing import DrawingSettings
        runner = self.document.runner

        def action():
            try:
                from core.drawing import export_drawings
                return export_drawings(runner, folder, DrawingSettings(*scales))
            except ImportError as e:
                raise ValueError(f'도면 저장에 필요한 모듈이 없습니다 (python -m pip install -r requirements.txt): {e}') from e
        done, files = self._busy('도면 저장 중…', action, '도면 저장 오류')
        if done:
            for path in files:
                self.log.appendPlainText(f'도면 저장: {path}')
            self.statusBar().showMessage(f'도면 {len(files)}개 저장: {folder}')
        return done

    def ask_bom(self):
        start = os.path.join(user_settings.get('export_dir') or '', '물량표.csv')
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, '물량표 저장', start, 'CSV (*.csv)')
        return self.save_bom(path) if path else False

    def save_bom(self, path):
        from core.quantities import bill_of_quantities, write_bom_csv
        runner = self.document.runner

        def action():
            rows = bill_of_quantities(runner)
            write_bom_csv(rows, path)
            return len(rows)
        done, count = self._busy('물량표 저장 중…', action, '물량표 저장 오류')
        if done:
            self.log.appendPlainText(f'물량표 저장: {path} ({count}행)')
            self.statusBar().showMessage(f'물량표 저장: {path}')
        return done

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
                    self.act_section, self.act_station, self.act_csv, self.act_drawings, self.act_bom):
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
        if run_dialog(dialog):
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
        name = os.path.basename(path) if path else '노선 없음' if runner is None else '저장 안 한 노선'
        self.setWindowTitle(f'{"● " if self.document.dirty else ""}{name} - {APP_NAME}')
        if runner is None:
            self.statusBar().showMessage('파일 > 새로 배치로 노선을 만들거나, 열기로 저장한 .dat 를 여세요')
            return
        counts = ', '.join(f'{track_label(t)} {len(runner.poledata[t])}본' for t in track_keys(runner))
        self.statusBar().showMessage(f'전주 {counts}')

    def _show_hover(self, text):
        self.hover.setText(text)


def _report_crash(kind, error, trace):
    """처리하지 못한 오류: PyQt5 는 그대로 두면 프로그램이 꺼진다 → 알리고 계속 (저장할 기회를 준다)"""
    text = ''.join(traceback.format_exception(kind, error, trace))
    if sys.stderr is not None:
        sys.stderr.write(text)
    window = next((w for w in QtWidgets.QApplication.topLevelWidgets() if isinstance(w, MainWindow)), None)
    if window is not None:
        window.log.appendPlainText(text)
    QtWidgets.QMessageBox.critical(window, '예상하지 못한 오류', f'{kind.__name__}: {error}\n\n자세한 내용은 로그에 있습니다. '
                                   '노선을 다른 이름으로 저장한 뒤 다시 여는 것이 안전합니다.')


def run(argv=None):
    argv = sys.argv if argv is None else argv
    app = pg.mkQApp(APP_NAME)
    theme.apply(app)
    sys.excepthook = _report_crash
    window = MainWindow()
    window.show()
    if len(argv) > 1:
        window.open(argv[1])
    return app.exec() if hasattr(app, 'exec') else app.exec_()
