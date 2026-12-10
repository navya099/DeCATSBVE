import tkinter as tk

import numpy as np
from matplotlib import pyplot as plt
from matplotlib.backends._backend_tk import NavigationToolbar2Tk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from tkinter import filedialog, messagebox

from matplotlib.collections import LineCollection

from core.model_rebuilder import alignment_for, rebuild
from event.events import MODEL_CHANGED, POLE_SELECTED, POLES_SELECTED
from core.pole import pole_edit
from core.pole import pole_units
from xref_module.dxf_controller.dxf_controller import DXFController
from xref_module.preview.preview_sevice import PreviewService
from xref_module.preview.preview_viewer import PreviewViewer
from core.tracks import track_keys, track_label
from gui.flow import FlowFrame
from core.alignment.rail_alignment import rail_segments


class PlotPoleMap(tk.Frame):
    def __init__(self, runner, events=None, master=None):
        super().__init__(master)
        self.selected_epole = None
        self.selected_epoles = []      # 같은 측점의 본선+상선 (미리보기·도면 저장 대상)
        self.selected_pole_scatter = None
        self.sel_xy = None
        self.selected_pole = None
        self.runner = runner
        self.events = events
        if self.events:
            self.events.bind(POLE_SELECTED, self.on_pole_selected)
            self.events.bind(POLES_SELECTED, self.on_poles_selected)
            self.events.bind(MODEL_CHANGED, self.on_model_changed)

        # Matplotlib Figure/Axes 생성
        plt.rcParams['font.family'] = 'Malgun Gothic'
        plt.rcParams['axes.unicode_minus'] = False

        self.fig, self.ax = plt.subplots(figsize=(8,8))
        # 아래쪽(버튼·툴바)이 그림보다 먼저 자리를 잡고, 버튼은 폭이 모자라면 줄을 넘긴다 (gui/flow.py)
        # — 그림이 먼저 pack(expand) 되면 낮은 해상도에서 버튼·툴바가 높이 0 으로 밀려 보이지 않았다
        bottom = tk.Frame(self)
        bottom.pack(side="bottom", fill="x")
        self.canvas = FigureCanvasTkAgg(self.fig, master=self)
        # 그림의 요청 크기(8×8 인치)가 창 배치를 키우지 않게 — 남는 자리를 채운다
        self.canvas.get_tk_widget().configure(width=1, height=1)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)

        # 배치도 클릭으로 전주 선택: 가장 가까운 전주(복주는 앞/뒤 각각)를 select_callback(트랙, 행 키) 으로 알림
        # (메인 앱이 편집기 테이블 선택에 연결 → 다른 화면도 그 선택을 따라감)
        self.select_callback = None
        self.pick_tolerance_px = 12
        self.canvas.mpl_connect('button_press_event', self.on_click)

        # 이동·미리보기·도면 버튼
        buttons = FlowFrame(bottom)
        buttons.pack(fill="x")
        for text, command in (("-1m", self.move_left), ("+1m", self.move_right),
                              ("전주 미리보기", self.show_preview), ("도면 저장", self.save_dxf)):
            buttons.add(tk.Button(buttons, text=text, command=command))

        # 툴바 (확대·이동·저장)
        toolbar = NavigationToolbar2Tk(self.canvas, bottom, pack_toolbar=False)
        toolbar.update()
        toolbar.pack(side="bottom", fill="x")
        self.toolbar = toolbar

        # ✅ 미리보기 뷰어를 한 번만 생성
        self.viewer = PreviewViewer()
        self.viewer.set_projection('front')

        self.service = PreviewService()

    def _require_selection(self, title):
        if not self.selected_epoles:
            messagebox.showwarning(title, '편집기 테이블에서 전주를 먼저 선택하세요.')
            return False
        return True

    def _build_preview(self):
        """선택한 측점의 미리보기 오브젝트 (선택 전주와 같은 측점의 모든 트랙 + 정거장이면 기둥·빔). 반환: 누락 목록.
        트랙은 실제 레일 위치(본선 기준 x)에 놓는다 — 이전: 본선 0, 그 밖은 모두 선로중심간격 위치"""
        from core.station.portal import track_offset
        self.viewer.objects.clear()
        missing_all = []
        direction = 1 if self.runner.track_direction['main'] == -1 else -1
        for epole in self.selected_epoles:
            pole = epole.pole
            offset = track_offset(self.runner, pole.track, pole.pos)
            try:        # 350급 파라메트릭 브래킷 지름·색 (데이터셋)
                self.service.parametric_settings = self.runner.dataprocessor.get_bracket_parametric()
                self.service.mast_settings = self.runner.dataprocessor.get_mast_parametric()
            except (AttributeError, ValueError):
                self.service.parametric_settings = self.service.mast_settings = None
            result = self.service.build(pole, 0 if pole.track == 'main' else 1, self.runner.track_distance, direction,
                                        mode=self.runner.track_mode, idxlib=self.runner.idxlib, offset_x=offset)
            for obj in result.objects:
                self.viewer.add_object(obj)
            missing_all.extend(result.missing)
        positions = {e.pole.pos for e in self.selected_epoles if getattr(e.pole, 'support', 'mast') == 'beam'}
        for portal in getattr(self.runner, 'station_portals', None) or []:
            if portal.pos in positions:
                result = self.service.build_portal(portal, idxlib=self.runner.idxlib,
                                                   settings=self.runner.dataprocessor.get_station_settings())
                for obj in result.objects:
                    self.viewer.add_object(obj)
                missing_all.extend(result.missing)
        return missing_all

    @staticmethod
    def _warn_missing(missing_all):
        if missing_all:
            messagebox.showwarning(
                '일부 파일 누락',
                '다음 파일을 찾을 수 없습니다:\n\n' + '\n'.join(missing_all[:15])
                + (f'\n… 외 {len(missing_all) - 15}건' if len(missing_all) > 15 else '')
                + "\n\n(BVE Object 폴더는 '유틸리티 > BVE Object 폴더 지정'에서 바꿀 수 있습니다)"
            )

    def show_preview(self):
        if not self._require_selection('전주 미리보기'):
            return
        self._warn_missing(self._build_preview())
        self.viewer.draw()
        self._pump_preview()

    PREVIEW_EVENT_MS = 30

    def _pump_preview(self):
        """미리보기(Qt) 창이 열려 있는 동안 Tk 타이머로 Qt 이벤트 처리 (Qt 이벤트 루프가 따로 돌지 않음)"""
        if getattr(self, '_preview_pumping', False):
            return
        self._preview_pumping = True

        def tick():
            try:
                self.viewer.process_events()
                if self.viewer.is_open() and self.winfo_exists():
                    self.after(self.PREVIEW_EVENT_MS, tick)
                    return
            except Exception as e:  # noqa: BLE001 - 창이 닫히는 중 등
                print(f'[미리보기 이벤트 처리 중단] {e}')
            self._preview_pumping = False
        self.after(self.PREVIEW_EVENT_MS, tick)

    def save_dxf(self):
        """선택 전주 도면(DXF) 저장 — 저장 위치를 묻는다 (이전: c:/temp 고정, 폴더가 없으면 실패)"""
        if not self._require_selection('도면 저장'):
            return
        first = self.selected_epoles[0]
        default_name = pole_units.unit_label(first.pole, getattr(first, 'which', None))
        filename = filedialog.asksaveasfilename(
            title='도면 저장 (DXF)', defaultextension='.dxf', initialfile=f'{default_name}.dxf',
            filetypes=[('DXF', '*.dxf'), ('모든 파일', '*.*')])
        if not filename:
            return
        try:
            self._warn_missing(self._build_preview())
        except Exception as e:
            messagebox.showwarning(
                '예외 발생',
                f'save_dxf 처리중 예외가 발생했습니다. {e}'
            )
            return

        try:
            dxfmgr = DXFController()
            dxfmgr.export_dxf(self.viewer.objects, filename, option='2d')
            messagebox.showinfo("도면 저장 완료", f"DXF 저장 완료: {filename}")
        except Exception as e:
            messagebox.showerror("저장 실패", f"DXF 저장 중 오류 발생:\n{e}")


    def draw_alignment(self):
        # 본선 선형
        if self.runner.polyline_with_sta:
            # (x, y) 좌표 쌍을 라인 세그먼트로 변환
            points = [(x, y) for _, x, y, _ in self.runner.polyline_with_sta]
            segments = [(points[i], points[i + 1]) for i in range(len(points) - 1)]
            lc = LineCollection(segments, colors="gray", linewidths=1, label="본선 선형")
            self.ax.add_collection(lc)

        # 상선 선형
        if self.runner.track_mode == "double" and self.runner.offset_line_with_25:
            points_sub = [(p[1], p[2]) for p in self.runner.offset_line_with_25]
            segments_sub = [(points_sub[i], points_sub[i + 1]) for i in range(len(points_sub) - 1)]
            lc_sub = LineCollection(segments_sub, colors="blue", linewidths=1, linestyles="--", label="상선 선형")
            self.ax.add_collection(lc_sub)

        # rail_info 의 그 밖의 레일 (정거장 다선 선로 후보): 레일이 그려지는 블록만
        self.draw_rails()

        self.ax.autoscale()  # 좌표 범위 자동 조정
        self.ax.legend()
        self.canvas.draw_idle()

    RAIL_COLORS = ['tab:orange', 'tab:purple', 'tab:brown', 'tab:pink', 'tab:olive', 'tab:cyan', 'tab:red']

    def draw_rails(self):
        """rail_info 레일(본선·상선 제외)을 레일이 그려지는 블록만 점선으로. 레일마다 색·범례 '레일 N'"""
        rails = getattr(self.runner, 'rail_alignments', None) or {}
        sub_key = getattr(self.runner, 'sub_rail_key', None) if self.runner.track_mode == 'double' else None
        colors = iter(self.RAIL_COLORS * 20)
        for key, segments in rail_segments(rails, skip=(sub_key,)).items():
            self.ax.add_collection(LineCollection(segments, colors=next(colors), linewidths=1,
                                                  linestyles=":", label=f"레일 {key}"))

    # 트랙별 전주 표시 (본선 파랑 o, 상선 초록 ^, 다선 선로는 차례로 다른 색)
    TRACK_STYLE = {'main': ('blue', 'o'), 'sub': ('green', '^')}
    EXTRA_STYLES = [('purple', 's'), ('orange', 'D'), ('brown', 'v'), ('teal', 'P'), ('magenta', 'X')]

    def draw_poles(self):
        if not self.runner.poledata:
            return
        extra = iter(self.EXTRA_STYLES * 10)
        for track in track_keys(self.runner):
            coords = np.array(self.unit_coords(track))
            if len(coords) == 0:
                continue
            color, marker = self.TRACK_STYLE.get(track) or next(extra)
            self.ax.scatter(coords[:, 0], coords[:, 1], c=color, marker=marker, label=f"{track_label(track)} 전주")

        self.ax.legend()
        self.canvas.draw_idle()

    def unit_coords(self, track):
        """실제 전주 좌표 목록 (복주 지지점은 앞·뒤 전주 2개)"""
        al = alignment_for(self.runner, track)
        return [u.coord(al) for u in pole_units.track_units(self.runner.poledata.get(track, []))]

    def nearest_unit(self, x_px, y_px):
        """화면 좌표(픽셀) → 가장 가까운 전주 단위 (트랙, PoleUnit). 허용 거리 밖이면 None"""
        if not self.runner or not self.runner.poledata:
            return None
        best = None
        to_px = self.ax.transData.transform
        for track, poles in self.runner.poledata.items():
            al = alignment_for(self.runner, track)
            units = pole_units.track_units(poles)
            if not units:
                continue
            coords = np.array([u.coord(al) for u in units], dtype=float)
            px = to_px(coords)
            d = np.hypot(px[:, 0] - x_px, px[:, 1] - y_px)
            i = int(np.argmin(d))
            if d[i] <= self.pick_tolerance_px and (best is None or d[i] < best[0]):
                best = (float(d[i]), track, units[i])
        return None if best is None else (best[1], best[2])

    def on_click(self, event):
        """왼쪽 클릭 → 가까운 전주 선택 (확대/이동 도구를 쓰는 중이면 무시)"""
        if event.button != 1 or event.inaxes is not self.ax or event.dblclick:
            return
        if getattr(self.toolbar, 'mode', ''):
            return
        found = self.nearest_unit(event.x, event.y)
        if found is None or self.select_callback is None:
            return
        track, unit = found
        self.select_callback(track, unit.key)

    def update_plot(self):
        self.ax.clear()
        self.ax.set_title("전주 위치 맵")
        self.ax.set_xlabel("X좌표")
        self.ax.set_ylabel("Y좌표")

        self.draw_alignment()
        self.draw_poles()
        self.canvas.draw_idle()

    def on_model_changed(self):
        """데이터 변경 시 배치도 다시 그리기 (선택 전주 강조 유지)"""
        if not self.runner:
            return
        self.update_plot()
        # ax.clear() 로 기존 강조 표시가 지워졌으므로 새로 만든다
        self.selected_pole_scatter = None
        self.selected_pole_text = None
        if self.selected_pole is not None and not any(
                p is self.selected_pole for poles in (self.runner.poledata or {}).values() for p in poles):
            self.selected_pole = self.selected_epole = None   # 삭제된 전주 (예: 정거장 삭제로 없어진 선로 지지점)
        if self.selected_pole is not None:
            self.highlight_pole(self.selected_pole.pos, getattr(self.selected_epole, 'which', None),
                                pole=self.selected_pole)

    def highlight_pole(self, pos, which=None, pole=None):
        """선택 전주 강조. 복주면 which(0 앞 / 1 뒤) 전주 위치에, 전주번호도 '-F' / '-B'"""
        if pole is None:
            pole = next((p for poles in self.runner.poledata.values() for p in poles if p.pos == pos), None)
        if pole is None:
            self.canvas.draw_idle()
            return
        self.selected_pole = pole
        unit = pole_units.PoleUnit(pole, which if getattr(pole, 'twin', None) is not None else None)
        self.sel_xy = unit.coord(alignment_for(self.runner, pole.track))
        label = unit.label

        if self.selected_pole_scatter:
            self.selected_pole_scatter.set_offsets([self.sel_xy])  # 기존 강조 위치 갱신
        else:
            self.selected_pole_scatter = self.ax.scatter(self.sel_xy[0], self.sel_xy[1], c="red", s=100, zorder=5)
        if getattr(self, "selected_pole_text", None):
            self.selected_pole_text.set_position(self.sel_xy)
            self.selected_pole_text.set_text(label)
        else:
            self.selected_pole_text = self.ax.text(self.sel_xy[0], self.sel_xy[1], label)

        # 뷰포트: 선택 전주가 이미 화면 안이면 확대 상태 유지 (배치도 클릭 선택), 밖이면 ±50m 로 이동
        (x0, x1), (y0, y1) = sorted(self.ax.get_xlim()), sorted(self.ax.get_ylim())
        visible = x0 <= self.sel_xy[0] <= x1 and y0 <= self.sel_xy[1] <= y1 and (x1 - x0) <= 400
        if not visible:
            self.ax.set_xlim(self.sel_xy[0] - 50, self.sel_xy[0] + 50)
            self.ax.set_ylim(self.sel_xy[1] - 50, self.sel_xy[1] + 50)
        self.canvas.draw_idle()

    def on_pole_selected(self, epole):
        self.selected_epole = epole
        self.highlight_pole(epole.pole.pos, getattr(epole, 'which', None), pole=epole.pole)

    def on_poles_selected(self, epoles):
        self.selected_epoles = epoles

    def move_left(self):
        self._move_pole(-1)

    def move_right(self):
        self._move_pole(+1)

    def _move_pole(self, delta):
        """선택 전주를 delta(m) 만큼 이동 (검증 후에만 반영, 구성품·전선 편집 유지)"""
        if not self.selected_epole:
            return
        pole = self.selected_epole.pole
        try:
            notices = pole_edit.move_pole(self.runner, pole, pole.pos + delta, alignment_for(self.runner, pole.track))
        except ValueError as e:
            messagebox.showerror('전주 이동', f'{pole.post_number}: {e}')
            return
        self.selected_pole = pole
        rebuild(self.runner)
        self.runner.log(f"전주 {pole.post_number} 이동 완료: {pole.pos}")
        for notice in notices:
            self.runner.log(notice)
        if self.events:
            self.events.emit(MODEL_CHANGED)
        else:
            self.on_model_changed()