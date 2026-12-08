"""정거장 기둥·빔 메시(BVE CSV 오브젝트) 생성 — BeamAssembler(navya099/test) bve/*_builder 이식

길이마다 오브젝트가 달라(빔 = 실제 기둥 간 거리) 라이브러리에 없는 것은 여기서 만든다.
코어 함수: 파일을 쓰지 않고 오브젝트 줄(list[str])만 돌려준다. 저장은 bve/station_csv.write_station_files.

원본과 달라진 점
    - 절대 경로(c:/temp 템플릿, D:/BVE 저장) 제거: 템플릿은 저장소 assets/station_templates/ (없으면 아래 대체)
    - 강관주 하부 강판 폭(cal_ring_width): 조건식이 항상 거짓이라 대부분 None 이던 버그 수정
    - 기둥 지름은 데이터셋 station.pipe_diameter — 원도 KR DR E-03050-17 강관 규격 (원본 표의 P12 0.3285·P20 0.5 는 오기)
    - 조립철주 L75x300x400 은 템플릿 없이 원도(KR DR E-03050-09) 치수로 생성
    - 템플릿이 없으면: 트러스빔은 본체만, 트러스라멘빔은 본체를 전체 길이로, H형강주·조립철주는 만들지 않음(목록에 남김)

좌표: x 빔 길이 방향(0 = 시작 기둥), y 높이, z 선로 방향. 원점 = 기둥 중심·지면.
"""
import math
import os

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                            'assets', 'station_templates')

# 오브젝트 모델 치수 (BeamAssembler 원본 그대로 — 오브젝트 형상 정의)
TRUSS = {'bottom': 7.36, 'top': 7.96, 'half': 0.138, 'gusset': 0.235, 'texture_length': 1.936}
RAHMEN = {'bottom': 7.315, 'height': 1.0, 'half': 0.225, 'knee': 4.73}
PIPE_BOTTOM = 0.381          # 기둥 바닥이 지면 아래로 들어가는 깊이 (기초 안)
PIPE_PLATE = 0.032           # 하부 강판 두께


class MeshResult:
    def __init__(self, lines, textures=(), problems=()):
        self.lines = lines
        self.textures = list(textures)     # 오브젝트가 쓰는 텍스처 파일 이름 (같은 폴더에 있어야 함)
        self.problems = list(problems)     # 대체로 만든 이유 (템플릿 없음 등)


def _num(v):
    return f'{round(v, 6):g}'


def _header(lines, comment=None):
    if comment:
        lines.append(f';{comment}')
    lines.append('CreateMeshBuilder,')


def _vertex(lines, x, y, z, nx=0.0, ny=0.0, nz=0.0):
    lines.append(f'AddVertex, {_num(x)}, {_num(y)}, {_num(z)}, {nx}, {ny}, {nz},')


def load_template(name):
    """assets/station_templates/<name>.csv 줄 목록, 없으면 None"""
    path = os.path.join(TEMPLATE_DIR, f'{name}.csv')
    if not os.path.isfile(path):
        return None
    with open(path, encoding='utf-8-sig') as f:
        return [line.rstrip('\r\n') for line in f]


def template_textures(lines):
    """템플릿이 쓰는 텍스처 파일 이름"""
    names = []
    for line in lines:
        if line.strip().lower().startswith('loadtexture'):
            name = line.split(',')[1].strip()
            if name and name not in names:
                names.append(name)
    return names


def transform_template(lines, dx=0.0, dy=0.0, dz=0.0, rotate_180=False, y_map=None):
    """템플릿의 AddVertex 좌표 이동 (180° 회전: x, z 부호 반전, y_map: 특정 높이 → 새 높이)"""
    out = []
    for line in lines:
        if line.strip().lower().startswith('addvertex'):
            parts = line.split(',')
            x, y, z = (float(p) for p in parts[1:4])
            if rotate_180:
                x, z = -x, -z
            if y_map:
                y = y_map.get(round(y, 3), y)
            parts[1:4] = [f' {round(x + dx, 3):g}', f' {round(y + dy, 3):g}', f' {round(z + dz, 3):g}']
            out.append(','.join(parts))
        else:
            out.append(line)
    return out


# ── 강관주 ──────────────────────────────────────────────
def plate_width(diameter):
    """강관주 하부 강판 폭 (원본 cal_ring_width 의 의도: 355.6 이하 0.65, 500 이하 0.85, 그 밖 1.0)"""
    if diameter <= 0.3556:
        return 0.65
    if diameter <= 0.5:
        return 0.85
    return 1.0


def _hexagon(radius):
    """6각형 (x, z, nx, nz)"""
    result = []
    for i in range(6):
        a = math.radians(i * 60)
        result.append((radius * math.cos(a), radius * math.sin(a), math.cos(a), math.sin(a)))
    return result


def _prism(lines, radius, bottom, top, comment):
    """6각 기둥 옆면 + 윗면 (원본 build_colum + build_circle)"""
    c = _hexagon(radius)
    _header(lines, comment)
    order = [(0, bottom), (5, top), (5, bottom), (0, top), (4, bottom), (4, top), (3, top), (3, bottom),
             (2, top), (2, bottom), (2, top), (1, bottom), (2, bottom), (1, top)]
    for k, y in order:
        x, z, nx, nz = c[k]
        _vertex(lines, x, y, z, nx, 0, nz)
    for a, b, d in ((0, 2, 1), (1, 3, 0), (1, 2, 4), (4, 5, 1), (6, 5, 4), (4, 7, 6), (8, 6, 7), (7, 9, 8),
                    (10, 12, 11), (11, 13, 10), (11, 0, 3), (3, 13, 11)):
        lines.append(f'AddFace, {a}, {b}, {d},')
    lines += ['LoadTexture, Metal_Corrogated_Shiny.jpg,', 'SetColor, 255, 255, 255, 255,']
    uv = [(0.333, -0.004), (0.5, 1.0), (0.5, -0.004), (0.333, 1.0), (0.667, -0.004), (0.667, 1.0), (0.833, 1.0),
          (0.833, -0.004), (1.0, 1.0), (1.0, -0.004), (0.0, 1.0), (0.167, -0.004), (0.0, -0.004), (0.167, 1.0)]
    lines += [f'SetTextureCoordinates, {i}, {u}, {v},' for i, (u, v) in enumerate(uv)]
    # 윗면
    _header(lines, f'{comment} 윗면')
    for k in (4, 2, 3, 5, 1, 0):
        x, z, _, _ = c[k]
        _vertex(lines, x, top, z, 0, 1, 0)
    lines += ['AddFace, 0, 2, 1,', 'AddFace, 1, 3, 0,', 'AddFace, 1, 4, 3,', 'AddFace, 4, 5, 3,',
              'SetColor, 255, 255, 255, 255,', 'LoadTexture, Metal_Corrogated_Shiny.jpg,']
    lines += [f'SetTextureCoordinates, {i}, {u}, {v},' for i, (u, v) in
              enumerate([(0.134, 1.0), (0.134, 0.537), (0.0, 0.768), (0.401, 1.0), (0.401, 0.537), (0.535, 0.768)])]


def pipe_pole(length, diameter):
    """강관주: 6각 기둥(지면 아래 0.381m ~ 길이 − 0.381m) + 하부 강판"""
    lines = [';DeCATSBVE 강관주 (BeamAssembler PIPEPoleBuilder)']
    _prism(lines, diameter / 2, -PIPE_BOTTOM, length - PIPE_BOTTOM, '기둥')
    _prism(lines, plate_width(diameter) / 2, -PIPE_BOTTOM, PIPE_PLATE - PIPE_BOTTOM, '하부 강판')
    return MeshResult(lines, ['Metal_Corrogated_Shiny.jpg'])


# ── 빔 ─────────────────────────────────────────────────
def truss_beam(length):
    """4각 트러스빔: 본체(양끝 거셋 여유 포함) + 양끝 거셋플레이트(템플릿 gausset_plate)"""
    t = TRUSS
    bottom, top, half, g = t['bottom'], t['top'], t['half'], t['gusset']
    mid = length / 2
    u = mid / t['texture_length'] - 1          # 텍스처 반복 (원본 calc_u_coord)
    lines, problems = [';DeCATSBVE 트러스빔 (BeamAssembler TRUSSBeamBuilder)'], []
    gusset = load_template('gausset_plate')
    textures = ['4각트러스빔.png']
    if gusset is None:
        problems.append('템플릿 gausset_plate.csv 없음 → 거셋플레이트 없이 본체만')
    else:
        lines += transform_template(gusset)
        textures += template_textures(gusset)
    _header(lines)
    for x1, end_normal in ((-g, 1), (length + g, -1)):    # 왼쪽 절반, 오른쪽 절반 (원본 정점 순서)
        quads = [  # (정점 4개, 법선)
            ([(mid, bottom, half), (mid, top, -half), (mid, bottom, -half), (mid, top, half)], (end_normal, 0, 0)),
            ([(mid, top, -half), (x1, top, half), (x1, top, -half), (mid, top, half)], (0, 1, 0)),
            ([(mid, top, -half), (x1, bottom, -half), (mid, bottom, -half), (x1, top, -half)], (0, 0, -1)),
            ([(x1, top, half), (mid, bottom, half), (x1, bottom, half), (mid, top, half)], (0, 0, 1)),
            ([(mid, bottom, half), (x1, bottom, -half), (x1, bottom, half), (mid, bottom, -half)], (0, -1, 0)),
        ]
        for verts, (nx, ny, nz) in quads:
            for x, y, z in verts:
                _vertex(lines, x, y, z, nx, ny, nz)
    faces = [(0, 2, 1), (1, 3, 0), (4, 6, 5), (5, 7, 4), (8, 10, 9), (9, 11, 8), (12, 14, 13), (13, 15, 12),
             (16, 18, 17), (17, 19, 16), (22, 20, 21), (23, 21, 20), (26, 24, 25), (27, 25, 24), (30, 28, 29),
             (31, 29, 28), (34, 32, 33), (35, 33, 32), (38, 36, 37), (39, 37, 36)]
    lines += [f'AddFace, {a}, {b}, {c},' for a, b, c in faces]
    lines += ['LoadTexture, 4각트러스빔.png,', 'SetColor, 255, 255, 255, 255,']
    half_uv = [(2.339, 0.936), (2.197, -2.219), (2.197, 0.936), (2.339, -2.219),
               (u, -41.0), (-1.0, -42.0), (-1.0, -41.0), (u, -42.0),
               (u, -41.0), (-1.0, -40.0), (u, -40.0), (-1.0, -41.0),
               (-1.0, -41.0), (u, -40.0), (-1.0, -40.0), (u, -41.0),
               (u, -42.0), (-1.0, -41.0), (-1.0, -42.0), (u, -41.0)]
    lines += [f'SetTextureCoordinates, {i}, {_num(a)}, {_num(b)},' for i, (a, b) in enumerate(half_uv * 2)]
    if gusset is not None:
        lines += transform_template(gusset, dx=length, rotate_180=True)
    return MeshResult(lines, textures, problems)


def truss_rahmen_beam(length):
    """4각 트러스라멘빔: 양끝 무릎(길이 4.73m) + 그 사이 본체 4면.
    무릎 템플릿: truss_rahmen_gausset_plate_L/R, 또는 하나(truss_rahmen_gausset_plate = 시작 쪽)면 끝 쪽은 180° 돌려
    빔 끝에 놓는다 (트러스빔 거셋과 같은 방식, 템플릿이 z 대칭이라 같은 모양)"""
    r = RAHMEN
    bottom, top, half = r['bottom'], r['bottom'] + r['height'], r['half']
    lines, problems = [';DeCATSBVE 트러스라멘빔 (BeamAssembler TrussRahmenBeamBuilder)'], []
    textures = ['트러스라멘빔M.png', '트러스라멘빔TOP.png']
    knee_l = load_template('truss_rahmen_gausset_plate_L') or load_template('truss_rahmen_gausset_plate')
    knee_r = load_template('truss_rahmen_gausset_plate_R')
    if knee_l is None:
        problems.append('템플릿 truss_rahmen_gausset_plate.csv 없음 → 무릎 없이 본체를 전체 길이로')
        x0, x1 = 0.0, length
    else:
        lines += transform_template(knee_l)
        textures += template_textures(knee_l) + (template_textures(knee_r) if knee_r else [])
        x0, x1 = r['knee'], length - r['knee']
    span = x1 - x0
    faces = [  # (정점, 법선, 텍스처)
        ([(x1, top, -half), (x0, bottom, -half), (x1, bottom, -half), (x0, top, -half)], (0, 0, -1), '트러스라멘빔M.png'),
        ([(x1, top, half), (x0, bottom, half), (x1, bottom, half), (x0, top, half)], (0, 0, -1), '트러스라멘빔M.png'),
        ([(x1, top, -half), (x0, top, half), (x0, top, -half), (x1, top, half)], (0, 1, 0), '트러스라멘빔TOP.png'),
        ([(x1, bottom, -half), (x0, bottom, half), (x0, bottom, -half), (x1, bottom, half)], (0, 1, 0),
         '트러스라멘빔TOP.png'),
    ]
    for verts, (nx, ny, nz), texture in faces:
        _header(lines)
        for x, y, z in verts:
            _vertex(lines, x, y, z, nx, ny, nz)
        lines += ['AddFace2, 0, 2, 1,', 'AddFace2, 1, 3, 0,', f'LoadTexture, {texture},', 'SetColor, 255, 255, 255, 255,']
        if texture.endswith('M.png'):
            uv = [(span, 0), (1, 1), (span, 1), (1, 0)]
        else:
            uv = [(0.28 + span, 1), (-0.8, 0), (-0.8, 1), (0.28 + span, 0)]
        lines += [f'SetTextureCoordinates, {i}, {_num(a)}, {_num(b)},' for i, (a, b) in enumerate(uv)]
    if knee_r is not None:
        lines += transform_template(knee_r, dx=length)
    elif knee_l is not None:
        lines += transform_template(knee_l, dx=length, rotate_180=True)
    return MeshResult(lines, list(dict.fromkeys(textures)), problems)


# ── H형강주·조립철주 (템플릿 필요) ─────────────────────
H_BEAM_TEMPLATES = {'H250x250': ('H빔250', 8.664, 0.336), 'H300x300': ('H빔350', 8.664, 0.336)}
STEEL_TEMPLATES = {'L75x300x400': '조립철주_L75X300X400', 'L75x450x450': '조립철주_L75X450X450',
                   'L90x450x450': '조립철주_L90X450X450'}


def h_beam_pole(length, spec):
    name, top, cut = H_BEAM_TEMPLATES.get(spec, (None, None, None))
    template = load_template(name) if name else None
    if template is None:
        return MeshResult(None, problems=[f'H형강주 {spec}: 템플릿 {name}.csv 없음'])
    return MeshResult([';DeCATSBVE H형강주'] + transform_template(template, y_map={top: length - cut}),
                      template_textures(template))


# 템플릿 없이 원도 치수로 만드는 조립철주 (KR DR E-03050-09·10): 규격 → (정면 폭, 측면 폭, 주재 ㄱ형강 변, 두께)
STEEL_DRAWN = {'L75x300x400': (0.400, 0.300, 0.075, 0.009)}


def _quad(lines, verts, start):
    """사각형 하나 (정점 4개, 양면). start = 이 메시 안에서 첫 정점 번호"""
    for x, y, z in verts:
        _vertex(lines, x, y, z)
    lines += [f'AddFace2, {start}, {start + 1}, {start + 2},', f'AddFace2, {start}, {start + 2}, {start + 3},']
    return start + 4


def drawn_steel_pole(length, spec):
    """원도 치수 조립철주: 모서리 ㄱ형강 4개(바닥 −0.6 ~ 길이 −0.6) + 4면 사재(텍스처, −0.215 ~ 길이 −0.6)
    + 철주갓(길이 −0.6 → 꼭지 길이 −0.4). 높이 규칙은 템플릿 조립철주와 같다"""
    front, side, leg, t = STEEL_DRAWN[spec]
    hx, hz = front / 2, side / 2
    bottom, top, apex = -0.6, length - 0.6, length - 0.4
    lines = [f';DeCATSBVE 조립철주 {spec} (원도 KR DR E-03050-09 치수로 생성)']
    # 주재: 모서리마다 ㄱ형강 = 두 판
    _header(lines, '주재 ㄱ형강')
    n = 0
    for sx in (-1, 1):
        for sz in (-1, 1):
            x_out, z_out = sx * hx, sz * hz
            x_in, z_in = sx * (hx - leg), sz * (hz - leg)
            x_t, z_t = sx * (hx - t), sz * (hz - t)
            for a, b, c, d in (((x_out, z_out), (x_in, z_out), (x_in, z_t), (x_out, z_t)),     # x 방향 판
                               ((x_out, z_out), (x_out, z_in), (x_t, z_in), (x_t, z_out))):    # z 방향 판
                for (p0x, p0z), (p1x, p1z) in ((a, b), (b, c), (c, d), (d, a)):
                    n = _quad(lines, [(p0x, bottom, p0z), (p1x, bottom, p1z), (p1x, top, p1z), (p0x, top, p0z)], n)
    lines += ['LoadTexture, Metal_Corrogated_Shiny.jpg,', 'SetColor, 255, 255, 255, 255,']
    # 사재: 네 면 (주재 안쪽), 텍스처는 0.5m 마다 반복
    _header(lines, '사재')
    lattice_bottom = -0.215
    v0, v1 = 2.0, 2.0 - (top - lattice_bottom) / 0.5
    n, uv = 0, []
    faces = [  # (정점 4개, 면 폭)
        ([(-hx + leg, lattice_bottom, hz - t), (hx - leg, lattice_bottom, hz - t), (hx - leg, top, hz - t),
          (-hx + leg, top, hz - t)], front - 2 * leg),
        ([(-hx + leg, lattice_bottom, -hz + t), (hx - leg, lattice_bottom, -hz + t), (hx - leg, top, -hz + t),
          (-hx + leg, top, -hz + t)], front - 2 * leg),
        ([(hx - t, lattice_bottom, -hz + leg), (hx - t, lattice_bottom, hz - leg), (hx - t, top, hz - leg),
          (hx - t, top, -hz + leg)], side - 2 * leg),
        ([(-hx + t, lattice_bottom, -hz + leg), (-hx + t, lattice_bottom, hz - leg), (-hx + t, top, hz - leg),
          (-hx + t, top, -hz + leg)], side - 2 * leg),
    ]
    for verts, width in faces:
        half_u = width * (0.6667 / 0.3) / 2       # 템플릿(폭 0.3m → u 0.167~0.833)과 같은 텍스처 밀도
        uv += [(0.5 - half_u, v0), (0.5 + half_u, v0), (0.5 + half_u, v1), (0.5 - half_u, v1)]
        n = _quad(lines, verts, n)
    lines += ['LoadTexture, 조립철주사재.png,', 'SetColor, 255, 255, 255, 255,']
    lines += [f'SetTextureCoordinates, {i}, {_num(u)}, {_num(v)},' for i, (u, v) in enumerate(uv)]
    # 철주갓: 사각뿔
    _header(lines, '철주갓')
    corners = [(-hx, -hz), (hx, -hz), (hx, hz), (-hx, hz)]
    for i in range(4):
        (ax, az), (bx, bz) = corners[i], corners[(i + 1) % 4]
        _vertex(lines, ax, top, az)
        _vertex(lines, bx, top, bz)
        _vertex(lines, 0, apex, 0)
    lines += [f'AddFace2, {3 * i}, {3 * i + 1}, {3 * i + 2},' for i in range(4)]
    lines += ['LoadTexture, Aluminum.jpg,', 'SetColor, 255, 255, 255, 255,']
    return MeshResult(lines, ['Metal_Corrogated_Shiny.jpg', '조립철주사재.png', 'Aluminum.jpg'])


def steel_pole(length, spec):
    name = STEEL_TEMPLATES.get(spec)
    template = load_template(name) if name else None
    if template is None and spec in STEEL_DRAWN:
        return drawn_steel_pole(length, spec)
    if template is None:
        return MeshResult(None, problems=[f'조립철주 {spec}: 템플릿 {name}.csv 없음'])
    return MeshResult([';DeCATSBVE 조립철주'] +
                      transform_template(template, y_map={8.4: length - 0.6, 8.6: length - 0.4}),
                      template_textures(template))


def column_mesh(column, settings):
    """StationColumn → MeshResult (lines 가 None 이면 만들 수 없음)"""
    if column.kind == '강관주':
        diameter = settings['pipe_diameter'].get(column.spec)
        if diameter is None:
            return MeshResult(None, problems=[f'강관주 규격 {column.spec} 의 지름이 데이터셋 station.pipe_diameter 에 없음'])
        return pipe_pole(column.length, diameter)
    from core.station.portal_beam import COLUMN_KIND, column_mesh as portal_column_mesh
    if column.kind == COLUMN_KIND:              # 350급 파라메트릭 H형강주 (포탈빔 기둥)
        return portal_column_mesh(column, settings)
    if column.kind == 'H형강주':
        return h_beam_pole(column.length, column.spec)
    if column.kind == '조립철주':
        return steel_pole(column.length, column.spec)
    return MeshResult(None, problems=[f'기둥 종류 {column.kind} 는 메시를 만들 수 없음'])


# 강관빔 형상 (원도 KR DR E-03090-06): 아래 강관 밑면 높이, 2단 사재(2-L50×6) 패널·끝 거리·굵기, 강관 다각형 변 수
# pole_margin·pole_step: 2단을 받는 기둥은 머리가 위 강관 꼭대기보다 pole_margin 이상 높도록 pole_step 단위로 길게
PIPE_BEAM = {'bottom': 8.0, 'panel': 1.2, 'end': 0.85, 'web': 0.05, 'sides': 8, 'pole_margin': 0.2, 'pole_step': 0.5}


def pipe_beam_row(length, table):
    """빔 길이에 맞는 강관빔 종별 (pipe_beam 표에서 처음 들어가는 행). 없으면 None"""
    return next((row for row in table if length <= row['max_length'] + 1e-9), None)


def pipe_beam_pole_length(row, length):
    """강관빔 종별에 필요한 기둥 길이 (1단은 그대로, 2단은 위 강관이 기둥 머리 아래에 들어가도록 늘림)"""
    if row is None or row['tiers'] != 2:
        return length
    p = PIPE_BEAM
    upper_top = p['bottom'] + row['diameter'] + float(row['tier_spacing'])
    need = upper_top + p['pole_margin'] + PIPE_BOTTOM          # 기둥 머리 = 길이 − PIPE_BOTTOM
    if length >= need - 1e-9:
        return length
    return math.ceil(need / p['pole_step'] - 1e-9) * p['pole_step']


def beam_bottom(beam_type, length, settings):
    """빔 아랫면 높이 (레일면 기준 m) — 빔에 매다는 애자 높이"""
    from core.station.portal_beam import heights, is_portal
    if is_portal(beam_type):
        return heights(beam_type, settings)[0]
    if beam_type == '트러스라멘빔':
        return RAHMEN['bottom']
    if beam_type == '강관빔':
        return PIPE_BEAM['bottom']
    return TRUSS['bottom']


def beam_top(beam_type, length, settings):
    """빔 윗면 높이 (레일면 기준 m) — 빔 위에 얹는 전주대용물(급전선) 높이 보정에 쓴다"""
    from core.station.portal_beam import heights, is_portal
    if is_portal(beam_type):
        return heights(beam_type, settings)[1]
    if beam_type == '트러스라멘빔':
        return RAHMEN['bottom'] + RAHMEN['height']
    if beam_type == '강관빔':
        row = pipe_beam_row(length, settings['pipe_beam']) or settings['pipe_beam'][-1]
        return PIPE_BEAM['bottom'] + row['diameter'] + (float(row['tier_spacing']) if row['tiers'] == 2 else 0.0)
    return TRUSS['top']


def _pipe_x(lines, x0, x1, y, z, radius, sides, start):
    """x 방향 다각형 관 (옆면만, 양면). 반환: 다음 정점 번호"""
    ring = [(radius * math.cos(2 * math.pi * k / sides), radius * math.sin(2 * math.pi * k / sides))
            for k in range(sides)]
    for k in range(sides):
        (ay, az), (by, bz) = ring[k], ring[(k + 1) % sides]
        start = _quad(lines, [(x0, y + ay, z + az), (x1, y + ay, z + az), (x1, y + by, z + bz),
                              (x0, y + by, z + bz)], start)
    return start


def _member(lines, a, b, half, start):
    """두 점 a→b 를 잇는 각재 (단면 half×2 정사각형, xy 평면 안의 부재)"""
    (ax, ay, az), (bx, by, bz) = a, b
    dx, dy = bx - ax, by - ay
    n = math.hypot(dx, dy) or 1.0
    px, py = -dy / n * half, dx / n * half          # 부재에 수직(xy 평면)
    corners = [(px, py, half), (-px, -py, half), (-px, -py, -half), (px, py, -half)]
    for k in range(4):
        (cx, cy, cz), (ex, ey, ez) = corners[k], corners[(k + 1) % 4]
        start = _quad(lines, [(ax + cx, ay + cy, az + cz), (bx + cx, by + cy, bz + cz),
                              (bx + ex, by + ey, bz + ez), (ax + ex, ay + ey, az + ez)], start)
    return start


def pipe_beam(length, settings):
    """강관빔: 1단 = 강관 하나, 2단 = 위·아래 강관 + 지그재그 사재(패널 1.2m, 기둥 중심에서 0.85m 부터).
    x 0 ~ 길이(기둥 중심 간), 아래 강관 밑면 높이 8.0m. 접속 클램프·처짐(캠버)은 그리지 않는다"""
    row = pipe_beam_row(length, settings['pipe_beam'])
    if row is None:
        return MeshResult(None, problems=[f'강관빔 {length:g}m: 빔 종별표(station.pipe_beam) 최대 '
                                          f'{settings["pipe_beam"][-1]["max_length"]:g}m 초과'])
    p = PIPE_BEAM
    r = row['diameter'] / 2
    lower = p['bottom'] + r
    inch = {0.2674: '10', 0.3185: '12', 0.3556: '14'}.get(round(row['diameter'], 4), f'Ø{row["diameter"] * 1000:g}')
    lines = [f';DeCATSBVE 강관빔 {length:g}m — P-{inch}\" {row["tiers"]}단 (원도 KR DR E-03090-06)']
    _header(lines, '강관')
    n = _pipe_x(lines, 0.0, length, lower, 0.0, r, p['sides'], 0)
    if row['tiers'] == 2:
        upper = lower + float(row['tier_spacing'])
        n = _pipe_x(lines, 0.0, length, upper, 0.0, r, p['sides'], n)
    lines += ['LoadTexture, Metal_Corrogated_Shiny.jpg,', 'SetColor, 255, 255, 255, 255,']
    if row['tiers'] == 2:
        _header(lines, '사재 2-L50×6')
        y_low, y_up = lower + r, upper - r         # 강관 표면 사이
        x, top, m = p['end'], False, 0
        points = []
        while x <= length - p['end'] + 1e-9:
            points.append((x, y_up if top else y_low))
            x += p['panel'] / 2
            top = not top
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            for z in (r * 0.6, -r * 0.6):          # 앞·뒤 한 쌍
                m = _member(lines, (x0, y0, z), (x1, y1, z), p['web'] / 2, m)
        lines += ['LoadTexture, Metal_Corrogated_Shiny.jpg,', 'SetColor, 255, 255, 255, 255,']
    return MeshResult(lines, ['Metal_Corrogated_Shiny.jpg'])


def beam_mesh(beam, settings=None):
    from core.station.portal_beam import beam_mesh as portal_mesh, is_portal
    if is_portal(beam.type):
        if settings is None:
            return MeshResult(None, problems=['포탈빔: 데이터셋 설정이 필요합니다'])
        return portal_mesh(beam, settings)
    if beam.type == '트러스빔':
        return truss_beam(beam.length)
    if beam.type == '트러스라멘빔':
        return truss_rahmen_beam(beam.length)
    if beam.type == '강관빔':
        if settings is None:
            return MeshResult(None, problems=['강관빔: 데이터셋 설정이 필요합니다'])
        return pipe_beam(beam.length, settings)
    return MeshResult(None, problems=[f'빔 형식 {beam.type} 은 메시를 만들 수 없음'])
