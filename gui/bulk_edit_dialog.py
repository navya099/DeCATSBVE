"""여러 전주 일괄 편집 창 — 테이블에서 고른 전주들에 같은 편집 (core/pole/bulk_edit.py).

할 수 없는 전주는 건너뛰고 이유를 미리 보여 준다. 적용 → 메인 편집기 commit_change (되돌리기 가능).
"""
import tkinter as tk
from tkinter import ttk, messagebox

from core.model_rebuilder import alignment_for
from core.pole import bulk_edit
from core.tracks import track_label


class BulkEditDialog(tk.Toplevel):
    def __init__(self, editor, poles):
        super().__init__(editor)
        self.editor = editor
        self.poles = list(poles)
        self.title('여러 전주 일괄 편집')
        self.geometry("560x420")
        self.transient(editor)
        tracks = sorted({p.track for p in self.poles}, key=str)
        first, last = min(self.poles, key=lambda p: p.pos), max(self.poles, key=lambda p: p.pos)
        ttk.Label(self, text=f'선택 전주 {len(self.poles)}개 ({", ".join(track_label(t) for t in tracks)}) '
                             f'{first.post_number} ~ {last.post_number}',
                  font=("맑은 고딕", 10, "bold")).pack(fill="x", padx=10, pady=(10, 6))

        form = ttk.Frame(self)
        form.pack(fill="x", padx=10)
        ttk.Label(form, text="편집").grid(row=0, column=0, sticky="w")
        self._ops = list(bulk_edit.OPS)
        self.op_var = tk.StringVar(value=bulk_edit.OPS[self._ops[0]])
        op_combo = ttk.Combobox(form, textvariable=self.op_var, values=[bulk_edit.OPS[k] for k in self._ops],
                                state="readonly", width=30)
        op_combo.grid(row=0, column=1, padx=4, sticky="w")
        op_combo.bind("<<ComboboxSelected>>", lambda e: self._op_changed())
        ttk.Label(form, text="값").grid(row=1, column=0, sticky="w", pady=4)
        self.value_var = tk.StringVar()
        self.value_combo = ttk.Combobox(form, textvariable=self.value_var, width=30)
        self.value_combo.grid(row=1, column=1, padx=4, sticky="w", pady=4)
        self.hint_var = tk.StringVar()
        ttk.Label(form, textvariable=self.hint_var, foreground="#6b7280").grid(row=1, column=2, sticky="w")
        self.value_var.trace_add('write', lambda *_: self.refresh())

        self.message = tk.Text(self, height=12, wrap="word", relief="flat", background=self.cget('background'))
        self.message.pack(fill="both", expand=True, padx=10, pady=6)
        buttons = ttk.Frame(self)
        buttons.pack(fill="x", padx=10, pady=(0, 10))
        ttk.Button(buttons, text="취소", command=self.destroy).pack(side="right")
        self.btn_apply = ttk.Button(buttons, text="적용", command=self.apply)
        self.btn_apply.pack(side="right", padx=4)
        self._op_changed()

    def op(self):
        return self._ops[[bulk_edit.OPS[k] for k in self._ops].index(self.op_var.get())]

    def set_op(self, op, value=''):
        self.op_var.set(bulk_edit.OPS[op])
        self._op_changed()
        self.value_var.set(value)

    def _op_changed(self):
        op = self.op()
        needs = op in bulk_edit.NEEDS_VALUE
        self.value_combo.state(['!disabled'] if needs else ['disabled'])
        values, hint = [], ''
        if op == 'gauge':
            values = sorted({f'{abs(p.gauge):g}' for p in self.poles})
            hint = '크기만 (좌/우는 그대로)'
        elif op == 'base_type':
            values = ['I', 'O', 'F']
        elif op == 'mast':
            values = sorted({p.mast.name for p in self.poles if p.mast is not None and p.mast.name})
            hint = '이름 또는 인덱스'
        elif op == 'foundation':
            values = sorted({p.mast.base.name for p in self.poles
                             if p.mast is not None and p.mast.base is not None and p.mast.base.name})
            hint = '이름 또는 인덱스'
        self.value_combo.configure(values=values)
        self.hint_var.set(hint)
        self.value_var.set(values[0] if needs and values else '')
        self.refresh()

    def _show(self, lines, ok):
        self.message.configure(state="normal")
        self.message.delete("1.0", "end")
        self.message.insert("end", '\n'.join(lines))
        self.message.configure(state="disabled", foreground="#374151" if ok else "#b91c1c")
        self.btn_apply.state(['!disabled'] if ok else ['disabled'])

    def refresh(self):
        op = self.op()
        try:
            targets, skipped = bulk_edit.check(self.editor.runner, self.poles, op,
                                               self.value_var.get() if op in bulk_edit.NEEDS_VALUE else None)
        except ValueError as e:
            return self._show([str(e)], False)
        lines = [f'적용 {len(targets)}개' + (f', 건너뜀 {len(skipped)}개' if skipped else '')]
        if op == 'flip':
            lines.append('방향을 뒤집으면 그 전주는 자동 구성으로 다시 만들어집니다 (직접 편집한 구성품은 사라짐).')
        if op == 'regenerate':
            lines.append('직접 편집한 구성품은 사라집니다.')
        lines += bulk_edit.skipped_text(bulk_edit.BulkResult(skipped=skipped))
        return self._show(lines, bool(targets))

    def apply(self):
        op = self.op()
        try:
            result = bulk_edit.apply(self.editor.runner, self.poles, op,
                                     self.value_var.get() if op in bulk_edit.NEEDS_VALUE else None, alignment_for)
        except ValueError as e:
            messagebox.showerror('일괄 편집', str(e), parent=self)
            return
        self.destroy()
        value = f' → {self.value_var.get()}' if op in bulk_edit.NEEDS_VALUE else ''
        self.editor.commit_change(f'일괄 편집: {bulk_edit.OPS[op]}{value} ({result.summary()})')
        lines = result.notices + bulk_edit.skipped_text(result)
        if lines:
            messagebox.showinfo('일괄 편집', f'{result.summary()}\n\n' + '\n'.join(lines))
