"""구간 위치 지정 창 — 자동 배치 전에 에어조인트·에어섹션 위치(중앙 측점)를 넣는다

입력 해석·검사는 core.section_layout 에 있고 이 창은 목록 편집만 맡는다. 확인하면 on_ok(항목 목록)을 부른다
(메인 창이 runner.fixed_sections 로 넘김). 목록이 비면 지금처럼 1600m 배수마다 에어조인트.
"""
import tkinter as tk
from tkinter import ttk, messagebox

from core import section_layout
from core.section_edit import SECTION_KINDS

KINDS = [k for k in ('airjoint_2span', 'airjoint_2span_double_pole', 'airsection_single', 'airsection_double')
         if k in SECTION_KINDS]
MODE_TEXT = {'max': '측점별 최대 경간', 'span': '경간 지정', 'positions': '전주 측점 지정'}


def _num(value):
    return f'{value:g}' if isinstance(value, (int, float)) else ''


class SectionLayoutDialog(tk.Toplevel):
    def __init__(self, parent, entries, airjoint_type='single', on_ok=None):
        super().__init__(parent)
        self.title('구간 위치 지정 (자동 배치)')
        self.geometry('760x520')
        self.transient(parent)
        self.airjoint_type = airjoint_type
        self.on_ok = on_ok
        self.entries = [dict(e) for e in entries or []]

        ttk.Label(self, text='에어조인트·에어섹션을 실제 위치에 고정합니다. 측점 = 구간 중앙 (5개 구간은 3호주, '
                             '이중 에어섹션은 가운데 경간의 중점).\n목록이 비어 있으면 1600m 배수마다 에어조인트를 둡니다.',
                  foreground='#374151', justify='left').pack(fill='x', padx=10, pady=(10, 4))

        cols = (('kind', '종류', 220), ('pos', '중앙 측점(m)', 90), ('mode', '구간 안 경간', 120),
                ('span', '경간(m)', 70), ('positions', '전주 측점', 220))
        box = ttk.Frame(self)
        box.pack(fill='both', expand=True, padx=10)
        self.tree = ttk.Treeview(box, columns=[c[0] for c in cols], show='headings', height=10, selectmode='browse')
        for key, text, width in cols:
            self.tree.heading(key, text=text)
            self.tree.column(key, width=width, anchor='w' if key in ('kind', 'positions') else 'center')
        scroll = ttk.Scrollbar(box, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side='left', fill='both', expand=True)
        scroll.pack(side='left', fill='y')
        self.tree.bind('<<TreeviewSelect>>', lambda e: self._load_selected())

        form = ttk.LabelFrame(self, text='구간')
        form.pack(fill='x', padx=10, pady=6)
        self._kind_by_label = {SECTION_KINDS[k].label: k for k in KINDS}
        self.kind_var = tk.StringVar(value=SECTION_KINDS[section_layout.default_kind(airjoint_type)].label)
        self.pos_var, self.span_var, self.positions_var = tk.StringVar(), tk.StringVar(), tk.StringVar()
        ttk.Label(form, text='종류').grid(row=0, column=0, padx=6, pady=3, sticky='e')
        ttk.Combobox(form, textvariable=self.kind_var, values=list(self._kind_by_label), state='readonly',
                     width=34).grid(row=0, column=1, columnspan=3, padx=6, pady=3, sticky='w')
        ttk.Label(form, text='중앙 측점').grid(row=1, column=0, padx=6, pady=3, sticky='e')
        ttk.Entry(form, textvariable=self.pos_var, width=12).grid(row=1, column=1, padx=6, pady=3, sticky='w')
        ttk.Label(form, text='경간 (비우면 측점별 최대 경간)').grid(row=1, column=2, padx=6, pady=3, sticky='e')
        ttk.Entry(form, textvariable=self.span_var, width=8).grid(row=1, column=3, padx=6, pady=3, sticky='w')
        ttk.Label(form, text='전주 측점 전부 (쉼표로, 주면 중앙·경간 무시)').grid(row=2, column=0, columnspan=2, padx=6,
                                                                       pady=3, sticky='e')
        ttk.Entry(form, textvariable=self.positions_var, width=40).grid(row=2, column=2, columnspan=2, padx=6, pady=3,
                                                                       sticky='w')
        row = ttk.Frame(form)
        row.grid(row=3, column=0, columnspan=4, sticky='w', padx=6, pady=4)
        ttk.Button(row, text='추가', command=self.add).pack(side='left')
        self.btn_update = ttk.Button(row, text='선택 수정', command=self.update_selected)
        self.btn_update.pack(side='left', padx=4)
        self.btn_remove = ttk.Button(row, text='삭제', command=self.remove_selected)
        self.btn_remove.pack(side='left')
        ttk.Button(row, text='모두 지우기', command=self.clear).pack(side='left', padx=4)

        bottom = ttk.Frame(self)
        bottom.pack(fill='x', padx=10, pady=(0, 10))
        ttk.Button(bottom, text='취소', command=self.destroy).pack(side='right')
        ttk.Button(bottom, text='확인', command=self.ok).pack(side='right', padx=4)
        self.refresh()

    # ── 목록 ─────────────────────────────────────────
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for n, e in enumerate(self.entries):
            kind = e.get('kind') or section_layout.default_kind(self.airjoint_type)
            self.tree.insert('', 'end', iid=str(n), values=(
                SECTION_KINDS[kind].label, _num(e.get('pos')), MODE_TEXT[section_layout.entry_mode(e)],
                _num(e.get('span')), ', '.join(_num(v) for v in e.get('positions') or [])))
        state = ['!disabled'] if self.tree.selection() else ['disabled']
        self.btn_update.state(state)
        self.btn_remove.state(state)

    def _selected(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def _load_selected(self):
        n = self._selected()
        state = ['!disabled'] if n is not None else ['disabled']
        self.btn_update.state(state)
        self.btn_remove.state(state)
        if n is None:
            return
        e = self.entries[n]
        self.kind_var.set(SECTION_KINDS[e.get('kind') or section_layout.default_kind(self.airjoint_type)].label)
        self.pos_var.set(_num(e.get('pos')))
        self.span_var.set(_num(e.get('span')))
        self.positions_var.set(', '.join(_num(v) for v in e.get('positions') or []))

    def _form_entry(self):
        """입력칸 → 항목 (core.section_layout.normalize 로 검사). 틀리면 ValueError"""
        raw = {'kind': self._kind_by_label[self.kind_var.get()], 'pos': self.pos_var.get().strip() or None,
               'span': self.span_var.get().strip() or None,
               'positions': [v.strip() for v in self.positions_var.get().replace(' ', ',').split(',') if v.strip()]
               or None}
        return section_layout.normalize([raw], self.airjoint_type)[0]

    def _try(self, action):
        try:
            action()
        except ValueError as e:
            messagebox.showerror('구간 위치 지정', str(e).replace('구간 위치 1번째: ', ''), parent=self)
            return
        self.refresh()

    def add(self):
        self._try(lambda: self.entries.append(self._form_entry()))

    def update_selected(self):
        n = self._selected()
        if n is not None:
            self._try(lambda: self.entries.__setitem__(n, self._form_entry()))

    def remove_selected(self):
        n = self._selected()
        if n is not None:
            del self.entries[n]
            self.refresh()

    def clear(self):
        self.entries = []
        self.refresh()

    def ok(self):
        try:
            entries = section_layout.normalize(self.entries, self.airjoint_type)
        except ValueError as e:
            messagebox.showerror('구간 위치 지정', str(e), parent=self)
            return
        if self.on_ok:
            self.on_ok(entries)
        self.destroy()
