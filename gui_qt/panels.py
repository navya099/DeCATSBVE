"""전주 테이블·속성창 (1단계: 보기 전용)"""
from pyqtgraph.Qt import QtCore, QtWidgets

from core.pole import pole_edit, pole_units
from core.tracks import track_keys, track_label

Qt = QtCore.Qt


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

    def __init__(self, poles, parent=None):
        super().__init__(parent)
        self.units = pole_units.track_units(poles)
        self.rows = {u.key: i for i, u in enumerate(self.units)}

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.units)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.COLUMNS)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole:
            return _text(self.COLUMNS[index.column()][1](self.units[index.row()]))
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return int(Qt.AlignmentFlag.AlignCenter)
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole:
            return self.COLUMNS[section][0] if orientation == Qt.Orientation.Horizontal else str(section + 1)
        return None


class PoleTable(QtWidgets.QTabWidget):
    """트랙마다 탭 하나"""

    def __init__(self, document):
        super().__init__()
        self.document = document
        self.tables = {}
        self._syncing = False
        document.model_changed.connect(self.reload)
        document.selection_changed.connect(self.show_selection)

    def reload(self):
        current = self.currentIndex()
        self._syncing = True
        while self.count():
            widget = self.widget(0)
            self.removeTab(0)
            widget.deleteLater()
        self.tables = {}
        runner = self.document.runner
        for track in track_keys(runner) if runner is not None else []:
            table = QtWidgets.QTableView()
            table.setModel(PoleTableModel(runner.poledata[track], table))
            table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
            table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
            table.setAlternatingRowColors(True)
            table.verticalHeader().setVisible(False)
            table.verticalHeader().setDefaultSectionSize(22)
            table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
            table.selectionModel().currentRowChanged.connect(
                lambda index, _old, t=track: self._row_changed(t, index))
            self.tables[track] = table
            self.addTab(table, f'{track_label(track)} ({len(runner.poledata[track])})')
        self.setCurrentIndex(max(0, min(current, self.count() - 1)))
        self._syncing = False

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
                if table.currentIndex().row() != row:
                    table.setCurrentIndex(table.model().index(row, 0))
                    table.scrollTo(table.model().index(row, 0),
                                   QtWidgets.QAbstractItemView.ScrollHint.PositionAtCenter)
        finally:
            self._syncing = False


class PropertyPanel(QtWidgets.QTreeWidget):
    """선택한 전주의 기본 값과 구성품"""

    def __init__(self, document):
        super().__init__()
        self.document = document
        self.setColumnCount(2)
        self.setHeaderLabels(['항목', '값'])
        self.setAlternatingRowColors(True)
        self.header().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        document.selection_changed.connect(self.show_selection)
        self.show_selection()

    def _group(self, title):
        item = QtWidgets.QTreeWidgetItem(self, [title])
        item.setFirstColumnSpanned(True)
        font = item.font(0)
        font.setBold(True)
        item.setFont(0, font)
        item.setExpanded(True)
        return item

    def show_selection(self, _source=None):
        self.clear()
        unit = self.document.unit
        if unit is None:
            self._group('전주를 고르면 속성이 나옵니다')
            return
        basic = self._group('전주')
        QtWidgets.QTreeWidgetItem(basic, ['트랙', track_label(self.document.track)])
        for name, read in PoleTableModel.COLUMNS:
            QtWidgets.QTreeWidgetItem(basic, [name, _text(read(unit))])
        parts = self._group('구성품')
        for row in pole_edit.components(unit.pole):
            item = QtWidgets.QTreeWidgetItem(parts, [row.role_text, row.name or f'(인덱스 {_text(row.index) or "없음"})'])
            x, y = ('-' if v is None else _text(float(v)) for v in row.offset)      # 높이를 정하지 않은 밴드 등
            for name, value in (('인덱스', row.index), ('위치', f'{x}, {y}'),
                                ('회전', row.rotation)):
                QtWidgets.QTreeWidgetItem(item, [name, _text(value)])
