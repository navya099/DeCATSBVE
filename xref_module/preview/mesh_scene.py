"""새 화면의 단면·3D 용 메시: 미리보기 목록(PreviewService.collect)을 numpy 배열로 배치 (GUI 없음)

미리보기 창(PreviewAssembler)과 같은 변환을 쓰되, 오브젝트 파일과 찾은 경로를 한 번만 읽어 여러 전주를 빨리 만든다
(tests/test_mesh_scene.py 가 두 결과가 같은지 확인).
단면 좌표: x 우측, y 진행 방향, z 위. 원점 = 본선(3D 는 그 트랙) 레일면.
"""
from dataclasses import dataclass, field

import numpy as np

from core.alignment.alignment import as_alignment
from core.drawing.scene import Scene, section_wires
from core.model_rebuilder import alignment_for
from core.pole import pole_units
from core.station.portal import track_offset
from core.tracks import track_keys
from file_io.file_controler import FileController
from xref_module.preview.preview_sevice import PreviewService
from xref_module.temp_parser import CSVObjectParser
from xref_module.vector3.vector3 import Vector3

CONFIGURED = ('main', 'sub')


class CachedPreviewService(PreviewService):
    """이름 → 경로를 기억한다 (못 찾은 이름도 — 없는 파일을 전주마다 다시 찾으면 큰 Object 폴더에서 매우 느림).
    오브젝트 파일을 바꾼 뒤에는 노선을 다시 열면 새로 읽는다"""

    def __init__(self, runner):
        super().__init__(runner.idxlib)
        self._found = {}
        self._templates = {}
        data = getattr(runner, 'dataprocessor', None)
        try:                      # 350급 파라메트릭 브래킷·기둥 (데이터셋). 형식이 틀리면 기본값
            self.parametric_settings = data.get_bracket_parametric()
            self.mast_settings = data.get_mast_parametric()
        except (AttributeError, ValueError):
            self.parametric_settings = self.mast_settings = None

    def find(self, name, index=None):
        key = (name, index)
        if key not in self._found:
            self._found[key] = super().find(name, index)
        return self._found[key]

    def template(self, item):
        """오브젝트 형상 (정점 N×3, 삼각형 M×3, 모서리 K×2) — 배치 전"""
        if item.lines is not None:
            return _template(item.lines)
        if item.path not in self._templates:
            reader = FileController()
            reader.set_path(item.path)
            reader.load()
            self._templates[item.path] = _template(reader.get_lines())
        return self._templates[item.path]


def _template(lines):
    vertices, triangles, edges = [], [], []
    for mesh in CSVObjectParser(lines).parse().meshes:
        base = len(vertices)
        vertices.extend((v.x, v.z, v.y) for v in mesh.vertices)        # BVE (우측, 위, 진행) → (우측, 진행, 위)
        for face in mesh.faces:
            triangles.extend((a + base, b + base, c + base) for a, b, c in face.triangles())
            edges.extend((a + base, b + base) for a, b in face.edges())
    return (np.array(vertices, dtype=float).reshape(-1, 3), np.array(triangles, dtype=np.int64).reshape(-1, 3),
            np.array(edges, dtype=np.int64).reshape(-1, 2))


def place(vertices, transform):
    """배치 (PreviewAssembler 와 같은 순서: 수직축 회전 → 캔트 회전 → 이동)"""
    a, b = np.radians(transform.rotation), np.radians(transform.roll)
    rz = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    ry = np.array([[np.cos(b), 0, np.sin(b)], [0, 1, 0], [-np.sin(b), 0, np.cos(b)]])
    pivot = np.array([transform.pivot.x, transform.pivot.z, transform.pivot.y], dtype=float)
    return vertices @ rz.T @ ry.T + pivot + (transform.x, transform.y, transform.z)


@dataclass
class MeshSet:
    """종류(PreviewCategory 이름)별로 합친 메시"""
    parts: dict = field(default_factory=dict)      # {종류: [(정점, 삼각형, 모서리), ...]}
    missing: list = field(default_factory=list)

    def add(self, service, items, missing, to_world=None):
        self.missing.extend(m for m in missing if m not in self.missing)
        for item in items:
            try:
                vertices, triangles, edges = service.template(item)
            except Exception as e:  # noqa: BLE001 - 파일 없음·형식 오류: 그 오브젝트만 빼고 누락 목록에
                text = f'{item.path}: {e}'
                if text not in self.missing:
                    self.missing.append(text)
                continue
            placed = place(vertices, item.transform)
            self.parts.setdefault(item.category.name, []).append(
                (to_world(placed) if to_world else placed, triangles, edges))

    def merged(self):
        """{종류: (정점, 삼각형, 모서리)}"""
        result = {}
        for category, parts in self.parts.items():
            starts = np.cumsum([0] + [len(p[0]) for p in parts])
            result[category] = (np.vstack([p[0] for p in parts]),
                                np.vstack([p[1] + s for p, s in zip(parts, starts)]),
                                np.vstack([p[2] + s for p, s in zip(parts, starts)]))
        return result


def _portals(runner, accept):
    return [p for p in getattr(runner, 'station_portals', None) or [] if accept(p.pos)]


def _station_settings(runner):
    return runner.dataprocessor.get_station_settings()


def section_meshes(runner, service, selected):
    """단면: 선택 전주와 같은 측점의 모든 트랙 전주(+정거장 기둥·빔), 레일·건축한계·노반"""
    result = MeshSet()
    pos, mode = selected.pos, runner.track_mode
    for track in track_keys(runner):
        poles = [p for p in runner.poledata[track] if p.pos == pos]
        index = 0 if track == 'main' else 1
        if not poles and track not in CONFIGURED:
            continue
        try:
            x = track_offset(runner, track, pos)
        except ValueError:            # 이 측점에 없는 트랙
            continue
        for k, pole in enumerate(poles):
            result.add(service, *service.collect(pole, index, mode=mode, offset_x=x, background=k == 0))
        if not poles:                 # 전주가 다른 측점에 있는 트랙(엇갈림)도 레일·노반은 그린다
            items, missing = [], []
            service.collect_background(items, missing, selected, index, mode, Vector3(x, 0, 0))
            result.add(service, items, missing)
    for portal in _portals(runner, lambda p: p == pos):
        result.add(service, *service.collect_portal(portal, settings=_station_settings(runner)))
    return result


def section_scene(runner, service, selected):
    """단면 장면 (x, 높이): 메시 모서리·전선 자리·전주(고르기용). 반환: (Scene, 누락 목록)"""
    scene = Scene()
    meshes = section_meshes(runner, service, selected)
    for category, (vertices, _, edges) in meshes.merged().items():
        scene.segments[category] = vertices[edges.ravel()][:, [0, 2]]
    coords = []
    for track in track_keys(runner):
        for pole in runner.poledata[track]:
            if pole.pos != selected.pos:
                continue
            x = track_offset(runner, track, pole.pos)
            for unit in pole_units.units(pole):
                scene.units.append((track, unit))
                coords.append((x + pole.gauge, 0.0))
            for layer, points in section_wires(runner, track, pole.pos, x).items():
                old = scene.points.get(layer)
                scene.points[layer] = points if old is None else np.vstack([old, points])
    scene.coords = np.array(coords, dtype=float).reshape(-1, 2)
    return scene, meshes.missing


def frame(alignment, station):
    """단면 좌표 → 노선 3D 좌표 변환 함수 (그 측점 블록의 방위)"""
    x, y, _ = alignment.point(station)
    a = np.radians(alignment.bearing(station))
    basis = np.array([[np.sin(a), -np.cos(a), 0], [np.cos(a), np.sin(a), 0], [0, 0, 1]])   # 우측, 진행, 위
    origin = np.array([x, y, alignment.elevation(station)])
    return lambda vertices: vertices @ basis + origin


def space_meshes(runner, service, start, end):
    """3D: 측점 start ~ end 전주·브래킷·설비와 정거장 기둥·빔 메시 (노선 좌표)"""
    result = MeshSet()
    for track in track_keys(runner):
        al = as_alignment(alignment_for(runner, track))
        for pole in runner.poledata[track]:
            if start <= pole.pos <= end:
                items, missing = service.collect(pole, 0, mode=runner.track_mode, offset_x=0.0, background=False)
                result.add(service, items, missing, frame(al, pole.pos))
    main = as_alignment(alignment_for(runner, 'main'))
    for portal in _portals(runner, lambda p: start <= p <= end):
        items, missing = service.collect_portal(portal, settings=_station_settings(runner))
        result.add(service, items, missing, frame(main, portal.pos))
    return result
