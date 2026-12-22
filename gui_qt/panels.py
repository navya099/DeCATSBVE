"""전주 테이블·속성창. 두 번 클릭(F2)으로 값을 고친다 — 편집은 commands 를 거쳐 코어 함수로"""
from pyqtgraph.Qt import QtCore, QtWidgets

from core.pole import pole_edit, pole_units
from core.tracks import track_keys, track_label
from gui_qt import commands
from gui_qt.dialogs import AddComponentDialog, library_line
from gui_qt.document import Signal
from gui_qt.widgets import later

Qt = QtCore.Qt
TARGET = Qt.ItemDataRole.UserRole           # 고칠 값의 자리 / 구성품 키
CHOICES = TARGET + 1                        # 고를 수 있는 값 목록


def _text(value):
    if value is None:
        return ''
    if isinstance(value, float):
        return f'{value:.4f}'.rstrip('0').rstrip('.')
    return str(value)


class PoleTableModel(QtCore.QAbstractTableModel):
    """한 트랙의 전주 단위(복주는 앞·뒤 두 행). 보이는 칸만 만들므로 전주가 많아도 빠르다"""
    COLUMNS = (
        ('전주번호', lambda u: u.label), ('측점', lambda u: u.station), ('경간', lambda u: u.pole.span),
        ('건식게이지', lambda u: u.pole.gauge), ('구조물', lambda u: u.pole.structure),
        ('구간', lambda u: u.pole.section or getattr(u.pole, 'flowstop', None)),
        ('기본 타입', lambda u: u.pole.base_type), ('곡선반경', lambda u: u.pole.radius),
        ('구배', lambda u: u.pole.pitch), ('캔트', lambda u: u.pole.cant), ('계획고', lambda u: u.pole.z),
    )

    edited = Signal(str, str, str)          # (전주 키, 항목, 입력한 글자)

    def __init__(self, poles, parent=None):
        super().__init__(parent)
        self._load(poles)

    def reset(self, poles):
        self.beginResetModel()
        self._load(poles)
        self.endResetModel()

    def _load(self, poles):
        self.units = pole_units.track_units(poles)
        self.rows = {u.key: i for i, u in enumerate(self.units)}

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.units)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.COLUMNS)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole:
            return _text(self.COLUMNS[index.column()][1](self.units[index.row()]))
        if role == Qt.ItemDataRole.EditRole and self._field(index) in commands.POLE_FIELDS:
            return commands.pole_field_text(self.units[index.row()], self._field(index))
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return int(Qt.AlignmentFlag.AlignCenter)
        return None

    def _field(self, index):
        return self.COLUMNS[index.column()][0]

    def flags(self, index):
        flags = super().flags(index)
        return flags | Qt.ItemFlag.ItemIsEditable if index.isValid() and self._field(
            index) in commands.POLE_FIELDS else flags

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        if role != Qt.ItemDataRole.EditRole:
            return False
        self.edited.emit(self.units[index.row()].key, self._field(index), str(value))
        return False                        # 값은 코어가 바꾸고 표는 model_changed 로 다시 읽는다

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole:
            return self.COLUMNS[section][0] if orientation == Qt.Orientation.Horizontal else str(section + 1)
        return None


class ValueDelegate(QtWidgets.QStyledItemDelegate):
    """값 입력 칸: 고를 것이 정해진 항목은 목록, 구성품 이름은 라이브러리 검색, 그 밖은 글자"""

    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.document = document

    @staticmethod
    def _choices(index):
        model = index.model()
        if isinstance(model, PoleTableModel):
            return pole_edit.BASE_TYPES if model.COLUMNS[index.column()][0] == '기본 타입' else None
        return index.data(CHOICES)

    def createEditor(self, parent, option, index):
        choices = self._choices(index)
        if choices:
            combo = QtWidgets.QComboBox(parent)
            combo.addItems(list(choices))
            combo.activated.connect(lambda _i: (self.commitData.emit(combo), self.closeEditor.emit(combo)))
            return combo
        if (index.data(TARGET) or ('', '', ''))[-1] == '이름':
            line = library_line(self.document.runner)
            line.setParent(parent)
            return line
        return QtWidgets.QLineEdit(parent)

    def setEditorData(self, editor, index):
        text = str(index.data(Qt.ItemDataRole.EditRole) or '')
        if isinstance(editor, QtWidgets.QComboBox):
            editor.setCurrentText(text)
        else:
            editor.setText(text)
            editor.selectAll()

    def setModelData(self, editor, model, index):
        text = editor.currentText() if isinstance(editor, QtWidgets.QComboBox) else editor.text()
        if text != str(index.data(Qt.ItemDataRole.EditRole) or ''):
            model.setData(index, text, Qt.ItemDataRole.EditRole)


class PoleTable(QtWidgets.QTabWidget):
    """트랙마다 탭 하나. Shift·Ctrl 클릭으로 여러 전주를 고른다 (일괄 편집용 — 다른 화면의 선택은 마지막에 누른 전주)"""
    menu_requested = Signal(object)         # 오른쪽 클릭한 화면 위치

    def __init__(self, document):
        super().__init__()
        self.document = document
        self.tables = {}
        self._syncing = False
        document.model_changed.connect(self.reload)
        document.selection_changed.connect(self.show_selection)

    def reload(self):
        runner = self.document.runner
        tracks = track_keys(runner) if runner is not None else []
        self._syncing = True
        if not self.document.opening and list(self.tables) == tracks:       # 편집 뒤: 보던 자리 유지
            for i, (track, table) in enumerate(self.tables.items()):
                scroll = table.verticalScrollBar().value()
                keys = self._selected_keys(table)
                table.model().reset(runner.poledata[track])
                if len(keys) > 1:
                    self._select_keys(table, keys)
                table.verticalScrollBar().setValue(scroll)
                self.setTabText(i, self._title(track))
        else:
            self._rebuild(runner, tracks)
        self._syncing = False

    @staticmethod
    def _selected_keys(table):
        units = table.model().units
        return [units[i.row()].key for i in table.selectionModel().selectedRows()]

    @staticmethod
    def _select_keys(table, keys):
        model, flags = table.model(), QtCore.QItemSelectionModel.SelectionFlag
        chosen = QtCore.QItemSelection()
        for key in keys:
            if key in model.rows:
                at = model.index(model.rows[key], 0)
                chosen.select(at, at)
        table.selectionModel().select(chosen, flags.ClearAndSelect | flags.Rows)

    @property
    def current_track(self):
        tracks = list(self.tables)
        return tracks[self.currentIndex()] if tracks else None

    def selected_poles(self):
        """지금 탭에서 고른 전주들 (복주는 한 번, 측점 순)"""
        table = self.tables.get(self.current_track)
        if table is None:
            return []
        rows = sorted(i.row() for i in table.selectionModel().selectedRows())
        poles = {id(p): p for p in (table.model().units[r].pole for r in rows)}
        return list(poles.values())

    def _title(self, track):
        return f'{track_label(track)} ({len(self.document.runner.poledata[track])})'

    def _edited(self, track, key, field, text):
        later(lambda: commands.set_pole_field(self.document, track, key, field, text))

    def _rebuild(self, runner, tracks):
        current = self.currentIndex()
        while self.count():
            widget = self.widget(0)
            self.removeTab(0)
            widget.deleteLater()
        self.tables = {}
        for track in tracks:
            table = QtWidgets.QTableView()
            model = PoleTableModel(runner.poledata[track], table)
            model.edited.connect(lambda key, field, text, t=track: self._edited(t, key, field, text))
            table.setModel(model)
            table.setItemDelegate(ValueDelegate(self.document, table))
            table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
            table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
            table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            table.customContextMenuRequested.connect(
                lambda at, view=table: self.menu_requested.emit(view.viewport().mapToGlobal(at)))
            table.setAlternatingRowColors(True)
            table.verticalHeader().setVisible(False)
            table.verticalHeader().setDefaultSectionSize(22)
            table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
            table.selectionModel().currentRowChanged.connect(
                lambda index, _old, t=track: self._row_changed(t, index))
            self.tables[track] = table
            self.addTab(table, self._title(track))
        self.setCurrentIndex(max(0, min(current, self.count() - 1)))

    def _row_changed(self, track, index):
        if not self._syncing and index.isValid():
            self.document.select(track, self.tables[track].model().units[index.row()].key, self)

    def show_selection(self, source=None):
        self._syncing = True
        try:
            for track, table in self.tables.items():
                row = table.model().rows.get(self.document.key) if track == self.document.track else None
                if row is None:
                    table.clearSelection()
                    table.setCurrentIndex(QtCore.QModelIndex())
                    continue
                self.setCurrentWidget(table)
                at, model = table.model().index(row, 0), table.selectionModel()
                if source is self.document and model.isRowSelected(row, QtCore.QModelIndex()):
                    model.setCurrentIndex(at, QtCore.QItemSelectionModel.SelectionFlag.NoUpdate)   # 여러 개 선택 유지
                elif table.currentIndex().row() != row or (source is not self and not model.isRowSelected(
                        row, QtCore.QModelIndex())):
                    table.setCurrentIndex(at)
                    table.scrollTo(table.model().index(row, 0),
                                   QtWidgets.QAbstractItemView.ScrollHint.PositionAtCenter)
        finally:
            self._syncing = False


class PropertyPanel(QtWidgets.QWidget):
    """선택한 전주의 값과 구성품 (고칠 수 있는 값은 두 번 클릭)"""

    def __init__(self, document):
        super().__init__()
        self.document = document
        self._filling = False
        self._open = set()                  # 펼쳐 둔 구성품 키 (전주를 옮겨 다녀도 유지)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels(['항목', '값'])
        self.tree.setAlternatingRowColors(True)
        self.tree.header().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        triggers = QtWidgets.QAbstractItemView.EditTrigger
        self.tree.setEditTriggers(triggers.DoubleClicked | triggers.EditKeyPressed)
        self.tree.setItemDelegateForColumn(1, ValueDelegate(document, self.tree))
        self.tree.itemChanged.connect(self._item_changed)
        self.tree.currentItemChanged.connect(lambda *_: self._update_buttons())
        self.tree.itemExpanded.connect(lambda item: self._remember(item, True))
        self.tree.itemCollapsed.connect(lambda item: self._remember(item, False))
        layout.addWidget(self.tree, 1)
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(4, 0, 4, 4)
        self.btn_add = QtWidgets.QPushButton('구성품 추가…')
        self.btn_remove = QtWidgets.QPushButton('구성품 삭제')
        self.btn_regenerate = QtWidgets.QPushButton('자동 구성으로')
        self.btn_regenerate.setToolTip('이 전주의 구성품을 자동 배치 규칙으로 다시 만듭니다 (직접 고친 구성품은 사라짐)')
        for button, action in ((self.btn_add, self.ask_add), (self.btn_remove, self.remove_current),
                               (self.btn_regenerate, self.regenerate)):
            button.clicked.connect(lambda _checked=False, f=action: f())
            row.addWidget(button)
        layout.addLayout(row)
        document.selection_changed.connect(self.show_selection)
        self.show_selection()

    # ── 표시 ─────────────────────────────────────────
    def _group(self, title):
        item = QtWidgets.QTreeWidgetItem(self.tree, [title])
        item.setFirstColumnSpanned(True)
        font = item.font(0)
        font.setBold(True)
        item.setFont(0, font)
        item.setExpanded(True)
        return item

    @staticmethod
    def _value(parent, name, value, target=None, choices=None):
        """값 한 줄. target 이 있으면 고칠 수 있음: ('pole', 항목) 또는 ('part', 구성품 키, 항목)"""
        item = QtWidgets.QTreeWidgetItem(parent, [name, _text(value)])
        if target is not None:
            item.setData(1, TARGET, target)
            item.setData(1, CHOICES, choices)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
            item.setToolTip(1, '두 번 클릭해서 고치기')
        return item

    def show_selection(self, _source=None):
        current = self.current_part()
        scroll = self.tree.verticalScrollBar().value()
        self._filling = True
        self.tree.clear()
        unit = self.document.unit
        if unit is None:
            self._group('전주를 고르면 속성이 나옵니다')
        else:
            self._fill(unit, current)
        self._filling = False
        self.tree.verticalScrollBar().setValue(scroll)
        self._update_buttons()

    def _fill(self, unit, current):
        basic = self._group('전주')
        self._value(basic, '트랙', track_label(self.document.track))
        for name, read in PoleTableModel.COLUMNS:
            if name in commands.POLE_FIELDS:
                self._value(basic, name, commands.pole_field_text(unit, name), ('pole', name),
                            pole_edit.BASE_TYPES if name == '기본 타입' else None)
            else:
                self._value(basic, name, read(unit))
        parts = self._group('구성품')
        for row in pole_edit.components(unit.pole):
            item = QtWidgets.QTreeWidgetItem(parts, [row.role_text or pole_edit.KIND_TEXT[row.kind],
                                                     row.name or f'(인덱스 {_text(row.index) or "없음"})'])
            item.setData(0, TARGET, row.key)
            item.setToolTip(1, row.detail if row.editable else f'{row.detail} (자동, 읽기 전용)')
            self._fill_part(item, unit.pole, row)
            item.setExpanded(row.key in self._open)
            if row.key == current:
                self.tree.setCurrentItem(item)

    def _fill_part(self, item, pole, row):
        def target(field):
            return ('part', row.key, field) if row.editable else None
        self._value(item, '이름', row.name, target('이름'))
        self._value(item, '인덱스', row.index, target('인덱스'))
        placed = None not in row.offset                      # 높이를 정하지 않은 밴드 등은 위치를 고칠 수 없음
        for name, value in zip('xy', row.offset):
            self._value(item, name, '-' if value is None else float(value), target(name) if placed else None)
        self._value(item, '회전', row.rotation, target('회전'))
        if row.kind == 'br' and row.editable:
            try:
                choices = pole_edit.bracket_choices(self.document.runner, pole, row.key)
            except (ValueError, KeyError, AttributeError):   # 형식을 바꿀 수 없는 브래킷
                return
            self._value(item, '형식', choices['type'], target('형식'), list(choices['types']))
            if choices['forms']:
                self._value(item, '오브젝트 구조물', choices['form'] or '', target('오브젝트 구조물'),
                            list(choices['forms']))

    def _remember(self, item, opened):
        key = item.data(0, TARGET)
        if key and not self._filling:
            (self._open.add if opened else self._open.discard)(key)

    # ── 편집 ─────────────────────────────────────────
    def current_part(self):
        """고른 줄의 구성품 키 (구성품이 아니면 None)"""
        item = self.tree.currentItem()
        while item is not None and not item.data(0, TARGET):
            item = item.parent()
        return None if item is None else item.data(0, TARGET)

    def _update_buttons(self):
        if self._filling:
            return
        unit, part = self.document.unit, self.current_part()
        self.btn_add.setEnabled(unit is not None)
        self.btn_regenerate.setEnabled(unit is not None)
        rows = pole_edit.components(unit.pole) if unit is not None and part else []
        self.btn_remove.setEnabled(any(r.key == part and r.editable and r.kind != 'mast' for r in rows))

    def _item_changed(self, item, column):
        target = item.data(1, TARGET)
        if self._filling or column != 1 or not target:
            return
        track, key, text = self.document.track, self.document.key, item.text(1)
        later(lambda: self._apply(track, key, tuple(target), text))

    def _apply(self, track, key, target, text):
        if target[0] == 'pole':
            done = commands.set_pole_field(self.document, track, key, target[1], text)
        else:
            done = commands.set_component_field(self.document, track, key, target[1], target[2], text)
        if not done:
            self.show_selection()           # 거부되면 입력한 글자를 원래 값으로

    def ask_add(self):
        dialog = AddComponentDialog(self.document.runner, self)
        if dialog.exec_() if hasattr(dialog, 'exec_') else dialog.exec():
            self.add_part(dialog.kind_key, dialog.values())

    def add_part(self, kind, values):
        """고른 구성품을 기준으로 추가: 피팅은 고른 브래킷에, 복주는 고른 쪽(뒤) 전주에"""
        unit, part = self.document.unit, self.current_part()
        parent = None
        if kind == 'fit':
            parent = part.split('/fit:')[0] if part else None
        elif (pole_edit.component_pole(unit.pole, part) == 1) if part else unit.which == pole_units.REAR:
            parent = 'twin'
        return commands.add_component(self.document, self.document.track, self.document.key, kind, values, parent)

    def remove_current(self):
        part = self.current_part()
        if part:
            commands.remove_component(self.document, self.document.track, self.document.key, part)

    def regenerate(self):
        if self.document.unit is not None:
            commands.regenerate(self.document, self.document.track, self.document.key)
