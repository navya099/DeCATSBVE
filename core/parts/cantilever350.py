"""350급 고속철도 가동브래킷 기하 계산 (코어, GUI 없이 동작)

test 저장소 `스크립트/철도/고속철도가동브래킷피팅계산도구.py` 를 옮긴 것 (단위 m). 고속철도 가동브래킷은 편위·가고·
전주 위치마다 경사·상부·수평파이프를 절단 가공하므로, 전주마다 이 식으로 고리(피팅)·파이프 끝점·길이를 구한다.
BVE 출력은 이 제원으로 만든 파이프 메시를 쓴다 (core/parts/cantilever350_mesh.py — 사용자 결정 2026-12, 표준
라이브러리 브래킷 대신). 고리 좌표(평행틀이 따를 자리)·물량(파이프 길이)·도면에도 쓴다.

좌표: x = 궤도중심 기준 (전주 쪽 −), y = 레일면 기준 높이.
    전주면 x = −g (건식게이지 g = 전주면 ~ 궤도중심)
    하부 피팅(hinge_lower) = (−g + 전주면~피팅, 전차선높이 + m)     m = 표준조립도 A04B01 (아래 fitting_m)
    하부 고정금구(밴드)   = 하부 피팅 − f   (스크립트 '브래킷 높이' 4970 = 5080 + 0 − 110)
    상부 피팅(hinge_upper) = 하부 피팅 + (0, 브래킷 간격 h)  — 전주 길이를 알면 구멍 B (select_mast):
                              토공 천공형별 H 전주 상단 − 2.0 / S 상단 − 0.2, 교량 H 는 B 구멍 묶음 (밑동 + 7.20 ± 0.15)
    전차선 = (편위, 전차선높이), 조가선 = (편위, 전차선높이 + 가고)
기둥 전주면: face_gauge / solve_for (카탈로그 기둥 face 포트, KRS PW 1802 H형강 H/2).
상수(전주면~피팅 0.2, f 0.11, h 1.8, 밴드간격 1.91, 수평파이프 0.6)는 데이터셋 bracket.cantilever.

에어조인트·에어섹션 (solve_section): 평행틀(A04C06·A04C07, A04C13·A04C14)에 브래킷 2개 — 고리 높이는 같고
선로 방향으로 ±평행틀 간격/2. 전주면 ~ 고리는 일반 브래킷과 같은 하나의 값(데이터셋 mast_to_fitting, 표준 0.2 —
사용자 결정: 고리 거리는 종류에 상관없이 통일, 부속이 모두 따른다). 브래킷마다 가고가 다르다 (조립도 A04B01 8-5·8-6, De-CAT350 교재 80쪽):
    중간주: 작용 브래킷 가고 1.40 · F형(비작용) 조가선 1.80 / 전차선 + 들림(데이터셋 F형 y, 수평파이프에 바로 — 8-5 '11')
    중앙주: 중간1 (시작 쪽 무효선이 이어지는 계통) 조가선 2.00 · 중간2 1.30, 전차선은 둘 다 기준 높이
가고는 기준 전차선(데이터셋 CW) 위 조가선 높이.
"""
import math
from dataclasses import dataclass, field

PIPE_GAP = 0.05          # 경사파이프 끝 ~ 상부파이프 끝, 보조파이프 이격 (스크립트 50mm)
ARM_GAP = 0.055          # 경사파이프 축 ~ 수평파이프 시작 (55mm)
SLOPE_LIFT = 0.07        # 경사파이프 끝이 조가선보다 높은 양 (스크립트 vertical = e + f − 110 + 70 = 피팅이 전차선 높이일 때)
SLOPE_DROP = 0.11        # 경사파이프 축 오프셋 (110mm)
ARM_END = {'I': -0.325, 'O': 1.375}  # 수평파이프 끝 = 편위 + (O: 곡선당김금구 1200 + 100 + 캡 75, I: 곡선당김금구 −500 + 100
                                     # + 캡 75 = 수직 보조파이프(−400) 너머 — 스크립트 I 는 −500 에서 끝나 보조파이프에 안 닿음)
RIGID_BACK = 0.4         # O(압축): 보조파이프 시작 = 경사파이프 끝에서 400mm 뒤 (A04B01 400*)
RIGID_ARM = 0.5          # O(압축): 보조파이프 끝 = 수평파이프 끝에서 500mm 안 (A04B01 400* + 100~)
RIGID_I = 0.4            # I(인장): 보조파이프 = 수평파이프에서 경사파이프까지 수직, 전차선(편위)에서 400mm 전주 쪽 (A04B01 400*)
STEADY_HEIGHT = 0.22     # 곡선당김금구 고리 = 전차선 + 220 (A04B01, 메시 5.30) — 곡선당김금구용 수직파이프 아래 끝
STEADY_AT = {'I': -0.5, 'O': 1.2}   # 수평파이프 위 곡선당김금구용 수직파이프 자리 = 편위 + (A04B01 500 / 1200)
LIFT_CLAMP = 0.175      # 들린 전차선을 수평파이프에 바로 걸 때 수평파이프 끝 = 편위 + 100 + 캡 75
DROP_TOP = 0.55          # 수평파이프 없는 I(터널 인장형): 수직파이프 자리 = 경사파이프 축이 전차선 + 550 인 곳 (메시 2cm 안)
M_LIMIT = 2.8            # A04B01: X1(피팅 ~ 궤도중심) ≤ 2800 이면 m = 0, 넘으면 m = 110
M_RISE = 0.11


def fitting_m(x1):
    """전차선 ~ 하부 피팅 높이 m (표준조립도 A04B01 'LOCATION NOMINAL': 2100 ≤ X1 ≤ 2800 → 0, X1 > 2800 → 110).
    2100 미만은 도면에 없어 0"""
    return M_RISE if x1 > M_LIMIT + 1e-9 else 0.0


@dataclass
class Cantilever:
    hinge_lower: tuple
    hinge_upper: tuple
    band_lower: float       # 하부 고정금구(밴드) 높이 = 하부 피팅 − f
    band_upper: float       # 상부 밴드 높이 = 상부 피팅 + (밴드간격 − 간격 − f) (기본 상수로 상부 피팅 높이)
    m: float
    slope: tuple            # 경사파이프 (시작, 끝)
    top: tuple              # 상부파이프
    arm: tuple              # 수평파이프 (수평파이프 없는 I 형이면 None)
    rigid: tuple            # 보조파이프 (수평파이프 없는 I 형이면 None)
    strut: tuple            # 사각파이프
    theta: float            # 경사파이프 각도 (rad)
    cw: tuple
    mw: tuple
    steady: tuple = None    # 곡선당김금구 고리 (곡선당김금구용 수직파이프 아래 끝)
    mast: tuple = None      # (표시, 길이, 상단 높이) — 전주 길이를 골랐을 때 (select_mast)
    drop: tuple = None      # 곡선당김금구용 수직파이프 (수평파이프 — 터널 인장형은 경사파이프 — 에서 고리까지)
    section: str = None     # H형강 단면 이름 (크기 규칙 mast_section 이 고른 것, 카탈로그 기둥 이름 형식)
    gauge: float = None     # 계산에 쓴 전주면 ~ 궤도중심 g
    warnings: list = field(default_factory=list)   # 사양과 맞지 않는 점 (전주 길이 없음, 교량 B 구멍 여유 부족 …)

    def lengths(self):
        """{파이프: 길이(m)} — 물량용"""
        return {name: math.dist(*getattr(self, name)) for name in ('slope', 'top', 'arm', 'rigid', 'strut', 'drop')
                if getattr(self, name) is not None}


def _at(p, length, angle):
    return p[0] + length * math.cos(angle), p[1] + length * math.sin(angle)


def _strut(slope, top, theta):
    """사각파이프: 경사파이프 중점에서 법선 방향, 상부파이프를 0.05 내린 선과 만나는 점 ~ 중점 + 0.05"""
    (sx0, sy0), (sx1, sy1) = slope
    (tx0, ty0), (tx1, ty1) = top
    xm, ym = (sx0 + sx1) / 2, (sy0 + sy1) / 2
    a1, b1 = math.cos(theta + math.pi / 2), math.sin(theta + math.pi / 2)
    vx, vy = tx1 - tx0, ty1 - ty0
    n = math.hypot(vx, vy)
    nx, ny = -vy / n, vx / n
    ox, oy = tx0 - PIPE_GAP * nx, ty0 - PIPE_GAP * ny
    t = ((ox - xm) * vy - (oy - ym) * vx) / (a1 * vy - b1 * vx)
    return (xm + t * a1, ym + t * b1), _at((xm, ym), PIPE_GAP, theta + math.pi / 2)


def solve(gauge, stagger, cw_height, system_height, bracket_type, settings, lift=0.0, upper_y=None):
    """전주 하나의 가동브래킷 기하. gauge = 전주면 ~ 궤도중심 (m, 양수), stagger = 편위 (전주 쪽 −),
    bracket_type 'I' / 'O', settings = DatasetGetter.get_cantilever_settings(구조물)
    (settings['i_arm'] 이 False 면 I 형은 수평·보조파이프 없이 곡선당김금구를 경사파이프에 — 터널).
    cw_height = 기준 전차선 높이 (고리 높이의 기준), system_height = 기준 전차선 ~ 조가선.
    lift > 0 이면 비작용 전차선을 그만큼 들어 수평파이프에 바로 건다 (A04B01 8-5: 수평파이프 = 기준 + 들림,
    곡선당김금구 없음). upper_y 를 주면 상부 피팅 높이 (전주 상단 − 2.0, select_mast) — 없으면 하부 + 간격"""
    f = settings['fitting_rise']
    mast_gap = settings['mast_to_fitting']
    m = fitting_m(gauge - mast_gap)
    vertical = system_height - m + SLOPE_LIFT       # 하부 피팅 ~ 조가선 + 0.07 (m = 0 이면 스크립트 식과 같음)
    horizontal = gauge - mast_gap + stagger
    slope_l = math.sqrt(horizontal ** 2 + vertical ** 2 - SLOPE_DROP ** 2)
    theta = math.atan(vertical / horizontal) + math.atan(SLOPE_DROP / slope_l)

    lower = (-gauge + mast_gap, cw_height + m)
    upper = (lower[0], lower[1] + settings['spacing'] if upper_y is None else upper_y)
    slope_end = _at(lower, slope_l, theta)
    top_end = _at(slope_end, PIPE_GAP, theta + math.pi / 2)

    arm_y = cw_height + (lift if lift > 0 else settings['arm_height'])
    d = (arm_y - lower[1] - ARM_GAP * math.sin(theta - math.pi / 2)) / math.sin(theta)
    arm_start = _at(_at(lower, d, theta), ARM_GAP, theta - math.pi / 2)
    arm_end = (stagger + (LIFT_CLAMP if lift > 0 else ARM_END[bracket_type]), arm_start[1])

    steady_y = cw_height + lift + STEADY_HEIGHT
    slope, top = (lower, slope_end), (upper, top_end)
    strut = _strut(slope, top, theta)
    if bracket_type == 'I' and not settings.get('i_arm', True):
        # 터널 인장형 (De-CAT350 교재 '터널구간(형태2)', 터널-I 메시): 수평·보조·지지(사각)파이프 없이
        # 경사파이프에서 곡선당김금구용 수직파이프를 내린다
        x = lower[0] + (cw_height + lift + DROP_TOP - lower[1]) / math.tan(theta)
        edge = _at(lower, PIPE_GAP, theta - math.pi / 2)            # 경사파이프 아래 면 (축에서 0.05)
        arm = rigid = strut = None
        drop = ((x, edge[1] + (x - edge[0]) * math.tan(theta)), (x, steady_y))
    else:
        if bracket_type == 'I':
            # 스크립트는 I 에도 O(압축) 식(경사 대각선)을 써서 조립도와 다름 — A04B01 인장 조립은 수직 보조파이프
            x = stagger - RIGID_I
            edge = _at(lower, PIPE_GAP, theta - math.pi / 2)
            rigid = ((x, edge[1] + (x - edge[0]) * math.tan(theta)), (x, arm_end[1] + PIPE_GAP))
        else:
            rigid = (_at(_at(slope_end, RIGID_BACK, theta + math.pi), PIPE_GAP, theta - math.pi / 2),
                     (arm_end[0] - RIGID_ARM, arm_end[1] + PIPE_GAP))
        arm = (arm_start, arm_end)
        x = stagger + STEADY_AT[bracket_type]
        drop = None if lift > 0 else ((x, arm_start[1]), (x, steady_y))

    band = lower[1] - f
    band_up = upper[1] + settings['band_spacing'] - settings['spacing'] - f
    return Cantilever(hinge_lower=lower, hinge_upper=upper, band_lower=band, band_upper=band_up,
                      m=m, slope=slope, top=top, arm=arm, rigid=rigid, strut=strut, theta=theta,
                      cw=(stagger, cw_height + lift), mw=(stagger, cw_height + system_height),
                      steady=drop[1] if drop else None, drop=drop)


def face_gauge(gauge, mast_spec):
    """건식게이지 g (전주면 ~ 궤도중심) = 데이터셋 게이지(전주 중심) − 기둥 'face' 포트 x (H형강 H/2, 터널 하수강 면).
    기둥이 카탈로그에 없거나 face 가 없으면 None"""
    if mast_spec is None or not mast_spec.has('face'):
        return None
    return abs(float(gauge)) - abs(mast_spec.port('face')[0])


def top_to_upper(table, settings):
    """전주 상단 ~ 상부 고리(구멍 B) — 천공형별 (KRS PW 1802 부도 3·4): H(급전선 선로 내측) 2.0, S(외측) 0.2"""
    return settings['top_to_upper_s'] if table.get('drilling') == 'S' else settings['top_to_upper']


def select_mast(foot, lengths, mw_height, settings, top_gap=None):
    """전주 길이 선택 (조립도 A10A04 길이표 역산): 상부 고리(전주 상단 − top_gap, 구멍 B) ≥ 조가선 + upper_clearance
    인 가장 짧은 전주. foot = RL 기준 전주 밑동, lengths = {표시: 길이}, mw_height = 그 전주에서 가장 높은 조가선,
    top_gap = 전주 상단 ~ 상부 고리 (없으면 settings top_to_upper — 천공형별 H).
    반환 (표시, 길이, 상단 높이). 표에 맞는 길이가 없으면 None"""
    gap = settings['top_to_upper'] if top_gap is None else top_gap
    need = mw_height + settings['upper_clearance'] + gap
    fits = sorted((length, mark) for mark, length in lengths.items() if foot + length >= need - 1e-9)
    if not fits:
        return None
    length, mark = fits[0]
    return mark, length, round(foot + length, 6)


def hole_group_upper(foot, top, top_gap, group, need):
    """교량 H형강주 B 구멍 묶음 (KRS PW 1802 부도 12~14): 가운데 = min(밑동 + base, 상단 − top_gap) — 표의 A1 이
    EE 2.00, EF 이상은 길이 − 7.20 — 에서 rows 단을 pitch 간격으로. 가운데가 need(조가선 + 여유) 이상이면 가운데,
    아니면 need 이상인 가장 낮은 구멍, 그것도 없으면 가장 높은 구멍. 반환 (구멍 높이, 여유를 지켰는지)"""
    center = min(foot + group['base'], top - top_gap)
    holes = [round(center + (k - (group['rows'] - 1) / 2) * group['pitch'], 6) for k in range(group['rows'])]
    ok = [h for h in holes if h >= max(need, center) - 1e-9]
    return (ok[0], True) if ok else (holes[-1], False)


def _mast_upper(dataset, structure, mw_height, settings):
    """(전주 선택, 상부 고리 높이, 경고 목록) — 길이표가 없으면 (None, None, []) → 상부 고리 = 하부 + 간격"""
    table = dataset.get_mast_lengths(structure)
    if not table:
        return None, None, []
    gap = top_to_upper(table, settings)
    mast = select_mast(table['foot'], table['lengths'], mw_height, settings, gap)
    if mast is None:
        return None, None, [f'{structure}: 조가선 {mw_height:.2f} 에 맞는 전주 길이가 길이표에 없습니다 '
                            f'(가장 긴 {max(table["lengths"].values()):.2f}) — 상부 고리를 하부 + 간격으로 계산']
    group = table.get('hole_group')
    if group is None or table.get('drilling') == 'S':
        return mast, mast[2] - gap, []
    need = mw_height + settings['upper_clearance']
    upper, ok = hole_group_upper(table['foot'], mast[2], gap, group, need)
    warn = [] if ok else [f'{structure} 전주 {mast[0]} {mast[1]:.2f}: B 구멍 최고 {upper:.2f} 가 조가선 + 여유 '
                          f'{need:.2f} 보다 낮습니다 ({need - upper:.2f} 부족, KRS PW 1802 교량 B 구멍 묶음)']
    return mast, upper, warn


def mast_section(dataset, structure, library_name, mast):
    """H형강 크기 규칙 (KRS PW 1802 부도 1·5 크기별 길이 범위, 사용자 결정 2026-12 '기본 유지, 넘으면 올림'):
    배치된 기둥(라이브러리 이름)의 크기부터 데이터셋 mast.parametric.size.<구조물> 순서대로, 고른 길이가 범위에 드는 첫
    크기. 규칙이 없거나 기둥이 표에 없으면 기둥 그대로. 반환 (단면 이름, [H, B, t1, t2] | None, 경고 목록)"""
    try:
        settings = dataset.get_mast_parametric()
    except (AttributeError, ValueError):
        return library_name, None, []
    ranges = settings['size'].get(structure) or {}
    names = list(ranges)
    if mast is None or library_name not in names:
        return library_name, settings['sections'].get(library_name), []
    length = mast[1]
    for name in names[names.index(library_name):]:
        low, high = ranges[name]
        if low - 1e-9 <= length <= high + 1e-9:
            return name, settings['sections'][name], []
    return library_name, settings['sections'].get(library_name), [
        f'{structure} 전주 {mast[0]} {length:.2f}: H형강 크기별 길이 범위(mast.parametric.size)에 맞는 크기가 없어 '
        f'{library_name} 그대로']


def _sized(dataset, structure, library_name, mast, full_gauge, g):
    """크기 규칙으로 바뀐 단면의 전주면 g = 게이지 − H/2 (크기가 그대로면 카탈로그 g). 반환 (단면, g, 경고)"""
    section, dims, warnings = mast_section(dataset, structure, library_name, mast)
    if section != library_name and dims is not None:
        g = abs(float(full_gauge)) - dims[0] / 2
    return section, g, warnings


def solve_for(dataset, idxlib, catalog, structure, mast_index, stagger, bracket_type, gauge=None):
    """데이터셋(DatasetGetter)·카탈로그로 구조물·기둥의 가동브래킷 기하. 기둥 전주면을 모르면 None.
    gauge = 궤도중심 ~ 전주 중심 (없으면 데이터셋 구조물 게이지).
    전주 길이표(mast.length)가 있으면 전주를 골라 상부 고리 = 구멍 B (_mast_upper). 사양과 맞지 않으면 c.warnings"""
    from core.parts.assemble import _name
    full = dataset.get_pole_gauge(structure) if gauge is None else gauge
    library = _name(idxlib, mast_index)
    g = face_gauge(full, catalog.get(library))
    if g is None:
        return None
    settings = dataset.get_cantilever_settings(structure)
    cw, e = float(dataset.get_contact_wire_height(structure)), float(dataset.get_system_height(structure))
    mast, upper_y, warnings = _mast_upper(dataset, structure, cw + e, settings)
    section, g, more = _sized(dataset, structure, library, mast, full, g)
    c = solve(g, stagger, cw, e, bracket_type, settings, upper_y=upper_y)
    c.mast, c.warnings, c.section, c.gauge = mast, warnings + more, section, g
    return c


# 에어조인트·에어섹션 전주 구성 (core/airjoint/aj_bracket_adder.py, core/airsection/as_bracket_adder.py 와 같은 짝):
# (전주, [(오프셋 이름, 브래킷 형식, 역할)]) — 역할 'f' = 비작용(들림), 'run' = 작용, 'high'/'low' = 중앙주 위·아래 조가선
SECTION_POLES = {
    'airjoint': (('중간주_시점', (('F형_시점', 'I', 'f'), ('AJ형_시점', 'I', 'run'))),
                 ('중앙주', (('AJ형_중간1', 'I', 'high'), ('AJ형_중간2', 'O', 'low'))),
                 ('중간주_끝', (('AJ형_끝', 'O', 'run'), ('F형_끝', 'O', 'f')))),
    'airsection': (('중간주_시점', (('F형_시점', 'O', 'f'), ('AS형_시점', 'I', 'run'))),
                   ('중앙주', (('AS형_중간1', 'O', 'high'), ('AS형_중간2', 'I', 'low'))),
                   ('중간주_끝', (('AS형_끝', 'I', 'run'), ('F형_끝', 'O', 'f')))),
}


@dataclass
class PairedCantilever:
    name: str               # 데이터셋 오프셋 이름 (F형_시점, AJ형_중간1 …)
    bracket_type: str       # 'I' / 'O'
    role: str               # 'f' / 'run' / 'high' / 'low'
    z: float                # 선로 방향 위치 (평행틀 지지축 기준, ±간격/2)
    cantilever: Cantilever
    bracket: object = None  # 배치된 BracketDATA (cantilever350_poles.solve_pole 이 짝지음)


def solve_section(dataset, idxlib, catalog, structure, mast_index, kind):
    """에어조인트(kind 'airjoint')·에어섹션('airsection') 평행 개소 전주별 브래킷 2개의 기하.
    반환 {전주: [PairedCantilever, PairedCantilever]}, 기둥 전주면을 모르면 None.
    편위·들림은 데이터셋 airjoint/airsection.offset (x, y), 가고·평행틀 간격은 bracket.cantilever"""
    out = {}
    for pole, _ in SECTION_POLES[kind]:
        items = solve_section_pole(dataset, idxlib, catalog, structure, mast_index, kind, pole)
        if items is None:
            return None
        out[pole] = items
    return out


def solve_section_pole(dataset, idxlib, catalog, structure, mast_index, kind, pole, names=None, gauge=None):
    """평행 개소 전주 하나(pole = SECTION_POLES 의 '중간주_시점'·'중앙주'·'중간주_끝')의 브래킷 기하 [PairedCantilever].
    names = 이 기둥에 단 브래킷의 오프셋 이름들 (없으면 둘 다 — 복주는 기둥마다 하나라 z 0), gauge = 궤도중심 ~ 전주 중심.
    한 기둥의 브래킷은 고리를 같이 쓴다 — 더 높은 조가선으로 전주 길이 (A10A04 E 1.40/1.80/2.00). 기둥 전주면을 모르면 None"""
    from core.parts.assemble import _name
    full = dataset.get_pole_gauge(structure) if gauge is None else gauge
    library = _name(idxlib, mast_index)
    g = face_gauge(full, catalog.get(library))
    if g is None:
        return None
    settings = dataset.get_cantilever_settings(structure)
    cw = float(dataset.get_contact_wire_height(structure))
    heights = {'run': float(dataset.get_system_height(structure)), 'f': settings['f_messenger'],
               'high': settings['axis_messenger_high'], 'low': settings['axis_messenger_low']}
    brackets = section_brackets(dataset, structure, kind, pole, names)
    if not brackets:
        return []
    mast, upper_y, warnings = _mast_upper(dataset, structure, cw + max(heights[r] for _, _, r in brackets), settings)
    section, g, more = _sized(dataset, structure, library, mast, full, g)
    return section_items(dataset, structure, g, upper_y, kind, pole, brackets, mast, warnings + more, section)


def section_brackets(dataset, structure, kind, pole, names=None):
    """평행 개소 전주의 [(오프셋 이름, 브래킷 형식, 역할)] (names 가 있으면 그 이름만)"""
    return [b for b in dict(SECTION_POLES[kind])[pole] if names is None or b[0] in names]


def section_items(dataset, structure, g, upper_y, kind, pole, brackets, mast=None, warnings=(), section=None):
    """평행 개소 브래킷들의 기하 [PairedCantilever] — 지지면 g(궤도중심 ~ 전주면)·상부 고리 upper_y 가 정해졌을 때.
    전주(solve_section_pole)와 정거장 빔 지지 에어조인트(cantilever350_poles.solve_station_pole)가 같이 쓴다"""
    offset = dataset.get_airjoint_offset if kind == 'airjoint' else dataset.get_airsection_offset
    specs = []
    for name, bracket_type, role in brackets:
        value = offset(name)
        stagger = abs(float(value.get('x', 0))) * (-1 if bracket_type == 'I' else 1)   # I 는 전주 쪽
        lift = abs(float(value.get('y', 0) or 0)) if role == 'f' else 0.0
        specs.append((name, bracket_type, role, stagger, lift))
    settings = dataset.get_cantilever_settings(structure)
    spread = settings['spreader_axis'] if kind == 'airsection' and pole == '중앙주' else settings['spreader']
    return pair_items(dataset, structure, g, upper_y, specs, mast, warnings, section, spread)


def role_heights(dataset, structure):
    """역할('run'·'f'·'high'·'low') → 기준 전차선 ~ 조가선 (가고)"""
    settings = dataset.get_cantilever_settings(structure)
    return {'run': float(dataset.get_system_height(structure)), 'f': settings['f_messenger'],
            'high': settings['axis_messenger_high'], 'low': settings['axis_messenger_low']}


def pair_items(dataset, structure, g, upper_y, specs, mast=None, warnings=(), section=None, spread=None):
    """한 지지점에 나란히 단 브래킷들의 기하 [PairedCantilever].
    specs = [(이름, 브래킷 형식 I/O, 역할, 편위(전주 쪽 −), 들림)], 둘이면 평행틀 간격(spread, 없으면 bracket.cantilever
    spreader)으로 z = ±간격/2. 평행 개소(section_items)와 건넘선 인류 C·B 전주(cantilever350_poles)가 같이 쓴다"""
    settings = dataset.get_cantilever_settings(structure)
    cw = float(dataset.get_contact_wire_height(structure))
    heights = role_heights(dataset, structure)
    spread = settings['spreader'] if spread is None else spread
    items = []
    for i, (name, bracket_type, role, stagger, lift) in enumerate(specs):
        c = solve(g, stagger, cw, heights[role], bracket_type, settings, lift=lift, upper_y=upper_y)
        c.mast, c.warnings, c.section, c.gauge = mast, list(warnings), section, g
        z = (i - 0.5) * spread if len(specs) == 2 else 0.0
        items.append(PairedCantilever(name, bracket_type, role, z, c))
    return items


def solve_pair_pole(dataset, idxlib, catalog, structure, mast_index, specs, gauge=None, spread=None):
    """기둥 하나에 단 브래킷들(specs — pair_items)의 기하. 전주 길이는 가장 높은 조가선으로 (solve_section_pole 과 같음).
    기둥 전주면을 모르면 None"""
    from core.parts.assemble import _name
    full = dataset.get_pole_gauge(structure) if gauge is None else gauge
    library = _name(idxlib, mast_index)
    g = face_gauge(full, catalog.get(library))
    if g is None:
        return None
    if not specs:
        return []
    settings = dataset.get_cantilever_settings(structure)
    cw = float(dataset.get_contact_wire_height(structure))
    heights = role_heights(dataset, structure)
    mast, upper_y, warnings = _mast_upper(dataset, structure, cw + max(heights[s[2]] for s in specs), settings)
    section, g, more = _sized(dataset, structure, library, mast, full, g)
    return pair_items(dataset, structure, g, upper_y, specs, mast, warnings + more, section, spread)
