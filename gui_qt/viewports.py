"""평면·종단·단면 뷰포트 (pyqtgraph) 와 뷰포트 배치(4분할 ↔ 한 칸 크게). 3D 는 view3d.py"""
import numpy as np
import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from core.alignment.alignment import as_alignment
from core.drawing.scene import Scene, plan_scene, profile_scene
from core.model_rebuilder import alignment_for
from core.pole import pole_edit
from core.tracks import track_keys, track_label
from gui_qt import commands, theme
from gui_qt.document import Signal
from xref_module.preview.mesh_scene import section_scene

PICK_PX = 14            # 클릭에서 이 픽셀 안의 전주를 고른다
MAX_LABELS = 60         # 화면에 이보다 많은 전주가 보이면 전주번호를 숨긴다


class ViewportFrame(QtWidgets.QFrame):
    """뷰포트 공통 틀: 제목줄(전체 보기·크게)과 보일 때만 그리기"""
    maximize_requested = Signal(object)
    hovered = Signal(str)
    title = ''

    def __init__(self, document):
        super().__init__()
        self.document = document
        self.scene = Scene()
        self._stale = False              # 숨어 있는 동안 바뀜 → 보일 때 다시 그림
        self.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.header = QtWidgets.QWidget()
        self.header.setToolTip('두 번 클릭: 크게 / 원래대로')
        self.bar = QtWidgets.QHBoxLayout(self.header)
        self.bar.setContentsMargins(8, 3, 4, 3)
        name = QtWidgets.QLabel(f'<b>{self.title}</b>')
        self.bar.addWidget(name)
        self.bar.addStretch(1)
        fit = QtWidgets.QToolButton()
        fit.setText('전체 보기')
        fit.clicked.connect(lambda: self.fit())
        self.bar.addWidget(fit)
        self.btn_max = QtWidgets.QToolButton()
        self.btn_max.setText('크게')
        self.btn_max.clicked.connect(lambda: self.maximize_requested.emit(self))
        self.bar.addWidget(self.btn_max)
        layout.addWidget(self.header)
        self.header.installEventFilter(self)

    def fit(self):
        raise NotImplementedError

    def eventFilter(self, watched, event):
        if watched is self.header and event.type() == QtCore.QEvent.Type.MouseButtonDblClick:
            self.maximize_requested.emit(self)
            return True
        return super().eventFilter(watched, event)


class MissingLabel(QtWidgets.QLabel):
    """찾지 못한 오브젝트 수 (마우스를 올리면 목록)"""

    def show_missing(self, missing):
        self.setText(f'<span style="color:#facc15">누락 {len(missing)}</span>' if missing else '')
        extra = f'\n… 외 {len(missing) - 20}건' if len(missing) > 20 else ''
        self.setToolTip('찾지 못한 오브젝트 파일\n' + '\n'.join(missing[:20]) + extra if missing else '')


class DragBox(pg.ViewBox):
    """고른 전주에서 시작한 왼쪽 끌기는 전주 옮기기로, 그 밖은 화면 이동으로"""
    drag = None                     # PoleDrag

    def mouseDragEvent(self, ev, axis=None):
        if self.drag is None or axis is not None or ev.button() != QtCore.Qt.MouseButton.LeftButton:
            return super().mouseDragEvent(ev, axis)
        if ev.isStart():
            start = self.mapSceneToView(ev.buttonDownScenePos())
            self.drag.begin(start.x(), start.y())
        if not self.drag.active:
            if self.drag.cancelled:                 # Esc 로 그만둔 끌기의 나머지는 버린다
                ev.accept()
                self.drag.cancelled = not ev.isFinish()
                return None
            return super().mouseDragEvent(ev, axis)
        ev.accept()
        now = self.mapSceneToView(ev.scenePos())
        self.drag.move(now.x(), now.y())
        if ev.isFinish():
            self.drag.finish()
        return None


class PoleDrag:
    """평면·종단에서 고른 전주를 끌어 측점 옮기기 (1m 단위). 놓을 때까지는 자리만 보이고 데이터는 그대로"""

    def __init__(self, viewport):
        self.viewport = viewport
        self.active = self.cancelled = False
        self.pos = self.problem = None
        self.ghost = pg.ScatterPlotItem(size=16, pen=pg.mkPen(theme.TEXT, width=2), brush=None)
        self.text = pg.TextItem(anchor=(0.5, 1.6), fill=pg.mkBrush(theme.PANEL))
        for item in (self.ghost, self.text):
            item.setZValue(30)

    def begin(self, x, y):
        """고른 전주 위에서 누른 것이면 시작"""
        view, doc = self.viewport, self.viewport.document
        self.active = self.cancelled = False
        i = None if doc.key is None else view.scene.index_of(doc.track, doc.key)
        if i is None:
            return False
        px, py = view.plot.vb.viewPixelSize()
        cx, cy = view.scene.coords[i]
        if np.hypot((cx - x) / px, (cy - y) / py) > PICK_PX:
            return False
        self.unit = view.scene.units[i][1]
        self.track, self.key, self.coord = doc.track, doc.key, (cx, cy)
        self.alignment = as_alignment(alignment_for(doc.runner, doc.track))
        poles = doc.runner.poledata[doc.track]
        k = next(n for n, p in enumerate(poles) if p is self.unit.pole)
        self.before = poles[k - 1].pos if k else None
        self.after = poles[k + 1].pos if k + 1 < len(poles) else None
        self.pos, self.problem = self.unit.pole.pos, None
        self.active = True
        view.plot.addItem(self.ghost, ignoreBounds=True)
        view.plot.addItem(self.text, ignoreBounds=True)
        return True

    def range(self):
        """끌 수 있는 측점 범위: 앞뒤 전주 사이 (노선 끝 전주는 200m 까지)"""
        pos = self.unit.pole.pos
        low = self.before if self.before is not None else pos - 200
        high = self.after if self.after is not None else pos + 200
        return max(low, self.alignment.start), min(high, self.alignment.end)

    def move(self, x, y):
        pole, offset = self.unit.pole, self.unit.station - self.unit.pole.pos
        low, high = self.range()
        station = self.viewport.station_at(self.alignment, x, y, low, high)
        self.pos = int(round(station - offset))
        self.problem = None
        if self.pos != pole.pos:
            try:
                pole_edit.check_moves(self.viewport.document.runner, [(pole, self.pos)], self.alignment)
            except ValueError as e:
                self.problem = str(e)
        at = min(max(self.pos + offset, self.alignment.start), self.alignment.end)
        spot = self.viewport.place_at(self.alignment, self.unit, at, self.coord)
        color = theme.SELECTED if self.problem else theme.TEXT
        self.ghost.setData([spot[0]], [spot[1]], pen=pg.mkPen(color, width=2))
        spans = [f'{name} {abs(self.pos - p):g}m' for name, p in (('앞', self.before), ('뒤', self.after))
                 if p is not None]
        self.text.setText('\n'.join([f'{self.unit.label}  {pole.pos} → {self.pos}m   {"  ".join(spans)}']
                                    + ([self.problem] if self.problem else [])), color=color)
        self.text.setPos(*spot)

    def finish(self):
        doc, track, key, pos = self.viewport.document, self.track, self.key, self.pos
        moved = pos != self.unit.pole.pos
        self._clear()
        if moved:                   # 마우스 처리가 끝난 뒤에 (편집하면 그래프를 다시 그림)
            QtCore.QTimer.singleShot(0, lambda: commands.move_pole(doc, track, key, pos))

    def cancel(self):
        if self.active:
            self._clear()
            self.cancelled = True

    def _clear(self):
        self.active = False
        for item in (self.ghost, self.text):
            self.viewport.plot.removeItem(item)


class Viewport(ViewportFrame):
    """2D 그래프 뷰포트. 하위 클래스가 build_scene 으로 좌표를 만든다"""

    def __init__(self, document):
        super().__init__(document)
        self._labels = []
        self.view = pg.PlotWidget(background=theme.BACKGROUND, viewBox=DragBox())
        self.plot = self.view.getPlotItem()
        self.plot.hideButtons()
        self.plot.showGrid(x=True, y=True, alpha=0.15)
        self.layout().addWidget(self.view, 1)
        self.marker = pg.ScatterPlotItem(size=16, pen=pg.mkPen(theme.SELECTED, width=2), brush=None)
        self.marker.setZValue(20)
        self.plot.scene().sigMouseClicked.connect(self._clicked)
        self.plot.scene().sigMouseMoved.connect(self._moved)
        self.plot.vb.sigRangeChanged.connect(self._update_labels)
        document.model_changed.connect(lambda: self.reload(fit=document.opening))
        document.selection_changed.connect(self.show_selection)

    def enable_drag(self):
        """고른 전주 끌어 옮기기 (하위 클래스가 station_at·place_at 을 정의)"""
        self.drag = PoleDrag(self)
        self.plot.vb.drag = self.drag
        self.header.setToolTip('두 번 클릭: 크게 / 원래대로\n고른 전주를 끌면 측점 이동 (Esc 취소)')
        escape = QtWidgets.QShortcut if hasattr(QtWidgets, 'QShortcut') else QtGui.QShortcut
        self._escape = escape(QtGui.QKeySequence('Esc'), self, self.drag.cancel,
                              context=QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)

    def station_at(self, alignment, x, y, low, high):
        raise NotImplementedError

    def place_at(self, alignment, unit, station, coord):
        raise NotImplementedError

    # ── 그리기 ───────────────────────────────────────
    def build_scene(self, runner):
        raise NotImplementedError

    def reload(self, fit=True):
        runner = self.document.runner
        self.scene = Scene() if runner is None else self.build_scene(runner)
        self.plot.clear()
        self._labels = []
        self.plot.addItem(self.marker)
        tracks = track_keys(runner) if runner is not None else []
        for track, points in self.scene.lines.items():
            self.plot.plot(points[:, 0], points[:, 1], pen=pg.mkPen(theme.track_color(tracks, track), width=1.5))
        for layer, points in self.scene.segments.items():
            self.plot.plot(points[:, 0], points[:, 1], connect='pairs', pen=pg.mkPen(theme.LAYER_COLORS[layer]))
        for layer, points in self.scene.points.items():
            self.plot.addItem(pg.ScatterPlotItem(points[:, 0], points[:, 1], size=7, pen=None,
                                                 brush=theme.LAYER_COLORS[layer]))
        self._draw_poles(tracks)
        if fit:
            self.fit()
        self._update_labels()

    def _draw_poles(self, tracks):
        """전주 점 (트랙마다 색)"""
        names = np.array([t for t, _ in self.scene.units])
        for track in tracks:
            points = self.scene.coords[names == track] if len(names) else []
            if len(points):
                self.plot.addItem(pg.ScatterPlotItem(points[:, 0], points[:, 1], size=6, pen=None,
                                                     brush=theme.track_color(tracks, track)))

    def fit(self):
        self.plot.vb.autoRange(items=[i for i in self.plot.items if i is not self.marker and i not in self._labels])

    def _update_labels(self, *_):
        """보이는 전주가 적을 때만 전주번호 (전체 보기에서 글자가 겹치지 않게)"""
        for item in self._labels:
            self.plot.removeItem(item)
        self._labels = []
        if not len(self.scene.coords):
            return
        (x0, x1), (y0, y1) = self.plot.vb.viewRange()
        c = self.scene.coords
        shown = np.nonzero((c[:, 0] >= x0) & (c[:, 0] <= x1) & (c[:, 1] >= y0) & (c[:, 1] <= y1))[0]
        if len(shown) > MAX_LABELS:
            return
        tracks = track_keys(self.document.runner)
        for i in shown:
            track, unit = self.scene.units[i]
            below = tracks.index(track) % 2 == 1        # 나란한 두 선로의 번호가 겹치지 않게 위·아래로
            text = pg.TextItem(unit.label, color=theme.track_color(tracks, track),
                               anchor=(0.5, -0.3 if below else 1.3))
            text.setPos(*c[i])
            self.plot.addItem(text, ignoreBounds=True)
            self._labels.append(text)

    # ── 선택 ─────────────────────────────────────────
    def show_selection(self, source=None):
        doc = self.document
        i = None if doc.key is None else self.scene.index_of(doc.track, doc.key)
        if i is None:
            self.marker.setData([], [])
            return
        x, y = self.scene.coords[i]
        self.marker.setData([x], [y])
        if source is not self and source is not doc:          # doc: 편집 뒤 다시 알림 — 보던 자리 유지
            self.focus(x, y)

    def focus(self, x, y):
        raise NotImplementedError

    def pick(self, x, y):
        """그래프 좌표에서 가까운 전주 선택 (PICK_PX 안에 없으면 선택 그대로). 반환: 골랐으면 True"""
        px, py = self.plot.vb.viewPixelSize()
        i, distance = self.scene.nearest(x, y, 1 / px, 1 / py)
        if i is None or distance > PICK_PX:
            return False
        track, unit = self.scene.units[i]
        self.document.select(track, unit.key, self)
        return True

    def _clicked(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton and self.plot.vb.sceneBoundingRect().contains(
                event.scenePos()):
            p = self.plot.vb.mapSceneToView(event.scenePos())
            self.pick(p.x(), p.y())

    def hover_text(self, x, y):
        raise NotImplementedError

    def _moved(self, pos):
        if self.plot.vb.sceneBoundingRect().contains(pos):
            p = self.plot.vb.mapSceneToView(pos)
            self.hovered.emit(self.hover_text(p.x(), p.y()))


class PlanViewport(Viewport):
    title = '평면'
    FOCUS = 150.0           # 다른 화면에서 고르면 ±150m

    def __init__(self, document):
        super().__init__(document)
        self.plot.setAspectLocked(True)
        self.enable_drag()

    def build_scene(self, runner):
        return plan_scene(runner)

    def station_at(self, alignment, x, y, low, high):
        return alignment.nearest_station(x, y, low, high)

    def place_at(self, alignment, unit, station, coord):
        return alignment.offset_point(station, unit.pole.gauge)

    def focus(self, x, y):
        (x0, x1), (y0, y1) = self.plot.vb.viewRange()
        if x0 <= x <= x1 and y0 <= y <= y1 and x1 - x0 <= self.FOCUS * 6:
            return          # 이미 잘 보이면 확대 상태 유지
        self.plot.vb.setRange(xRange=(x - self.FOCUS, x + self.FOCUS), yRange=(y - self.FOCUS / 2, y + self.FOCUS / 2))

    def hover_text(self, x, y):
        return f'평면  X {x:,.2f}  Y {y:,.2f}'


class ProfileViewport(Viewport):
    title = '종단'
    FOCUS = 200.0

    def __init__(self, document):
        self.track = None
        super().__init__(document)
        self.enable_drag()
        self.track_combo = QtWidgets.QComboBox()
        self.track_combo.setToolTip('종단에 보일 트랙')
        self.track_combo.activated.connect(lambda i: self.set_track(self.track_combo.itemData(i)))
        self.bar.insertWidget(1, self.track_combo)

    def build_scene(self, runner):
        tracks = [t for t in track_keys(runner) if runner.poledata[t]]
        if self.track not in tracks:
            self.track = tracks[0] if tracks else None
        self.track_combo.clear()
        for t in tracks:
            self.track_combo.addItem(track_label(t), t)
        self.track_combo.setCurrentIndex(self.track_combo.findData(self.track))
        return profile_scene(runner, self.track)

    def station_at(self, alignment, x, y, low, high):
        return min(max(x, low), high)

    def place_at(self, alignment, unit, station, coord):
        return station, coord[1] + alignment.elevation(station) - alignment.elevation(unit.station)

    def set_track(self, track):
        """종단 트랙 바꾸기 (보고 있던 측점 범위는 유지)"""
        if track == self.track or self.document.runner is None:
            return
        self.track = track
        self.reload(fit=False)
        self.show_selection(self)

    def show_selection(self, source=None):
        doc = self.document
        if doc.key is not None and doc.track != self.track:
            self.set_track(doc.track)            # 다른 트랙 전주를 고르면 그 트랙 종단으로
        super().show_selection(source)

    def focus(self, x, y):
        (x0, x1), (y0, y1) = self.plot.vb.viewRange()
        if x0 <= x <= x1 and y0 <= y <= y1 and x1 - x0 <= self.FOCUS * 6:
            return
        self.plot.vb.setRange(xRange=(x - self.FOCUS, x + self.FOCUS), yRange=(y - 12, y + 12))

    def hover_text(self, x, y):
        return f'종단({track_label(self.track) if self.track else "-"})  측점 {x:,.1f}m  높이 {y:,.2f}m'


class SectionViewport(Viewport):
    """선택한 전주 측점의 단면 (본선 기준 x, 레일면 위 높이): 전주·브래킷·설비, 레일·건축한계·노반, 전선 자리"""
    title = '단면'

    def __init__(self, document):
        self._shown = None                       # 지금 그린 측점
        super().__init__(document)
        self.plot.setAspectLocked(True)
        self.caption = QtWidgets.QLabel()
        self.missing = MissingLabel()
        self.bar.insertWidget(1, self.caption)
        self.bar.insertWidget(2, self.missing)
        for k, (text, tip, delta) in enumerate((('◀', '앞 전주 (Alt+←)', -1), ('▶', '다음 전주 (Alt+→)', 1))):
            button = QtWidgets.QToolButton()
            button.setText(text)
            button.setToolTip(tip)
            button.clicked.connect(lambda _checked=False, d=delta: document.step(d))
            self.bar.insertWidget(4 + k, button)

    def build_scene(self, runner):
        unit = self.document.unit
        if unit is None:
            self._shown = None
            self.caption.setText('전주를 고르세요')
            self.missing.show_missing([])
            return Scene()
        scene, missing = section_scene(runner, self.document.previews, unit.pole)
        self._shown = unit.pole.pos
        self.caption.setText(f'측점 {unit.pole.pos}  {unit.pole.structure}')
        self.missing.show_missing(missing)
        return scene

    def reload(self, fit=True):
        if not self.isVisible():
            self._stale = True
            return
        self._stale = False
        super().reload(fit)

    def showEvent(self, event):
        super().showEvent(event)
        if self._stale:
            self.reload()
            self.show_selection()

    def show_selection(self, source=None):
        unit = self.document.unit
        pos = None if unit is None else unit.pole.pos
        if pos != self._shown:
            self.reload(fit=self._shown is None)         # 측점을 옮겨도 확대 상태 유지 (전주끼리 비교)
        super().show_selection(source)

    def fit(self):
        """전주·선로가 보이는 범위 (노반 단면은 넓어서 기준으로 삼지 않음)"""
        xs = list(self.scene.coords[:, 0]) + [p for v in self.scene.points.values() for p in v[:, 0]] + [0.0]
        self.plot.vb.setRange(xRange=(min(xs) - 3, max(xs) + 3), yRange=(-1.5, 10.5))

    def focus(self, x, y):
        pass

    def hover_text(self, x, y):
        return f'단면  본선에서 {x:+.3f}m  레일면 위 {y:.3f}m'


class ViewportArea(QtWidgets.QSplitter):
    """뷰포트 4분할 (rows: 줄마다 뷰포트 목록), 한 칸을 크게/원래대로"""

    def __init__(self, rows):
        super().__init__(QtCore.Qt.Orientation.Vertical)
        self.maximized = None
        self.rows = []
        self.viewports = []
        for row in rows:
            splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
            splitter.setChildrenCollapsible(False)
            for v in row:
                splitter.addWidget(v)
                v.setMinimumSize(200, 120)
                v.maximize_requested.connect(self.toggle)
                self.viewports.append(v)
            splitter.setSizes([1000] * len(row))
            self.addWidget(splitter)
            self.rows.append((splitter, list(row)))
        self.setSizes([1000] * len(self.rows))
        self.setChildrenCollapsible(False)

    def toggle(self, viewport):
        self.maximized = None if self.maximized is viewport else viewport
        for splitter, row in self.rows:
            for v in row:
                v.setVisible(self.maximized in (None, v))
                v.btn_max.setText('원래대로' if v is self.maximized else '크게')
            splitter.setVisible(self.maximized is None or self.maximized in row)
