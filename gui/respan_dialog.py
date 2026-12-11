"""경간 재배치 창 — 고정 전주 두 개 사이의 일반 전주를 최대 경간으로 채우거나 정한 수로 고르게 다시 나눈다.

미리보기(pole_edit.plan_respan)를 바로 보여 주고, 적용은 pole_edit.respan → 메인 편집기 commit_change.
"""
import tkinter as tk
from tkinter import ttk, messagebox

from core.model_rebuilder import alignment_for
from core.pole import pole_edit
from core.tracks import track_label


class RespanDialog(tk.Toplevel):
    def __init__(self, editor, track, start, end):
        super().__init__(editor)
        self.editor, self.track = editor, track
        self.title(f'경간 재배치 — {track_label(track)}')
        self.geometry("620x480")
        self.transient(editor)
        self.plan = None
        poles = editor.runner.poledata.get(track, [])
        self._poles = list(poles)
        self._labels = [f'{p.post_number} ({p.pos:g}m{", " + p.section if p.section else ""})' for p in poles]

        top = ttk.Frame(self)
        top.pack(fill="x", padx=10, pady=(10, 4))
        ttk.Label(top, text="시작 전주").grid(row=0, column=0, sticky="w")
        self.start_var = tk.StringVar(value=self._label(start))
        self.start_combo = ttk.Combobox(top, textvariable=self.start_var, values=self._labels, state="readonly", width=30)
        self.start_combo.grid(row=0, column=1, padx=4, sticky="w")
        ttk.Label(top, text="끝 전주").grid(row=1, column=0, sticky="w")
        self.end_var = tk.StringVar(value=self._label(end))
        self.end_combo = ttk.Combobox(top, textvariable=self.end_var, values=self._labels, state="readonly", width=30)
        self.end_combo.grid(row=1, column=1, padx=4, sticky="w")
        for combo in (self.start_combo, self.end_combo):
            combo.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        ttk.Label(top, text="두 전주는 그대로 두고 사이의 일반 전주만 다시 나눕니다.",
                  foreground="#6b7280").grid(row=0, column=2, rowspan=2, padx=8, sticky="w")

        mode = ttk.Frame(self)
        mode.pack(fill="x", padx=10, pady=4)
        self.mode_var = tk.StringVar(value=pole_edit.RESPAN_MAX)
        ttk.Radiobutton(mode, text="최대 경간으로 채움", value=pole_edit.RESPAN_MAX, variable=self.mode_var,
                        command=self.refresh).pack(side="left")
        ttk.Radiobutton(mode, text="사이 전주 수로 고르게", value=pole_edit.RESPAN_COUNT, variable=self.mode_var,
                        command=self.refresh).pack(side="left", padx=(12, 4))
        self.count_var = tk.StringVar()
        self.count_entry = ttk.Spinbox(mode, from_=0, to=999, textvariable=self.count_var, width=6,
                                       command=self.refresh)
        self.count_entry.pack(side="left")
        ttk.Label(mode, text="개").pack(side="left")
        self.count_var.trace_add('write', lambda *_: self.refresh())

        columns = ("구분", "전주번호", "현재 측점", "새 측점", "앞 경간")
        self.tree = ttk.Treeview(self, columns=columns, show="headings", height=12)
        for col in columns:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=100, anchor="center")
        self.tree.pack(fill="both", expand=True, padx=10)

        self.message_var = tk.StringVar()
        self.message_label = ttk.Label(self, textvariable=self.message_var, wraplength=590, justify="left")
        self.message_label.pack(fill="x", padx=10, pady=4)
        buttons = ttk.Frame(self)
        buttons.pack(fill="x", padx=10, pady=(0, 10))
        ttk.Button(buttons, text="취소", command=self.destroy).pack(side="right")
        self.btn_apply = ttk.Button(buttons, text="적용", command=self.apply)
        self.btn_apply.pack(side="right", padx=4)
        self.count_var.set(str(max(0, self._poles.index(end) - self._poles.index(start) - 1)))
        self.refresh()

    def _label(self, pole):
        return self._labels[next(i for i, p in enumerate(self._poles) if p is pole)]

    def _pole(self, var):
        return self._poles[self._labels.index(var.get())]

    def refresh(self):
        mode = self.mode_var.get()
        self.count_entry.state(['!disabled'] if mode == pole_edit.RESPAN_COUNT else ['disabled'])
        for row in self.tree.get_children():
            self.tree.delete(row)
        self.plan = None
        try:
            count = int(self.count_var.get()) if mode == pole_edit.RESPAN_COUNT else None
        except ValueError:
            return self._show(['사이 전주 수는 정수로 입력하세요.'], [])
        try:
            plan = pole_edit.plan_respan(self.editor.runner, self._pole(self.start_var), self._pole(self.end_var),
                                         mode, count)
        except ValueError as e:
            return self._show([str(e)], [])
        self.plan = plan
        spans = plan.spans
        self.tree.insert("", "end", values=("시작 (고정)", plan.start.post_number, f'{plan.start.pos:g}', '', ''))
        for k, pos in enumerate(plan.positions):
            old = plan.old[k] if k < len(plan.old) else None
            kind = '추가' if old is None else ('그대로' if old.pos == pos else '이동')
            self.tree.insert("", "end", values=(kind, old.post_number if old is not None else '(새 전주)',
                                                f'{old.pos:g}' if old is not None else '', f'{pos:g}', f'{spans[k]:g}m'))
        for p in plan.removed:
            self.tree.insert("", "end", values=("삭제", p.post_number, f'{p.pos:g}', '', ''))
        self.tree.insert("", "end", values=("끝 (고정)", plan.end.post_number, f'{plan.end.pos:g}',
                                            f'{plan.end.pos:g}', f'{spans[-1]:g}m'))
        return self._show(plan.problems, plan.notices)

    def _show(self, problems, notices):
        plan = self.plan
        if problems:
            text = '\n'.join(problems)
        elif plan is not None and [p.pos for p in plan.old] == plan.positions:
            problems, text = ['변경 없음'], '지금 배치와 같습니다.'
        else:
            text = '\n'.join([f'사이 전주 {len(plan.old)} → {len(plan.positions)}개 '
                              f'(추가 {plan.added}, 삭제 {len(plan.removed)})', *notices])
        self.message_var.set(text)
        self.message_label.configure(foreground="#b91c1c" if problems else "#374151")
        self.btn_apply.state(['disabled'] if problems else ['!disabled'])

    def apply(self):
        if self.plan is None or not self.plan.ok:
            return
        plan = self.plan
        try:
            notices = pole_edit.respan(self.editor.runner, plan, alignment_for(self.editor.runner, self.track))
        except ValueError as e:
            messagebox.showerror('경간 재배치 불가', str(e), parent=self)
            return
        self.destroy()
        self.editor.commit_change(f'경간 재배치 {plan.start.post_number}~{plan.end.post_number}: '
                                  f'사이 전주 {len(plan.old)} → {len(plan.positions)}개')
        if notices:
            messagebox.showinfo('경간 재배치', '\n'.join(notices))
