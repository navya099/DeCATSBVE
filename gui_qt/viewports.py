"""평면·종단 뷰포트 (pyqtgraph) 와 뷰포트 배치(나란히 보기 ↔ 한 칸 크게)"""
import numpy as np
import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtWidgets

from core.drawing.scene import Scene, plan_scene, profile_scene
from core.tracks import track_keys, track_label
from gui_qt import theme
from gui_qt.document import Signal

PICK_PX = 14            # 클릭에서 이 픽셀 안의 전주를 고른다
MAX_LABELS = 60         # 화면에 이보다 많은 전주가 보이면 전주번호를 숨긴다


class Viewport(QtWidgets.QFrame):
    """제목줄 + 그래프. 하위 클래스가 build_scene 으로 좌표를 만든다"""
    maximize_requested = Signal(object)
    hovered = Signal(str)
    title = ''

    def __init__(self, document):
        super().__init__()
        self.document = document
        self.scene = Scene()
        self._labels = []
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
        fit.clicked.connect(self.fit)
        self.bar.addWidget(fit)
        self.btn_max = QtWidgets.QToolButton()
        self.btn_max.setText('크게')
        self.btn_max.clicked.connect(lambda: self.maximize_requested.emit(self))
        self.bar.addWidget(self.btn_max)
        layout.addWidget(self.header)
        self.header.installEventFilter(self)

        self.view = pg.PlotWidget(background=theme.BACKGROUND)
        self.plot = self.view.getPlotItem()
        self.plot.hideButtons()
        self.plot.showGrid(x=True, y=True, alpha=0.15)
        layout.addWidget(self.view, 1)
        self.marker = pg.ScatterPlotItem(size=16, pen=pg.mkPen(theme.SELECTED, width=2), brush=None)
        self.marker.setZValue(20)
        self.plot.scene().sigMouseClicked.connect(self._clicked)
        self.plot.scene().sigMouseMoved.connect(self._moved)
        self.plot.vb.sigRangeChanged.connect(self._update_labels)
        document.model_changed.connect(self.reload)
        document.selection_changed.connect(self.show_selection)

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
        if source is not self:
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

    def eventFilter(self, watched, event):
        if watched is self.header and event.type() == QtCore.QEvent.Type.MouseButtonDblClick:
            self.maximize_requested.emit(self)
            return True
        return super().eventFilter(watched, event)


class PlanViewport(Viewport):
    title = '평면'
    FOCUS = 150.0           # 다른 화면에서 고르면 ±150m

    def __init__(self, document):
        super().__init__(document)
        self.plot.setAspectLocked(True)

    def build_scene(self, runner):
        return plan_scene(runner)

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
        self.plot.vb.setMouseEnabled(x=True, y=True)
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


class ViewportArea(QtWidgets.QSplitter):
    """뷰포트들을 나눠 보이고, 한 칸을 크게/원래대로"""

    def __init__(self, viewports):
        super().__init__(QtCore.Qt.Orientation.Vertical)
        self.viewports = list(viewports)
        self.maximized = None
        for v in self.viewports:
            self.addWidget(v)
            v.maximize_requested.connect(self.toggle)
        self.setChildrenCollapsible(False)

    def toggle(self, viewport):
        self.maximized = None if self.maximized is viewport else viewport
        for v in self.viewports:
            v.setVisible(self.maximized in (None, v))
            v.btn_max.setText('원래대로' if v is self.maximized else '크게')
