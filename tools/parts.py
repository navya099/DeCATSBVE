"""부품 카탈로그 도구 (docs/port_assembly.md 6절) — 저장소 루트에서

    python -m tools.parts scan <오브젝트.csv>...        메시(변환 명령 적용)에서 포트 후보 (기둥 base, 기초 top …)
    python -m tools.parts check [--root assets/preview]  카탈로그 포트와 메시를 비교 (허용 2cm 넘으면 보고)

지금 검사하는 종류: mast (base = 메시 최저점), foundation (top = 메시 최고점), hanger (base·top = 메시 최저·최고점),
bracket (hinge_upper·hinge_lower = 그 자리에 핀 고리 정점이 있는지, 구간 포트 steady_arm = 양 끝에 지지관 정점이 있는지),
band (ear = 메시 x 최대), steady_arm (곡선당김금구 registration·clamp = 그 자리에 정점이 있는지),
spreader (평행틀 ear_* = 그 자리(x, y, z)에 귀판 정점이 있는지),
messenger_fitting (조가선 지지금구 pipe = 그 자리에 파이프 클램프 정점이 있는지), 구간 포트 messenger(상부 파이프) 양 끝.
"""
import math
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.parts.catalog import load_catalog  # noqa: E402
from core.parts.mesh import bounds, read_vertices  # noqa: E402

TOLERANCE = 0.02     # 닫힘 오차 허용값 (사용자 결정 2cm)
RULES = {
    'mast': {'base': lambda b: (0.0, b[1][0]), 'top': lambda b: (0.0, b[1][1])},
    'foundation': {'top': lambda b: (0.0, b[1][1])},
    'hanger': {'base': lambda b: (0.0, b[1][0]), 'bottom': lambda b: (0.0, b[1][0]), 'top': lambda b: (0.0, b[1][1])},
    'feeder_frame': {'beam': lambda b: (0.0, b[1][0])},
}
RING = 0.03          # 핀 고리 반지름 (CaKo250 브래킷 메시 0.022~0.025) — 포트(고리 중심)에서 가장 가까운 정점까지
NEAR = {'bracket': ('hinge_upper', 'hinge_lower', 'hanger_upper', 'hanger_lower'),       # 포트 자리에 정점이 있어야 하는 종류
        'steady_arm': ('registration', 'clamp'),
        'messenger_fitting': ('pipe',),
        'feeder': ('af',),
        'feeder_frame': ('af', 'af_left', 'af_right'),
        'tension': ('cw', 'mw', 'wire'),
        'spreader': ('ear_upper_front', 'ear_upper_rear', 'ear_lower_front', 'ear_lower_rear')}
SOLID = {'spreader', 'tension'}                           # 3차원 거리 (평행틀 귀판·장력장치 고리는 z 로 갈림)
EAR = {'band': 'ear'}                                     # x = 메시 x 최대


def nearest(vertices, port, solid=False):
    """선로 직각 평면(x, y)에서 포트와 가장 가까운 정점까지 거리 (solid: z 포함 3차원)"""
    px, py, pz = port[0], port[1], port[2] if solid and len(port) > 2 else 0.0
    if solid:
        return min(math.dist((v[0], v[1], v[2]), (px, py, pz)) for v in vertices)
    return min(math.hypot(v[0] - px, v[1] - py) for v in vertices)


def candidates(path, kind=None):
    """{포트: (x, y)} — 종류를 모르면 모든 규칙"""
    b = bounds(read_vertices(path))
    rules = RULES.get(kind) or {k: f for r in RULES.values() for k, f in r.items()}
    return {name: f(b) for name, f in rules.items()}, b


def check(root):
    """(어긋남 [(이름, 포트, 카탈로그 y, 메시 y, 확인됨)], 검사한 포트 수). 확인된 항목(checked)의 어긋남이 오류,
    확인 전 항목은 사람이 볼 목록 (메시 최저·최고점은 후보일 뿐 — 접합부와 다를 수 있음)"""
    catalog = load_catalog()
    problems, checked = [], 0
    for folder, _, files in os.walk(root):
        for f in files:
            if not f.lower().endswith('.csv'):
                continue
            name = os.path.splitext(f)[0]
            spec = catalog.get(name)
            if spec is None:
                continue
            path = os.path.join(folder, f)
            if spec.kind in NEAR:
                vertices = read_vertices(path)
                for port in NEAR[spec.kind]:
                    if not spec.has(port) or not vertices:
                        continue
                    checked += 1
                    gap = nearest(vertices, spec.port(port), spec.kind in SOLID)
                    if gap > float(spec.dims.get('ring', RING)) + TOLERANCE:     # 큰 고리(전주대용물 클램프)는 dims.ring
                        problems.append((name, port, 0.0, gap, spec.checked))
                for seg in spec.segments:                    # 구간 포트: 양 끝
                    ends = spec.segment(seg)
                    if not ends or not vertices:
                        continue
                    checked += 1
                    gap = max(nearest(vertices, end) for end in ends)
                    if gap > RING + TOLERANCE:
                        problems.append((name, f'{seg}(구간)', 0.0, gap, spec.checked))
                if spec.kind not in RULES:      # 둘 다 있는 종류(전주대용물: 현수점 + 바닥)는 아래 규칙도
                    continue
            if spec.kind in EAR and spec.has(EAR[spec.kind]):
                checked += 1
                want = spec.port(EAR[spec.kind])[0]
                got_x = bounds(read_vertices(path))[0][1]
                if abs(want - got_x) > TOLERANCE:
                    problems.append((name, EAR[spec.kind], want, got_x, spec.checked))
                continue
            if spec.kind not in RULES:
                continue
            got, _ = candidates(path, spec.kind)
            for port, (_, y) in got.items():
                if not spec.has(port):
                    continue
                checked += 1
                want = spec.port(port)[1]
                if abs(want - y) > TOLERANCE:
                    problems.append((name, port, want, y, spec.checked))
    return problems, checked


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('scan')
    s.add_argument('files', nargs='+')
    c = sub.add_parser('check')
    c.add_argument('--root', default='assets/preview')
    a = ap.parse_args(argv)
    if a.cmd == 'scan':
        for path in a.files:
            got, b = candidates(path)
            print(f'{os.path.basename(path)}: x{b[0]} y{b[1]} z{b[2]}')
            for port, (x, y) in got.items():
                print(f'    {port}: ({x:.3f}, {y:.3f})')
        return 0
    problems, checked = check(a.root)
    for name, port, want, y, confirmed in problems:
        tag = '어긋남' if confirmed else '확인 필요'
        if port.startswith('hinge') or port in ('registration', 'clamp') or port.endswith('(구간)'):
            print(f'[{tag}] {name}.{port}: 포트 자리에서 메시 정점까지 {y:.3f}m (고리 반지름 {RING:g} + 허용)')
        else:
            axis = 'x' if port == 'ear' else 'y'
            print(f'[{tag}] {name}.{port}: 카탈로그 {axis} {want:.3f} / 메시 {y:.3f} (Δ {y - want:+.3f})')
    errors = [p for p in problems if p[4]]
    print(f'포트 {checked}개 검사, 어긋남 {len(errors)}개, 확인 필요 {len(problems) - len(errors)}개 '
          f'(허용 {TOLERANCE * 100:g}cm)')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
