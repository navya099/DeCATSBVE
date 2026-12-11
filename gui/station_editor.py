"""정거장 편집기 — 정거장 범위 자동 판정·수동 추가·삭제, 브래킷 설치 규칙.
코어 함수(core/station/station_edit.py) → rebuild → MODEL_CHANGED"""
import tkinter as tk
from tkinter import messagebox, ttk

from core.model_rebuilder import alignment_for, rebuild
from core.station.bracket_rules import FEEDER_MODES, PAIRING_RULES, SINGLE_RULES, check_middle_spacing
from core.station.mast_zone import BEAM_MODES
from core.station.station_edit import (apply_station, detect_stations, plan_station, remove_station,
                                       set_station_rules, station_ranges)
from core.station.tunnel_portal import apply_tunnel_beams, remove_tunnel_beams, tunnel_beams
from event.events import MODEL_CHANGED


class StationEditor(tk.Toplevel):
    def __init__(self, runner, event=None):
        super().__init__()
        self.runner = runner
        self.event = event
        self.title('정거장 편집')
        self.geometry('980x800')
        self.candidates = []          # 자동 판정 후보 (StationPlan)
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

        # 자동 판정 (노선 전체, core.station.station_edit.detect_stations)
        auto = ttk.LabelFrame(self, text='자동 판정 (노선 전체 — 이어진 빔 측점을 한 정거장 후보로)')
        auto.pack(fill='x', padx=8, pady=(0, 6))
        row = ttk.Frame(auto)
        row.pack(fill='x')
        try:
            s = runner.dataprocessor.get_station_settings()
            default_min, default_gap = s['auto_min_positions'], s['auto_merge_gap']
        except Exception:  # noqa: BLE001 - 데이터셋 오류는 찾을 때 알린다
            default_min, default_gap = 3, 1
        self.min_positions_var = tk.StringVar(value=str(default_min))
        self.merge_gap_var = tk.StringVar(value=str(default_gap))
        ttk.Label(row, text='최소 빔 측점 수').pack(side='left', padx=4)
        ttk.Entry(row, textvariable=self.min_positions_var, width=5).pack(side='left')
        ttk.Label(row, text='사이에 낀 전주 합치기(개)').pack(side='left', padx=(12, 4))
        ttk.Entry(row, textvariable=self.merge_gap_var, width=5).pack(side='left')
        ttk.Button(row, text='자동 찾기', command=self.detect).pack(side='left', padx=8)
        ttk.Button(row, text='선택한 후보 추가 (선택 없으면 적용 가능한 후보 모두)',
                   command=self.add_candidates).pack(side='left')
        self.candidate_tree = ttk.Treeview(auto, columns=('범위', '빔 측점', '선로', '상태'), show='headings',
                                           height=6, selectmode='extended')
        for col, width in (('범위', 180), ('빔 측점', 60), ('선로', 260), ('상태', 420)):
            self.candidate_tree.heading(col, text=col)
            self.candidate_tree.column(col, width=width, anchor='w' if col == '상태' else 'center')
        self.candidate_tree.pack(fill='x', pady=4)
        self.candidate_tree.bind('<Double-1>', self.on_candidate_open)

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
        # 정거장별 중간 기둥 간격 (빈칸 = 데이터셋 station.middle_pole_min_spacing) — 이웃 선로 간격이 이 값 이상이면 중간 기둥
        self.middle_spacing_var = tk.StringVar(value='')
        ttk.Label(rules, text='중간 기둥 간격(m, 빈칸=기본)').pack(side='left', padx=(12, 4))
        ttk.Entry(rules, textvariable=self.middle_spacing_var, width=6).pack(side='left')
        # 빔 범위 (추가할 때만 — 바꾸려면 정거장을 지우고 다시 추가): 기본값 = 데이터셋 station.beams_at_turnouts_only
        self.beams_var = tk.StringVar(value='기본값')
        ttk.Label(rules, text='빔 범위').pack(side='left', padx=(12, 4))
        ttk.Combobox(rules, textvariable=self.beams_var, values=['기본값', *BEAM_MODES.values()],
                     state='readonly', width=14).pack(side='left')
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

        tunnel = ttk.LabelFrame(self, text='터널 갱구 빔 (진입·진출구 바로 앞 전주 1개 — 정거장 빔과 같은 형식)')
        tunnel.pack(fill='x', padx=8, pady=(0, 6))
        ttk.Button(tunnel, text='갱구 빔 설치', command=self.add_tunnel_beams).pack(side='left', padx=4, pady=4)
        ttk.Button(tunnel, text='갱구 빔 모두 해제', command=self.remove_tunnel_beams).pack(side='left', padx=4)
        self.tunnel_var = tk.StringVar()
        ttk.Label(tunnel, textvariable=self.tunnel_var).pack(side='left', padx=8)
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
        positions = sorted(p for rng in tunnel_beams(self.runner) for p in rng.positions)
        self.tunnel_var.set(f"설치 {len(positions)}개" + (f": {', '.join(f'{p:g}m' for p in positions[:12])}"
                                                         + (' …' if len(positions) > 12 else '') if positions else ''))

    def on_model_changed(self):
        if self.winfo_exists():
            self.refresh()

    def _range(self):
        try:
            return float(self.start_var.get()), float(self.end_var.get())
        except ValueError:
            raise ValueError('시작·끝 측점을 숫자로 입력하세요.')

    def _rules(self):
        """콤보·입력 → (pairing, single, feeder, middle_spacing, beams). 중간 기둥 간격이 숫자가 아니면 ValueError"""
        pairing = next(k for k, v in PAIRING_RULES.items() if v == self.pairing_var.get())
        single = next(k for k, v in SINGLE_RULES.items() if v == self.single_var.get())
        feeder = next(k for k, v in FEEDER_MODES.items() if v == self.feeder_var.get())
        beams = next((k for k, v in BEAM_MODES.items() if v == self.beams_var.get()), '')
        return pairing, single, feeder, check_middle_spacing(self.middle_spacing_var.get().strip() or 0), beams

    def _plan(self):
        start, end = self._range()
        return plan_station(self.runner, start, end, *self._rules())

    def show_plan(self, plan):
        self.preview_text.delete('1.0', 'end')
        lines = [f'빔 측점 {len(plan.positions)}개' + (f' ({plan.positions[0]}~{plan.positions[-1]}m)'
                                                     if plan.positions else '')
                 + (f', 건넘선 {len(plan.crossovers)}개' if getattr(plan, 'crossovers', None) else '')]
        for pos in getattr(plan, 'beam_positions', plan.positions):
            rails = ', '.join(f'{k}({x:+.2f})' for k, x in sorted(plan.rails[pos].items(), key=lambda kv: kv[1]))
            lines.append(f'  {pos}m  레일 {rails}')
            if plan.mounts.get(pos):
                lines.append(f'          브래킷 {plan.mounts[pos]}')
        for c in getattr(plan, 'crossovers', []):
            lines.append(f'  {c.label}')
        for pos, tol, group in getattr(plan, 'turnout_beams', []):
            lines.append(f'  분기주축 빔 {pos:g}m: ' + ', '.join(t.label for t in group))
        if getattr(plan, 'crossover_beams', None):
            lines.append(f'  건넘선 한가운데 새 빔: {", ".join(f"{p:g}m" for p in plan.crossover_beams)} '
                         '(가까운 전주를 옮기거나 새로 세움)')
        lines += [f'↔ 정거장 밖으로 옮김: {m}' for m in getattr(plan, 'moves', [])]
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
        try:
            rng = apply_station(self.runner, plan, alignment_for)
        except ValueError as e:
            rebuild(self.runner)
            messagebox.showerror('정거장 추가', str(e), parent=self)
            return
        moved = f', 구간 이동 {len(rng.moved)}개' if rng.moved else ''
        self._commit(f'{rng.label} 추가: 빔 측점 {len(rng.positions)}개{moved}')

    def apply_rules(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo('브래킷 설치 규칙', '규칙을 적용할 정거장을 선택하세요.', parent=self)
            return
        try:
            pairing, single, feeder, middle_spacing, _ = self._rules()     # 빔 범위는 추가할 때만
        except ValueError as e:
            messagebox.showerror('브래킷 설치 규칙', str(e), parent=self)
            return
        rng, notes = set_station_rules(self.runner, selected[0], pairing, single, alignment_for, feeder,
                                       middle_spacing)
        self.preview_text.delete('1.0', 'end')
        self.preview_text.insert('1.0', '\n'.join(f'ℹ {m}' for m in notes))
        self._commit(f'{rng.label} 브래킷 규칙: {rng.rules_label}')

    def detect(self):
        try:
            min_positions, merge_gap = int(self.min_positions_var.get()), int(self.merge_gap_var.get())
            found = detect_stations(self.runner, min_positions, merge_gap, *self._rules())
        except ValueError as e:
            messagebox.showerror('자동 판정', str(e), parent=self)
            return
        self.candidates = found.plans
        self.candidate_tree.delete(*self.candidate_tree.get_children())
        for i, plan in enumerate(found.plans):
            rails = sorted({k for v in plan.rails.values() for k in v})
            state = '적용 가능' if plan.ok else f'⚠ {plan.problems[0]}' + (
                f' 외 {len(plan.problems) - 1}건' if len(plan.problems) > 1 else '')
            crossing = sorted({c.rail for c in plan.crossovers})
            tracks = ', '.join(map(str, rails)) + (f' / 건넘선 {", ".join(map(str, crossing))}' if crossing else '')
            self.candidate_tree.insert('', 'end', iid=str(i), values=(
                f'{plan.start:g}~{plan.end:g}m', len(plan.beam_positions), tracks, state))
        ok = sum(p.ok for p in found.plans)
        short = ', '.join(f'{a:g}~{b:g}m({n})' for a, b, n in found.short)
        self.message_var.set(f'후보 {len(found.plans)}개 (적용 가능 {ok}개)'
                             + (f' — 빔 측점 {found.min_positions}개 미만이라 뺀 묶음: {short}' if short else ''))

    def on_candidate_open(self, _event=None):
        """후보 두 번 클릭 → 범위 입력란에 넣고 미리보기 (수동으로 고쳐 추가할 수 있게)"""
        selected = self.candidate_tree.selection()
        if not selected:
            return
        plan = self.candidates[int(selected[0])]
        self.start_var.set(f'{plan.start:g}')
        self.end_var.set(f'{plan.end:g}')
        self.show_plan(plan)

    def add_candidates(self):
        selected = [self.candidates[int(i)] for i in self.candidate_tree.selection()]
        plans = selected or [p for p in self.candidates if p.ok]
        if not plans:
            messagebox.showinfo('자동 판정', '추가할 후보가 없습니다. 먼저 자동 찾기를 하세요.', parent=self)
            return
        bad = [p for p in plans if not p.ok]
        if bad:
            messagebox.showerror('자동 판정', '적용할 수 없는 후보가 있습니다:\n' + '\n'.join(
                f'{p.start:g}~{p.end:g}m: {p.problems[0]}' for p in bad[:10]), parent=self)
            return
        added, moved, errors = 0, 0, []
        for plan in plans:
            try:
                rng = apply_station(self.runner, plan, alignment_for)
            except ValueError as e:
                errors.append(f'{plan.start:g}~{plan.end:g}m: {e}')
                continue
            added += 1
            moved += len(rng.moved)
        self.candidates = []
        self.candidate_tree.delete(*self.candidate_tree.get_children())
        self._commit(f'자동 판정 정거장 {added}개 추가' + (f', 구간 이동 {moved}개' if moved else ''))
        if errors:
            messagebox.showerror('자동 판정', '추가하지 못한 후보:\n' + '\n'.join(errors[:10]), parent=self)

    def remove(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo('정거장 삭제', '삭제할 정거장을 선택하세요.', parent=self)
            return
        rng = remove_station(self.runner, selected[0], alignment_for)
        self._commit(f'{rng.label} 삭제')

    def add_tunnel_beams(self):
        try:
            added, notes = apply_tunnel_beams(self.runner, alignment_for)
        except ValueError as e:
            messagebox.showerror('터널 갱구 빔', str(e), parent=self)
            return
        for note in notes:
            self.runner.log(f'⚠️ {note}')
        self._commit(f'터널 갱구 빔 {len(added)}개 설치' + (f' (알림 {len(notes)}개 — 로그)' if notes else ''))
        if notes:
            messagebox.showinfo('터널 갱구 빔', '\n'.join(notes[:15]), parent=self)

    def remove_tunnel_beams(self):
        removed = remove_tunnel_beams(self.runner, alignment_for)
        self._commit(f'터널 갱구 빔 {removed}개 해제')

    def _commit(self, message):
        rebuild(self.runner)
        self.runner.log(message)
        self.message_var.set(message)
        if self.event:
            self.event.emit(MODEL_CHANGED)
        else:
            self.refresh()
