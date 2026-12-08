"""350급 파라메트릭 가동브래킷 메시 (코어, GUI 없이 동작)

사용자 결정 (2026-12): 350급은 표준 라이브러리 브래킷(구조물별 대표 메시)을 쓰지 않고, 전주마다 계산한 제원
(core/parts/cantilever350.py `Cantilever`)으로 파이프 메시를 만들어 쓴다. 메시에는 파이프만 넣는다 —
곡선당김금구·조가선 지지금구는 라이브러리 오브젝트를 계산 점에 그대로 둔다.

좌표 (메시): 원점 = 하부 고리(hinge_lower), x = 궤도 쪽 +, 전주 쪽 − (Cantilever 와 같은 방향), y = 위, z = 선로 방향.
    BVE 배치: (고리 x, 고리 y) — 전주가 오른쪽이라 브래킷을 180° 돌린 경우 x 부호를 바꾼다 (place).
같은 메시로 묶기: 파이프 끝점(고리 기준)을 데이터셋 bracket.parametric.round(기본 1cm)로 반올림해 같으면 같은 이름.
이름 = '가동브래킷350-<I|O>-<해시 8자리>' (치수에서 결정 — 실행마다 같은 이름).
"""
import hashlib
import math

from core.parts.cantilever350_poles import PIPE_NAMES

PIPES = tuple(PIPE_NAMES)          # slope, top, arm, rigid, strut, drop
SQUARE = {'strut'}                 # 사각파이프: 정사각 단면


def _snap(value, step):
    return round(round(value / step) * step, 6)


def pipes(cantilever, step):
    """((이름, x0, y0, x1, y1), …) — 하부 고리 기준, step 단위로 반올림 (없는 파이프는 빠짐)"""
    hx, hy = cantilever.hinge_lower
    out = []
    for name in PIPES:
        seg = getattr(cantilever, name, None)
        if seg is None:
            continue
        (x0, y0), (x1, y1) = seg
        out.append((name, _snap(x0 - hx, step), _snap(y0 - hy, step), _snap(x1 - hx, step), _snap(y1 - hy, step)))
    return tuple(out)


def mesh_name(bracket_type, segments):
    digest = hashlib.md5(repr((bracket_type, segments)).encode('utf-8')).hexdigest()[:8]
    return f'가동브래킷350-{bracket_type}-{digest}'


def place(cantilever, rotation):
    """BVE 오프셋 (x, y) — 하부 고리. 180° 돌린 브래킷(오른쪽 전주)은 x 부호 반대"""
    hx, hy = cantilever.hinge_lower
    flipped = abs((float(rotation or 0) % 360) - 180) < 1e-6
    return (round(-hx if flipped else hx, 6), round(hy, 6))


def _num(v):
    return f'{round(v, 6):g}'


def _tube(name, x0, y0, x1, y1, diameter, sides, color):
    """파이프 하나 (축이 xy 평면 위): 옆면 + 양 끝 마개"""
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 1e-9:
        return []
    ux, uy = -dy / length, dx / length          # 축에 수직 (xy 평면)
    square = name in SQUARE
    n = 4 if square else sides
    r = diameter / 2 * (math.sqrt(2) if square else 1.0)
    start = math.pi / 4 if square else 0.0
    lines = [f'CreateMeshBuilder, ;{PIPE_NAMES[name]}']
    for x, y in ((x0, y0), (x1, y1)):
        for k in range(n):
            a = start + 2 * math.pi * k / n
            c, s = math.cos(a) * r, math.sin(a) * r
            lines.append(f'AddVertex, {_num(x + ux * c)}, {_num(y + uy * c)}, {_num(s)},')
    for k in range(n):
        k1 = (k + 1) % n
        lines.append(f'AddFace2, {k}, {k1}, {n + k1}, {n + k},')
    lines.append('AddFace2, ' + ', '.join(str(k) for k in range(n)) + ',')
    lines.append('AddFace2, ' + ', '.join(str(n + k) for k in range(n)) + ',')
    lines.append(f'SetColor, {color[0]}, {color[1]}, {color[2]}, 255,')
    return lines


def mesh_lines(segments, settings, title=None):
    """BVE CSV 오브젝트 줄 — segments = pipes(...), settings = DatasetGetter.get_bracket_parametric()"""
    lines = [f';{title or "350급 가동브래킷"} — DeCATSBVE 파라메트릭 (원점 = 하부 고리)']
    for name, x0, y0, x1, y1 in segments:
        lines += _tube(name, x0, y0, x1, y1, settings['diameter'][name], settings['sides'], settings['color'])
    return lines


def apply(results, settings):
    """계산 결과의 브래킷을 파라메트릭 메시로 바꾼다: BracketDATA.index·bracket_name·mesh, 위치(사용자가 고정하지
    않았으면 offset = 하부 고리). 인덱스는 index_start 부터 처음 나온 순서. 반환 {이름: 인덱스}"""
    registry = {}
    for r in results:
        for item in r.items:
            bracket = getattr(item, 'bracket', None)
            if bracket is None:
                continue
            segments = pipes(item.cantilever, settings['round'])
            name = mesh_name(item.bracket_type, segments)
            if name not in registry:
                registry[name] = settings['index_start'] + len(registry)
            bracket.index, bracket.bracket_name, bracket.mesh = registry[name], name, segments
            if not getattr(bracket, 'fixed', False):
                bracket.offset = place(item.cantilever, bracket.rotation)
    return registry


def collect(runner):
    """모든 트랙 전주의 파라메트릭 브래킷 {인덱스: (이름, segments)} (인덱스 순)"""
    out = {}
    for poles in (getattr(runner, 'poledata', None) or {}).values():
        for pole in poles:
            for b in pole.brackets or []:
                segments = getattr(b, 'mesh', None)
                if segments:
                    out.setdefault(b.index, (b.bracket_name, segments))
    return dict(sorted(out.items()))
