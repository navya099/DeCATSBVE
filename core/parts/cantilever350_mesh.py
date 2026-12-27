"""350급 파라메트릭 가동브래킷 메시 (코어, GUI 없이 동작)

사용자 결정 (2026-12): 350급은 표준 라이브러리 브래킷(구조물별 대표 메시)을 쓰지 않고, 전주마다 계산한 제원
(core/parts/cantilever350.py `Cantilever`)으로 파이프 메시를 만들어 쓴다. 메시에는 파이프만 넣는다 —
곡선당김금구·조가선 지지금구는 라이브러리 오브젝트를 계산 점에 그대로 둔다.

파이프끼리 붙는 곳에는 클램프 단순 메시 (KRS PW 1417 클레비스형 파이프 클램프 — Φ49 A05D13, Φ38 A04D16, 모양 같음):
상대 파이프를 감싸는 슬리브 + 핀(붙는 파이프 끝)까지 나가는 클레비스 귀. 핀 ~ 상대 파이프 축 52 — 계산의 파이프 끝 50mm 와
같은 자리 (데이터셋 bracket.parametric.clamp, 슬리브 반지름 = 상대 파이프 반지름 + wall).

경사·상부파이프의 고리 쪽에는 장간애자 단순 메시 (KRS PW 0055 고속철도용 장간애자 T-mx, 부도 1·2 — 데이터셋
bracket.parametric.insulator): 아이형 단말(고리 핀이 구멍 중심, 폭 49·두께 16) + 단말 금구 + 몸체 Φ52 + 갓
(대 Φ155 7장·소 Φ125 6장 번갈아) + 폐쇄형 캡(Φ49 파이프가 86 꽂힘). 취부 길이 625 = 아이 구멍 중심 ~ 캡 시작.
파이프는 캡 안(캡 끝 − 꽂힘)에서 시작한다 — 계산 제원(segments)은 그대로 고리에서 시작 (클램프·이름은 안 바뀜).

전주면 ~ 고리 사이의 지지금구·가동고리는 core/parts/mount350.py 가 만든다 — 기둥에 바로 다는 브래킷만 (평행틀에 다는 것은
평행틀 귀가, 터널은 고리가 하수강 면에 붙어 없음).

좌표 (메시): 원점 = 하부 고리(hinge_lower), x = 궤도 쪽 +, 전주 쪽 − (Cantilever 와 같은 방향), y = 위, z = 선로 방향.
    BVE 배치: (고리 x, 고리 y) — 전주가 오른쪽이라 브래킷을 180° 돌린 경우 x 부호를 바꾼다 (place).
같은 메시로 묶기: 파이프 끝점(고리 기준)을 데이터셋 bracket.parametric.round(기본 1cm)로 반올림해 같으면 같은 이름.
이름 = '가동브래킷350-<I|O>-<해시 8자리>' (치수에서 결정 — 실행마다 같은 이름).
"""
import hashlib
import math

from core.parts import mount350
from core.parts.cantilever350_poles import PIPE_NAMES

PIPES = tuple(PIPE_NAMES)          # slope, top, arm, rigid, strut, drop
SQUARE = {'strut'}                 # 사각파이프: 정사각 단면
INSULATED = ('slope', 'top')       # 고리 쪽에 장간애자가 달린 파이프 (시작점 = 고리)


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


def _prism(label, p0, p1, radius, sides, color, start=0.0):
    """축이 xy 평면 위인 다각기둥 (옆면 + 양 끝 마개)"""
    (x0, y0), (x1, y1) = p0, p1
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 1e-9:
        return []
    ux, uy = -dy / length, dx / length          # 축에 수직 (xy 평면)
    lines = [f'CreateMeshBuilder, ;{label}']
    for x, y in ((x0, y0), (x1, y1)):
        for k in range(sides):
            a = start + 2 * math.pi * k / sides
            c, s = math.cos(a) * radius, math.sin(a) * radius
            lines.append(f'AddVertex, {_num(x + ux * c)}, {_num(y + uy * c)}, {_num(s)},')
    for k in range(sides):
        k1 = (k + 1) % sides
        lines.append(f'AddFace2, {k}, {k1}, {sides + k1}, {sides + k},')
    lines.append('AddFace2, ' + ', '.join(str(k) for k in range(sides)) + ',')
    lines.append('AddFace2, ' + ', '.join(str(sides + k) for k in range(sides)) + ',')
    lines.append(f'SetColor, {color[0]}, {color[1]}, {color[2]}, 255,')
    return lines


def _box(label, p0, p1, half_width, half_thickness, color):
    """축 p0→p1 (xy 평면) 직육면체: 축에 수직 xy 쪽 ±half_width, z ±half_thickness"""
    (x0, y0), (x1, y1) = p0, p1
    length = math.hypot(x1 - x0, y1 - y0)
    if length < 1e-9:
        return []
    ux, uy = -(y1 - y0) / length, (x1 - x0) / length
    lines = [f'CreateMeshBuilder, ;{label}']
    for x, y in ((x0, y0), (x1, y1)):
        for sa, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            lines.append(f'AddVertex, {_num(x + ux * half_width * sa)}, {_num(y + uy * half_width * sa)}, '
                         f'{_num(half_thickness * sz)},')
    for face in ((0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        lines.append('AddFace2, ' + ', '.join(map(str, face)) + ',')
    lines.append(f'SetColor, {color[0]}, {color[1]}, {color[2]}, 255,')
    return lines


def insulator_end(settings):
    """고리 ~ 장간애자 캡 끝 (파이프 축 방향, m)"""
    ins = settings['insulator']
    return ins['length'] + ins['cap_length']


def pipe_start(settings):
    """장간애자가 달린 파이프의 메시 시작 = 캡 끝 − 꽂힘 (고리에서, m)"""
    return insulator_end(settings) - settings['insulator']['insertion']


def _insulator(x0, y0, x1, y1, settings):
    """장간애자 단순 메시 — (x0, y0) = 고리(아이 구멍 중심), (x1, y1) 쪽으로 (KRS PW 0055 부도 1)"""
    ins, metal = settings['insulator'], settings['color']
    length = math.hypot(x1 - x0, y1 - y0)
    if length < 1e-9:
        return []
    ax, ay = (x1 - x0) / length, (y1 - y0) / length

    def at(d):
        return x0 + ax * d, y0 + ay * d
    sides, color = ins['sides'], ins['color']
    eye = ins['eye_width'] / 2
    end_fitting = ins['eye_length'] + ins['end_length']
    lines = _box('장간애자 아이', at(-eye), at(ins['eye_length']), ins['eye_thickness'] / 2, eye, metal)
    lines += _prism('장간애자 단말 금구', at(ins['eye_length']), at(end_fitting), ins['end_diameter'] / 2, sides, metal)
    lines += _prism('장간애자 몸체', at(end_fitting), at(ins['length']), ins['core'] / 2, sides, color)
    count, half = ins['sheds'], ins['shed_thickness'] / 2
    a, b = ins['shed_from'], ins['shed_to']
    for k in range(count):
        d = a + (b - a) * k / (count - 1) if count > 1 else (a + b) / 2
        diameter = ins['shed_large'] if k % 2 == 0 else ins['shed_small']
        lines += _prism('장간애자 갓', at(d - half), at(d + half), diameter / 2, sides, color)
    lines += _prism('장간애자 캡', at(ins['length']), at(insulator_end(settings)), ins['cap_diameter'] / 2, sides, metal)
    return lines


def _tube(name, x0, y0, x1, y1, diameter, sides, color):
    """파이프 하나: 원통 (사각파이프는 정사각 단면)"""
    if name in SQUARE:
        return _prism(PIPE_NAMES[name], (x0, y0), (x1, y1), diameter / 2 * math.sqrt(2), 4, color, math.pi / 4)
    return _prism(PIPE_NAMES[name], (x0, y0), (x1, y1), diameter / 2, sides, color)


# 클램프 자리: (붙는 파이프, 끝 0=시작/1=끝, 상대 파이프) — cantilever350.solve 의 파이프 끝 규칙.
# 곡선당김금구용 수직파이프는 수평파이프에서 (축에서 시작 — 클램프 없음), 수평파이프가 없으면(터널 인장형) 경사파이프에서
JOINTS = (('top', 1, 'slope'), ('arm', 0, 'slope'), ('rigid', 0, 'slope'), ('rigid', 1, 'arm'),
          ('strut', 0, 'top'), ('strut', 1, 'slope'), ('drop', 0, ('arm', 'slope')))


def clamps(segments, diameters):
    """[(상대 파이프, 상대 축 위 발 (x, y), 상대 축 방향 단위 (ax, ay), 핀 방향 단위 (ux, uy), 핀 거리)] — 붙는 파이프
    끝이 상대 파이프 표면 밖에 있는 곳만 (곡선당김금구용 수직파이프가 수평파이프 축에서 시작하면 클램프 없음)"""
    seg = {name: ((x0, y0), (x1, y1)) for name, x0, y0, x1, y1 in segments}
    out = []
    for pipe, end, hosts in JOINTS:
        host = next((h for h in ((hosts,) if isinstance(hosts, str) else hosts) if h in seg), None)
        if pipe not in seg or host is None:
            continue
        px, py = seg[pipe][end]
        (hx0, hy0), (hx1, hy1) = seg[host]
        dx, dy = hx1 - hx0, hy1 - hy0
        length = math.hypot(dx, dy)
        if length < 1e-9:
            continue
        ax, ay = dx / length, dy / length
        t = (px - hx0) * ax + (py - hy0) * ay
        fx, fy = hx0 + ax * t, hy0 + ay * t
        d = math.hypot(px - fx, py - fy)
        if d <= diameters[host] / 2 + 1e-9:
            continue
        out.append((host, (fx, fy), (ax, ay), ((px - fx) / d, (py - fy) / d), d))
    return out


def _clamp(host, foot, axis, toward, distance, settings):
    """클램프 단순 메시: 슬리브(상대 파이프 둘레, 길이 clamp.length) + 클레비스 귀(상대 파이프 표면 ~ 핀 + lug_margin,
    폭 lug_width(상대 축 방향) · 두께 lug_thickness(z))"""
    c, color = settings['clamp'], settings['color']
    r = settings['diameter'][host] / 2
    (fx, fy), (ax, ay), (ux, uy) = foot, axis, toward
    half = c['length'] / 2
    lines = _prism('클램프', (fx - ax * half, fy - ay * half), (fx + ax * half, fy + ay * half), r + c['wall'],
                   settings['sides'], color)
    r0, r1, w, t = r, distance + c['lug_margin'], c['lug_width'] / 2, c['lug_thickness'] / 2
    lines.append('CreateMeshBuilder, ;클레비스 귀')
    for dist in (r0, r1):
        for sa, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            x = fx + ux * dist + ax * w * sa
            y = fy + uy * dist + ay * w * sa
            lines.append(f'AddVertex, {_num(x)}, {_num(y)}, {_num(t * sz)},')
    for face in ((0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        lines.append('AddFace2, ' + ', '.join(map(str, face)) + ',')
    lines.append(f'SetColor, {color[0]}, {color[1]}, {color[2]}, 255,')
    return lines


def mesh_lines(segments, settings, title=None):
    """BVE CSV 오브젝트 줄 — segments = pipes(...), settings = DatasetGetter.get_bracket_parametric()"""
    lines = [f';{title or "350급 가동브래킷"} — DeCATSBVE 파라메트릭 (원점 = 하부 고리)']
    for segment in segments:
        name, x0, y0, x1, y1 = segment
        if mount350.is_mount(name):
            lines += mount350.mesh_lines(segment, settings)
            continue
        if name in INSULATED:
            lines += _insulator(x0, y0, x1, y1, settings)
            length = math.hypot(x1 - x0, y1 - y0)
            start = min(pipe_start(settings), length)
            x0, y0 = x0 + (x1 - x0) * start / length, y0 + (y1 - y0) * start / length
        lines += _tube(name, x0, y0, x1, y1, settings['diameter'][name], settings['sides'], settings['color'])
    for joint in clamps(segments, settings['diameter']):
        lines += _clamp(*joint, settings)
    return lines


def mounts(result, item, flange, settings):
    """기둥에 바로 다는 브래킷의 지지금구 제원 (상부·하부). 평행틀이 있는 전주는 ()
    (구버전 .dat 은 짝을 못 찾아 평행틀 브래킷 하나만 z 0 으로 계산될 수 있어 z 만으로는 모른다)"""
    from core.parts.frames import frames
    if flange is None or frames(result.pole) or abs(item.z) > 1e-9 or abs(getattr(item.bracket, 'dpos', 0) or 0) > 1e-9:
        return ()
    (lx, ly), (_, uy) = item.cantilever.hinge_lower, item.cantilever.hinge_upper
    return mount350.segments(_snap(lx + result.face_gauge, settings['round']), _snap(uy - ly, settings['round']),
                             flange, settings)


def apply(results, settings, flange_width=None):
    """계산 결과의 브래킷을 파라메트릭 메시로 바꾼다: BracketDATA.index·bracket_name·mesh, 위치(사용자가 고정하지
    않았으면 offset = 하부 고리). 인덱스는 index_start 부터 처음 나온 순서. 반환 {이름: 인덱스}
    flange_width(result): 브래킷이 붙는 기둥 면의 폭 (지지금구 — 없으면 None)"""
    registry = {}
    for r in results:
        flange = flange_width(r) if flange_width is not None else None
        for item in r.items:
            bracket = getattr(item, 'bracket', None)
            if bracket is None:
                continue
            segments = pipes(item.cantilever, settings['round']) + mounts(r, item, flange, settings)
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
