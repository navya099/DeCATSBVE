"""데이터셋 편집 창 — 설정값 트리·경간표·검사, 커스텀 저장 (편집·검사는 core/dataset_edit.py)

표준 데이터셋(config/)은 덮어쓰지 않는다. 검사 오류가 있으면 저장하지 않는다.
"""
import os

from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from core.dataset_edit import KEY_TEXT, path_text
from gui_qt import theme
from gui_qt.widgets import Message, Table, button_row, later

Qt = QtCore.Qt
COLORS = {'error': theme.SELECTED, 'warning': '#fbbf24', 'changed': '#60a5fa'}
LEVEL_TEXT = {'error': '오류', 'warning': '경고'}
PATH_ROLE = int(Qt.ItemDataRole.UserRole)


def _fmt(value):
    if value is None:
        return 'null'
    return f'{value:.10g}' if isinstance(value, float) else str(value)


class DatasetEditor(QtWidgets.QDialog):
    use_requested = QtCore.pyqtSignal(str, str) if hasattr(QtCore, 'pyqtSignal') else QtCore.Signal(str, str)

    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.setWindowTitle('데이터셋 편집')
        self.resize(980, 700)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.doc = document
        self.items = {}                         # 경로 글 → 트리 줄
        self._filling = False
        body = QtWidgets.QVBoxLayout(self)
        self.header = QtWidgets.QLabel()
        self.header.setWordWrap(True)
        body.addWidget(self.header)
        self.tabs = QtWidgets.QTabWidget()
        body.addWidget(self.tabs, 1)
        self._build_values()
        self._build_spans()
        self.checks = Table(['수준', '위치', '내용'])
        self.checks.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.checks.horizontalHeader().setStretchLastSection(True)
        self.checks.cellDoubleClicked.connect(lambda row, _c: self._go_to(self.checks.item_of(row).where))
        self.tabs.addTab(self.checks, '검사')
        self.message = Message()
        body.addWidget(self.message)
        row, (self.btn_save, _, _, _) = button_row(
            ('저장', self.save), ('다른 이름으로 저장…', self.save_as), ('저장하고 실행 설정에 지정', self.save_and_use),
            ('닫기', self.close))
        body.addWidget(row)
        self.refresh()

    # ── 설정값 ───────────────────────────────────────
    def _build_values(self):
        page = QtWidgets.QWidget()
        body = QtWidgets.QVBoxLayout(page)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText('항목 찾기 (예: gauge, 토공, 급전선)')
        self.search.textChanged.connect(lambda _t: self._filter())
        body.addWidget(self.search)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(['항목', '값', '표준값', '상태'])
        for column, width in enumerate((300, 220, 220)):
            self.tree.setColumnWidth(column, width)
        self.tree.setAlternatingRowColors(True)
        self.tree.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.itemDoubleClicked.connect(self._start_edit)
        self.tree.itemChanged.connect(self._value_edited)
        self.tree.itemSelectionChanged.connect(self._update_buttons)
        body.addWidget(self.tree, 1)
        note = QtWidgets.QLabel('값을 두 번 눌러 고칩니다. 빈칸이나 null 은 "없음", 목록은 [1, 2] 처럼 씁니다.')
        note.setEnabled(False)
        body.addWidget(note)
        row, (self.btn_reset, self.btn_add, self.btn_remove) = button_row(
            ('표준값으로', self.reset_value), ('하위 항목 추가…', self.add_key), ('항목 삭제', self.remove_key))
        body.addWidget(row)
        self.tabs.addTab(page, '설정값')

    def _path(self):
        chosen = self.tree.selectedItems()
        return chosen[0].data(0, PATH_ROLE) if chosen else None

    def _fill_values(self, problems):
        by_where = {}
        for p in problems:
            by_where.setdefault(p.where, []).append(p)
        opened = {k for k, item in self.items.items() if item.isExpanded()}
        chosen = self._path()
        scroll = self.tree.verticalScrollBar().value()
        self._filling = True
        self.tree.clear()
        self.items = {}
        changed = self.doc.changed_paths()

        def add(parent, node, prefix):
            for key, value in node.items():
                path = prefix + (key,)
                name = path_text(path)
                mine = [p for w, ps in by_where.items() if w == name or w.startswith(name + '.') for p in ps]
                level = 'error' if any(p.level == 'error' for p in mine) else 'warning' if mine else None
                label = f'{key} ({KEY_TEXT[key]})' if not prefix and key in KEY_TEXT else str(key)
                if isinstance(value, dict):
                    cells = [label, '', '', f'하위에 {LEVEL_TEXT[level]}' if level else '']
                else:
                    standard, has = self.doc.template_value(path)
                    level = level or ('changed' if path in changed else None)
                    status = mine[0].message if mine else '변경됨' if level else ''
                    cells = [label, _fmt(value), _fmt(standard) if has else '(표준에 없음)', status]
                item = QtWidgets.QTreeWidgetItem(parent, cells)
                item.setData(0, PATH_ROLE, path)
                if not isinstance(value, dict):
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                if level:
                    for column in range(4):
                        item.setForeground(column, QtGui.QBrush(QtGui.QColor(COLORS[level])))
                self.items[name] = item
                if isinstance(value, dict):
                    add(item, value, path)
                    item.setExpanded(name in opened)
        add(self.tree, self.doc.data, ())
        self._filling = False
        if chosen is not None and path_text(chosen) in self.items:
            self.tree.setCurrentItem(self.items[path_text(chosen)])
        self.tree.verticalScrollBar().setValue(scroll)
        self._filter()

    def _filter(self):
        """찾는 글자가 들어 있는 항목(과 그 위·아래)만 보인다"""
        word = self.search.text().strip().lower()

        def visit(item, above):
            hit = above or word in item.text(0).lower()
            below = [visit(item.child(i), hit) for i in range(item.childCount())]
            shown = hit or any(below)
            item.setHidden(not shown)
            if word and any(below):
                item.setExpanded(True)
            return shown
        for i in range(self.tree.topLevelItemCount()):
            visit(self.tree.topLevelItem(i), not word)

    def _start_edit(self, item, _column):
        if not isinstance(self.doc.get(item.data(0, PATH_ROLE)), dict):
            self.tree.editItem(item, 1)

    def _value_edited(self, item, column):
        if self._filling or column != 1:
            return
        path, text = item.data(0, PATH_ROLE), item.text(1)
        if text == _fmt(self.doc.get(path)):
            return
        later(lambda: self._change(lambda: self.doc.set(path, text), f'{path_text(path)} 수정'))

    def _update_buttons(self):
        path = self._path()
        group = path is not None and isinstance(self.doc.get(path), dict)
        standard = path is not None and self.doc.template_value(path)[1]
        self.btn_reset.setEnabled(path is not None and not group and standard)
        self.btn_add.setEnabled(group)
        self.btn_remove.setEnabled(path is not None and not standard)

    def _change(self, action, done):
        """데이터셋 편집 하나. 거부되면 이유를 보이고 화면을 원래 값으로"""
        try:
            action()
        except (ValueError, KeyError) as e:
            self.refresh()
            self.message.show_text(str(e).strip("'"), bad=True)
            return False
        self.refresh()
        self.message.show_text(done)
        return True

    def reset_value(self):
        path = self._path()
        if path is not None:
            self._change(lambda: self.doc.reset_to_template(path), f'{path_text(path)} 표준값으로')

    def add_key(self):
        path = self._path()
        if path is None:
            return
        name, ok = QtWidgets.QInputDialog.getText(self, '하위 항목 추가', f'{path_text(path)} 아래 새 항목 이름')
        if not ok:
            return
        value, ok = QtWidgets.QInputDialog.getText(self, '하위 항목 추가', f'{name} 값 (비우면 null, {{}} 이면 묶음)')
        if ok and self._change(lambda: self.doc.add_key(path, name, value), f'{path_text(path)}.{name.strip()} 추가'):
            self._go_to(path_text((*path, name.strip())))

    def remove_key(self):
        path = self._path()
        if path is not None:
            self._change(lambda: self.doc.remove_key(path), f'{path_text(path)} 삭제')

    # ── 경간표 ───────────────────────────────────────
    def _build_spans(self):
        page = QtWidgets.QWidget()
        body = QtWidgets.QVBoxLayout(page)
        top = QtWidgets.QHBoxLayout()
        self.sheet = QtWidgets.QComboBox()
        self.sheet.currentIndexChanged.connect(lambda _i: self._fill_spans())
        top.addWidget(QtWidgets.QLabel('시트'))
        top.addWidget(self.sheet)
        top.addWidget(QtWidgets.QLabel('경간 길이(m) → 전선 오브젝트 인덱스. 칸을 두 번 눌러 고칩니다.'))
        top.addStretch(1)
        body.addLayout(top)
        self.spans = QtWidgets.QTableWidget()
        self.spans.setAlternatingRowColors(True)
        self.spans.verticalHeader().setDefaultSectionSize(22)
        self.spans.itemChanged.connect(self._span_edited)
        body.addWidget(self.spans, 1)
        row, _ = button_row(('행 추가', self.add_span), ('행 삭제', self.remove_span))
        body.addWidget(row)
        self.tabs.addTab(page, '경간표')

    def _fill_spans(self):
        frame = self.doc.spans.get(self.sheet.currentText())
        now, scroll = self.spans.currentRow(), self.spans.verticalScrollBar().value()
        self._filling = True
        self.spans.clear()
        columns = [] if frame is None else list(frame.columns)
        self.spans.setColumnCount(len(columns))
        self.spans.setHorizontalHeaderLabels([str(c) for c in columns])
        self.spans.setRowCount(0 if frame is None else len(frame))
        for r in range(self.spans.rowCount()):
            for c, name in enumerate(columns):
                self.spans.setItem(r, c, QtWidgets.QTableWidgetItem(_fmt(frame.at[r, name])))
        if 0 <= now < self.spans.rowCount():
            self.spans.setCurrentCell(now, max(0, self.spans.currentColumn()))
        self.spans.verticalScrollBar().setValue(scroll)
        self._filling = False

    def _span_edited(self, cell):
        if self._filling:
            return
        sheet, row, text = self.sheet.currentText(), cell.row(), cell.text()
        column = self.doc.spans[sheet].columns[cell.column()]
        if text != _fmt(self.doc.spans[sheet].at[row, column]):
            later(lambda: self._change(lambda: self.doc.set_span_cell(sheet, row, column, text),
                                       f'경간표 {sheet} {row + 1}행 {column} 수정'))

    def add_span(self):
        sheet = self.sheet.currentText()
        if sheet and self._change(lambda: self.doc.add_span_row(sheet), f'경간표 {sheet} 행 추가'):
            self.spans.setCurrentCell(self.spans.rowCount() - 1, 0)
            self.spans.scrollToBottom()

    def remove_span(self):
        sheet, row = self.sheet.currentText(), self.spans.currentRow()
        if row >= 0:
            self._change(lambda: self.doc.remove_span_row(sheet, row), f'경간표 {sheet} {row + 1}행 삭제')

    # ── 표시 ─────────────────────────────────────────
    def refresh(self):
        doc = self.doc
        problems = doc.validate()
        kind = '표준 데이터셋 (저장하면 커스텀 파일로)' if doc.is_standard else '커스텀 데이터셋'
        speed = (doc.data.get('design') or {}).get('speed')
        self.header.setText(f'<b>{kind} · {speed}km/h{" · 수정됨" if doc.dirty else ""}</b><br>{doc.json_path} '
                            f'— 비교 기준: 표준 {doc.template_speed}km/h')
        self._fill_values(problems)
        sheet = self.sheet.currentText()
        self.sheet.blockSignals(True)
        self.sheet.clear()
        self.sheet.addItems(list(doc.spans))
        self.sheet.setCurrentIndex(max(0, self.sheet.findText(sheet)))
        self.sheet.blockSignals(False)
        self._fill_spans()
        self.checks.fill([((LEVEL_TEXT[p.level], p.where, p.message), p, COLORS[p.level]) for p in problems])
        errors = sum(p.level == 'error' for p in problems)
        self.tabs.setTabText(2, f'검사 (오류 {errors}, 경고 {len(problems) - errors})' if problems else '검사 (문제 없음)')
        self.btn_save.setEnabled(not doc.is_standard)
        self._update_buttons()

    def _go_to(self, where):
        """검사 결과의 위치로 (없는 항목이면 가장 가까운 위 항목)"""
        if where.startswith('경간표:'):
            self.tabs.setCurrentIndex(1)
            self.sheet.setCurrentIndex(max(0, self.sheet.findText(where.split(':', 1)[1])))
            return
        parts = where.split('.')
        item = next((self.items['.'.join(parts[:n])] for n in range(len(parts), 0, -1)
                     if '.'.join(parts[:n]) in self.items), None)
        if item is not None:
            self.search.clear()
            self.tabs.setCurrentIndex(0)
            self.tree.setCurrentItem(item)
            self.tree.scrollToItem(item)

    # ── 저장 ─────────────────────────────────────────
    def _save(self, *paths):
        """반환: (json, xlsx) — 저장하지 못했으면 None"""
        try:
            saved = self.doc.save(*paths)
        except (ValueError, OSError) as e:
            self.refresh()
            self.message.show_text(f'저장하지 못했습니다. {e}', bad=True)
            if isinstance(e, ValueError):
                self.tabs.setCurrentIndex(2)
            return None
        self.refresh()
        self.message.show_text(f'저장: {saved[0]}')
        return saved

    def save(self):
        return self.save_as() if self.doc.is_standard else self._save()

    def save_as(self):
        speed = (self.doc.data.get('design') or {}).get('speed', '')
        json_path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, '커스텀 데이터셋 저장', f'custom_{speed}.json', '데이터셋 (*.json)')
        if not json_path:
            return None
        stem = os.path.splitext(json_path)[0]
        xlsx_path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, '커스텀 경간표(spandata) 저장', f'{stem}_spandata.xlsx', '엑셀 (*.xlsx)')
        return self._save(json_path, xlsx_path) if xlsx_path else None

    def save_and_use(self):
        saved = self.save()
        if saved:
            self.use_requested.emit(*saved)
            self.close()

    def _may_close(self):
        if not self.doc.dirty:
            return True
        buttons = QtWidgets.QMessageBox.StandardButton
        return QtWidgets.QMessageBox.question(
            self, '데이터셋 편집', '저장하지 않은 변경이 있습니다. 버리고 닫을까요?', buttons.Discard | buttons.Cancel,
            buttons.Cancel) == buttons.Discard

    def closeEvent(self, event):
        if self._may_close():
            super().closeEvent(event)
        else:
            event.ignore()

    def reject(self):
        self.close()                            # Esc 도 저장하지 않은 변경을 묻는다
