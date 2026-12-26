"""3D 뷰포트 (OpenGL): 노선 전체는 선으로, 보고 있는 전주 둘레는 실제 오브젝트 메시로"""
import math

import numpy as np
import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtWidgets

from core.alignment.alignment import as_alignment
from core.drawing.scene import NO_MAST, Scene, mast_extent, space_scene
from core.model_rebuilder import alignment_for
from gui_qt import theme
from gui_qt.viewports import PICK_PX, MissingLabel, ViewportFrame
from xref_module.preview.mesh_scene import space_meshes

try:
    import pyqtgraph.opengl as gl
    from OpenGL.GL import GL_BLEND, GL_CULL_FACE, GL_DEPTH_TEST
    ON_TOP = {GL_DEPTH_TEST: False, GL_BLEND: False, GL_CULL_FACE: False}
except Exception:  # noqa: BLE001 - PyOpenGL 이 없거나 이 PC 의 OpenGL 을 못 찾음: 3D 칸에 안내만 (다른 뷰포트는 그대로)
    gl = None

DETAIL = 250.0                      # 메시를 만드는 범위: 보고 있는 측점 앞뒤 (m)
LIGHT = np.array([0.35, -0.5, 0.8]) / np.linalg.norm([0.35, -0.5, 0.8])


def _rgba(color):
    return np.array(pg.mkColor(color).getRgbF(), dtype=np.float32)


def face_colors(vertices, triangles, color):
    """면마다 밝기를 준 색 (앞뒤 구분 없이 — BVE 오브젝트는 면 방향이 섞여 있음)"""
    a, b, c = (vertices[triangles[:, k]] for k in range(3))
    normal = np.cross(b - a, c - a)
    length = np.linalg.norm(normal, axis=1)
    length[length == 0] = 1.0
    shade = 0.45 + 0.55 * np.abs(normal @ LIGHT) / length
    colors = np.tile(_rgba(color), (len(triangles), 1))
    colors[:, :3] *= shade[:, None].astype(np.float32)
    return colors


if gl is not None:
    class SpaceView(gl.GLViewWidget):
        """마우스: 왼쪽 끌기 회전, 가운데(휠) 끌기 또는 Ctrl+왼쪽 이동, 휠 확대. 끌지 않은 클릭은 clicked"""

        def __init__(self, clicked):
            super().__init__()
            surface = self.format()
            surface.setSamples(4)               # 가는 파이프·전선의 계단 현상 줄이기
            self.setFormat(surface)
            self._clicked = clicked
            self._press = None
            self._anchor = None                 # 선택 전주 번호를 붙일 3D 점
            self.label = QtWidgets.QLabel(self)
            self.label.setStyleSheet(f'color: {theme.SELECTED}; background: {theme.PANEL}; font-weight: bold;'
                                     f'border: 1px solid {theme.SELECTED}; border-radius: 3px; padding: 1px 5px;')
            self.label.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.label.hide()

        def set_label(self, point, text=''):
            """3D 점 위에 글자 (메시에 가리지 않음). point 가 None 이면 숨김"""
            self._anchor = None if point is None else np.array([point], dtype=float)
            self.label.setText(text)
            self.label.adjustSize()
            self.place_label()

        def place_label(self):
            px = (np.inf, np.inf) if self._anchor is None else self.project(self._anchor)[0]
            visible = bool(np.all(np.isfinite(px))) and self.rect().contains(int(px[0]), int(px[1]))
            if visible:
                target = QtCore.QPoint(int(px[0]) - self.label.width() // 2, int(px[1]) - self.label.height())
                if self.label.pos() != target:
                    self.label.move(target)
            if self.label.isHidden() == visible:
                self.label.setVisible(visible)

        def paintGL(self, *args, **kwargs):
            super().paintGL(*args, **kwargs)
            QtCore.QTimer.singleShot(0, self.place_label)        # 카메라가 움직이면 글자도 따라감

        def mousePressEvent(self, event):
            self._press = event.pos()
            super().mousePressEvent(event)

        def mouseReleaseEvent(self, event):
            super().mouseReleaseEvent(event)
            press, self._press = self._press, None
            if press is not None and event.button() == QtCore.Qt.MouseButton.LeftButton and (
                    event.pos() - press).manhattanLength() < 4:
                self._clicked(event.pos().x(), event.pos().y())

        def project(self, points):
            """3D 점 N×3 → 화면 픽셀 N×2 (카메라 뒤는 무한대)"""
            view = np.array(self.viewMatrix().data(), dtype=float).reshape(4, 4)      # 열 우선 = 행 벡터 × 행렬
            camera = np.column_stack([points, np.ones(len(points))]) @ view
            depth = -camera[:, 2]
            scale = self.width() / 2 / math.tan(math.radians(self.opts['fov']) / 2)
            with np.errstate(divide='ignore', invalid='ignore'):
                px = np.column_stack([self.width() / 2 + camera[:, 0] / depth * scale,
                                      self.height() / 2 - camera[:, 1] / depth * scale])
            px[depth <= 0] = np.inf
            return px


class SpaceViewport(ViewportFrame):
    title = '3D'

    def __init__(self, document):
        super().__init__(document)
        self.view = None
        self.origin = np.zeros(3)         # 그릴 때 빼는 값 (평면 좌표가 커서 그대로 쓰면 OpenGL 32비트 정밀도가 모자람)
        self.detail_range = None          # 메시를 만들어 둔 측점 범위
        self._fit_next = False            # 새 노선: 다음에 그릴 때 전체 보기 (숨어 있었으면 보일 때)
        self._meshes = []
        self._marks = []
        self.missing = MissingLabel()
        self.bar.insertWidget(1, self.missing)
        if gl is None:
            label = QtWidgets.QLabel('3D 를 보려면 PyOpenGL 이 필요합니다\n(python -m pip install -r requirements.txt)')
            label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            self.layout().addWidget(label, 1)
            return
        self.view = SpaceView(self.pick)
        self.view.setBackgroundColor(theme.BACKGROUND)
        self.view.setToolTip('왼쪽 끌기: 회전 · 휠 끌기 또는 Ctrl+왼쪽 끌기: 이동 · 휠: 확대 · 클릭: 전주 고르기')
        self.layout().addWidget(self.view, 1)
        document.model_changed.connect(lambda: self.reload(fit=document.opening))
        document.selection_changed.connect(self.show_selection)

    # ── 그리기 ───────────────────────────────────────
    def reload(self, fit=True):
        if self.view is None:
            return
        self._fit_next = self._fit_next or fit
        if not self.isVisible():
            self._stale = True
            return
        self._stale = False
        runner = self.document.runner
        self.view.clear()
        self._meshes, self._marks, self.detail_range = [], [], None
        self.missing.show_missing([])
        self.scene = Scene() if runner is None else space_scene(runner)
        if not len(self.scene.coords):
            return
        if self._fit_next:
            self.origin = np.array(self.scene.coords[0])
        for layer, points in self.scene.segments.items():
            self.view.addItem(gl.GLLinePlotItem(pos=(points - self.origin).astype(np.float32), mode='lines',
                                                color=tuple(_rgba(theme.LAYER_COLORS[layer])), width=1,
                                                antialias=True, glOptions='opaque'))
        if self._fit_next:
            self.fit()
            self._fit_next = False

    def showEvent(self, event):
        super().showEvent(event)
        if self._stale:
            self.reload(fit=False)
            self.show_selection()

    def fit(self):
        """노선 전체를 비스듬히 위에서"""
        if self.view is None or not len(self.scene.coords):
            return
        low, high = self.scene.coords.min(axis=0), self.scene.coords.max(axis=0)
        center = (low + high) / 2 - self.origin
        self.view.setCameraPosition(pos=pg.Vector(*center), distance=float(np.linalg.norm(high - low)) + 30,
                                    elevation=50, azimuth=-90)

    def _show_details(self, pos):
        """측점 둘레 전주를 실제 메시로 (이미 만들어 둔 범위 안쪽이면 그대로)"""
        if self.detail_range is not None and abs(pos - sum(self.detail_range) / 2) <= DETAIL / 2:
            return
        for item in self._meshes:
            self.view.removeItem(item)
        self._meshes = []
        self.detail_range = (pos - DETAIL, pos + DETAIL)
        meshes = space_meshes(self.document.runner, self.document.previews, *self.detail_range)
        self.missing.show_missing(meshes.missing)
        for category, (vertices, triangles, _) in meshes.merged().items():
            if not len(triangles):
                continue
            item = gl.GLMeshItem(vertexes=(vertices - self.origin).astype(np.float32), faces=triangles.astype(np.uint32),
                                 faceColors=face_colors(vertices, triangles, theme.LAYER_COLORS[category]),
                                 smooth=False, shader=None, glOptions='opaque')
            self.view.addItem(item)
            self._meshes.append(item)

    # ── 선택 ─────────────────────────────────────────
    def show_selection(self, source=None):
        if self.view is None:
            return
        if not self.isVisible():
            self._stale = True
            return
        for item in self._marks:
            self.view.removeItem(item)
        self._marks = []
        self.view.set_label(None)
        doc = self.document
        i = None if doc.key is None else self.scene.index_of(doc.track, doc.key)
        if i is None:
            return
        unit = self.scene.units[i][1]
        self._show_details(unit.pole.pos)
        al = as_alignment(alignment_for(doc.runner, doc.track))
        x, y = al.offset_point(unit.station, unit.pole.gauge)
        foot = np.array([x, y, al.elevation(unit.station)]) - self.origin
        top = foot + (0, 0, (mast_extent(unit) or NO_MAST)[1])
        line = np.array([top + (0, 0, 0.2), top + (0, 0, 1.7)], dtype=np.float32)         # 기둥을 가리지 않게 바로 위에
        mark = gl.GLLinePlotItem(pos=line, color=tuple(_rgba(theme.SELECTED)), width=4, glOptions=ON_TOP)
        mark.setDepthValue(10)            # 맨 나중에, 메시에 가리지 않게
        self._marks = [mark]
        self.view.addItem(mark)
        self.view.set_label(line[1], unit.label)
        if source is not self and source is not doc:
            center = np.array(al.point(unit.station)) - self.origin
            center[2] = foot[2] + 4
            self.view.setCameraPosition(pos=pg.Vector(*center), distance=35, elevation=18,
                                        azimuth=al.bearing(unit.station) + 180 + 25)     # 진행 방향을 비스듬히 바라봄

    def pick(self, px, py):
        """화면 픽셀에서 가까운 전주 선택 (기둥 가운데 기준). 반환: 골랐으면 True"""
        if not len(self.scene.coords):
            return False
        points = self.view.project(self.scene.coords - self.origin)
        d = np.hypot(points[:, 0] - px, points[:, 1] - py)
        i = int(np.argmin(d))
        if not d[i] <= PICK_PX * 2:
            return False
        track, unit = self.scene.units[i]
        self.document.select(track, unit.key, self)
        return True
