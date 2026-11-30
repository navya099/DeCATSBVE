"""정거장 편집기 — 정거장 범위(수동) 추가·삭제, 브래킷 설치 규칙.
코어 함수(core/station/station_edit.py) → rebuild → MODEL_CHANGED"""
import tkinter as tk
from tkinter import messagebox, ttk

from core.model_rebuilder import alignment_for, rebuild
from core.station.bracket_rules import FEEDER_MODES, PAIRING_RULES, SINGLE_RULES
from core.station.station_edit import (apply_station, plan_station, remove_station, set_station_rules,
                                       station_ranges)
from event.events import MODEL_CHANGED


class StationEditor(tk.Toplevel):
    def __init__(self, runner, event=None):
        super().__init__()
        self.runner = runner
        self.event = event
        self.title('정거장 편집')
        self.geometry('980x580')
        if self.event:
            self.event.bind(MODEL_CHANGED, self.on_model_changed)

        form = ttk.LabelFrame(self, text='정거장 범위 추가 (범위 안 본선 전주 측점에서 선로가 2개 이상이면 빔)')
        form.pack(fill='x', padx=8, pady=6)
        self.start_var = tk.StringVar()
        self.end_var = tk.StringVar()
        ttk.Label(form, text='시작 측점').pack(side='left', padx=4)
        ttk.Entry(form, textvariable=self.start_var, width=10).pack(side='left')
        ttk.Label(form, text='끝 측점').pack(side='left', padx=4)
        ttk.Entry(form, textvariable=self.end_var, width=10).pack(side='left')
        ttk.Button(form, text='미리보기', command=self.preview).pack(side='left', padx=6)
        ttk.Button(form, text='추가', command=self.add).pack(side='left')

        # 브래킷 설치 규칙 (현장마다 달라 옵션 — core/station/bracket_rules.py). 기본값은 데이터셋
        rules = ttk.LabelFrame(self, text='브래킷 설치 규칙 (추가할 때 적용, 선택한 정거장에 다시 적용 가능)')
        rules.pack(fill='x', padx=8, pady=(0, 6))
        try:
            settings = runner.dataprocessor.get_station_settings()
            default_pairing, default_single = settings['bracket_pairing'], settings['single_track_support']
            default_feeder = settings['feeder']['mode']
        except Exception:  # noqa: BLE001 - 데이터셋 오류는 적용할 때 알린다
            default_pairing, default_single, default_feeder = 'nearest', 'hanger', 'single'
        self.pairing_var = tk.StringVar(value=PAIRING_RULES[default_pairing])
        self.single_var = tk.StringVar(value=SINGLE_RULES[default_single])
        self.feeder_var = tk.StringVar(value=FEEDER_MODES[default_feeder])
        ttk.Label(rules, text='하수강 짝짓기').pack(side='left', padx=4)
        ttk.Combobox(rules, textvariable=self.pairing_var, values=list(PAIRING_RULES.values()),
                     state='readonly', width=22).pack(side='left')
        ttk.Label(rules, text='짝이 남는 선로').pack(side='left', padx=(12, 4))
        ttk.Combobox(rules, textvariable=self.single_var, values=list(SINGLE_RULES.values()),
                     state='readonly', width=16).pack(side='left')
        ttk.Label(rules, text='급전선 전주대용물').pack(side='left', padx=(12, 4))
        ttk.Combobox(rules, textvariable=self.feeder_var, values=list(FEEDER_MODES.values()),
                     state='readonly', width=18).pack(side='left')
        ttk.Button(rules, text='선택한 정거장에 적용', command=self.apply_rules).pack(side='left', padx=8)

        self.preview_text = tk.Text(self, height=12, wrap='none')
        self.preview_text.pack(fill='both', expand=True, padx=8)

        box = ttk.LabelFrame(self, text='정거장 범위')
        box.pack(fill='both', expand=True, padx=8, pady=6)
        self.tree = ttk.Treeview(box, columns=('범위', '빔 측점', '첫 빔', '마지막 빔', '브래킷 규칙'),
                                 show='headings', height=5)
        for col, width in (('범위', 180), ('빔 측점', 60), ('첫 빔', 80), ('마지막 빔', 80), ('브래킷 규칙', 400)):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=width, anchor='center')
        self.tree.pack(fill='both', expand=True)
        ttk.Button(box, text='선택한 정거장 삭제', command=self.remove).pack(anchor='w', pady=4)
        self.message_var = tk.StringVar()
        ttk.Label(self, textvariable=self.message_var, foreground='blue').pack(anchor='w', padx=8, pady=(0, 6))
        self.refresh()

    # ── 화면 ─────────────────────────────────────
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for rng in station_ranges(self.runner):
            first = rng.positions[0] if rng.positions else ''
            last = rng.positions[-1] if rng.positions else ''
            self.tree.insert('', 'end', iid=rng.uid, values=(rng.label, len(rng.positions), first, last,
                                                             rng.rules_label))

    def on_model_changed(self):
        if self.winfo_exists():
            self.refresh()

    def _range(self):
        try:
            return float(self.start_var.get()), float(self.end_var.get())
        except ValueError:
            raise ValueError('시작·끝 측점을 숫자로 입력하세요.')

    def _rules(self):
        """콤보 선택 → (pairing, single) 키"""
        pairing = next(k for k, v in PAIRING_RULES.items() if v == self.pairing_var.get())
        single = next(k for k, v in SINGLE_RULES.items() if v == self.single_var.get())
        feeder = next(k for k, v in FEEDER_MODES.items() if v == self.feeder_var.get())
        return pairing, single, feeder

    def _plan(self):
        start, end = self._range()
        return plan_station(self.runner, start, end, *self._rules())

    def show_plan(self, plan):
        self.preview_text.delete('1.0', 'end')
        lines = [f'빔 측점 {len(plan.positions)}개' + (f' ({plan.positions[0]}~{plan.positions[-1]}m)'
                                                     if plan.positions else '')]
        for pos in plan.positions:
            rails = ', '.join(f'{k}({x:+.2f})' for k, x in sorted(plan.rails[pos].items(), key=lambda kv: kv[1]))
            lines.append(f'  {pos}m  레일 {rails}')
            if plan.mounts.get(pos):
                lines.append(f'          브래킷 {plan.mounts[pos]}')
        lines += [f'⚠ {m}' for m in plan.problems]
        lines += [f'ℹ {m}' for m in plan.notes]
        self.preview_text.insert('1.0', '\n'.join(lines))

    # ── 동작 ─────────────────────────────────────
    def preview(self):
        try:
            self.show_plan(self._plan())
        except ValueError as e:
            messagebox.showerror('정거장', str(e), parent=self)

    def add(self):
        try:
            plan = self._plan()
        except ValueError as e:
            messagebox.showerror('정거장 추가', str(e), parent=self)
            return
        self.show_plan(plan)
        if not plan.ok:
            messagebox.showerror('정거장 추가', '\n'.join(plan.problems), parent=self)
            return
        rng = apply_station(self.runner, plan, alignment_for)
        self._commit(f'{rng.label} 추가: 빔 측점 {len(rng.positions)}개')

    def apply_rules(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo('브래킷 설치 규칙', '규칙을 적용할 정거장을 선택하세요.', parent=self)
            return
        pairing, single, feeder = self._rules()
        rng, notes = set_station_rules(self.runner, selected[0], pairing, single, alignment_for, feeder)
        self.preview_text.delete('1.0', 'end')
        self.preview_text.insert('1.0', '\n'.join(f'ℹ {m}' for m in notes))
        self._commit(f'{rng.label} 브래킷 규칙: {rng.rules_label}')

    def remove(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo('정거장 삭제', '삭제할 정거장을 선택하세요.', parent=self)
            return
        rng = remove_station(self.runner, selected[0], alignment_for)
        self._commit(f'{rng.label} 삭제')

    def _commit(self, message):
        rebuild(self.runner)
        self.runner.log(message)
        self.message_var.set(message)
        if self.event:
            self.event.emit(MODEL_CHANGED)
        else:
            self.refresh()
