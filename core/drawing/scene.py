"""뷰포트에 그릴 평면·종단 장면 (좌표 배열만 — GUI·ezdxf 없이 동작)

도면(core/drawing/plan_profile.py)과 같은 규칙으로 좌표를 만든다 (tests/test_scene.py 가 DXF 와 같은지 확인).
    평면: (x, y) 평면 좌표
    종단: (측점, 높이) — 높이 = 레일면 계획고 + 레일면 위 높이, 과장 없음 (화면이 세로 배율을 따로 정한다)
    3D: (x, y, 높이) — 노선 전체를 선으로 (전주·브래킷 메시는 xref_module/preview/mesh_scene.py)
선분 묶음은 N×2 (3D 는 N×3) 배열로 두 점씩 한 선분 (pyqtgraph connect='pairs').
"""
from dataclasses import dataclass, field

import numpy as np

from core.alignment.alignment import as_alignment
from core.drawing.plan_profile import CATENARY_LABELS, _wires
from core.drawing.settings import mast_dimensions, wire_layer
from core.model_rebuilder import alignment_for
from core.pole import pole_units
from core.tracks import track_keys


RAIL_HALF_GAUGE = 0.7475         # 궤간 1435 레일 두부 중심까지 (3D 레일 선)

NO_MAST = (5.0, 5.0)             # 기둥이 없는 전주를 표시할 높이


def _points(rows, dim=2):
    return np.array(rows, dtype=float).reshape(-1, dim)


@dataclass
class Scene:
    lines: dict = field(default_factory=dict)        # {트랙 또는 '레일 N': 선형 (이어진 점)}
    segments: dict = field(default_factory=dict)     # {레이어 키(core/drawing/settings.LAYERS): 선분 묶음}
    points: dict = field(default_factory=dict)       # {레이어 키: 점} — 단면에서 전선 자리
    units: list = field(default_factory=list)        # [(트랙, PoleUnit)] — coords 와 같은 순서
    coords: np.ndarray = field(default_factory=lambda: _points([]))   # 전주 위치 (고르기·표시용)

    def index_of(self, track, key):
        """전주 단위 위치 번호 (없으면 None)"""
        return next((i for i, (t, u) in enumerate(self.units) if t == track and u.key == key), None)

    def nearest(self, x, y, sx=1.0, sy=1.0):
        """(x, y) 에서 가장 가까운 전주 (번호, 거리). sx·sy: 단위 길이당 픽셀 — 거리를 픽셀로 잰다"""
        if not len(self.coords):
            return None, float('inf')
        d = np.hypot((self.coords[:, 0] - x) * sx, (self.coords[:, 1] - y) * sy)
        i = int(np.argmin(d))
        return i, float(d[i])


def _wire_spans(runner, track):
    """[(레이어, 전주, 전선, 시작 측점, 시작 (x, 높이), 끝 (x, 높이))] — 전차선 객체에 든 조가선은 가고만큼 위에 따로"""
    data = runner.dataprocessor
    for pole, wd, w in _wires(runner, track):
        start = w.station if w.station is not None else pole.pos
        yield wire_layer(w.label), pole, w, start, tuple(w.offset), tuple(w.end_point)
        if w.label in CATENARY_LABELS and data is not None and not any(x.label == '조가선' for x in wd.wires):
            h1 = data.get_system_height(pole.structure)
            h2 = data.get_system_height(pole.next_structure or pole.structure)
            yield ('messenger', pole, w, start, (w.offset[0], w.offset[1] + h1),
                   (w.end_point[0], w.end_point[1] + h2))


def mast_extent(unit):
    """전주 단위의 기둥 (아래, 위) 높이 (레일면 기준). 기둥이 없으면(브래킷을 하수강에 단 터널 평행 개소) None"""
    mast = unit.pole.twin.mast if unit.which == pole_units.REAR else unit.pole.mast
    if mast is None:
        return None
    height, _, base = mast_dimensions(mast.name)
    return base, base + height


def plan_scene(runner):
    """평면: 모든 트랙의 선형·전주·브래킷·전선 + rail_info 의 그 밖의 레일"""
    from core.alignment.rail_alignment import rail_segments
    scene = Scene()
    segments, coords = {}, []
    for track in track_keys(runner):
        al = as_alignment(alignment_for(runner, track))
        scene.lines[track] = _points([(p[1], p[2]) for p in al])
        for pole in runner.poledata[track]:
            for unit in pole_units.units(pole):
                scene.units.append((track, unit))
                coords.append(unit.coord(al))
            for _, dpos in pole_units.bracket_stations(pole):
                station = pole.pos + dpos
                segments.setdefault('bracket', []).extend(
                    (al.offset_point(station, 0), al.offset_point(station, pole.gauge)))
        for pole, _, w in _wires(runner, track):
            start = w.station if w.station is not None else pole.pos
            segments.setdefault(wire_layer(w.label), []).extend(
                (al.offset_point(start, w.offset[0]), al.offset_point(pole.next_pos, w.end_point[0])))
    sub_key = getattr(runner, 'sub_rail_key', None) if getattr(runner, 'track_mode', None) == 'double' else None
    rails = [point for segs in rail_segments(getattr(runner, 'rail_alignments', None) or {}, skip=(sub_key,)).values()
             for seg in segs for point in seg]
    if rails:
        segments['rail'] = rails
    scene.segments = {k: _points(v) for k, v in segments.items()}
    scene.coords = _points(coords)
    return scene


def profile_scene(runner, track):
    """종단: 한 트랙의 종단선형·전주·브래킷 지지점·전선. 전주 위치(coords)는 기둥 가운데 높이"""
    scene = Scene()
    if track not in (runner.poledata or {}):
        return scene
    al = as_alignment(alignment_for(runner, track))
    scene.lines[track] = _points([(p[0], p[3]) for p in al])
    segments, coords = {}, []

    def at(station, height):
        return station, al.elevation(station) + height

    for pole in runner.poledata[track]:
        for unit in pole_units.units(pole):
            extent = mast_extent(unit)
            if extent is not None:
                segments.setdefault('pole', []).extend(at(unit.station, h) for h in extent)
            scene.units.append((track, unit))
            coords.append(at(unit.station, sum(extent or NO_MAST) / 2))
        for bracket, dpos in pole_units.bracket_stations(pole):
            heights = [f.offset[1] for f in bracket.fittings or []]
            if len(heights) > 1:         # 지지점(금구) 사이를 세로로 이어 브래킷 자리를 표시
                segments.setdefault('bracket', []).extend(
                    (at(pole.pos + dpos, min(heights)), at(pole.pos + dpos, max(heights))))
    for layer, pole, _, start, (_, h1), (_, h2) in _wire_spans(runner, track):
        segments.setdefault(layer, []).extend((at(start, h1), at(pole.next_pos, h2)))
    scene.segments = {k: _points(v) for k, v in segments.items()}
    scene.coords = _points(coords)
    return scene


def _at(al, station, x, height):
    """트랙 단면 위치 (x 우측 +, 레일면 위 높이) → 3D 좌표"""
    return (*al.offset_point(station, x), al.elevation(station) + height)


def space_scene(runner):
    """3D: 모든 트랙의 레일·전선·전주(세로선). coords 는 기둥 가운데"""
    from core.alignment.rail_alignment import rail_segments
    scene = Scene()
    segments, coords = {}, []
    for track in track_keys(runner):
        al = as_alignment(alignment_for(runner, track))
        stations = [p[0] for p in al]
        for side in (-RAIL_HALF_GAUGE, RAIL_HALF_GAUGE):
            rail = [_at(al, s, side, 0.0) for s in stations]
            segments.setdefault('rail', []).extend(p for pair in zip(rail, rail[1:]) for p in pair)
        for pole in runner.poledata[track]:
            for unit in pole_units.units(pole):
                extent = mast_extent(unit)
                if extent is not None:
                    segments.setdefault('pole', []).extend(_at(al, unit.station, pole.gauge, h) for h in extent)
                scene.units.append((track, unit))
                coords.append(_at(al, unit.station, pole.gauge, sum(extent or NO_MAST) / 2))
        for layer, pole, w, start, (x1, h1), (x2, h2) in _wire_spans(runner, track):
            end = pole.next_pos if w.end_station is None else w.end_station
            segments.setdefault(layer, []).extend((_at(al, start, x1, h1), _at(al, end, x2, h2)))
    sub_key = getattr(runner, 'sub_rail_key', None) if getattr(runner, 'track_mode', None) == 'double' else None
    rails = getattr(runner, 'rail_alignments', None) or {}
    for key in rail_segments(rails, skip=(sub_key,)):
        al = rails[key]
        visible, points = getattr(al, 'visible_blocks', None), list(al)
        segments.setdefault('rail', []).extend(
            p[1:4] for a, b in zip(points, points[1:]) if visible is None or a[0] in visible for p in (a, b))
    scene.segments = {k: _points(v, 3) for k, v in segments.items()}
    scene.coords = _points(coords, 3)
    return scene


def section_wires(runner, track, pos, offset_x=0.0):
    """단면(측점 pos)에서 시작하는 전선 자리 {레이어: N×2 (본선 기준 x, 레일면 위 높이)}"""
    result = {}
    for layer, pole, _, _, (x, h), _ in _wire_spans(runner, track):
        if pole.pos == pos:
            result.setdefault(layer, []).append((offset_x + x, h))
    return {k: _points(v) for k, v in result.items()}
