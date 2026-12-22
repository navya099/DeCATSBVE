"""정거장: 목록 패널(규칙·삭제, 터널 갱구 빔), 추가 창(범위 직접 입력·자동 찾기). 코어: core.station.station_edit"""
from pyqtgraph.Qt import QtCore, QtWidgets

from core.station.bracket_rules import FEEDER_MODES, PAIRING_RULES, SINGLE_RULES, check_middle_spacing
from core.station.mast_zone import BEAM_MODES
from core.station.station_edit import detect_stations, plan_station, station_ranges
from core.station.tunnel_portal import tunnel_beams
from gui_qt import commands, theme
from gui_qt.document import Signal
from gui_qt.widgets import EditDialog, Table, button_row, later


def _settings(runner):
    try:
        return runner.dataprocessor.get_station_settings()
    except Exception:  # noqa: BLE001 - 데이터셋 오류는 적용할 때 코어가 알린다
        return None


class StationPanel(QtWidgets.QWidget):
    def __init__(self, document):
        super().__init__()
        self.document = document
        self.add_dialog = self.rules_dialog = None
        self._syncing = False
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.table = Table(['정거장', '빔', '첫 빔', '마지막 빔', '브래킷 규칙'])
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)
        row, (self.btn_add, self.btn_rules, self.btn_remove, self.btn_tunnel, self.btn_tunnel_off) = button_row(
            ('정거장 추가…', self.open_add), ('브래킷 규칙…', self.open_rules), ('정거장 삭제', self.remove),
            ('터널 갱구 빔 설치', lambda: commands.add_tunnel_beams(self.document)),
            ('갱구 빔 모두 해제', lambda: commands.remove_tunnel_beams(self.document)))
        self.btn_tunnel.setToolTip('모든 터널 진입·진출구 바로 앞 전주 1개를 정거장 빔과 같은 형식으로')
        self.tunnel = QtWidgets.QLabel()
        row.layout().addWidget(self.tunnel)
        layout.addWidget(row)
        self.table.itemSelectionChanged.connect(self._row_changed)
        document.model_changed.connect(self.reload)
        self.reload()

    def reload(self):
        runner = self.document.runner
        current = self.current
        ranges = station_ranges(runner) if runner is not None else []
        self._syncing = True
        self.table.fill([((r.label, len(r.positions), *([f'{r.positions[0]:g}', f'{r.positions[-1]:g}']
                                                       if r.positions else ['', '']), r.rules_label), r)
                         for r in ranges])
        self.table.select_item(lambda r: current is not None and r.uid == current.uid)
        self._syncing = False
        beams = sorted(p for r in tunnel_beams(runner) for p in r.positions) if runner is not None else []
        self.tunnel.setText(f'갱구 빔 {len(beams)}개' if beams else '')
        self.tunnel.setToolTip(', '.join(f'{p:g}m' for p in beams))
        self.btn_tunnel_off.setEnabled(bool(beams))
        self._update_buttons()

    @property
    def current(self):
        """고른 정거장 (StationRange)"""
        return next(iter(self.table.selected()), None)

    def _row_changed(self):
        rng = self.current
        self._update_buttons()
        if self._syncing or rng is None or not rng.positions:
            return
        pole = next((p for p in self.document.runner.poledata.get('main', []) if p.pos == rng.positions[0]), None)
        if pole is not None:                # 첫 빔 전주로
            self.document.select('main', f'{pole.uid}|', self)

    def _update_buttons(self):
        for button in (self.btn_add, self.btn_tunnel):
            button.setEnabled(self.document.runner is not None)
        for button in (self.btn_rules, self.btn_remove):
            button.setEnabled(self.current is not None)

    def open_add(self):
        self.add_dialog = StationAddDialog(self.document, self)
        self.add_dialog.show()

    def open_rules(self):
        if self.current is not None:
            self.rules_dialog = StationRulesDialog(self.document, self.current, self)
            self.rules_dialog.show()

    def remove(self):
        if self.current is not None:
            commands.remove_station(self.document, self.current)


class RulesForm(QtWidgets.QWidget):
    """브래킷 설치 규칙 입력. 처음 값: rng 의 규칙, 없으면 데이터셋 기본값"""
    changed = Signal()

    def __init__(self, runner, rng=None, beams=False):
        super().__init__()
        form = QtWidgets.QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        settings = _settings(runner) or {'bracket_pairing': 'nearest', 'single_track_support': 'hanger',
                                         'feeder': {'mode': 'single'}}
        pairing, single = rng.rules(settings) if rng else (settings['bracket_pairing'], settings['single_track_support'])
        feeder = rng.feeder_mode(settings) if rng else settings['feeder']['mode']
        self.pairing = self._combo(form, '하수강 짝짓기', PAIRING_RULES, pairing)
        self.single = self._combo(form, '짝이 남는 선로', SINGLE_RULES, single)
        self.feeder = self._combo(form, '급전선 전주대용물', FEEDER_MODES, feeder)
        spacing = getattr(rng, 'middle_spacing', 0.0) if rng else 0.0
        self.spacing = QtWidgets.QLineEdit(f'{spacing:g}' if spacing else '')
        self.spacing.setPlaceholderText('빈칸 = 데이터셋 기본값')
        self.spacing.textChanged.connect(lambda _t: self.changed.emit())
        form.addRow('중간 기둥 간격 (m)', self.spacing)
        self.beams = self._combo(form, '빔 범위', {'': '기본값', **BEAM_MODES}, '') if beams else None

    def _combo(self, form, text, choices, value):
        combo = QtWidgets.QComboBox()
        for key, label in choices.items():
            combo.addItem(label, key)
        combo.setCurrentIndex(max(0, combo.findData(value)))
        combo.currentIndexChanged.connect(lambda _i: self.changed.emit())
        form.addRow(text, combo)
        return combo

    def values(self):
        """(pairing, single, feeder, middle_spacing). 간격이 숫자가 아니면 ValueError"""
        return (self.pairing.currentData(), self.single.currentData(), self.feeder.currentData(),
                check_middle_spacing(self.spacing.text().strip() or 0))


class StationRulesDialog(EditDialog):
    def __init__(self, document, rng, parent=None):
        super().__init__(document, f'브래킷 규칙 — {rng.label}', parent)
        self.rng = rng
        self.rules = RulesForm(document.runner, rng)
        self.body.addWidget(self.rules)
        self.finish()
        self.rules.changed.connect(self.refresh)

    def refresh(self):
        try:
            self.rules.values()
        except ValueError as e:
            return self.result(str(e), False)
        return self.result('빔 범위는 정거장을 지우고 다시 추가해야 바뀝니다.', True)

    def apply(self):
        commands.set_station_rules(self.document, self.rng, *self.rules.values())


def plan_text(plan):
    """정거장 계획 미리보기 글"""
    where = f' ({plan.positions[0]:g}~{plan.positions[-1]:g}m)' if plan.positions else ''
    lines = [f'⚠ {m}' for m in plan.problems]
    lines.append(f'빔 측점 {len(plan.positions)}개{where}'
                 + (f', 건넘선 {len(plan.crossovers)}개' if plan.crossovers else ''))
    lines += [f'↔ 정거장 밖으로 옮김: {m}' for m in plan.moves]
    lines += [f'ℹ {m}' for m in plan.notes]
    lines += [f'  {c.label}' for c in plan.crossovers]
    lines += [f'  분기주축 빔 {pos:g}m: {", ".join(t.label for t in group)}' for pos, _tol, group in plan.turnout_beams]
    if plan.crossover_beams:
        lines.append(f'  건넘선 한가운데 새 빔: {", ".join(f"{p:g}m" for p in plan.crossover_beams)} '
                     '(가까운 전주를 옮기거나 새로 세움)')
    for pos in plan.beam_positions:
        rails = ', '.join(f'{k}({x:+.2f})' for k, x in sorted(plan.rails.get(pos, {}).items(), key=lambda kv: kv[1]))
        lines.append(f'  {pos:g}m  레일 {rails}')
        if plan.mounts.get(pos):
            lines.append(f'          브래킷 {plan.mounts[pos]}')
    return '\n'.join(lines)


class StationAddDialog(EditDialog):
    """자동 찾기로 후보를 고르거나 범위를 직접 넣고, 미리보기를 확인한 뒤 추가. 후보를 여러 개 고르면 한꺼번에 추가"""
    closes_on_change = False
    apply_text = '추가'

    def __init__(self, document, parent=None):
        super().__init__(document, '정거장 추가', parent)
        self.resize(760, 680)
        self.plan = None
        top = QtWidgets.QHBoxLayout()
        self.body.addLayout(top)
        left = QtWidgets.QFormLayout()
        top.addLayout(left)
        self.start, self.end = QtWidgets.QLineEdit(), QtWidgets.QLineEdit()
        left.addRow('시작 측점 (m)', self.start)
        left.addRow('끝 측점 (m)', self.end)
        settings = _settings(document.runner) or {'auto_min_positions': 3, 'auto_merge_gap': 1}
        self.min_positions = QtWidgets.QSpinBox(minimum=1, maximum=99, value=int(settings['auto_min_positions']))
        self.merge_gap = QtWidgets.QSpinBox(maximum=99, value=int(settings['auto_merge_gap']))
        left.addRow('최소 빔 측점 수', self.min_positions)
        left.addRow('사이에 낀 전주 합치기 (개)', self.merge_gap)
        find = QtWidgets.QPushButton('노선 전체에서 자동 찾기')
        find.setAutoDefault(False)
        find.clicked.connect(lambda _checked=False: self.detect())
        left.addRow(find)
        self.rules = RulesForm(document.runner, beams=True)
        top.addWidget(self.rules, 1)
        self.table = Table(['후보', '빔', '선로', '상태'], multi=True)
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.body.addWidget(self.table, 1)
        self.text = QtWidgets.QPlainTextEdit(readOnly=True)
        self.text.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        self.body.addWidget(self.text, 2)
        self.finish()
        for line in (self.start, self.end):
            line.editingFinished.connect(self.preview)
            line.textEdited.connect(lambda _t: self._typed())
        self.rules.changed.connect(self._rules_changed)
        self.table.itemSelectionChanged.connect(self._candidate_changed)
        document.model_changed.connect(self._model_changed)

    # ── 미리보기 ─────────────────────────────────────
    def _rule_values(self):
        return (*self.rules.values(), self.rules.beams.currentData())

    def _busy(self, action):
        """오래 걸릴 수 있는 계산: 모래시계, 입력이 틀리면 이유 표시. 반환: 결과 또는 None"""
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            return action()
        except ValueError as e:
            self.result(str(e), False)
            return None
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

    def _typed(self):
        """범위를 고치는 중: 후보 선택과 옛 미리보기를 버린다"""
        self.plan = None
        self.table.clearSelection()
        self.refresh()

    def _rules_changed(self):
        self.table.fill([])                 # 후보는 옛 규칙으로 계산한 것
        self.preview()

    def _model_changed(self):
        self.plan = None
        self.table.fill([])
        self.text.clear()
        self.refresh()

    def detect(self):
        found = self._busy(lambda: detect_stations(self.document.runner, self.min_positions.value(),
                                                   self.merge_gap.value(), *self._rule_values()))
        if found is None:
            return
        self.plan = None
        self.table.fill([self._candidate(p) for p in found.plans])
        self.text.clear()
        ok = sum(p.ok for p in found.plans)
        short = ', '.join(f'{a:g}~{b:g}m({n})' for a, b, n in found.short)
        self.result(f'후보 {len(found.plans)}개 (적용 가능 {ok}개) — 추가할 후보를 고르세요 (Shift·Ctrl 로 여러 개)'
                    + (f'\n빔 측점 {found.min_positions}개 미만이라 뺀 묶음: {short}' if short else ''), False)
        self.message.show_text(self.message.text())

    @staticmethod
    def _candidate(plan):
        rails = ', '.join(map(str, sorted({k for v in plan.rails.values() for k in v})))
        crossing = ', '.join(map(str, sorted({c.rail for c in plan.crossovers})))
        more = f' 외 {len(plan.problems) - 1}건' if len(plan.problems) > 1 else ''
        return ((f'{plan.start:g}~{plan.end:g}m', len(plan.beam_positions),
                 rails + (f' / 건넘선 {crossing}' if crossing else ''),
                 '적용 가능' if plan.ok else f'⚠ {plan.problems[0] if plan.problems else "빔 없음"}{more}'),
                plan, None if plan.ok else theme.SELECTED)

    def _candidate_changed(self):
        chosen = self.table.selected()
        if chosen:
            self.plan = chosen[-1]
            self.start.setText(f'{self.plan.start:g}')
            self.end.setText(f'{self.plan.end:g}')
            self.text.setPlainText('\n\n'.join(plan_text(p) for p in chosen))
        self.refresh()

    def preview(self):
        """입력한 범위의 계획"""
        if self.plan is not None and self.table.selected():
            return
        self.plan = None
        self.text.clear()
        if self.start.text().strip() and self.end.text().strip():
            self.plan = self._busy(lambda: plan_station(
                self.document.runner, commands.number(self.start.text(), '시작 측점'),
                commands.number(self.end.text(), '끝 측점'), *self._rule_values()))
            if self.plan is None:
                return
            self.text.setPlainText(plan_text(self.plan))
        self.refresh()

    def plans(self):
        return self.table.selected() or ([self.plan] if self.plan is not None else [])

    def refresh(self):
        plans = self.plans()
        if not plans:
            self.result('범위를 넣거나 자동 찾기로 후보를 고르세요.', False)
            return self.message.show_text(self.message.text())
        bad = [p for p in plans if not p.ok]
        if bad:
            return self.result('\n'.join(f'{p.start:g}~{p.end:g}m: {p.problems[0] if p.problems else "빔 없음"}'
                                         for p in bad[:5]), False)
        return self.result(f'정거장 {len(plans)}곳을 추가할 수 있습니다.', True)

    def apply(self):
        plans = self.plans()
        later(lambda: commands.add_stations(self.document, plans))
