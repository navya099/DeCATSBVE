"""줄바꿈 배치 프레임 — 폭이 모자라면 다음 줄로 넘긴다 (낮은 해상도에서 버튼·입력칸이 잘리지 않게)

    row = FlowFrame(parent)
    row.add(tk.Button(row, text='...'))          # 자식은 row 의 자식으로 만든다
    group = row.group()                         # 라벨 + 입력칸처럼 함께 넘길 묶음
"""
import tkinter as tk


class FlowFrame(tk.Frame):
    def __init__(self, master, padx=1, pady=1, **kw):
        super().__init__(master, **kw)
        self._items = []
        self._rows = []
        self._width = 0
        self._layout = None
        self._pad = (padx, pady)
        self.bind('<Configure>', self._on_configure)

    def add(self, widget):
        self._items.append(widget)
        self._relayout(self._width)
        return widget

    def group(self):
        """함께 줄을 넘길 묶음 프레임 (라벨 + 입력칸). 안에는 pack(side='left') 로 넣고 add 로 등록"""
        return tk.Frame(self, bg=self.cget('bg'))

    def _on_configure(self, event):
        if event.width != self._width:
            self._width = event.width
            self._relayout(event.width)

    def _relayout(self, width):
        padx, pady = self._pad
        limit = width if width > 1 else float('inf')
        layout, row, used = [], 0, 0
        for w in self._items:
            need = w.winfo_reqwidth() + 2 * padx
            if used and used + need > limit:
                row, used = row + 1, 0
            layout.append(row)
            used += need
        if layout == self._layout:
            return
        self._layout = layout
        count = (layout[-1] + 1) if layout else 0
        while len(self._rows) < count:
            frame = tk.Frame(self, bg=self.cget('bg'))
            self._rows.append(frame)
        for i, frame in enumerate(self._rows):
            if i < count:
                frame.pack(side='top', fill='x', anchor='w')
            else:
                frame.pack_forget()
        for w, r in zip(self._items, layout):
            w.pack_forget()
            w.pack(in_=self._rows[r], side='left', padx=padx, pady=pady)
            w.lift(self._rows[r])          # 줄 프레임이 나중에 만들어졌으면 위젯을 가린다
