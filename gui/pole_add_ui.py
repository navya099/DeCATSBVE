import tkinter as tk
from tkinter import ttk

class PoleADDUI(tk.Toplevel):
    def __init__(self, defaults=None):
        """defaults: 기본값 {'pos', 'gauge', 'base_type', 'post_number'} (core.pole.pole_edit.suggest_new_pole)"""
        super().__init__()
        self.title("전주 추가")
        self.protocol("WM_DELETE_WINDOW", self.cancle)

        self.entry_post_number_var = tk.StringVar()
        self.entry_pos_var = tk.DoubleVar()
        self.entry_gauge_var = tk.DoubleVar()
        self.entry_section_var = tk.StringVar()
        self.entry_base_type_var = tk.StringVar()

        # 구간(에어조인트·에어섹션 등)은 여러 전주를 묶는 단위라 전주 하나에 지정하지 않음 → 구간 편집기 사용
        base_type_list = ['I', 'O', 'F']

        # event가 None일 수 있으므로 초기화 시점에는 바인딩하지 않음
        tk.Label(self, text="전주번호").grid(row=0, column=0, padx=5, pady=5)
        self.entry_post_number = ttk.Entry(self, width=10, textvariable=self.entry_post_number_var)
        self.entry_post_number.grid(row=0, column=1, padx=5, pady=5)

        tk.Label(self, text="측점").grid(row=1, column=0, padx=5, pady=5)
        self.entry_pos = ttk.Entry(self, width=10, textvariable=self.entry_pos_var)
        self.entry_pos.grid(row=1, column=1, padx=5, pady=5)

        tk.Label(self, text="건식게이지").grid(row=2, column=0, padx=5, pady=5)
        self.entry_gauge = ttk.Entry(self, width=10, textvariable=self.entry_gauge_var)
        self.entry_gauge.grid(row=2, column=1, padx=5, pady=5)

        tk.Label(self, text="구간").grid(row=4, column=0, padx=5, pady=5)
        tk.Label(self, text="일반개소 (구간은 '구간 편집'에서 지정)").grid(row=4, column=1, padx=5, pady=5, sticky="w")

        tk.Label(self, text="기본 타입").grid(row=5, column=0, padx=5, pady=5)
        self.entry_base_type = ttk.Combobox(self, width=10, values=base_type_list, textvariable=self.entry_base_type_var)
        self.entry_base_type.grid(row=5, column=1, padx=5, pady=5)

        for var, key in ((self.entry_post_number_var, 'post_number'), (self.entry_pos_var, 'pos'),
                         (self.entry_gauge_var, 'gauge'), (self.entry_base_type_var, 'base_type')):
            if defaults and defaults.get(key) is not None:
                var.set(defaults[key])
        tk.Label(self, text="기본값: 선택한 전주 뒤 가운데 측점, 그 자리 구조물 게이지·전주 방향, 앞 전주와 반대 타입",
                 foreground='gray').grid(row=7, column=0, columnspan=2, padx=5, pady=(0, 5), sticky='w')

        self.result = None   # 확인을 눌렀을 때만 입력값 (취소·창 닫기면 None)
        ttk.Button(self, text="확인", command=self.ok).grid(row=6, column=0, padx=5, pady=5)
        ttk.Button(self, text="취소", command=self.cancle).grid(row=6, column=1, padx=5, pady=5)


    def ok(self):
        try:
            self.result = self._values()
        except tk.TclError:   # 숫자 칸에 숫자가 아닌 값
            from tkinter import messagebox
            messagebox.showerror('전주 추가', '측점과 건식게이지는 숫자로 입력하세요.', parent=self)
            return
        self.destroy()

    def cancle(self):
        self.result = None
        self.destroy()

    def comfirm(self):
        """확인으로 닫았으면 입력값, 취소했으면 None"""
        return self.result

    def _values(self):
        return {
            "post_number": self.entry_post_number_var.get(),
            "pos": self.entry_pos_var.get(),
            "gauge": self.entry_gauge_var.get(),
            "section": None,
            "base_type": self.entry_base_type_var.get()
        }