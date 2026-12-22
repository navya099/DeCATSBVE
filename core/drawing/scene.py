"""뷰포트에 그릴 평면·종단 장면 (좌표 배열만 — GUI·ezdxf 없이 동작)

도면(core/drawing/plan_profile.py)과 같은 규칙으로 좌표를 만든다 (tests/test_scene.py 가 DXF 와 같은지 확인).
    평면: (x, y) 평면 좌표
    종단: (측점, 높이) — 높이 = 레일면 계획고 + 레일면 위 높이, 과장 없음 (화면이 세로 배율을 따로 정한다)
선분 묶음은 N×2 배열로 두 점씩 한 선분 (pyqtgraph connect='pairs').
"""
from dataclasses import dataclass, field

import numpy as np

from core.alignment.alignment import as_alignment
from core.drawing.plan_profile import CATENARY_LABELS, _wires
from core.drawing.settings import mast_dimensions, wire_layer
from core.model_rebuilder import alignment_for
from core.pole import pole_units
from core.tracks import track_keys


def _points(rows):
    return np.array(rows, dtype=float).reshape(-1, 2)


@dataclass
class Scene:
    lines: dict = field(default_factory=dict)        # {트랙 또는 '레일 N': 선형 (이어진 점)}
    segments: dict = field(default_factory=dict)     # {레이어 키(core/drawing/settings.LAYERS): 선분 묶음}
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
    data = runner.dataprocessor
    scene.lines[track] = _points([(p[0], p[3]) for p in al])
    segments, coords = {}, []

    def at(station, height):
        return station, al.elevation(station) + height

    for pole in runner.poledata[track]:
        for unit in pole_units.units(pole):
            mast = pole.twin.mast if unit.which == pole_units.REAR else pole.mast
            height, _, base = mast_dimensions(mast.name) if mast is not None else (0.0, 0.0, 5.0)
            if mast is not None:
                segments.setdefault('pole', []).extend((at(unit.station, base), at(unit.station, base + height)))
            scene.units.append((track, unit))
            coords.append(at(unit.station, base + height / 2))
        for bracket, dpos in pole_units.bracket_stations(pole):
            heights = [f.offset[1] for f in bracket.fittings or []]
            if len(heights) > 1:         # 지지점(금구) 사이를 세로로 이어 브래킷 자리를 표시
                segments.setdefault('bracket', []).extend(
                    (at(pole.pos + dpos, min(heights)), at(pole.pos + dpos, max(heights))))
    for pole, wd, w in _wires(runner, track):
        start, end = (w.station if w.station is not None else pole.pos), pole.next_pos
        segments.setdefault(wire_layer(w.label), []).extend((at(start, w.offset[1]), at(end, w.end_point[1])))
        if w.label in CATENARY_LABELS and data is not None and not any(x.label == '조가선' for x in wd.wires):
            h1 = data.get_system_height(pole.structure)
            h2 = data.get_system_height(pole.next_structure or pole.structure)
            segments.setdefault('messenger', []).extend(
                (at(start, w.offset[1] + h1), at(end, w.end_point[1] + h2)))
    scene.segments = {k: _points(v) for k, v in segments.items()}
    scene.coords = _points(coords)
    return scene
