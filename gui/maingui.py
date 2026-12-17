"""
AutoPOLE - 전차선로 설계시스템 개선된 메인 UI
원본 코드의 로직은 그대로 유지하면서 UI/UX를 대폭 개선합니다.
"""

import os
import tkinter as tk
from tkinter import ttk, messagebox
from tkinter.filedialog import asksaveasfilename, askdirectory, askopenfilename

import pandas as pd

# ──────────────────────────────────────────────
#  아래 import들은 원본 프로젝트 구조에 맞게 유지
# ──────────────────────────────────────────────
from bve.bvecsv import BVECSV
from core.history import EditHistory, take_label
from core.manual_pole_runner import ManualRunner
from core.runner import AutoRunner
from core.tracks import csv_file_names, rail_index, track_keys, track_label
from dataset.dataset_getter import DatasetGetter
from dataset.dataset_manager import load_dataset
from event.event_controller import EventController
from event.events import MODEL_CHANGED
from core.model_rebuilder import normalize
from file_io.filemanager import write_to_file, save_runner, load_runner
from core.dataset_edit import DatasetDocument
from gui.dataset_gui import DatasetEditor
from gui.maineditor import AutoPoleEditor
from gui.pole_plotter import PlotPoleMap
from xref_module.index_libmgr import IndexLibrary


# ══════════════════════════════════════════════
#  색상 팔레트 & 스타일 상수
# ══════════════════════════════════════════════
PALETTE = {
    "bg":         "#0f1117",   # 최외곽 배경 (거의 검정)
    "surface":    "#1a1d27",   # 패널 배경
    "surface2":   "#22263a",   # 카드 / 프레임
    "border":     "#2e3347",   # 테두리
    "accent":     "#3b82f6",   # 파랑 강조
    "accent2":    "#60a5fa",   # 밝은 파랑
    "success":    "#22c55e",   # 초록
    "warning":    "#f59e0b",   # 주황
    "danger":     "#ef4444",   # 빨강
    "text":       "#e2e8f0",   # 기본 텍스트
    "text_dim":   "#64748b",   # 흐린 텍스트
    "text_label": "#94a3b8",   # 라벨 텍스트
    "log_bg":     "#0a0d13",   # 로그 배경
    "log_fg":     "#4ade80",   # 로그 텍스트 (터미널 녹색)
}

FONT_MONO  = ("Consolas", 9)
FONT_LABEL = ("맑은 고딕", 9)
FONT_BOLD  = ("맑은 고딕", 9, "bold")
FONT_TITLE = ("맑은 고딕", 11, "bold")
FONT_SMALL = ("맑은 고딕", 8)


# ══════════════════════════════════════════════
#  공통 위젯 헬퍼
# ══════════════════════════════════════════════

def styled_frame(parent, **kw):
    kw.setdefault("bg", PALETTE["surface"])
    kw.setdefault("bd", 0)
    return tk.Frame(parent, **kw)


def section_label(parent, text):
    """섹션 구분 헤더 레이블"""
    f = tk.Frame(parent, bg=PALETTE["surface"])
    tk.Label(
        f, text=text, font=FONT_BOLD,
        fg=PALETTE["accent2"], bg=PALETTE["surface"],
        padx=4, pady=2
    ).pack(side="left")
    tk.Frame(f, bg=PALETTE["border"], height=1).pack(
        side="left", fill="x", expand=True, padx=(6, 0)
    )
    return f


def show_errors(title, header, errors, limit=15):
    """오류 목록 경고창 (많으면 앞 limit 개 + 나머지 개수, 전체는 로그에)"""
    lines = list(errors[:limit])
    if len(errors) > limit:
        lines.append(f'… 외 {len(errors) - limit}건 (전체는 로그 참고)')
    messagebox.showwarning(title, header + '\n\n' + '\n'.join(lines))


def make_entry(parent, label_text, variable, width=9):
    """라벨 + Entry 쌍"""
    f = tk.Frame(parent, bg=PALETTE["surface2"])
    tk.Label(
        f, text=label_text, font=FONT_LABEL,
        fg=PALETTE["text_label"], bg=PALETTE["surface2"],
        padx=4
    ).pack(side="top", anchor="w")
    e = tk.Entry(
        f, textvariable=variable, width=width,
        font=FONT_MONO,
        fg=PALETTE["text"], bg=PALETTE["bg"],
        insertbackground=PALETTE["accent"],
        relief="flat", bd=0,
        highlightthickness=1,
        highlightbackground=PALETTE["border"],
        highlightcolor=PALETTE["accent"],
    )
    e.pack(side="top", fill="x", padx=4, pady=(0, 4))
    return f


def make_button(parent, text, command, style="normal", **kw):
    """스타일드 버튼"""
    color_map = {
        "normal":  (PALETTE["surface2"],  PALETTE["text"],    PALETTE["border"]),
        "primary": (PALETTE["accent"],    "#ffffff",          PALETTE["accent"]),
        "success": (PALETTE["success"],   "#ffffff",          PALETTE["success"]),
        "danger":  (PALETTE["danger"],    "#ffffff",          PALETTE["danger"]),
        "warning": (PALETTE["warning"],   "#000000",          PALETTE["warning"]),
    }
    bg, fg, hl = color_map.get(style, color_map["normal"])
    btn = tk.Button(
        parent, text=text, command=command,
        font=FONT_LABEL, fg=fg, bg=bg,
        activeforeground=fg,
        activebackground=PALETTE["accent2"] if style == "primary" else bg,
        relief="flat", bd=0, cursor="hand2",
        padx=10, pady=5,
        highlightthickness=1,
        highlightbackground=hl,
        **kw
    )
    # 호버 효과
    def on_enter(e, b=btn, c=PALETTE["accent2"] if style == "primary" else PALETTE["border"]):
        b.config(highlightbackground=c)
    def on_leave(e, b=btn, c=hl):
        b.config(highlightbackground=c)
    btn.bind("<Enter>", on_enter)
    btn.bind("<Leave>", on_leave)
    return btn


def make_radio(parent, text, variable, value):
    return tk.Radiobutton(
        parent, text=text, variable=variable, value=value,
        font=FONT_LABEL,
        fg=PALETTE["text"], bg=PALETTE["surface2"],
        selectcolor=PALETTE["accent"],
        activebackground=PALETTE["surface2"],
        activeforeground=PALETTE["accent2"],
        relief="flat", bd=0, cursor="hand2",
    )


def make_check(parent, text, variable):
    return tk.Checkbutton(
        parent, text=text, variable=variable,
        font=FONT_LABEL,
        fg=PALETTE["text"], bg=PALETTE["surface2"],
        selectcolor=PALETTE["bg"],
        activebackground=PALETTE["surface2"],
        activeforeground=PALETTE["accent2"],
        relief="flat", bd=0, cursor="hand2",
    )


def card(parent, title_text=None, padx=8, pady=6):
    """둥근 테두리 카드 프레임"""
    outer = tk.Frame(parent, bg=PALETTE["border"], bd=0)
    inner = tk.Frame(outer, bg=PALETTE["surface2"], bd=0)
    inner.pack(fill="both", expand=True, padx=1, pady=1)
    if title_text:
        hdr = tk.Frame(inner, bg=PALETTE["surface2"])
        hdr.pack(fill="x", padx=padx, pady=(pady, 2))
        tk.Label(
            hdr, text=title_text, font=FONT_BOLD,
            fg=PALETTE["accent2"], bg=PALETTE["surface2"]
        ).pack(side="left")
        tk.Frame(hdr, bg=PALETTE["border"], height=1).pack(
            side="left", fill="x", expand=True, padx=(8, 0)
        )
    body = tk.Frame(inner, bg=PALETTE["surface2"])
    body.pack(fill="both", expand=True, padx=padx, pady=(2, pady))
    return outer, body


def scrollable(parent, width, bg):
    """세로 스크롤 영역 (낮은 해상도에서 사이드바 카드가 잘리지 않게). 반환: (바깥 프레임, 내용 프레임)
    내용이 창보다 짧으면 스크롤바를 숨기고, 마우스가 영역 위에 있을 때만 휠로 스크롤한다"""
    outer = tk.Frame(parent, bg=bg, width=width)
    outer.pack_propagate(False)
    bar = tk.Scrollbar(outer, orient="vertical", width=10, relief="flat", bd=0,
                       bg=PALETTE["surface"], troughcolor=PALETTE["bg"])
    canvas = tk.Canvas(outer, bg=bg, highlightthickness=0, bd=0, yscrollcommand=bar.set)
    bar.config(command=canvas.yview)
    canvas.pack(side="left", fill="both", expand=True)
    inner = tk.Frame(canvas, bg=bg)
    window = canvas.create_window(0, 0, window=inner, anchor="nw")

    def refresh(_event=None):
        canvas.configure(scrollregion=(0, 0, inner.winfo_reqwidth(), inner.winfo_reqheight()))
        canvas.itemconfigure(window, width=canvas.winfo_width())
        overflow = inner.winfo_reqheight() > canvas.winfo_height()
        if overflow and not bar.winfo_ismapped():
            bar.pack(side="right", fill="y", before=canvas)
        elif not overflow and bar.winfo_ismapped():
            bar.pack_forget()
            canvas.yview_moveto(0)

    inner.bind("<Configure>", refresh)
    canvas.bind("<Configure>", refresh)

    def wheel(event):
        if not bar.winfo_ismapped():
            return
        if getattr(event, "num", None) == 4:
            step = -1
        elif getattr(event, "num", None) == 5:
            step = 1
        else:
            step = -1 if event.delta > 0 else 1
        canvas.yview_scroll(step * 3, "units")

    def enter(_event):
        canvas.bind_all("<MouseWheel>", wheel)
        canvas.bind_all("<Button-4>", wheel)
        canvas.bind_all("<Button-5>", wheel)

    def leave(_event):
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            canvas.unbind_all(seq)

    outer.bind("<Enter>", enter)
    outer.bind("<Leave>", leave)
    outer.canvas, outer.inner = canvas, inner
    return outer, inner


# ══════════════════════════════════════════════
#  메인 앱
# ══════════════════════════════════════════════

class AutoPoleApp(tk.Tk):
    def __init__(self):
        super().__init__()

        # ── 상태 변수 ──────────────────────────
        self.tunnel_direction = {'main': None, 'sub': None}
        self.db = None
        self.dataset = None
        # 커스텀 모드 전용 데이터셋 경로 (표준 데이터셋은 항상 소스 폴더 config/ 사용)
        self.custom_dataset_json = None
        self.custom_spandata = None
        self.idxlib = None
        self.runner = None   # BaseRunner | None

        # ── 윈도우 기본 설정 ───────────────────
        self.title("AutoPOLE  ─  전차선로 설계시스템")
        self.configure(bg=PALETTE["bg"])
        self.minsize(900, 560)   # 낮은 해상도 (1280×720 등) — 사이드바는 스크롤, 로그는 분할 창

        # 원본 객체들 (실제 사용 시 주석 해제)
        self.events = EventController()
        # 편집 되돌리기: 편집마다(MODEL_CHANGED) runner 상태 기록 (core/history.py)
        self.history = EditHistory()
        self._restoring = False

        self._apply_ttk_style()
        self._build_ui()
        self.events.bind(MODEL_CHANGED, self._record_history)
        self.editor.undo_handler, self.editor.redo_handler = self.undo, self.redo
        for seq, handler in (("<Control-z>", self.undo), ("<Control-Z>", self.undo),
                             ("<Control-y>", self.redo), ("<Control-Y>", self.redo)):
            self.bind_all(seq, lambda e, h=handler: self._history_key(e, h))

    # ────────────────────────────────────────
    #  ttk 스타일
    # ────────────────────────────────────────
    def _apply_ttk_style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Dark.TPanedwindow",
            background=PALETTE["bg"],
            sashrelief="flat",
            sashwidth=4,
        )

    # ────────────────────────────────────────
    #  전체 UI 구성
    # ────────────────────────────────────────
    def _build_ui(self):
        # ① 최상단 타이틀 바
        self._build_titlebar()
        # 본문(사이드바 + 콘텐츠)과 하단 로그를 세로 분할 창에 — 창이 낮아도 로그가 최소 높이를 지키고, 경계를 끌어 조절
        split = tk.PanedWindow(self, orient="vertical", bg=PALETTE["bg"], bd=0,
                               sashwidth=6, sashrelief="flat", showhandle=False)
        split.pack(fill="both", expand=True)
        self.main_split = split
        # ② 좌측 사이드바 (설정 패널, 세로 스크롤) + 우측 메인 콘텐츠
        body = tk.Frame(split, bg=PALETTE["bg"])
        sidebar = self._build_sidebar(body)
        sidebar.pack(side="left", fill="y", padx=(8, 4), pady=(0, 4))

        self._build_content(body)
        split.add(body, stretch="always", minsize=240)

        # ③ 하단 로그 패널
        log = self._build_logpanel(split)
        split.add(log, stretch="never", minsize=80, height=160)

    # ────────────────────────────────────────
    #  ① 타이틀 바
    # ────────────────────────────────────────
    def _build_titlebar(self):
        bar = tk.Frame(self, bg=PALETTE["surface"], height=48)
        bar.pack(fill="x", side="top")
        bar.pack_propagate(False)

        # 로고 / 제목
        tk.Label(
            bar, text="⚡ AutoPOLE",
            font=("맑은 고딕", 14, "bold"),
            fg=PALETTE["accent2"], bg=PALETTE["surface"], padx=16
        ).pack(side="left", fill="y")

        tk.Label(
            bar, text="전차선로 설계시스템",
            font=FONT_LABEL, fg=PALETTE["text_dim"], bg=PALETTE["surface"]
        ).pack(side="left", fill="y")

        # 구분선
        tk.Frame(bar, bg=PALETTE["border"], width=1).pack(
            side="left", fill="y", padx=12, pady=8
        )

        # 빠른 액션 버튼들 (타이틀 바 우측)
        btn_configs = [
            ("새로 만들기",   self.run_and_open_editor, "primary"),
            ("CSV 저장",      self.save,                "success"),
            ("데이터 저장",   self.save_pickle,         "normal"),
            ("데이터 로드",   self.load_pickle,         "normal"),
            ("종료",          self.exit_app,            "danger"),
        ]
        for txt, cmd, sty in btn_configs:
            make_button(bar, txt, cmd, style=sty).pack(
                side="left", padx=4, pady=8
            )

    # ────────────────────────────────────────
    #  ② 사이드바 (설정 모음)
    # ────────────────────────────────────────
    def _build_sidebar(self, parent):
        outer, sidebar = scrollable(parent, 272, PALETTE["surface"])   # 스크롤바 10 포함
        self.sidebar_scroll = outer

        # ── 기본 파라미터 ──
        c_outer, c_body = card(sidebar, "📐 설계 파라미터")
        c_outer.pack(fill="x", pady=(8, 4))

        self.entry_speed_var       = tk.IntVar(value=150)
        self.entry_start_sta_var   = tk.DoubleVar(value=0.0)
        self.entry_end_sta_var     = tk.DoubleVar(value=0.0)
        self.entry_brokenchain_var = tk.DoubleVar(value=0.0)

        for lbl, var in [
            ("설계속도 (km/h)",  self.entry_speed_var),
            ("시작 측점",        self.entry_start_sta_var),
            ("끝 측점",          self.entry_end_sta_var),
            ("파정 (m)",         self.entry_brokenchain_var),
        ]:
            make_entry(c_body, lbl, var).pack(fill="x", pady=2)

        # ── 생성 모드 ──
        c_outer2, c_body2 = card(sidebar, "⚙️ 생성 모드")
        c_outer2.pack(fill="x", pady=4)

        self.gen_mode = tk.StringVar(value="auto")
        self.is_custom_mode = tk.BooleanVar(value=False)
        self.is_create_dxf  = tk.BooleanVar(value=False)

        row1 = tk.Frame(c_body2, bg=PALETTE["surface2"])
        row1.pack(fill="x", pady=2)
        make_radio(row1, "자동 생성", self.gen_mode, "auto").pack(side="left", padx=(0, 8))
        make_radio(row1, "수동 생성", self.gen_mode, "manual").pack(side="left")

        row2 = tk.Frame(c_body2, bg=PALETTE["surface2"])
        row2.pack(fill="x", pady=2)
        make_check(row2, "커스텀 모드", self.is_custom_mode).pack(side="left", padx=(0, 8))
        make_check(row2, "도면 작성 (DXF)", self.is_create_dxf).pack(side="left")
        # 도면 축척: 'CSV 저장' 때 도면 작성(DXF)을 켜면 같은 폴더에 평면도·종단면도 저장
        self.plan_scale_var = tk.StringVar(value="1000")
        self.profile_v_scale_var = tk.StringVar(value="100")
        row_sc = tk.Frame(c_body2, bg=PALETTE["surface2"])
        row_sc.pack(fill="x", pady=(2, 0))
        make_entry(row_sc, "평면 축척 1:", self.plan_scale_var, width=6).pack(side="left", fill="x", expand=True)
        make_entry(row_sc, "종단 수직 축척 1:", self.profile_v_scale_var, width=6).pack(side="left", fill="x",
                                                                                expand=True)
        make_button(c_body2, "커스텀 데이터셋 지정", self.select_custom_dataset).pack(fill="x", pady=(4, 0))

        # 자동 배치 에어조인트 방식: 단주(전주 1개에 브래킷 2개) / 복주(2·3·4호주에 전주 2개, 레거시 방식)
        self.airjoint_type = tk.StringVar(value="single")
        tk.Label(c_body2, text="에어조인트 (자동 배치)", font=FONT_SMALL,
                 fg=PALETTE["text_dim"], bg=PALETTE["surface2"]).pack(anchor="w", pady=(6, 0))
        row_aj = tk.Frame(c_body2, bg=PALETTE["surface2"])
        row_aj.pack(fill="x", pady=2)
        make_radio(row_aj, "단주", self.airjoint_type, "single").pack(side="left", padx=(0, 8))
        make_radio(row_aj, "복주", self.airjoint_type, "double_pole").pack(side="left")
        # 복주 쌍 전주 간격: 자동 배치와 구간 편집기의 복주 에어조인트에 적용 (비우면 데이터셋 값)
        self.double_pole_spacing = tk.StringVar(value="1.0")
        make_entry(c_body2, "복주 쌍 전주 간격 (m, 비우면 데이터셋 값)", self.double_pole_spacing, width=8).pack(
            fill="x", pady=(2, 0))
        self.double_pole_spacing.trace_add('write', lambda *_: self._sync_double_pole_spacing())
        # 복주 급전선설비: 두 전주 모두 / 앞 전주만 / 데이터셋 값
        self.double_pole_feeder = tk.StringVar(value="both")
        tk.Label(c_body2, text="복주 급전선설비", font=FONT_SMALL,
                 fg=PALETTE["text_dim"], bg=PALETTE["surface2"]).pack(anchor="w", pady=(2, 0))
        row_fd = tk.Frame(c_body2, bg=PALETTE["surface2"])
        row_fd.pack(fill="x", pady=2)
        make_radio(row_fd, "두 전주", self.double_pole_feeder, "both").pack(side="left", padx=(0, 4))
        make_radio(row_fd, "앞 전주만", self.double_pole_feeder, "front").pack(side="left", padx=(0, 4))
        make_radio(row_fd, "데이터셋", self.double_pole_feeder, "dataset").pack(side="left")
        self.double_pole_feeder.trace_add('write', lambda *_: self._sync_double_pole_spacing())
        # 구간 위치 지정: 실제 노선 에어조인트·에어섹션 위치(중앙 측점) — 비우면 1600m 배수마다 자동 (core/section_layout.py)
        self.fixed_sections = []
        self.fixed_sections_text = tk.StringVar()
        make_button(c_body2, "구간 위치 지정…", self.open_section_layout).pack(fill="x", pady=(6, 0))
        tk.Label(c_body2, textvariable=self.fixed_sections_text, font=FONT_SMALL,
                 fg=PALETTE["text_dim"], bg=PALETTE["surface2"]).pack(anchor="w")
        self._show_fixed_sections()

        # ── 트랙 설정 ──
        c_outer3, c_body3 = card(sidebar, "🛤️ 트랙 설정")
        c_outer3.pack(fill="x", pady=4)

        self.track_mode = tk.StringVar(value="single")
        row_tm = tk.Frame(c_body3, bg=PALETTE["surface2"])
        row_tm.pack(fill="x", pady=(0, 6))
        make_radio(row_tm, "단선", self.track_mode, "single").pack(side="left", padx=(0, 8))
        make_radio(row_tm, "복선", self.track_mode, "double").pack(side="left")

        # 단선 방향
        tk.Label(c_body3, text="본선 방향", font=FONT_SMALL,
                 fg=PALETTE["text_dim"], bg=PALETTE["surface2"]).pack(anchor="w")
        self.single_direction = tk.StringVar(value="L")
        row_sd = tk.Frame(c_body3, bg=PALETTE["surface2"])
        row_sd.pack(fill="x", pady=(0, 4))
        make_radio(row_sd, "좌측", self.single_direction, "L").pack(side="left", padx=(0, 8))
        make_radio(row_sd, "우측", self.single_direction, "R").pack(side="left")

        # 터널 방향 (단선)
        self.tunnel_direction['main'] = tk.StringVar(value="R")
        tk.Label(c_body3, text="터널 전주 설치", font=FONT_SMALL,
                 fg=PALETTE["text_dim"], bg=PALETTE["surface2"]).pack(anchor="w")
        row_td = tk.Frame(c_body3, bg=PALETTE["surface2"])
        row_td.pack(fill="x", pady=(0, 6))
        make_radio(row_td, "좌측", self.tunnel_direction['main'], "L").pack(side="left", padx=(0, 8))
        make_radio(row_td, "우측", self.tunnel_direction['main'], "R").pack(side="left")

        # 복선 방향
        self.double_direction = tk.StringVar(value="mainL_subR")
        tk.Label(c_body3, text="복선 배치", font=FONT_SMALL,
                 fg=PALETTE["text_dim"], bg=PALETTE["surface2"]).pack(anchor="w")
        make_radio(c_body3, "본선 L / 상선 R",
                   self.double_direction, "mainL_subR").pack(anchor="w")
        make_radio(c_body3, "본선 R / 상선 L",
                   self.double_direction, "mainR_subL").pack(anchor="w")

        # 선로 중심 간격
        self.track_distance = tk.DoubleVar(value=4.3)
        make_entry(c_body3, "선로중심간격 (m)", self.track_distance, width=8).pack(
            fill="x", pady=(6, 0)
        )

        # 상선 레일번호: 비우면 선로중심간격으로 일정 오프셋, 입력하면 rail_info.txt 의 실제 레일 좌표 사용
        self.sub_rail_key = tk.StringVar(value="")
        make_entry(c_body3, "상선 레일번호 (rail_info)", self.sub_rail_key, width=8).pack(
            fill="x", pady=(6, 0)
        )

        # ── 유틸리티 버튼 ──
        c_outer4, c_body4 = card(sidebar, "🔧 유틸리티")
        c_outer4.pack(fill="x", pady=4)

        util_buttons = [
            ("러너 갱신",        self.update_runner_tracks, "normal"),
            ("라이브러리 갱신",  self.refresh_library,      "normal"),
            ("데이터셋 불러오기", self.on_load_dataset,      "normal"),
            ("데이터셋 편집",    self.edit_dataset,          "normal"),
            ("BVE Object 폴더 지정", self.select_object_root, "normal"),
            ("물량표 저장 (CSV)", self.save_bom, "normal"),
            ("로그 클리어",      self.clear_log,             "warning"),
        ]
        for txt, cmd, sty, *enabled in util_buttons:
            state = "normal" if (enabled[0] if enabled else True) else "disabled"
            make_button(c_body4, txt, cmd, style=sty, state=state).pack(
                fill="x", pady=2
            )

        # ── 상태 표시 ──
        c_outer5, c_body5 = card(sidebar, "📊 상태")
        c_outer5.pack(fill="x", pady=4)

        self.status_var = tk.StringVar(value="대기 중")
        self.status_lbl = tk.Label(
            c_body5, textvariable=self.status_var,
            font=FONT_MONO, fg=PALETTE["success"], bg=PALETTE["surface2"],
            anchor="w"
        )
        self.status_lbl.pack(fill="x")

        return outer

    # ────────────────────────────────────────
    #  ③ 메인 콘텐츠 (에디터 + 플로터)
    # ────────────────────────────────────────
    def _build_content(self, parent):
        content = tk.Frame(parent, bg=PALETTE["bg"])
        content.pack(side="left", fill="both", expand=True)  # ← 반드시 pack 해야 보임
        paned = ttk.PanedWindow(content, orient="horizontal")
        paned.pack(fill="both", expand=True)

        # 좌측 에디터
        editor_wrapper = tk.Frame(paned, bg=PALETTE["surface"], bd=0)
        tk.Label(
            editor_wrapper, text="전주 에디터",
            font=FONT_TITLE, fg=PALETTE["text"], bg=PALETTE["surface"],
            padx=8, pady=6
        ).pack(fill="x")
        tk.Frame(editor_wrapper, bg=PALETTE["border"], height=1).pack(fill="x")

        self.editor_frame = tk.Frame(editor_wrapper, bg=PALETTE["surface"])
        self.editor_frame.pack(fill="both", expand=True)
        # 실제 사용 시:
        self.editor = AutoPoleEditor(self.runner, self.events, master=self.editor_frame)
        self.editor.pack(fill="both", expand=True)

        paned.add(editor_wrapper, weight=1)

        # 우측 플로터
        plotter_wrapper = tk.Frame(paned, bg=PALETTE["surface"], bd=0)
        tk.Label(
            plotter_wrapper, text="배치도",
            font=FONT_TITLE, fg=PALETTE["text"], bg=PALETTE["surface"],
            padx=8, pady=6
        ).pack(fill="x")
        tk.Frame(plotter_wrapper, bg=PALETTE["border"], height=1).pack(fill="x")

        self.plotter_frame = tk.Frame(plotter_wrapper, bg=PALETTE["surface"])
        self.plotter_frame.pack(fill="both", expand=True)
        # 실제 사용 시:
        self.plotter = PlotPoleMap(self.runner, self.events, master=self.plotter_frame)
        self.plotter.pack(fill="both", expand=True)
        self.plotter.select_callback = self.editor.select_unit   # 배치도 클릭 → 테이블 선택

        paned.add(plotter_wrapper, weight=1)

        # 처음 자리잡을 때 에디터를 콘텐츠 폭의 45% 로 (기본은 배치도 그림의 요청 폭이 커서 에디터가 좁아짐)
        def first_sash(event):
            if event.width > 200:
                paned.unbind("<Configure>")
                paned.sashpos(0, int(event.width * 0.45))
        paned.bind("<Configure>", first_sash)

    # ────────────────────────────────────────
    #  ④ 하단 로그 패널
    # ────────────────────────────────────────
    def _build_logpanel(self, parent):
        wrap = tk.Frame(parent, bg=PALETTE["bg"])
        log_outer = tk.Frame(wrap, bg=PALETTE["border"])
        log_outer.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        log_inner = tk.Frame(log_outer, bg=PALETTE["log_bg"])
        log_inner.pack(fill="both", expand=True, padx=1, pady=1)

        # 로그 헤더
        hdr = tk.Frame(log_inner, bg=PALETTE["surface"], height=26)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        tk.Label(
            hdr, text="▶ 시스템 로그",
            font=FONT_BOLD, fg=PALETTE["accent2"], bg=PALETTE["surface"],
            padx=10
        ).pack(side="left", fill="y")

        # 로그 텍스트
        log_body = tk.Frame(log_inner, bg=PALETTE["log_bg"])
        log_body.pack(fill="both", expand=True)

        scrollbar = tk.Scrollbar(log_body, bg=PALETTE["surface"],
                                 troughcolor=PALETTE["log_bg"],
                                 width=10, relief="flat", bd=0)
        scrollbar.pack(side="right", fill="y")

        self.log_box = tk.Text(
            log_body,
            font=FONT_MONO,
            fg=PALETTE["log_fg"],
            bg=PALETTE["log_bg"],
            insertbackground=PALETTE["log_fg"],
            relief="flat", bd=0,
            padx=10, pady=6,
            yscrollcommand=scrollbar.set,
            state="normal",
        )
        self.log_box.pack(fill="both", expand=True)
        scrollbar.config(command=self.log_box.yview)

        # 태그 (로그 레벨별 색상)
        self.log_box.tag_config("INFO",    foreground=PALETTE["log_fg"])
        self.log_box.tag_config("WARN",    foreground=PALETTE["warning"])
        self.log_box.tag_config("ERROR",   foreground=PALETTE["danger"])
        self.log_box.tag_config("SUCCESS", foreground="#86efac")
        return wrap

    # ════════════════════════════════════════
    #  원본 로직 메서드 (변경 없음)
    # ════════════════════════════════════════

    def _set_status(self, text, color="success"):
        c = {"success": PALETTE["success"],
             "warning": PALETTE["warning"],
             "error":   PALETTE["danger"],
             "idle":    PALETTE["text_dim"]}.get(color, PALETTE["text"])
        self.status_var.set(text)
        self.status_lbl.config(fg=c)

    def refresh_library(self):
        SHEET_ID   = "1z0aUcuZCxOQp2St3icbQMbOkrSPfJK_8iZ2JKFDbW8c"
        SHEET_NAME = "freeobj"
        URL = (f"https://docs.google.com/spreadsheets/d/{SHEET_ID}"
               f"/gviz/tq?tqx=out:csv&sheet={SHEET_NAME}")
        self.idxlib = IndexLibrary(pd.read_csv(URL))
        if self.runner:
             self.runner.idxlib = self.idxlib
        self._set_status("라이브러리 갱신 완료")
        self.log_append("라이브러리 갱신 완료", "SUCCESS")

    def exit_app(self):
        self.quit()
        self.destroy()

    def clear_log(self):
        self.log_box.config(state="normal")
        self.log_box.delete("1.0", tk.END)

    def log_append(self, message: str, level: str = "INFO"):
        """로그 박스에 메시지 추가 (레벨별 색상)"""
        self.log_box.config(state="normal")
        self.log_box.insert(tk.END, message + "\n", level)
        self.log_box.see(tk.END)

    def _double_pole_spacing_value(self):
        """입력한 복주 쌍 전주 간격(m). 비우면 None(데이터셋 값). 숫자가 아니거나 0 이하면 ValueError"""
        text = self.double_pole_spacing.get().strip()
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            raise ValueError(f'복주 쌍 전주 간격은 숫자로 입력하세요: {text}') from None
        if value <= 0:
            raise ValueError(f'복주 쌍 전주 간격은 0보다 커야 합니다: {text}')
        return value

    def _double_pole_feeder_value(self):
        """복주 급전선설비 'both' | 'front' | None(데이터셋 값)"""
        value = self.double_pole_feeder.get()
        return None if value == 'dataset' else value

    def _sync_double_pole_spacing(self):
        """실행 뒤 간격·급전선설비를 바꾸면 이후 구간 편집기에서 추가·재생성하는 복주 에어조인트에 바로 적용"""
        if self.runner is None:
            return
        self.runner.double_pole_feeder = self._double_pole_feeder_value()
        try:
            self.runner.double_pole_spacing = self._double_pole_spacing_value()
        except ValueError:
            return  # 입력 중인 값 (실행 시 오류로 알림)

    def update_inputs(self):
        try:
            if self.gen_mode.get() == 'auto':
                self.runner = AutoRunner()
                self.runner.log_widget = self.log_box
                self.runner.log("현재 모드: 자동 배치모드")
            else:
                self.runner = ManualRunner()
                self.runner.log_widget = self.log_box
                self.runner.log("현재 모드: 수동 배치모드")
            self.runner.designspeed = int(self.entry_speed_var.get())
            self.runner.iscustommode = int(self.is_custom_mode.get())
            self.runner.custom_dataset_json = self.custom_dataset_json
            self.runner.custom_spandata = self.custom_spandata
            self.runner.is_create_dxf = int(self.is_create_dxf.get())
            self.runner.airjoint_type = self.airjoint_type.get()
            self.runner.fixed_sections = [dict(e) for e in self.fixed_sections]
            self.runner.double_pole_spacing = self._double_pole_spacing_value()
            self.runner.double_pole_feeder = self._double_pole_feeder_value()
            self.runner.idxlib = self.idxlib
            self.runner.track_mode = self.track_mode.get()
            self.runner.start_station = self.entry_start_sta_var.get()
            self.runner.end_station = self.entry_end_sta_var.get()
            self.runner.brokenchain = self.entry_brokenchain_var.get()
            self._set_status("입력 갱신 완료")
            self.log_append("입력값 갱신됨", "INFO")
            if not self.filepath_getter():
                self.log_append("⚠️ info 파일 경로가 지정되지 않았습니다.", "WARN")
                self._set_status("입력 오류", "error")
                return False
            self._apply_track_settings()
            return True
        except (ValueError, tk.TclError):
            # tk.IntVar/DoubleVar.get() 은 잘못된 숫자에 TclError 를 던진다
            self.log_append("⚠️ 숫자를 입력하세요", "WARN")
            self._set_status("입력 오류", "error")
            return False

    def filepath_getter(self):
        folder      = askdirectory(title='info 파일 경로 지정')
        if not folder:
            return False
        # BVEParser 출력: bve_alignment.txt(좌표·곡선·구배 한 파일) 우선, 없으면 기존 3개 파일
        alignment_path = os.path.join(folder, 'bve_alignment.txt')
        coord_path  = os.path.join(folder, 'bve_coordinates.txt')
        curve_path  = os.path.join(folder, 'curve_info.txt')
        pitch_path  = os.path.join(folder, 'pitch_info.txt')
        rail_info_path = os.path.join(folder, 'rail_info.txt')
        structue_path = askopenfilename(
            title='구조물 파일 열기',
            defaultextension=".xlsx",
            filetypes=[("XLSX files", "*.xlsx")],
        )
        if self.runner:
            self.runner.alignment_file_path = alignment_path if os.path.isfile(alignment_path) else None
            self.runner.coord_file_path     = coord_path
            self.runner.curve_file_path     = curve_path
            self.runner.pitch_file_path     = pitch_path
            self.runner.structure_file_path = structue_path
            self.runner.rail_info_file_path = rail_info_path if os.path.exists(rail_info_path) else None
        return True

    def _apply_track_settings(self):
        """UI의 트랙 방향/간격 설정을 runner에 반영"""
        if self.runner.track_mode == "single":
            self.runner.track_direction['main'] = -1 if self.single_direction.get() == 'L' else 1
            self.runner.track_distance = 0.0
            self.runner.tunnel_direction['main'] = -1 if self.tunnel_direction['main'].get() == 'L' else 1
            self.runner.log(f"현재 모드: 단일 트랙 (본선 {self.runner.track_direction})")
        else:
            if self.double_direction.get() == 'mainL_subR':
                self.runner.track_direction['main'] = -1
                self.runner.track_direction['sub'] = 1
            else:
                self.runner.track_direction['main'] = 1
                self.runner.track_direction['sub'] = -1

            self.runner.track_distance = self.track_distance.get()
            key = self.sub_rail_key.get().strip()
            self.runner.sub_rail_key = int(key) if key else None  # 숫자가 아니면 ValueError
            # 복선 터널은 방향 반전
            self.runner.tunnel_direction['main'] = self.runner.track_direction['main'] * -1
            self.runner.tunnel_direction['sub'] = self.runner.track_direction['sub'] * -1
            self.runner.log(f"현재 모드: 이중 트랙 ({self.runner.track_direction})")

    def update_runner_tracks(self):
        """실행 중 runner의 트랙 관련 속성만 갱신"""
        if not self.runner:
            self.log_append("⚠️ 러너가 없습니다. 먼저 새로 만들기를 실행하세요.", "WARN")
            return
        try:
            self._apply_track_settings()
        except (ValueError, tk.TclError):
            self.log_append("⚠️ 숫자를 입력하세요", "WARN")
            self._set_status("입력 오류", "error")
            return
        self.log_append("트랙 속성 갱신 완료", "SUCCESS")
        self._set_status("트랙 갱신 완료")

    def drawing_settings(self):
        """입력한 도면 축척 → DrawingSettings (숫자가 아니거나 0 이하면 ValueError)"""
        from core.drawing import DrawingSettings
        try:
            plan, vertical = float(self.plan_scale_var.get()), float(self.profile_v_scale_var.get())
        except ValueError:
            raise ValueError('도면 축척은 숫자로 입력하세요 (예: 평면 1000, 종단 수직 100).') from None
        return DrawingSettings(plan_scale=plan, profile_v_scale=vertical)

    def save_drawings(self, folder):
        """평면도·종단면도(DXF) 저장. 실패해도 CSV 저장은 유지하고 오류만 알림"""
        from core.drawing import export_drawings
        try:
            files = export_drawings(self.runner, folder, self.drawing_settings())
        except Exception as e:  # noqa: BLE001 - 도면 실패가 CSV 저장을 막지 않도록
            messagebox.showerror('도면 저장 실패', str(e))
            self.log_append(f"❌ 도면 저장 실패: {e}", "ERROR")
            return []
        for path in files:
            self.log_append(f"✅ 도면 저장 → {path}", "SUCCESS")
        return files

    def save_bom(self, path=None):
        """구성품 역할별 물량표(CSV) 저장 — 전주·브래킷·금구·설비 수량, 전선 경간 수·길이"""
        from core.quantities import bill_of_quantities, write_bom_csv
        if not self.runner or not self.runner.poledata:
            messagebox.showwarning('물량표', '저장할 데이터가 없습니다. 먼저 실행하세요.')
            return None
        path = path or asksaveasfilename(title='물량표 저장', initialfile='물량표.csv', defaultextension='.csv',
                                         filetypes=[('CSV', '*.csv')])
        if not path:
            return None
        try:
            rows = bill_of_quantities(self.runner)
            write_bom_csv(rows, path)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror('물량표 저장 실패', str(e))
            self.log_append(f"❌ 물량표 저장 실패: {e}", "ERROR")
            return None
        self.log_append(f"✅ 물량표 저장 ({len(rows)}행) → {path}", "SUCCESS")
        self._set_status("물량표 저장 완료")
        return path

    def select_object_root(self):
        """전주 미리보기·도면 저장에 쓰는 BVE Object 폴더 지정 (PC별 설정, ~/.decatsbve/settings.json)"""
        from file_io import user_settings
        current = user_settings.get('bve_object_root')
        path = askdirectory(title='BVE Object 폴더 선택 (Railway\\Object)',
                            initialdir=current if os.path.isdir(current) else None)
        if not path:
            return
        user_settings.set('bve_object_root', path)
        self.log_append(f"BVE Object 폴더: {path}", "INFO")
        self._set_status("Object 폴더 지정됨")

    def _show_fixed_sections(self):
        n = len(self.fixed_sections)
        self.fixed_sections_text.set(f'지정 구간 {n}곳 (1600m 자동 대신)' if n else '지정 없음 — 1600m 배수마다 에어조인트')

    def open_section_layout(self):
        from gui.section_layout_dialog import SectionLayoutDialog

        def on_ok(entries):
            self.fixed_sections = entries
            self._show_fixed_sections()
            self.log_append(f"구간 위치 지정: {len(entries)}곳" if entries else "구간 위치 지정 해제 (1600m 자동)")
        self.section_layout_dialog = SectionLayoutDialog(self, self.fixed_sections, self.airjoint_type.get(), on_ok)

    def run_and_open_editor(self):
        try:
            if not self.update_inputs():
                return
            self.refresh_library()
            self.load_dataset()
            self.runner.run()
            self._show_new_runner()
            errors = self.runner.processing_errors()
            if errors:
                self._set_status(f"생성 완료 — 오류 {len(errors)}건", "warning")
                self.log_append(f"⚠️ 전주 배치 완료, 처리 오류 {len(errors)}건 (빠진 전주·전선)", "WARN")
                show_errors('처리 오류', '다음 전주·전선이 만들어지지 않아 출력에서 빠졌거나 조립·계산 점검에 걸렸습니다.', errors)
            else:
                self._set_status("생성 완료", "success")
                self.log_append("✅ 전주 배치 완료", "SUCCESS")
        except Exception as e:
            messagebox.showerror('에러', f'러너 실행중 오류가 발생했습니다.\n{e}')
            self._set_status("실행 오류", "error")
            self.log_append(f"❌ {e}", "ERROR")

    def _show_new_runner(self):
        """새 runner(실행/로드 결과)를 편집기·배치도에 연결하고 MODEL_CHANGED 로 갱신. 되돌리기 기록은 여기서 새로 시작"""
        self.editor.runner = self.runner
        self.plotter.runner = self.runner
        self.editor.selected_pole = None
        self.plotter.selected_epole = None
        self.plotter.selected_pole = None
        self.history.reset(self.runner)
        self._emit_restored()

    # ── 되돌리기·다시 실행 ─────────────────────────
    def _record_history(self):
        if self._restoring or self.runner is None:
            return
        self.history.record(self.runner, take_label(self.runner))
        self._update_history_buttons()

    def _emit_restored(self):
        """상태를 바꾼 뒤(되돌리기·새 runner) 화면 갱신 — 이 갱신은 기록하지 않음"""
        self._restoring = True
        try:
            self.events.emit(MODEL_CHANGED)
        finally:
            self._restoring = False
        self._update_history_buttons()

    def _history_key(self, event, handler):
        """Ctrl+Z / Ctrl+Y — 글자 입력 칸에 커서가 있을 때는 그 칸의 입력으로 두고 모델은 건드리지 않음"""
        if event.widget.winfo_class() in ('Entry', 'TEntry', 'Text', 'TCombobox', 'Spinbox', 'TSpinbox'):
            return None
        handler()
        return "break"

    def undo(self):
        self._step(self.history.undo, '되돌림')

    def redo(self):
        self._step(self.history.redo, '다시 실행')

    def _step(self, action, verb):
        if self.runner is None:
            return
        try:
            label = action(self.runner)
        except ValueError as e:
            self._set_status(str(e), "warning")
            return
        self.plotter.selected_epole = None      # 전주 객체가 새로 만들어짐 → 편집기가 uid 로 선택을 다시 찾음
        self.plotter.selected_pole = None
        self._emit_restored()
        self.runner.log(f'{"↶" if verb == "되돌림" else "↷"} {verb}: {label}')
        take_label(self.runner)
        self._set_status(f'{verb}: {label}', "success")

    def _update_history_buttons(self):
        editor = getattr(self, 'editor', None)
        if editor is None or not hasattr(editor, 'btn_undo'):
            return
        undo, redo = self.history.undo_label, self.history.redo_label
        editor.btn_undo.configure(state="normal" if undo else "disabled",
                                  text=f"↶ 되돌리기 ({self.history.undo_count})" if undo else "↶ 되돌리기")
        editor.btn_redo.configure(state="normal" if redo else "disabled",
                                  text=f"↷ 다시 실행 ({self.history.redo_count})" if redo else "↷ 다시 실행")

    def save(self):
        if not self.runner or not self.runner.poledata:
            messagebox.showwarning('저장 오류', '저장할 데이터가 없습니다. 먼저 실행하세요.')
            return
        try:
            main_path = askdirectory(title='저장 경로 선택')
            if main_path:
                # 정거장마다 '정거장명.txt' 하나 (단면 기둥·빔 + 그 정거장 다선 선로 전주·전선 — bve/station_csv)
                # 메시는 BVE Object 폴더(사용자 설정)가 있으면 그 아래 custom_object_dir 에 바로, 없으면 저장 폴더 아래
                from bve.station_csv import write_station_bundles
                from xref_module.path_resolver import PathResolver
                errors = []
                # 소수 경간 파라메트릭 전선: 전선 CSV 보다 먼저 (원본 메시가 없으면 반올림 길이 전선으로 바꿈)
                from bve.wire_parametric_files import prepare_wire_objects, write_wire_parametric_files
                wire_objects, wire_object_errors = prepare_wire_objects(self.runner)
                errors += wire_object_errors
                mesh_dir = None
                if PathResolver.object_root() and os.path.isdir(PathResolver.object_root()):
                    folder = self.runner.dataprocessor.get_station_settings()['custom_object_dir']
                    mesh_dir = PathResolver.object_path(folder)
                station = write_station_bundles(self.runner, main_path, '정거장오브젝트.txt', mesh_dir)
                in_stations = station['tracks'] if station else set()
                if station:
                    errors += station['problems'] + station['mesh_problems']
                    self.runner.log(f"정거장·터널 갱구 빔 {len(station['files'])}개 파일 → {', '.join(station['files'])}")
                    if station['meshes']:
                        self.runner.log(f"정거장 오브젝트 {station['meshes']}개 → {station['mesh_dir']}")
                # 나머지 트랙(본선 전주.txt·전차선.txt, 상선 상선전주.txt…)은 트랙마다 전주·전선 CSV
                for track in track_keys(self.runner):
                    if track in in_stations:
                        continue
                    saver = BVECSV(self.runner.poledata[track], self.runner.wire_data[track],
                                   track_index=rail_index(self.runner, track))
                    pole_name, wire_name = csv_file_names(track)
                    write_to_file(os.path.join(main_path, pole_name), saver.create_pole_csv())
                    write_to_file(os.path.join(main_path, wire_name), saver.create_wire_csv())
                    prefix = '' if track == 'main' else f'[{track_label(track)}] '
                    errors += [f'{prefix}{e}' for e in saver.errors]
                # 350급 파라메트릭 브래킷 (계산 제원 메시) 목록·메시 — 정거장과 같은 규칙으로 Object 폴더
                from bve.bracket350_files import write_bracket350_files, write_mast350_files
                has_object_root = PathResolver.object_root() and os.path.isdir(PathResolver.object_root())
                dp = self.runner.dataprocessor
                for write, settings, list_name, what in (
                        (write_bracket350_files, dp.get_bracket_parametric, '가동브래킷오브젝트.txt', '가동브래킷'),
                        (write_mast350_files, dp.get_mast_parametric, '전주오브젝트.txt', 'H형강주')):
                    mesh_dir = PathResolver.object_path(settings()['object_dir']) if has_object_root else None
                    written = write(self.runner, main_path, list_name, mesh_dir)
                    if written:
                        self.runner.log(f"350급 {what} 오브젝트 {written['objects']}개 → {written['mesh_dir']}")
                wire_dir = (PathResolver.object_path(dp.get_wire_parametric()['object_dir'])
                            if has_object_root else None)
                written = write_wire_parametric_files(self.runner, main_path, wire_objects, '전선오브젝트.txt', wire_dir)
                if written:
                    self.runner.log(f"소수 경간 전선 오브젝트 {written['objects']}개 → {written['mesh_dir']}")
                self.runner.log("txt 저장 성공!")
                if self.is_create_dxf.get():
                    self.save_drawings(main_path)
                errors = self.runner.processing_errors() + errors
                if errors:
                    self._set_status(f"CSV 저장 — 누락 {len(errors)}건", "warning")
                    self.log_append(f"⚠️ CSV 저장 완료 → {main_path} (누락 {len(errors)}건)", "WARN")
                    show_errors('CSV 저장', '저장은 했지만 다음 항목이 출력에서 빠졌거나 조립·계산 점검에 걸렸습니다.', errors)
                else:
                    self._set_status("CSV 저장 완료", "success")
                    self.log_append(f"✅ CSV 저장 완료 → {main_path}", "SUCCESS")
            else:
                messagebox.showerror('저장 오류', '경로가 지정되지 않았습니다.')
        except Exception as e:
            messagebox.showerror('치명적 에러', f'저장 중 오류: {e}')
            self.log_append(f"❌ {e}", "ERROR")

    PICKLE_DEFAULT_NAME = 'decatsbve.dat'
    PICKLE_FILETYPES = [("DeCATSBVE data", "*.dat"), ("All files", "*.*")]

    def save_pickle(self):
        if not self.runner:
            messagebox.showwarning('저장 오류', '저장할 데이터가 없습니다. 먼저 실행하세요.')
            return
        path = asksaveasfilename(
            title='데이터 저장',
            initialfile=self.PICKLE_DEFAULT_NAME,
            defaultextension=".dat",
            filetypes=self.PICKLE_FILETYPES,
        )
        if not path:
            return
        try:
            save_runner(self.runner, path)
        except Exception as e:
            messagebox.showerror('저장 오류', f'데이터 저장 중 오류: {e}')
            self.log_append(f"❌ {e}", "ERROR")
            return
        messagebox.showinfo('정보', '데이터 저장이 완료됐습니다.')
        self.log_append(f"💾 데이터 저장 완료 → {path}", "SUCCESS")
        self._set_status("저장 완료")

    def load_pickle(self):
        path = askopenfilename(title='데이터 로드', filetypes=self.PICKLE_FILETYPES)
        if not path:
            return
        try:
            runner = load_runner(path)
            runner.log_widget = self.log_box
            normalize(runner)  # 구버전 .dat 보정 (전주 uid, 흐름방지 위치 분리, 구간 enum)
            self.runner = runner
            # 저장 당시 설정으로 UI를 맞춘 뒤 라이브러리/데이터셋 재로드
            if int(self.entry_speed_var.get()) != runner.designspeed or bool(self.is_custom_mode.get()) != bool(runner.iscustommode):
                self.log_append(f"저장된 설정으로 변경: 설계속도 {runner.designspeed}, "
                                f"사용자정의 모드 {'ON' if runner.iscustommode else 'OFF'}", "WARN")
            self.entry_speed_var.set(runner.designspeed)
            self.is_custom_mode.set(bool(runner.iscustommode))
            self.airjoint_type.set(getattr(runner, 'airjoint_type', 'single'))
            self.fixed_sections = [dict(e) for e in getattr(runner, 'fixed_sections', None) or []]
            self._show_fixed_sections()
            # 두 값을 먼저 읽고 설정 (입력값 변경 trace 가 runner 값을 덮어쓰므로)
            spacing = getattr(runner, 'double_pole_spacing', None)
            feeder = getattr(runner, 'double_pole_feeder', None) or 'dataset'
            self.double_pole_feeder.set(feeder)
            self.double_pole_spacing.set('' if spacing is None else f'{spacing:g}')
            # 저장 당시 커스텀 데이터셋 경로 복원 (구버전 .dat 에는 없음)
            self.custom_dataset_json = getattr(runner, 'custom_dataset_json', None) or self.custom_dataset_json
            self.custom_spandata = getattr(runner, 'custom_spandata', None) or self.custom_spandata
            self.refresh_library()
            self.load_dataset()

            self._show_new_runner()
        except Exception as e:
            messagebox.showerror('로드 오류', f'데이터 로드 중 오류: {e}')
            self._set_status("로드 오류", "error")
            self.log_append(f"❌ {e}", "ERROR")
            return
        messagebox.showinfo('정보', '데이터 로드가 완료됐습니다.')
        self.log_append("📂 데이터 로드 완료", "SUCCESS")
        self._set_status("로드 완료")

    def select_custom_dataset(self):
        """커스텀 모드용 데이터셋 JSON / spandata xlsx 지정. 둘 다 선택해야 반영"""
        json_path = askopenfilename(title='커스텀 데이터셋 JSON 선택',
                                    filetypes=[("JSON files", "*.json *.JSON"), ("All files", "*.*")])
        if not json_path:
            return False
        xlsx_path = askopenfilename(title='커스텀 경간(spandata) xlsx 선택',
                                    filetypes=[("XLSX files", "*.xlsx"), ("All files", "*.*")])
        if not xlsx_path:
            return False
        self.custom_dataset_json, self.custom_spandata = json_path, xlsx_path
        if self.runner:
            self.runner.custom_dataset_json, self.runner.custom_spandata = json_path, xlsx_path
        self.log_append(f"커스텀 데이터셋 지정: {json_path} / {xlsx_path}", "INFO")
        return True

    def load_dataset(self):
        """데이터셋 로드. 표준: 소스 폴더 config/, 커스텀: 사용자가 지정한 경로. 실패 시 예외"""
        custom = bool(self.is_custom_mode.get())
        if custom and not (self.custom_dataset_json and self.custom_spandata):
            if not self.select_custom_dataset():
                raise ValueError('커스텀 모드입니다. 커스텀 데이터셋 JSON 과 spandata xlsx 를 지정하세요.')
        self.dataset = load_dataset(int(self.entry_speed_var.get()), custom,
                                    self.custom_dataset_json, self.custom_spandata)
        self.db = DatasetGetter(self.dataset)
        if self.runner:
            self.runner.dataprocessor = self.db
        mode = '커스텀' if custom else '표준'
        self.log_append(f"데이터셋 로드됨({mode}): {self.dataset['_source']['json']}", "INFO")

    def on_load_dataset(self):
        """'데이터셋 불러오기' 버튼"""
        try:
            self.load_dataset()
            self._set_status("데이터셋 로드 완료")
        except Exception as e:
            messagebox.showerror('데이터셋 오류', str(e))
            self._set_status("데이터셋 오류", "error")
            self.log_append(f"❌ {e}", "ERROR")

    def edit_dataset(self):
        """데이터셋 편집기 열기: 커스텀 모드면 지정한 커스텀 데이터셋, 아니면 현재 설계속도의 표준 데이터셋"""
        try:
            if bool(self.is_custom_mode.get()) and self.custom_dataset_json and self.custom_spandata:
                doc = DatasetDocument.load(self.custom_dataset_json, self.custom_spandata)
            else:
                doc = DatasetDocument.from_standard(int(self.entry_speed_var.get()))
        except Exception as e:
            messagebox.showerror('데이터셋 편집', f'데이터셋을 열 수 없습니다: {e}')
            return None
        return DatasetEditor(doc, on_use=self.use_custom_dataset)

    def use_custom_dataset(self, json_path, xlsx_path):
        """편집기에서 저장한 데이터셋을 커스텀 데이터셋으로 지정하고 다시 읽음 (다음 실행부터 적용)"""
        self.custom_dataset_json, self.custom_spandata = json_path, xlsx_path
        self.is_custom_mode.set(True)
        if self.runner:
            self.runner.iscustommode = 1
            self.runner.custom_dataset_json, self.runner.custom_spandata = json_path, xlsx_path
        self.on_load_dataset()
        self.log_append("커스텀 데이터셋 지정: 다음 실행부터 적용됩니다 (지금 전주는 다시 실행하거나 "
                        "'자동 구성으로 되돌리기'로 반영)", "INFO")