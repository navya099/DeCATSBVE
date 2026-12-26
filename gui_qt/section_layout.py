"""구간 위치 지정 창 — 자동 배치 전에 에어조인트·에어섹션 위치(중앙 측점)를 넣는다 (검사는 core/section_layout.py)"""
from pyqtgraph.Qt import QtWidgets

from core import section_layout
from core.section_edit import SECTION_KINDS
from gui_qt.widgets import Message, Table, button_row

KINDS = [k for k in ('airjoint_2span', 'airjoint_2span_double_pole', 'airsection_single', 'airsection_double')
         if k in SECTION_KINDS]
MODE_TEXT = {'max': '측점별 최대 경간', 'span': '경간 지정', 'positions': '전주 측점 지정'}


def _num(value):
    return f'{value:.10g}' if isinstance(value, (int, float)) else ''


class SectionLayoutDialog(QtWidgets.QDialog):
    def __init__(self, entries, airjoint_type='single', parent=None):
        super().__init__(parent)
        self.setWindowTitle('구간 위치 지정 (자동 배치)')
        self.resize(780, 480)
        self.airjoint_type = airjoint_type
        self.entries = [dict(e) for e in entries or []]
        body = QtWidgets.QVBoxLayout(self)
        note = QtWidgets.QLabel('에어조인트·에어섹션을 실제 위치에 고정합니다. 측점은 구간 중앙입니다 (5개 구간은 3호주, 이중 에어섹션은 '
                                '가운데 경간의 중점).\n목록이 비어 있으면 1600m 배수마다 에어조인트를 둡니다.')
        note.setWordWrap(True)
        body.addWidget(note)
        self.table = Table(['종류', '중앙 측점 (m)', '구간 안 경간', '경간 (m)', '전주 측점'])
        self.table.itemSelectionChanged.connect(self._load_selected)
        body.addWidget(self.table, 1)
        form = QtWidgets.QFormLayout()
        self.kind = QtWidgets.QComboBox()
        for key in KINDS:
            self.kind.addItem(SECTION_KINDS[key].label, key)
        self.kind.setCurrentIndex(self.kind.findData(section_layout.default_kind(airjoint_type)))
        self.pos, self.span, self.positions = (QtWidgets.QLineEdit() for _ in range(3))
        self.span.setPlaceholderText('비우면 측점별 최대 경간')
        self.positions.setPlaceholderText('쉼표로 나눠 구간 전주 측점 전부 — 넣으면 중앙 측점·경간은 쓰지 않음')
        for label, widget in (('종류', self.kind), ('중앙 측점 (m)', self.pos), ('경간 (m)', self.span),
                              ('전주 측점', self.positions)):
            form.addRow(label, widget)
        body.addLayout(form)
        row, (_, self.btn_update, self.btn_remove, _) = button_row(
            ('추가', self.add_entry), ('고른 줄 수정', self.update_entry), ('삭제', self.remove_entry),
            ('모두 지우기', self.clear))
        body.addWidget(row)
        self.message = Message()
        body.addWidget(self.message)
        kinds = QtWidgets.QDialogButtonBox.StandardButton
        buttons = QtWidgets.QDialogButtonBox()
        buttons.addButton(kinds.Ok).setText('확인')
        buttons.addButton(kinds.Cancel).setText('취소')
        for button in buttons.buttons():
            button.setAutoDefault(False)            # 입력 칸에서 Enter 로 창이 닫히지 않게
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        body.addWidget(buttons)
        self._refresh()

    def _refresh(self, chosen=None):
        rows = []
        for e in self.entries:
            kind = e.get('kind') or section_layout.default_kind(self.airjoint_type)
            rows.append(((SECTION_KINDS[kind].label, _num(e.get('pos')), MODE_TEXT[section_layout.entry_mode(e)],
                          _num(e.get('span')), ', '.join(_num(v) for v in e.get('positions') or [])), e))
        self.table.fill(rows)
        self.table.select_item(lambda e: e is chosen)
        self._load_selected()

    def _index(self):
        chosen = self.table.selected()
        return next((n for n, e in enumerate(self.entries) if chosen and e is chosen[0]), None)

    def _load_selected(self):
        n = self._index()
        self.btn_update.setEnabled(n is not None)
        self.btn_remove.setEnabled(n is not None)
        if n is None:
            return
        e = self.entries[n]
        self.kind.setCurrentIndex(self.kind.findData(e.get('kind') or section_layout.default_kind(self.airjoint_type)))
        self.pos.setText(_num(e.get('pos')))
        self.span.setText(_num(e.get('span')))
        self.positions.setText(', '.join(_num(v) for v in e.get('positions') or []))

    def _form_entry(self):
        raw = {'kind': self.kind.currentData(), 'pos': self.pos.text().strip() or None,
               'span': self.span.text().strip() or None,
               'positions': [v for v in self.positions.text().replace(' ', ',').split(',') if v] or None}
        return section_layout.normalize([raw], self.airjoint_type)[0]

    def _put(self, place):
        """입력 칸 → 항목. place(항목) 으로 목록에 넣는다"""
        try:
            entry = self._form_entry()
        except ValueError as e:
            self.message.show_text(str(e).replace('구간 위치 1번째: ', ''), bad=True)
            return
        place(entry)
        self.message.show_text('')
        self._refresh(entry)

    def add_entry(self):
        self._put(self.entries.append)

    def update_entry(self):
        n = self._index()
        if n is not None:
            self._put(lambda entry: self.entries.__setitem__(n, entry))

    def remove_entry(self):
        n = self._index()
        if n is not None:
            del self.entries[n]
            self._refresh()

    def clear(self):
        self.entries = []
        self._refresh()

    def accept(self):
        try:
            self.entries = section_layout.normalize(self.entries, self.airjoint_type)
        except ValueError as e:
            self.message.show_text(str(e), bad=True)
            return
        super().accept()
