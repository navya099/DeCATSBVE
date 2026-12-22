"""구간(에어조인트·에어섹션·흐름방지): 목록 패널, 추가 창, 이동 창. 구간 종류·검사는 core.section_edit"""
from pyqtgraph.Qt import QtWidgets

from core import section_edit
from core.model_rebuilder import alignment_for
from core.tracks import track_label
from gui_qt import commands, theme
from gui_qt.widgets import EditDialog, Table, button_row, later

TRACK_CHOICES = (('본선 + 상선', ('main', 'sub')), ('본선', ('main',)), ('상선', ('sub',)))


class SectionPanel(QtWidgets.QWidget):
    """노선의 구간 목록. 줄을 누르면 그 구간 전주로, 구간 전주를 고르면 그 줄로"""

    def __init__(self, document):
        super().__init__()
        self.document = document
        self.add_dialog = self.move_dialog = None
        self._syncing = False
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.table = Table(['트랙', '종류', '시작(m)', '끝(m)', '전주', '용도'])
        layout.addWidget(self.table, 1)
        row, (self.btn_add, self.btn_move, self.btn_remove) = button_row(
            ('구간 추가…', self.open_add), ('구간 이동…', self.open_move), ('구간 삭제', self.remove))
        layout.addWidget(row)
        self.table.itemSelectionChanged.connect(self._row_changed)
        document.model_changed.connect(self.reload)
        document.selection_changed.connect(self.show_selection)
        self.reload()

    def reload(self):
        runner = self.document.runner
        found = section_edit.find_sections(runner) if runner is not None else []
        self._syncing = True
        self.table.fill([((track_label(s.track), s.label, s.start_pos, s.end_pos,
                           f'{s.poles[0].post_number} ~ {s.poles[-1].post_number}',
                           s.kind.purpose if s.kind else '삭제 후 다시 추가하세요'), s,
                          None if s.kind else theme.SELECTED) for s in found])
        self._syncing = False
        self._update_buttons()

    @property
    def current(self):
        """고른 구간 (SectionInstance) — 없으면 None"""
        return next(iter(self.table.selected()), None)

    def _contains(self, inst):
        unit = self.document.unit
        return unit is not None and inst.track == self.document.track and any(p is unit.pole for p in inst.poles)

    def show_selection(self, _source=None):
        current = self.current
        if current is None or not self._contains(current):
            self._syncing = True
            self.table.select_item(self._contains)
            self._syncing = False
        self._update_buttons()

    def _row_changed(self):
        inst = self.current
        if not self._syncing and inst is not None and not self._contains(inst):
            self.document.select(inst.track, f'{inst.poles[0].uid}|', self)
        self._update_buttons()

    def _update_buttons(self):
        inst = self.current
        self.btn_add.setEnabled(self.document.runner is not None)
        self.btn_remove.setEnabled(inst is not None)
        self.btn_move.setEnabled(inst is not None and inst.kind is not None
                                 and inst.kind.category in section_edit.MOVABLE_CATEGORIES)

    def open_add(self):
        self.add_dialog = SectionAddDialog(self.document, self)
        self.add_dialog.show()

    def open_move(self):
        if self.btn_move.isEnabled():
            self.move_dialog = SectionMoveDialog(self.document, self.current, self)
            self.move_dialog.show()

    def remove(self):
        if self.current is not None:
            commands.remove_section(self.document, self.current)


class SectionAddDialog(EditDialog):
    """고른 전주(구간 시작 전주)부터 구간 추가. 열어 둔 채로 다른 화면에서 전주를 바꿔 고를 수 있다"""
    closes_on_change = False
    apply_text = '추가'

    def __init__(self, document, parent=None):
        super().__init__(document, '구간 추가', parent)
        self.resize(820, 440)
        self.plans = []
        form = QtWidgets.QFormLayout()
        self.body.addLayout(form)
        self.kind = QtWidgets.QComboBox()
        for kind in section_edit.SECTION_KINDS.values():
            self.kind.addItem(kind.label, kind.id)
        self.tracks = QtWidgets.QComboBox()
        self.start = QtWidgets.QLabel()
        form.addRow('종류', self.kind)
        form.addRow('적용 트랙', self.tracks)
        form.addRow('시작 전주', self.start)
        self.table = Table(['트랙', '전주번호', '측점(m)', '현재', '새 구간'])
        self.body.addWidget(self.table, 1)
        self._load_tracks()
        self.finish()
        self.kind.currentIndexChanged.connect(lambda _i: self.refresh())
        self.tracks.currentIndexChanged.connect(lambda _i: self.refresh())
        document.model_changed.connect(self._load_tracks)
        document.selection_changed.connect(self.refresh)

    def _load_tracks(self):
        """데이터가 있는 트랙만 (복선이면 기본 본선 + 상선 = 자동 배치와 같음)"""
        poledata = self.document.runner.poledata
        choices = [(text, tracks) for text, tracks in TRACK_CHOICES if all(poledata.get(t) for t in tracks)]
        if [self.tracks.itemText(i) for i in range(self.tracks.count())] != [text for text, _ in choices]:
            self.tracks.blockSignals(True)
            self.tracks.clear()
            for text, tracks in choices:
                self.tracks.addItem(text, tracks)
            self.tracks.blockSignals(False)

    def refresh(self, _source=None):
        unit = self.document.unit
        self.plans = []
        if unit is None:
            self.start.setText('화면이나 표에서 전주를 고르세요')
            self.table.fill([])
            return self.result('', False)
        self.start.setText(f'{track_label(self.document.track)} {unit.pole.post_number} ({unit.pole.pos:g}m)')
        self.plans = section_edit.plan_add_tracks(self.document.runner, self.tracks.currentData() or (),
                                                  unit.pole.pos, self.kind.currentData())
        self.table.fill([((track_label(plan.track), p.post_number, p.pos, section_edit.section_tag_label(now), new),
                          None, theme.SELECTED if now else None)
                         for plan in self.plans for p, now, new in plan.assignments])
        problems = [f'[{track_label(plan.track)}] {m}' for plan in self.plans for m in plan.problems]
        kind = section_edit.SECTION_KINDS[self.kind.currentData()]
        return self.result('\n'.join(problems) or f'{section_edit.CATEGORY_TEXT[kind.category]}: {kind.purpose}',
                           bool(self.plans) and not problems)

    def apply(self):
        plans = self.plans
        later(lambda: commands.add_section(self.document, plans))


class SectionMoveDialog(EditDialog):
    """통째로(한 전주 기준, 경간 유지) 또는 전주별 측점 지정(경간 변경). 멀리 옮기기는 앞뒤 일반 전주를 다시 나눈다"""

    def __init__(self, document, instance, parent=None):
        super().__init__(document, f'구간 이동 — {instance.label}', parent)
        self.resize(820, 460)
        self.instance = instance
        poles = instance.poles
        self.body.addWidget(QtWidgets.QLabel(f'<b>{track_label(instance.track)} {instance.label}</b> '
                                             f'{poles[0].post_number} ~ {poles[-1].post_number}'))
        self.keep = QtWidgets.QRadioButton('통째로 (경간 유지)', checked=True)
        self.each = QtWidgets.QRadioButton('전주별 측점 지정 (아래 표에서 새 측점을 고침)')
        self.base = QtWidgets.QComboBox()
        self.base.addItems([f'{p.post_number} ({section_edit.section_tag_label(p.section)})' for p in poles])
        unit = document.unit
        self.base.setCurrentIndex(next((i for i, p in enumerate(poles) if unit is not None and p is unit.pole), 0))
        self.new_pos = QtWidgets.QLineEdit()
        row = QtWidgets.QHBoxLayout()
        for w in (self.keep, QtWidgets.QLabel('기준 전주'), self.base, QtWidgets.QLabel('새 측점'), self.new_pos):
            row.addWidget(w)
        self.body.addLayout(row)
        self.body.addWidget(self.each)
        self.table = Table(['전주번호', '구간', '현재 측점', '새 측점', '앞 경간'])
        self.table.fill([((p.post_number, section_edit.section_tag_label(p.section), f'{p.pos:g}', f'{p.pos:g}', ''),
                          p, None, (3,)) for p in poles])
        self.body.addWidget(self.table, 1)
        self.far = QtWidgets.QCheckBox('멀리 옮기기 — 앞뒤 일반 전주를 최대 경간으로 다시 나눔\n'
                                       '(옛 자리는 채우고, 새 자리에 걸리는 전주는 삭제)')
        self.body.addWidget(self.far)
        self._filling = False
        self.new_pos.setText(f'{poles[self.base.currentIndex()].pos:g}')
        self.finish()
        self.base.currentIndexChanged.connect(lambda i: self.new_pos.setText(f'{poles[i].pos:g}'))
        self.new_pos.textChanged.connect(lambda _t: self.refresh())
        self.keep.toggled.connect(lambda _on: self.refresh())
        self.far.toggled.connect(lambda _on: self.refresh())
        self.table.cellChanged.connect(lambda _r, c: c == 3 and not self._filling and self.refresh())

    def positions(self):
        poles = self.instance.poles
        if self.keep.isChecked():
            return section_edit.shifted_positions(self.instance, poles[self.base.currentIndex()],
                                                  commands.number(self.new_pos.text(), '새 측점'))
        return [commands.number(self.table.item(r, 3).text(), '새 측점') for r in range(len(poles))]

    def _outer(self, side):
        """구간 바깥 앞(−1)·뒤(+1) 전주"""
        poles = self.document.runner.poledata[self.instance.track]
        i = next(k for k, p in enumerate(poles) if p is self.instance.poles[0 if side < 0 else -1]) + side
        return poles[i] if 0 <= i < len(poles) else None

    def _show_positions(self, positions):
        previous = None if self.far.isChecked() else self._outer(-1)      # 멀리 옮기면 앞 전주도 다시 나뉨
        points = [None if previous is None else previous.pos, *positions]
        self._filling = True
        for r, pos in enumerate(positions):
            if self.keep.isChecked():
                self.table.item(r, 3).setText(f'{pos:g}')
            self.table.item(r, 4).setText('' if points[r] is None else f'{pos - points[r]:g}m')
        self._filling = False

    def refresh(self):
        keep = self.keep.isChecked()
        self.base.setEnabled(keep)
        self.new_pos.setEnabled(keep)
        views = QtWidgets.QAbstractItemView.EditTrigger
        self.table.setEditTriggers(views.NoEditTriggers if keep else views.AllEditTriggers)
        try:
            positions = self.positions()
        except ValueError as e:
            return self.result(str(e), False)
        self._show_positions(positions)
        if positions == [p.pos for p in self.instance.poles]:
            return self.result('측점을 바꾸세요.', False)
        if self.far.isChecked():
            return self._preview_far(positions)
        problems = section_edit.check_move(self.document.runner, self.instance, positions, alignment_for)
        if problems:
            text = '\n'.join(problems)
            if '앞이어야' in text or '뒤여야' in text:
                text += '\n앞뒤 일반 전주를 넘어 옮기려면 "멀리 옮기기"를 켜세요.'
            return self.result(text, False)
        after = self._outer(1)
        return self.result('이동 가능' + ('' if after is None else f' (마지막 전주 → {after.post_number}: '
                                                               f'{after.pos - positions[-1]:g}m)'), True)

    def _preview_far(self, positions):
        try:
            plan = section_edit.plan_far_move(self.document.runner, self.instance, positions, alignment_for)
        except ValueError as e:
            return self.result(str(e), False)
        if not plan.ok:
            return self.result('\n'.join(plan.problems), False)
        more = len(plan.notices) - 4
        return self.result('\n'.join([
            f'다시 나누는 범위: {plan.lo.post_number}({plan.lo.pos:g}m) ~ {plan.hi.post_number}({plan.hi.pos:g}m), '
            f'추가 {plan.added}, 삭제 {len(plan.removed)}', *plan.notices[:4]]
            + ([f'… 외 {more}건'] if more > 0 else [])), True)

    def apply(self):
        commands.move_section(self.document, self.instance, self.positions(), self.far.isChecked())
