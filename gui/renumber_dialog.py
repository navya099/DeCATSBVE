"""전주번호 정리 창 — 트랙 전주번호를 측점 순서대로 자동 배치 규칙({km}-{순번}D/U)으로 다시 매긴다.

미리보기(pole_edit.plan_renumber)에서 바뀌는 전주만 보여 주고, 적용은 pole_edit.renumber → 메인 편집기 commit_change.
"""
import tkinter as tk
from tkinter import ttk

from core.pole import pole_edit
from core.tracks import sort_tracks, track_label


class RenumberDialog(tk.Toplevel):
    def __init__(self, editor, tracks=None):
        super().__init__(editor)
        self.editor = editor
        self.title('전주번호 정리')
        self.geometry("560x480")
        self.transient(editor)
        runner = editor.runner
        available = sort_tracks([t for t, ps in runner.poledata.items() if ps])
        chosen = set(tracks or available)

        ttk.Label(self, text='측점 순서대로 {km}-{km 안 순번}{D 좌측 / U 우측} (자동 배치와 같은 규칙). '
                             '다선 선로는 같은 측점 본선 번호-레일 번호.',
                  wraplength=530, justify="left").pack(fill="x", padx=10, pady=(10, 4))
        row = ttk.Frame(self)
        row.pack(fill="x", padx=10)
        self.track_vars = {}
        for track in available:
            var = tk.BooleanVar(value=track in chosen)
            ttk.Checkbutton(row, text=track_label(track), variable=var, command=self.refresh).pack(side="left", padx=(0, 8))
            self.track_vars[track] = var

        columns = ("트랙", "측점", "지금 번호", "새 번호")
        self.tree = ttk.Treeview(self, columns=columns, show="headings", height=14)
        for col in columns:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=120, anchor="center")
        self.tree.pack(fill="both", expand=True, padx=10, pady=6)
        self.message_var = tk.StringVar()
        ttk.Label(self, textvariable=self.message_var, wraplength=530, justify="left").pack(fill="x", padx=10)
        buttons = ttk.Frame(self)
        buttons.pack(fill="x", padx=10, pady=10)
        ttk.Button(buttons, text="취소", command=self.destroy).pack(side="right")
        self.btn_apply = ttk.Button(buttons, text="적용", command=self.apply)
        self.btn_apply.pack(side="right", padx=4)
        self.refresh()

    def tracks(self):
        return [t for t, var in self.track_vars.items() if var.get()]

    def refresh(self):
        for row in self.tree.get_children():
            self.tree.delete(row)
        plan = pole_edit.plan_renumber(self.editor.runner, self.tracks())
        total = 0
        for track, changes in plan.items():
            for pole, old, new in changes:
                self.tree.insert("", "end", values=(track_label(track), f'{pole.pos:g}', old, new))
            total += len(changes)
        notes = [f'바뀌는 전주 {total}개' if total else '바꿀 전주번호가 없습니다.']
        others = [t for t in self.track_vars if t not in ('main', 'sub')]
        if self.track_vars.get('main') is not None and self.track_vars['main'].get() \
                and any(not self.track_vars[t].get() for t in others):
            notes.append('다선 선로 번호는 본선 번호를 따르므로 같이 정리하는 것이 좋습니다.')
        self.message_var.set('\n'.join(notes))
        self.btn_apply.state(['!disabled'] if total else ['disabled'])

    def apply(self):
        tracks = self.tracks()
        count = pole_edit.renumber(self.editor.runner, tracks)
        self.destroy()
        if count:
            self.editor.commit_change(f'전주번호 정리 ({", ".join(track_label(t) for t in tracks)}): {count}개')
