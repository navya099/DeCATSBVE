"""350급(고속철도) 문형 조립 빔 — KRS PW 1803 Portal Beam/HSL (코어, GUI 없이 동작)

사용자 결정 (2026-12): 350급 역구내 빔은 파라메트릭 생성 (docs/station_plan.md "350급 정거장구간").
형식은 기둥 간 거리(SPAN)로 정한다 (데이터셋 station.portal_beam.types):
    포탈빔-A10D04  10.8 < SPAN ≤ 19.8  H형강주 305 용 (부도 6~10)  ㄱ100×100×10, 현재 사이 305, 높이 300 → 550
    포탈빔-A10D03  19.8 < SPAN ≤ 30.3  ㄷ조립철주 500 용 (부도 1~5)  ㄱ130×130×12, 현재 사이 505, 높이 440 → 650
빔 길이 L 은 SPAN 범위표(0.75m 단위)로 정해지고 기둥은 양 끝 구간(end) 안에 들어간다 — 양쪽 내민 길이 = (L − SPAN)/2.

형상 (부도 2·3·7·8): 네 모서리 ㄱ형강 현재(다리는 바깥·위아래로), 윗면은 수평, 아랫면은 끝 end 구간 depth_end 에서
taper 구간을 지나 가운데 depth_mid 로 내려간다. 수직재(옆면 강판)·횡재(윗·아랫면 강판)는 panel(0.75m) 간격.
접속판·비틀림방지판·끝 X 가새·역세그(캠버)·전주밴드는 그리지 않는다 (대표 형상).

좌표 (core/station/mesh.py 와 같음): x 빔 길이 방향(0 = 시작 기둥 중심), y 레일면 기준 높이, z 선로 방향.
빔 가운데 아랫면 = station.portal_beam.bottom (호남고속 역구내 표준장주도 RL + 7.52).
"""
import math

PREFIX = '포탈빔'


def is_portal(beam_type):
    return str(beam_type or '').startswith(PREFIX)


def beam_table(settings):
    """빔 형식 상한 표 (portal.beam_table 형식) — 형식별 SPAN 상한"""
    return [{'type': t['type'], 'max_length': t['max_span']} for t in settings['portal_beam']['types']]


def portal_type(beam_type, settings):
    return next((t for t in settings['portal_beam']['types'] if t['type'] == beam_type), None)


def portal_row(span, row):
    """SPAN → (빔 길이 L, 표시). SPAN 이 형식 범위보다 짧으면 첫 행 (긴 빔 — 기둥이 끝 구간 안쪽으로 더 들어감)"""
    k = max(0, math.ceil((span - row['first_span']) / row['step'] - 1e-9))
    k = min(k, len(row['marks']) - 1)
    return round(row['first_length'] + row['step'] * k, 6), row['marks'][k]


def bottom_profile(row, length):
    """아랫면 높이 변화 [(빔 왼쪽 끝 기준 x, 깊이)] — 끝 구간 → 헌치 → 가운데 → 헌치 → 끝 구간"""
    e, t = row['end'], row['taper']
    a, b = row['depth_end'], row['depth_mid']
    if length < 2 * (e + t):                       # 짧은 빔: 헌치가 가운데에서 만남
        half = length / 2
        mid = a + (b - a) * max(0.0, min(1.0, (half - e) / t))
        return [(0.0, a), (min(e, half), a), (half, mid), (length - min(e, half), a), (length, a)]
    return [(0.0, a), (e, a), (e + t, b), (length - e - t, b), (length - e, a), (length, a)]


def _depth_at(profile, x):
    for (x0, d0), (x1, d1) in zip(profile, profile[1:]):
        if x0 - 1e-9 <= x <= x1 + 1e-9:
            return d0 if x1 == x0 else d0 + (d1 - d0) * (x - x0) / (x1 - x0)
    return profile[-1][1]


def heights(beam_type, settings):
    """(가운데 아랫면, 윗면) 레일면 기준 — 하수강·전주대용물 높이 기준"""
    row = portal_type(beam_type, settings)
    bottom = settings['portal_beam']['bottom']
    return bottom, bottom + (row['depth_mid'] if row else 0.0)


class _Builder:
    """한 CreateMeshBuilder 에 상자(위·아래 높이가 x 따라 바뀌는 프리즘)를 모은다"""

    def __init__(self):
        self.vertices, self.faces = [], []

    def prism(self, x0, x1, lo0, hi0, lo1, hi1, z0, z1):
        n = len(self.vertices)
        for x, lo, hi in ((x0, lo0, hi0), (x1, lo1, hi1)):
            self.vertices += [(x, lo, z0), (x, lo, z1), (x, hi, z1), (x, hi, z0)]
        for face in ((0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            self.faces.append(tuple(n + i for i in face))

    def lines(self, color):
        def num(v):
            return f'{round(v, 6):g}'
        out = ['CreateMeshBuilder,']
        out += [f'AddVertex, {num(x)}, {num(y)}, {num(z)},' for x, y, z in self.vertices]
        out += ['AddFace2, ' + ', '.join(map(str, f)) + ',' for f in self.faces]
        out.append(f'SetColor, {color[0]}, {color[1]}, {color[2]}, 255,')
        return out


def mesh_lines(beam_type, span, settings):
    """BVE CSV 줄 — 기둥 간 거리 span 의 포탈빔. 형식이 데이터셋에 없으면 ValueError"""
    row = portal_type(beam_type, settings)
    if row is None:
        raise ValueError(f'빔 형식 {beam_type} 이 데이터셋 station.portal_beam.types 에 없음')
    length, mark = portal_row(span, row)
    left = -(length - span) / 2                     # 빔 왼쪽 끝 x (시작 기둥 중심 기준)
    bottom, top = heights(beam_type, settings)
    leg, t = row['angle']
    w = row['width'] / 2
    profile = [(left + x, top - d) for x, d in bottom_profile(row, length)]
    plate = 0.01
    b = _Builder()
    for s in (1, -1):                               # 앞·뒤 현재
        zi, zo = s * w, s * (w + leg)
        zt = s * (w + t)
        # 위 현재: 수평 다리(바깥) + 수직 다리(아래로)
        b.prism(left, left + length, top - t, top, top - t, top, min(zi, zo), max(zi, zo))
        b.prism(left, left + length, top - leg, top, top - leg, top, min(zi, zt), max(zi, zt))
        # 아래 현재: 아랫면 따라 (수평 다리 + 수직 다리(위로))
        for (x0, y0), (x1, y1) in zip(profile, profile[1:]):
            if x1 - x0 < 1e-9:
                continue
            b.prism(x0, x1, y0, y0 + t, y1, y1 + t, min(zi, zo), max(zi, zo))
            b.prism(x0, x1, y0, y0 + leg, y1, y1 + leg, min(zi, zt), max(zi, zt))
    # 수직재·횡재: 가운데에서 panel 간격, 양 끝 0.26 안쪽까지
    half = row['panel']
    xs, k = [], 0
    centre = left + length / 2
    while True:
        found = False
        for x in {centre + k * half, centre - k * half}:
            if left + 0.26 - 1e-9 <= x <= left + length - 0.26 + 1e-9:
                xs.append(x)
                found = True
        if not found:
            break
        k += 1
    for x in sorted(xs):
        y = top - _depth_at([(left + px, d) for px, d in bottom_profile(row, length)], x)
        x0, x1 = x - 0.05, x + 0.05
        for s in (1, -1):                           # 옆면 수직재 (현재 안쪽 면)
            z0, z1 = sorted((s * (w - plate), s * w))
            b.prism(x0, x1, y + t, top - t, y + t, top - t, z0, z1)
        b.prism(x0, x1, top - t - plate, top - t, top - t - plate, top - t, -w, w)      # 윗면 횡재
        b.prism(x0, x1, y + t, y + t + plate, y + t, y + t + plate, -w, w)              # 아랫면 횡재
    title = (f';DeCATSBVE {beam_type} MARK {mark} — 빔 길이 {length:g}m, SPAN {span:g}m '
             f'(KRS PW 1803, 원점 = 시작 기둥 중심, 가운데 아랫면 RL+{bottom:g})')
    return [title] + b.lines(settings['portal_beam']['color'])


def beam_mesh(beam, settings):
    """StationBeam → core.station.mesh.MeshResult"""
    from core.station.mesh import MeshResult
    row = portal_type(beam.type, settings)
    if row is None:
        return MeshResult(None, problems=[f'빔 형식 {beam.type} 이 데이터셋 station.portal_beam.types 에 없음'])
    problems = []
    if beam.length < row['min_span'] - 1e-9:
        problems.append(f'{beam.type}: 기둥 간 거리 {beam.length:g}m 가 형식 최소 SPAN {row["min_span"]:g}m 보다 짧아 '
                        f'첫 행(빔 {row["first_length"]:g}m)으로 만듦')
    return MeshResult(mesh_lines(beam.type, beam.length, settings), problems=problems)


# ── 정거장 기둥 (350급 파라메트릭 H형강주) ─────────────────────
# 사용자 결정 (2026-12): 두 형식 모두 H형강주 (호남고속 역구내 표준장주도). 단면 = types[].column (mast.parametric.sections),
# 길이 = mast.length.<structure> 길이표에서 밑동(column.foot) + 길이 ≥ 빔 윗면 + head 인 가장 짧은 것.
# 메시는 core/parts/mast350_mesh (원점 = 밑동) 를 밑동 높이만큼 내려(TranslateAll) 레일면 원점으로 놓는다.
COLUMN_KIND = 'H형주'


def column_length(top, settings):
    """빔 윗면 top 을 받는 기둥 길이 → (길이, 길이표 안에서 찾았는지). 모자라면 길이표의 가장 긴 것"""
    col = settings['portal_beam']['column']
    need = top + col['head'] - col['foot']
    for length in col['lengths']:
        if length >= need - 1e-9:
            return length, True
    return col['lengths'][-1], False


def size_columns(columns, beams, settings, pos=None):
    """포탈빔을 받는 기둥의 단면·길이를 정한다 (양쪽 빔 중 큰 것). 문제 문장 목록을 돌려준다"""
    problems = []
    sections = settings['portal_beam']['column']['sections']
    for k, column in enumerate(columns):
        rows = [portal_type(b.type, settings) for b in beams if k in (b.start, b.end) and is_portal(b.type)]
        rows = [r for r in rows if r is not None]
        if not rows:
            continue
        section = max((r['column'] for r in rows), key=lambda name: sections[name][0] * sections[name][1])
        top = max(heights(r['type'], settings)[1] for r in rows)
        length, ok = column_length(top, settings)
        if not ok:
            problems.append(f'{pos}m: 기둥 {k + 1} — 빔 윗면 {top:g}m 를 받을 길이가 길이표에 없어 {length:g}m')
        column.kind, column.spec, column.length = COLUMN_KIND, section.removeprefix(COLUMN_KIND + '-'), length
    return problems


def column_mesh(column, settings):
    """StationColumn(kind 'H형주') → MeshResult — 단면이 데이터셋에 없으면 lines None"""
    from core.parts import mast350_mesh
    from core.station.mesh import MeshResult
    col = settings['portal_beam']['column']
    name = f'{column.kind}-{column.spec}'
    section = col['sections'].get(name)
    if section is None:
        return MeshResult(None, problems=[f'기둥 단면 {name} 이 데이터셋 station.portal_beam 형식 column 에 없음'])
    foot = col['foot']
    found = None if column.on_platform else mast350_mesh.foundation_box(col['foundation'], foot, col['ground'])
    fpw = getattr(column, 'fpw', 0)
    clamp = mast350_mesh.clamp_spec(col.get('fpw_clamp'), foot, column.length) if fpw else None
    geom = mast350_mesh.geometry(section, column.length, None, found, clamp)
    lines = mast350_mesh.mesh_lines(geom, col, title=f'정거장 기둥 {name} {column.length:g}m (밑동 RL{foot:+g})')
    if fpw > 0:                               # 보호선 크램프는 메시 −x(바깥) 쪽 — 오른쪽 바깥 기둥은 돌린다
        lines.append('RotateAll, 0, 1, 0, 180,')
    return MeshResult(lines + [f'TranslateAll, 0, {foot:g}, 0,'])


# ── 하수강 (KRS PW 1806 부도 5 하수강 A12D01, 350급 파라메트릭) ─────────────────────
# 빔에 매단 사각파이프. 위끝 = 빔 윗면 (현재 사이를 지나 윗면 지지금구에 — 호남고속 역구내 표준장주도), 길이 = 표시별
# 길이표에서 아래끝 ≤ 하부 밴드(하부 고리 − f) − gap 인 가장 짧은 것. 전주면 = 하수강 면 (선로 쪽 size/2).
# 메시 제원 Mast.mesh = (HANGER_TAG, size, wall, length, mark, part) — 원점 = 아래끝 가운데 (core/parts/mast350_mesh 가 씀)
HANGER_TAG = '하수강350'


def is_hanger_geom(geom):
    return bool(geom) and geom[0] == HANGER_TAG


def lower_band(dataset, structure, face):
    """전주면 ~ 궤도중심 face 에서 350급 계산의 하부 밴드 높이 (하부 고리 − f, core/parts/cantilever350.solve 와 같음)"""
    from core.parts.cantilever350 import fitting_m
    cs = dataset.get_cantilever_settings(structure)
    cw = float(dataset.get_contact_wire_height(structure))
    return cw + fitting_m(face - cs['mast_to_fitting']) - cs['fitting_rise']


def hanger_geometry(beam_type, gauge, settings, dataset, structure):
    """하수강 제원 → (geom, 아래끝 높이, 문제 목록). gauge = 선로 중심 ~ 하수강 중심"""
    h = settings['portal_beam']['hanger']
    top = heights(beam_type, settings)[1]
    need = top - (lower_band(dataset, structure, abs(gauge) - h['size'] / 2) - h['gap'])
    rows = sorted((length, mark) for mark, length in h['lengths'].items())
    fits = [r for r in rows if r[0] >= need - 1e-9]
    problems = [] if fits else [f'하수강 {h["part"]}: 필요 길이 {need:.2f}m 가 길이표보다 길어 가장 긴 것']
    length, mark = (fits or rows[-1:])[0]
    geom = (HANGER_TAG, h['size'], h['wall'], length, mark, h['part'])
    return geom, round(top - length, 6), problems


def hanger_name(geom):
    _, size, _, length, mark, part = geom
    return f'하수강350-{part}-{mark}-{size * 1000:g}-{length:.2f}m'


def hanger_lines(geom, color, title=None):
    """사각파이프 네 벽 (원점 = 아래끝 가운데, y 위)"""
    from core.parts.mast350_mesh import _box
    _, size, wall, length, mark, part = geom
    a, b = size / 2, size / 2 - wall
    lines = [f';{title or hanger_name(geom)} — DeCATSBVE 파라메트릭 하수강 {part} MARK {mark} (원점 = 아래끝)']
    lines += _box('벽(선로 쪽)', b, a, 0.0, length, -a, a, color)
    lines += _box('벽(반대)', -a, -b, 0.0, length, -a, a, color)
    lines += _box('벽(앞)', -b, b, 0.0, length, b, a, color)
    lines += _box('벽(뒤)', -b, b, 0.0, length, -a, -b, color)
    return lines


# ── 급전선 전주대용물 (호남고속 고정용, 기둥 = 고정 하수강 A04D49) ─────────────────────
# 빔을 지나 서는 사각파이프 기둥 + 위끝 팔(바깥쪽 arm) + 현수애자. 팔 높이 = 빔 아랫면 + rise (빔 형식과 상관없이 일정 —
# 추진계획 37쪽 '급전선 높이 일정'), 기둥 아래끝 = 빔 아랫면 − below. 원래 전주 쪽(side)이 바깥: 선로 중심 + side × offset 에
# 기둥, 급전선 = 기둥 + side × arm, 팔 − drop.
# 메시 제원 EquipmentDATA.mesh = (FRAME_TAG, size, wall, length, arm, arm_size, drop, part) — 원점 = 기둥 아래끝 가운데,
# 팔은 −x 로 (오른쪽 바깥(side +1)이면 180° 돌려 놓는다)
FRAME_TAG = '전주대용물350'
INSULATOR = {'width': 0.16, 'core': 0.06, 'clamp': 0.05}     # 현수애자 대표 형상 (갓 지름·몸체·아래 클램프 높이)


def is_frame_geom(geom):
    return bool(geom) and geom[0] == FRAME_TAG


def frame_geometry(settings):
    """전주대용물 → (geom, 기둥 아래끝 높이, 팔 높이) 레일면 기준"""
    f = settings['portal_beam']['feeder']
    bottom = settings['portal_beam']['bottom']
    arm_y = bottom + f['rise']
    foot = bottom - f['below']
    geom = (FRAME_TAG, f['size'], f['wall'], round(arm_y - foot, 6), f['arm'], f['arm_size'], f['drop'], f['part'])
    return geom, round(foot, 6), round(arm_y, 6)


def frame_af(settings, frame_x, side):
    """급전선 현수점 (x, y) — 선로 중심 기준"""
    f = settings['portal_beam']['feeder']
    _, _, arm_y = frame_geometry(settings)
    return round(frame_x + side * f['arm'], 6), round(arm_y - f['drop'], 6)


def frame_name(geom):
    _, size, _, length, arm, _, drop, part = geom
    return f'전주대용물350-{part}-{size * 1000:g}-{length:.2f}m-팔{arm:g}-{drop:g}'


def frame_lines(geom, color, title=None):
    from core.parts.mast350_mesh import _box
    _, size, wall, length, arm, arm_size, drop, part = geom
    a, b = size / 2, size / 2 - wall
    lines = [f';{title or frame_name(geom)} — DeCATSBVE 파라메트릭 급전선 전주대용물 (기둥 {part}, 원점 = 기둥 아래끝)']
    lines += _box('기둥 벽', b, a, 0.0, length, -a, a, color)
    lines += _box('기둥 벽', -a, -b, 0.0, length, -a, a, color)
    lines += _box('기둥 벽', -b, b, 0.0, length, b, a, color)
    lines += _box('기둥 벽', -b, b, 0.0, length, -a, -b, color)
    h = arm_size / 2
    lines += _box('팔', -arm - h, a, length - arm_size, length, -h, h, color)
    ins, top = INSULATOR, length - arm_size
    clamp_y = length - drop
    lines += _box('현수애자 몸체', -arm - ins['core'] / 2, -arm + ins['core'] / 2, clamp_y + ins['clamp'], top,
                  -ins['core'] / 2, ins['core'] / 2, [150, 150, 150])
    for k in range(4):                       # 갓
        y = clamp_y + ins['clamp'] + (top - clamp_y - ins['clamp']) * (k + 1) / 5
        lines += _box('현수애자 갓', -arm - ins['width'] / 2, -arm + ins['width'] / 2, y - 0.01, y + 0.01,
                      -ins['width'] / 2, ins['width'] / 2, [150, 150, 150])
    lines += _box('급전선 클램프', -arm - 0.02, -arm + 0.02, clamp_y, clamp_y + ins['clamp'], -0.03, 0.03, color)
    return lines


def column_fpw(settings, dataset):
    """포탈빔 기둥 보호선 지지크램프 (mast.parametric.fpw_clamp — 일반 350급 H형강주와 같은 높이·이격) {height, clearance,
    edge} | None"""
    try:
        return dataset.get_mast_parametric().get('fpw_clamp')
    except (AttributeError, ValueError):
        return None


def column_fpw_point(column, x, settings, clamp):
    """보호선 지점 (선로 중심 x 기준 (x, y)) — 기둥 바깥 플랜지 면 뒤 clearance"""
    half = settings['portal_beam']['column']['sections'].get(f'{column.kind}-{column.spec}', [0.0])[0] / 2
    side = column.fpw or (1 if column.x > x else -1)
    return round(column.x - x + side * (half + clamp['clearance']), 6), round(clamp['height'], 6)
