"""편집 창·패널이 같이 쓰는 작은 부품: 읽기용 표, 문제/안내 글, 버튼 줄"""
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from gui_qt import theme

Qt = QtCore.Qt


def later(action):
    """입력 칸·버튼 처리가 끝난 뒤 실행 (편집하면 표·창이 새로 만들어지므로 그 안에서 바로 하지 않는다)"""
    QtCore.QTimer.singleShot(0, action)


class Table(QtWidgets.QTableWidget):
    """줄 단위로 고르는 표. 줄마다 붙인 자료(item)는 selected() 로 돌려받는다"""

    def __init__(self, columns, multi=False):
        super().__init__(0, len(columns))
        self.columns = list(columns)
        self._items = []
        self.setHorizontalHeaderLabels(self.columns)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(22)
        self.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.setAlternatingRowColors(True)
        views = QtWidgets.QAbstractItemView
        self.setSelectionBehavior(views.SelectionBehavior.SelectRows)
        self.setSelectionMode(views.SelectionMode.ExtendedSelection if multi else views.SelectionMode.SingleSelection)

    def fill(self, rows):
        """rows: [(칸 글자들, 자료, 색 또는 None, 고칠 수 있는 칸 번호들)] — 뒤쪽은 생략 가능"""
        self.setRowCount(len(rows))
        self._items = []
        for r, (cells, *rest) in enumerate(rows):
            item, color, editable = (*rest, *(None, None, ())[len(rest):])
            self._items.append(item)
            for c, text in enumerate(cells):
                cell = QtWidgets.QTableWidgetItem(str(text))
                cell.setTextAlignment(int(Qt.AlignmentFlag.AlignCenter))
                if c not in editable:
                    cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if color:
                    cell.setForeground(QtGui.QBrush(QtGui.QColor(color)))
                self.setItem(r, c, cell)

    def item_of(self, row):
        return self._items[row] if 0 <= row < len(self._items) else None

    def selected(self):
        return [self._items[i.row()] for i in sorted(self.selectionModel().selectedRows(), key=lambda i: i.row())]

    def select_item(self, match):
        """match(자료) 인 첫 줄을 고른다 (없으면 선택 없음)"""
        row = next((r for r, item in enumerate(self._items) if match(item)), None)
        if row is None:
            self.clearSelection()
            self.setCurrentCell(-1, -1)
        elif row not in [i.row() for i in self.selectionModel().selectedRows()]:
            self.selectRow(row)


class Message(QtWidgets.QLabel):
    def __init__(self):
        super().__init__()
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

    def show_text(self, text, bad=False):
        self.setText(text)
        self.setStyleSheet(f'color: {theme.SELECTED if bad else theme.TEXT}')


def button_row(*buttons):
    """[(글자, 함수)] → (줄 위젯, [버튼])"""
    box = QtWidgets.QWidget()
    row = QtWidgets.QHBoxLayout(box)
    row.setContentsMargins(4, 2, 4, 4)
    made = []
    for text, handler in buttons:
        button = QtWidgets.QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(lambda _checked=False, f=handler: f())
        row.addWidget(button)
        made.append(button)
    row.addStretch(1)
    return box, made


class EditDialog(QtWidgets.QDialog):
    """편집 창 틀: 아래에 안내 글과 적용·닫기. 데이터가 바뀌면(적용됨·되돌려짐) closes_on_change 창은 닫힌다 —
    미리보기가 들고 있는 전주가 옛 객체가 되기 때문"""
    closes_on_change = True
    apply_text = '적용'

    def __init__(self, document, title, parent=None):
        super().__init__(parent)
        self.document = document
        self.setWindowTitle(title)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.body = QtWidgets.QVBoxLayout(self)
        if self.closes_on_change:
            self.setWindowModality(Qt.WindowModality.WindowModal)
            document.model_changed.connect(self.close)

    def finish(self):
        """마지막에 부른다: 안내 글·버튼을 달고 첫 미리보기"""
        self.message = Message()
        self.body.addWidget(self.message)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        self.btn_apply = QtWidgets.QPushButton(self.apply_text)
        self.btn_apply.clicked.connect(lambda _checked=False: self.apply())
        self.btn_close = QtWidgets.QPushButton('취소' if self.closes_on_change else '닫기')
        self.btn_close.setAutoDefault(False)
        self.btn_close.clicked.connect(lambda _checked=False: self.close())
        row.addWidget(self.btn_apply)
        row.addWidget(self.btn_close)
        self.body.addLayout(row)
        self.refresh()

    def result(self, text, ok):
        """미리보기 결과: 글과 적용 가능 여부"""
        self.message.show_text(text, bad=not ok)
        self.btn_apply.setEnabled(ok)

    def refresh(self):
        raise NotImplementedError

    def apply(self):
        raise NotImplementedError
