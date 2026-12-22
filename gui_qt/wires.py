"""전선 패널: 고른 전주에서 시작하는 경간의 전선. 지지점 값은 표에서 바로 고친다 (편집 내용은 core.wire.wire_overrides)"""
from pyqtgraph.Qt import QtWidgets

from core.tracks import track_label
from core.wire import wire_overrides
from gui_qt import commands, theme
from gui_qt.dialogs import FormDialog, library_line
from gui_qt.widgets import Table, button_row, later

STATUS = {'auto': ('자동', None), 'edited': ('편집', '#60a5fa'), 'added': ('추가', '#34d399'), 'removed': ('삭제됨', theme.DIM)}
FIRST = 2               # 지지점 값 첫 칸


def _number(value, digits=3):
    return '' if value is None else f'{value:.{digits}f}'


class WirePanel(QtWidgets.QWidget):
    def __init__(self, document):
        super().__init__()
        self.document = document
        self.info = None
        self._filling = False
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        top = QtWidgets.QHBoxLayout()
        top.setContentsMargins(6, 3, 6, 0)
        self.title = QtWidgets.QLabel()
        self.link = QtWidgets.QCheckBox('앞뒤 경간 같이 이어서 고치기', checked=True)
        self.link.setToolTip('시작점을 고치면 앞 경간의 끝점을, 끝점을 고치면 뒤 경간의 시작점을 같은 값으로')
        top.addWidget(self.title, 1)
        top.addWidget(self.link)
        layout.addLayout(top)
        self.table = Table(['전선', '인덱스', *commands.WIRE_FIELDS, '평면각', '종단각', '상태'])
        self.table.cellChanged.connect(self._cell_changed)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        layout.addWidget(self.table, 1)
        row, (self.btn_add, self.btn_remove, self.btn_reset, self.btn_reset_all) = button_row(
            ('전선 추가…', self.ask_add), ('전선 삭제', self.remove), ('자동값으로', self.reset),
            ('경간 전체 자동값', self.reset_all))
        layout.addWidget(row)
        document.selection_changed.connect(self.show_selection)
        self.show_selection()

    @property
    def current(self):
        """고른 전선 (WireRow)"""
        return next(iter(self.table.selected()), None)

    def show_selection(self, _source=None):
        doc, unit = self.document, self.document.unit
        chosen = self.current
        self.info = info = None if unit is None or not doc.runner.wire_data else wire_overrides.span_info(
            doc.runner, doc.track, unit.pole.pos)
        if info is None:
            self.title.setText('전주를 고르면 그 전주에서 시작하는 경간의 전선이 나옵니다' if unit is None
                               else f'{unit.pole.post_number}: 여기서 시작하는 경간이 없습니다')
        else:
            self.title.setText(f'<b>{track_label(info.track)} {info.pole.post_number} → {info.next_pole.post_number}</b> '
                               f'{info.pos:g} ~ {info.next_pos:g}m, 경간 {info.next_pos - info.pos:g}m')
        self._filling = True
        self.table.fill([self._row(r) for r in info.wires] if info else [])
        self.table.select_item(lambda r: chosen is not None and r.key == chosen.key)
        self._filling = False
        self._update_buttons()

    @staticmethod
    def _row(r):
        status, color = STATUS[r.status]
        points = [*(r.offset or (None, None)), *(r.end_point or (None, None))]
        if not r.editable and r.status != 'removed':
            status, color = f'{status} (읽기 전용)', theme.DIM
        return ((r.label, r.index, *(_number(v) for v in points), _number(r.adjusted_angle, 4),
                 _number(r.topdown_angle, 4), status), r, color, range(FIRST, FIRST + 4) if r.editable else ())

    def _update_buttons(self):
        row = self.current
        self.btn_add.setEnabled(self.info is not None)
        self.btn_reset_all.setEnabled(self.info is not None and any(r.status != 'auto' for r in self.info.wires))
        self.btn_remove.setEnabled(row is not None and row.editable)
        self.btn_reset.setEnabled(row is not None and row.status != 'auto')

    # ── 편집 ─────────────────────────────────────────
    def _cell_changed(self, r, c):
        if self._filling:
            return
        doc, link = self.document, self.link.isChecked()
        track, key, wire = doc.track, doc.key, self.table.item_of(r).key
        field, text = self.table.columns[c], self.table.item(r, c).text()

        def apply():
            if not commands.set_wire_field(doc, track, key, wire, field, text, link):
                self.show_selection()           # 거부되면 원래 값으로
        later(apply)

    def _run(self, command, *args):
        return command(self.document, self.document.track, self.document.key, *args)

    def remove(self):
        if self.current is not None:
            self._run(commands.remove_wire, self.current.key, self.current.label)

    def reset(self):
        if self.current is not None:
            self._run(commands.reset_wire, self.current.key, self.current.label)

    def reset_all(self):
        self._run(commands.reset_span)

    def add(self, values):
        return self._run(commands.add_wire, values)

    def ask_add(self):
        dialog = AddWireDialog(self.document.runner, self.current, self)
        if dialog.exec_() if hasattr(dialog, 'exec_') else dialog.exec():
            self.add(dialog.values())


class AddWireDialog(FormDialog):
    """전선 추가 입력. 고른 전선이 있으면 그 지지점이 처음 값"""

    def __init__(self, runner, like=None, parent=None):
        super().__init__('전선 추가', parent)
        points = [*like.offset, *like.end_point] if like is not None and like.offset else [0, 0, 0, 0]
        self.add('label', '전선 이름', QtWidgets.QLineEdit())
        self.add('name', '오브젝트', library_line(runner)).setMinimumWidth(320)
        self.add('index', '인덱스', QtWidgets.QLineEdit())
        for key, text, value in zip(('sx', 'sy', 'ex', 'ey'), commands.WIRE_FIELDS, points):
            self.add(key, f'{text} (m)', QtWidgets.QLineEdit(f'{value:g}'))
        self.finish('오브젝트 이름이나 인덱스 중 하나만 넣어도 됩니다. 각도는 지지점과 선형으로 계산됩니다.')
