"""350급 가동브래킷 지지금구·가동고리 단순 메시 (코어, GUI 없이 동작)

기둥 플랜지 면 ~ 브래킷 고리 핀 사이를 잇는 금구. 350급 H형강주에는 밴드가 없고 이 금구를 볼트로 단다.
형상은 사용자가 준 3D 모델(고속전철용 금구, STEP)을 단순화 — 볼트·구멍·모따기·용접부는 뺐다:
    상부: 브래킷 지지금구 TF-3 (A04D19) + 상부가동고리 HT-3 (A04D20)
    하부: 브래킷 지지금구 BST-180 / BST-260 (A04D21) + 하부가동고리 HS-3 (A04D22)
설치면 ~ 수직핀 138, 수직핀 ~ 고리 핀 60(상부)·62(하부) → 198·200 = 계산의 전주면 ~ 고리 0.2 (mast_to_fitting).

상부는 판 가운데 = 고리 높이. 하부는 지지금구가 위로 경사져 판 가운데가 수직핀보다 110, 고리 핀보다 143 낮다
(= 구멍 간격 1910 − 143 = 고리 간격 1767, 조립도 A04B01 '1760').
하부 판 폭은 플랜지 폭으로 고른다: 볼트(긴 구멍)가 플랜지 바깥에 오는 가장 작은 것 (200 계열 BST-180, 250·300 BST-260).

좌표는 브래킷 메시와 같다: 고리 핀 기준 x = 궤도 쪽 +, y = 위, z = 선로 방향. 브래킷 메시 제원(BracketDATA.mesh)에
(이름, 전주면 x, 판 가운데 y, 고리 x, 고리 y) 한 줄로 들어가고 여기서 도형으로 바꾼다. 치수는 데이터셋 bracket.parametric.mount.
"""
import math

UPPER, LOWER = '지지금구상부', '지지금구하부'


def is_mount(name):
    return name == UPPER or name.startswith(LOWER)


def lower_width(flange, mount):
    """하부 지지금구 판 폭: 플랜지 폭 이상을 감당하는 가장 작은 것 (모두 작으면 가장 큰 것)"""
    sizes = sorted(mount['lower_widths'], key=lambda s: s[0])
    return next((width for limit, width in sizes if flange <= limit + 1e-9), sizes[-1][1])


def segments(gap, spacing, flange, settings):
    """전주면 ~ 고리 gap, 상·하부 고리 간격 spacing → 메시 제원 두 줄 (하부 고리 기준). 가동고리가 들어갈 틈이 없으면 ()"""
    mount = settings['mount']
    if flange is None or gap <= max(mount['upper_eye'], mount['lower_eye']) + mount['plate_thickness']:
        return ()
    gap, drop = round(gap, 6), mount['lower_rise'] + mount['lower_eye_rise']
    width = lower_width(flange, mount)
    return ((UPPER, -gap, round(spacing, 6), 0.0, round(spacing, 6)),
            (f'{LOWER}{width * 1000:g}', -gap, round(-drop, 6), 0.0, 0.0))


def _num(v):
    return f'{round(v, 6):g}'


def _solid(label, ring0, ring1, color):
    """꼭짓점 수가 같은 두 단면을 이은 입체 (옆면 + 양 끝)"""
    n = len(ring0)
    lines = [f'CreateMeshBuilder, ;{label}']
    lines += [f'AddVertex, {_num(x)}, {_num(y)}, {_num(z)},' for x, y, z in (*ring0, *ring1)]
    lines += [f'AddFace2, {k}, {(k + 1) % n}, {n + (k + 1) % n}, {n + k},' for k in range(n)]
    lines.append('AddFace2, ' + ', '.join(str(k) for k in range(n)) + ',')
    lines.append('AddFace2, ' + ', '.join(str(n + k) for k in range(n)) + ',')
    lines.append(f'SetColor, {color[0]}, {color[1]}, {color[2]}, 255,')
    return lines


def _side(label, points, z0, z1, color):
    """옆모습 (x, y) 다각형을 z0 ~ z1 로"""
    return _solid(label, [(x, y, z0) for x, y in points], [(x, y, z1) for x, y in points], color)


def _flat(label, points, y0, y1, color):
    """윗모습 (x, z) 다각형을 y0 ~ y1 로"""
    return _solid(label, [(x, y0, z) for x, z in points], [(x, y1, z) for x, z in points], color)


def _box(label, x0, x1, y0, y1, z0, z1, color):
    return _side(label, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, z1, color)


def _ear(x_pin, x_root, half, radius):
    """귀 윗모습 (x, z): 뿌리에서 핀까지, 끝은 둥글게"""
    arc = [(x_pin + radius * math.cos(a), radius * math.sin(a))
           for a in (-math.pi / 2, -math.pi / 4, 0, math.pi / 4, math.pi / 2)]
    return [(x_root, -half), *arc, (x_root, half)]


def _fork_and_barrel(x_pin, x_root, y, sides, color):
    """지지금구 포크 귀 둘 + 가동고리 통 (수직핀 축, 높이 가운데 y)"""
    lines = []
    for y0, y1 in ((y - 0.046, y - 0.036), (y + 0.036, y + 0.046)):
        lines += _flat('지지금구 귀', _ear(x_pin, x_root, 0.017, 0.017), y0, y1, color)
    ring = [(x_pin + 0.0157 * math.cos(2 * math.pi * k / sides), 0.0157 * math.sin(2 * math.pi * k / sides))
            for k in range(sides)]
    return lines + _flat('가동고리 통', ring, y - 0.035, y + 0.035, color)


def _swivel(profile, color):
    """가동고리 옆판 둘 — 장간애자 아이(두께 16)를 사이에 낀다"""
    return _side('가동고리 옆판', profile, 0.009, 0.0175, color) + _side('가동고리 옆판', profile, -0.0175, -0.009, color)


def _round_end(cx, cy, radius, start, end, steps=6):
    return [(cx + radius * math.cos(math.radians(start + (end - start) * k / steps)),
             cy + radius * math.sin(math.radians(start + (end - start) * k / steps))) for k in range(steps + 1)]


def _upper(face, eye_x, eye_y, settings):
    m, sides, color = settings['mount'], settings['sides'], settings['mount']['color']
    pin = eye_x - m['upper_eye']
    k = (pin - face) / m['pin']                       # 전주면 ~ 고리 거리가 표준(138)과 다르면 지지금구 다리를 늘린다
    plate, neck = face + m['plate_thickness'], face + 0.113 * k
    half, width = m['plate_height'] / 2, m['upper_width'] / 2
    lines = _box('지지금구 판', face, plate, eye_y - half, eye_y + half, -width, width, color)
    leg = [(plate, -0.042), (neck, -0.017), (neck, 0.017), (plate, 0.042)]
    for y0, y1 in ((-half + 0.002, -half + 0.009), (half - 0.009, half - 0.002)):
        lines += _flat('지지금구 다리', leg, eye_y + y0, eye_y + y1, color)
    lines += _box('지지금구 리브', plate, neck, eye_y - half + 0.009, eye_y + half - 0.009, -0.004, 0.004, color)
    lines += _box('지지금구 머리판', neck - 0.01, neck, eye_y - 0.046, eye_y + 0.046, -0.017, 0.017, color)
    lines += _fork_and_barrel(pin, neck, eye_y, sides, color)
    profile = [(pin + 0.008, eye_y + 0.035), (pin + 0.008, eye_y - 0.035), (pin + 0.014, eye_y - 0.035),
               *_round_end(eye_x, eye_y, 0.018, -70, 70), (pin + 0.014, eye_y + 0.035)]
    return lines + _swivel(profile, color)


def _lower(face, base_y, eye_x, eye_y, width, settings):
    m, sides, color = settings['mount'], settings['sides'], settings['mount']['color']
    pin, barrel_y = eye_x - m['lower_eye'], eye_y - m['lower_eye_rise']
    k = (pin - face) / m['pin']
    plate, neck = face + m['plate_thickness'], face + 0.113 * k
    half, w = m['plate_height'] / 2, width / 2
    outline = [(-w + 0.022, -0.025), (-half, -half), (half, -half), (w - 0.022, -0.025), (w, -0.01), (w, 0.01),
               (w - 0.022, 0.025), (half, half), (-half, half), (-w + 0.022, 0.025), (-w, 0.01), (-w, -0.01)]
    lines = _solid('지지금구 판', [(face, base_y + y, z) for z, y in outline],
                   [(plate, base_y + y, z) for z, y in outline], color)
    for a, b in ((-0.038, -0.036), (0.024, 0.024)):    # 경사 다리 둘: 판 쪽 (base + a) → 머리판 쪽 (barrel + b), 두께 12
        lines += _solid('지지금구 다리',
                        [(plate, base_y + a, -0.038), (plate, base_y + a + 0.012, -0.038),
                         (plate, base_y + a + 0.012, 0.038), (plate, base_y + a, 0.038)],
                        [(neck, barrel_y + b, -0.018), (neck, barrel_y + b + 0.012, -0.018),
                         (neck, barrel_y + b + 0.012, 0.018), (neck, barrel_y + b, 0.018)], color)
    lines += _side('지지금구 리브', [(plate, base_y - 0.034), (neck, barrel_y - 0.034), (neck, barrel_y + 0.034),
                               (plate, base_y + 0.034)], -0.0045, 0.0045, color)
    lines += _box('지지금구 머리판', neck - 0.01, neck, barrel_y - 0.046, barrel_y + 0.046, -0.018, 0.018, color)
    lines += _fork_and_barrel(pin, neck, barrel_y, sides, color)
    profile = [(pin + 0.008, barrel_y + 0.035), (pin + 0.008, barrel_y - 0.035), (pin + 0.015, barrel_y - 0.035),
               *_round_end(eye_x, eye_y, 0.0175, -45, 110), (pin + 0.016, barrel_y + 0.035)]
    return lines + _swivel(profile, color)


def mesh_lines(segment, settings):
    """메시 제원 한 줄 → BVE CSV 줄"""
    name, face, base_y, eye_x, eye_y = segment
    if name == UPPER:
        return _upper(face, eye_x, eye_y, settings)
    return _lower(face, base_y, eye_x, eye_y, float(name[len(LOWER):]) / 1000, settings)
