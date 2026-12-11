"""터널 인류 하수강 메시 생성 (150·250급 복선 터널 에어조인트 인류 — KR DR E-03210-22 터널용 스프링식 자동장력조정장치)

    python -m tools.make_tunnel_anchor_hanger            # assets/preview/전철전력/공통/하수강/터널인류하수강.csv

좌표 (BVE 오브젝트): x 선로 직각, y 높이(레일면 기준), z 선로 방향 — 전선(무효선)이 +z 쪽.
원점 = 장력장치(스프링식자동장력조절장치.csv) 원점 = 밸런서 인류용 금구가 하수강을 감싸는 자리 (같은 회전으로 놓는다).
- 하수강 H200×200×8, 길이 1150 (y 5.60 ~ 6.75 — 장력장치의 밸런서 인류 금구 높이 5.64 ~ 6.74 를 덮음)
- 상부 강판 PL30 550×550 (천장 앵커)
- 경사재 FB50×9: 하수강 뒤(전선 반대쪽) 811mm 천장 강판(350×350) → 하수강 뒷면 (천장에서 0.61m 아래)
- 장력장치 매달기: 장력장치 행거 고리(z 1.42, y 5.99) 위 천장 ㄱ형강 L75×75 450 + 턴버클 봉 M20
"""
import math
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'assets', 'preview', '전철전력', '공통', '하수강', '터널인류하수강.csv')

BOTTOM, TOP = 5.60, 6.75          # 하수강 아래·위 끝
PLATE = 0.03                      # 상부 강판 두께
CEILING = TOP + PLATE             # 천장면 (강판 윗면)
H, TW, TF = 0.2, 0.008, 0.012     # H200×200×8 (플랜지 두께 12)
BRACE_Z = -0.811                  # 경사재 천장 끝 (하수강 중심에서 선로 방향, 전선 반대쪽)
BRACE_DROP = 0.61                 # 경사재가 하수강에 닿는 높이 = 천장 − 0.61 (길이 1015, 수평 811)
HANG_Z, HANG_Y = 1.42, 5.99       # 장력장치 행거 고리
STEEL = (110, 110, 115)


def box(lo, hi):
    """축 정렬 직육면체 (lo, hi = (x, y, z))"""
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
         (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (3, 7, 6, 2), (0, 4, 7, 3), (1, 2, 6, 5)]
    return v, f


def bar(a, b, w, t):
    """a → b 사이 평강 (단면 w × t, 폭 방향 = x)"""
    ax, ay, az = a
    bx, by, bz = b
    dy, dz = by - ay, bz - az
    n = math.hypot(dy, dz)
    ny, nz = -dz / n * t / 2, dy / n * t / 2          # y-z 평면 안 두께 방향
    v = []
    for (py, pz) in ((ay, az), (by, bz)):
        for sx, s in ((-w / 2, -1), (w / 2, -1), (w / 2, 1), (-w / 2, 1)):
            v.append((ax + sx, py + s * ny, pz + s * nz))
    f = [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
    return v, f


def rod(a, b, r, n=8):
    """a → b 수직 봉 (반지름 r)"""
    ax, ay, az = a
    by = b[1]
    v = [(ax + r * math.cos(2 * math.pi * k / n), y, az + r * math.sin(2 * math.pi * k / n))
         for y in (ay, by) for k in range(n)]
    f = [tuple(range(n))[::-1], tuple(range(n, 2 * n))]
    f += [(k, (k + 1) % n, n + (k + 1) % n, n + k) for k in range(n)]
    return v, f


def parts():
    h = H / 2
    out = [
        # 하수강: 웨브(선로 방향) + 플랜지 2 (x = ±0.1)
        box((-TW / 2, BOTTOM, -h + TF), (TW / 2, TOP, h - TF)),
        box((-h, BOTTOM, -h), (h, TOP, -h + TF)),
        box((-h, BOTTOM, h - TF), (h, TOP, h)),
        # 상부 강판 550×550×30
        box((-0.275, TOP, -0.275), (0.275, CEILING, 0.275)),
        # 경사재 천장 강판 350×350 + 평강 FB50×9
        box((-0.175, TOP, BRACE_Z - 0.175), (0.175, CEILING, BRACE_Z + 0.175)),
        bar((0.0, TOP, BRACE_Z), (0.0, CEILING - BRACE_DROP, -h), 0.05, 0.009),
        # 장력장치 매달기: 천장 ㄱ형강 L75 450 + 턴버클 봉 M20
        box((-0.225, CEILING - 0.075, HANG_Z - 0.0375), (0.225, CEILING, HANG_Z + 0.0375)),
        rod((0.0, HANG_Y, HANG_Z), (0.0, CEILING - 0.075, HANG_Z), 0.01),
    ]
    return out


def write(path=OUT):
    lines = [';터널 인류 하수강 (150·250급 복선 터널 에어조인트 인류, KR DR E-03210-22) — DeCATSBVE',
             ';원점 = 장력장치 원점 (밸런서 인류 금구), 전선 +z. 생성: python -m tools.make_tunnel_anchor_hanger', '']
    for v, f in parts():
        lines.append('CreateMeshBuilder,')
        lines += [f'AddVertex, {x:.4f}, {y:.4f}, {z:.4f},' for x, y, z in v]
        lines += ['AddFace2, ' + ', '.join(str(i) for i in face) + ',' for face in f]
        lines.append('SetColor, {}, {}, {},'.format(*STEEL))
        lines.append('')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines))
    return path


if __name__ == '__main__':
    print(write())
