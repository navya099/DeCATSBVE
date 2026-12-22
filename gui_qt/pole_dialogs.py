"""여러 전주를 한꺼번에 고치는 창: 일괄 편집, 경간 재배치, 전주번호 정리. 미리보기·검사는 코어, 적용은 commands"""
from pyqtgraph.Qt import QtWidgets

from core.pole import bulk_edit, pole_edit
from core.tracks import sort_tracks, track_label
from gui_qt import commands, theme
from gui_qt.widgets import EditDialog, Table


class BulkEditDialog(EditDialog):
    def __init__(self, document, poles, parent=None):
        super().__init__(document, '여러 전주 일괄 편집', parent)
        self.poles = list(poles)
        first, last = self.poles[0], self.poles[-1]
        self.body.addWidget(QtWidgets.QLabel(
            f'<b>{track_label(first.track)} 전주 {len(self.poles)}개</b> ({first.post_number} ~ {last.post_number})'))
        form = QtWidgets.QFormLayout()
        self.body.addLayout(form)
        self.op_combo = QtWidgets.QComboBox()
        for op, text in bulk_edit.OPS.items():
            self.op_combo.addItem(text, op)
        self.value = QtWidgets.QComboBox(editable=True)
        self.value.setMinimumWidth(320)
        form.addRow('편집', self.op_combo)
        form.addRow('값', self.value)
        self.hint = QtWidgets.QLabel()
        self.hint.setEnabled(False)
        form.addRow('', self.hint)
        self.finish()
        self.op_combo.currentIndexChanged.connect(lambda _i: self._op_changed())
        self.value.currentTextChanged.connect(lambda _t: self.refresh())
        self._op_changed()

    @property
    def op(self):
        return self.op_combo.currentData()

    @property
    def value_text(self):
        return self.value.currentText() if self.op in bulk_edit.NEEDS_VALUE else None

    def set_op(self, op, value=None):
        self.op_combo.setCurrentIndex(self.op_combo.findData(op))
        if value is not None:
            self.value.setCurrentText(value)

    def _op_changed(self):
        masts = [p.mast for p in self.poles if p.mast is not None]
        values, hint = {
            'gauge': (sorted({f'{abs(p.gauge):g}' for p in self.poles}), '크기만 (좌/우는 그대로)'),
            'base_type': (pole_edit.BASE_TYPES, ''),
            'mast': (sorted({m.name for m in masts if m.name}), '이름 또는 인덱스'),
            'foundation': (sorted({m.base.name for m in masts if m.base is not None and m.base.name}), '이름 또는 인덱스'),
        }.get(self.op, ((), ''))
        self.value.blockSignals(True)
        self.value.clear()
        self.value.addItems(list(values))
        self.value.blockSignals(False)
        self.value.setEnabled(self.op in bulk_edit.NEEDS_VALUE)
        self.hint.setText(hint)
        self.refresh()

    def refresh(self):
        try:
            targets, skipped = bulk_edit.check(self.document.runner, self.poles, self.op, self.value_text)
        except ValueError as e:
            return self.result(str(e), False)
        lines = [f'적용 {len(targets)}개' + (f', 건너뜀 {len(skipped)}개' if skipped else '')]
        if self.op == 'flip':
            lines.append('방향을 뒤집으면 그 전주는 자동 구성으로 다시 만들어집니다 (직접 편집한 구성품은 사라짐).')
        if self.op == 'regenerate':
            lines.append('직접 편집한 구성품은 사라집니다.')
        lines += bulk_edit.skipped_text(bulk_edit.BulkResult(skipped=skipped))
        return self.result('\n'.join(lines), bool(targets))

    def apply(self):
        commands.bulk_edit(self.document, self.poles, self.op, self.value_text)


class RespanDialog(EditDialog):
    """고정 전주 두 개 사이의 일반 전주를 최대 경간으로 채우거나 정한 수로 고르게 다시 나눈다"""

    def __init__(self, document, track, start, end, parent=None):
        super().__init__(document, f'경간 재배치 — {track_label(track)}', parent)
        self.resize(640, 520)
        self.plan = None
        self.poles = list(document.runner.poledata[track])
        form = QtWidgets.QFormLayout()
        self.body.addLayout(form)
        self.start, self.end = QtWidgets.QComboBox(), QtWidgets.QComboBox()
        for combo, pole, text in ((self.start, start, '시작 전주'), (self.end, end, '끝 전주')):
            combo.addItems([f'{p.post_number} ({p.pos:g}m{", " + str(p.section) if p.section else ""})'
                            for p in self.poles])
            combo.setCurrentIndex(self._index(pole))
            form.addRow(text, combo)
        self.fill_max = QtWidgets.QRadioButton('최대 경간으로 채움', checked=True)
        self.fill_count = QtWidgets.QRadioButton('사이 전주 수로 고르게')
        self.count = QtWidgets.QSpinBox(maximum=999, suffix='개')
        self.count.setValue(max(0, self._index(end) - self._index(start) - 1))
        row = QtWidgets.QHBoxLayout()
        for w in (self.fill_max, self.fill_count, self.count):
            row.addWidget(w)
        row.addStretch(1)
        form.addRow('방법', row)
        form.addRow('', QtWidgets.QLabel('두 전주는 그대로 두고 사이의 일반 전주만 다시 나눕니다.'))
        self.table = Table(['구분', '전주번호', '현재 측점', '새 측점', '앞 경간'])
        self.body.addWidget(self.table, 1)
        self.finish()
        for combo in (self.start, self.end):
            combo.currentIndexChanged.connect(lambda _i: self.refresh())
        self.fill_max.toggled.connect(lambda _on: self.refresh())
        self.count.valueChanged.connect(lambda _n: self.refresh())

    def _index(self, pole):
        return next(i for i, p in enumerate(self.poles) if p is pole)

    def refresh(self):
        by_count = self.fill_count.isChecked()
        self.count.setEnabled(by_count)
        self.plan = None
        self.table.fill([])
        try:
            plan = pole_edit.plan_respan(self.document.runner, self.poles[self.start.currentIndex()],
                                         self.poles[self.end.currentIndex()],
                                         pole_edit.RESPAN_COUNT if by_count else pole_edit.RESPAN_MAX,
                                         self.count.value() if by_count else None)
        except ValueError as e:
            return self.result(str(e), False)
        self.plan = plan
        rows = [(('시작 (고정)', plan.start.post_number, f'{plan.start.pos:g}', '', ''),)]
        for k, pos in enumerate(plan.positions):
            old = plan.old[k] if k < len(plan.old) else None
            kind = '추가' if old is None else '그대로' if old.pos == pos else '이동'
            rows.append(((kind, '(새 전주)' if old is None else old.post_number,
                          '' if old is None else f'{old.pos:g}', f'{pos:g}', f'{plan.spans[k]:g}m'),))
        rows += [(('삭제', p.post_number, f'{p.pos:g}', '', ''), None, theme.SELECTED) for p in plan.removed]
        rows.append((('끝 (고정)', plan.end.post_number, f'{plan.end.pos:g}', f'{plan.end.pos:g}',
                      f'{plan.spans[-1]:g}m'),))
        self.table.fill(rows)
        if plan.problems:
            return self.result('\n'.join(plan.problems), False)
        if [p.pos for p in plan.old] == plan.positions:
            return self.result('지금 배치와 같습니다.', False)
        return self.result('\n'.join([f'사이 전주 {len(plan.old)} → {len(plan.positions)}개 '
                                      f'(추가 {plan.added}, 삭제 {len(plan.removed)})', *plan.notices]), True)

    def apply(self):
        if self.plan is not None and self.plan.ok:
            commands.respan(self.document, self.plan)


class RenumberDialog(EditDialog):
    """측점 순서대로 자동 배치 규칙({km}-{순번}D/U)으로 전주번호를 다시 매긴다"""

    def __init__(self, document, parent=None):
        super().__init__(document, '전주번호 정리', parent)
        self.resize(560, 480)
        note = QtWidgets.QLabel('측점 순서대로 {km}-{km 안 순번}{D 좌측 / U 우측} (자동 배치와 같은 규칙). '
                                '다선 선로는 같은 측점 본선 번호-레일 번호.')
        note.setWordWrap(True)
        self.body.addWidget(note)
        row = QtWidgets.QHBoxLayout()
        self.boxes = {}
        for track in sort_tracks([t for t, ps in document.runner.poledata.items() if ps]):
            self.boxes[track] = QtWidgets.QCheckBox(track_label(track), checked=True)
            self.boxes[track].toggled.connect(lambda _on: self.refresh())
            row.addWidget(self.boxes[track])
        row.addStretch(1)
        self.body.addLayout(row)
        self.table = Table(['트랙', '측점', '지금 번호', '새 번호'])
        self.body.addWidget(self.table, 1)
        self.finish()

    @property
    def tracks(self):
        return [t for t, box in self.boxes.items() if box.isChecked()]

    def refresh(self):
        plan = pole_edit.plan_renumber(self.document.runner, self.tracks)
        rows = [((track_label(t), f'{p.pos:g}', old, new),) for t, changes in plan.items() for p, old, new in changes]
        self.table.fill(rows)
        notes = [f'바뀌는 전주 {len(rows)}개' if rows else '바꿀 전주번호가 없습니다.']
        if 'main' in self.tracks and any(t not in ('main', 'sub') and t not in self.tracks for t in self.boxes):
            notes.append('다선 선로 번호는 본선 번호를 따르므로 같이 정리하는 것이 좋습니다.')
        self.result('\n'.join(notes), bool(rows))

    def apply(self):
        commands.renumber(self.document, self.tracks)
