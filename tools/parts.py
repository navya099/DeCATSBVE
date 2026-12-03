"""부품 카탈로그 도구 (docs/port_assembly.md 6절) — 저장소 루트에서

    python -m tools.parts scan <오브젝트.csv>...        메시(변환 명령 적용)에서 포트 후보 (기둥 base, 기초 top …)
    python -m tools.parts check [--root assets/preview]  카탈로그 포트와 메시를 비교 (허용 2cm 넘으면 보고)

지금 검사하는 종류: mast (base = 메시 최저점), foundation (top = 메시 최고점).
"""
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
}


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
            if spec is None or spec.kind not in RULES:
                continue
            got, _ = candidates(os.path.join(folder, f), spec.kind)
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
        print(f'[{tag}] {name}.{port}: 카탈로그 y {want:.3f} / 메시 {y:.3f} (Δ {y - want:+.3f})')
    errors = [p for p in problems if p[4]]
    print(f'포트 {checked}개 검사, 어긋남 {len(errors)}개, 확인 필요 {len(problems) - len(errors)}개 '
          f'(허용 {TOLERANCE * 100:g}cm)')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
