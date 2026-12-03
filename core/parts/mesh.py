"""BVE CSV 오브젝트 정점 읽기 — 파일 안 변환 명령(Translate·Rotate·Scale, …All)을 적용한 좌표
(포트 추출·점검용, docs/port_assembly.md 6·12절 — 원본을 CSV 명령으로 옮긴 원점이 포트에 반영되도록)"""
import math
import re

_NUM = r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?'


def _args(line):
    parts = [p.strip() for p in line.split(',')[1:]]
    out = []
    for p in parts:
        m = re.match(_NUM, p)
        out.append(float(m.group(0)) if m else 0.0)
    return out


def _rotate(v, axis, deg):
    x, y, z = v
    ax, ay, az = axis
    n = math.sqrt(ax * ax + ay * ay + az * az) or 1.0
    ax, ay, az = ax / n, ay / n, az / n
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    dot = ax * x + ay * y + az * z
    cx, cy, cz = ay * z - az * y, az * x - ax * z, ax * y - ay * x
    return (x * c + cx * s + ax * dot * (1 - c), y * c + cy * s + ay * dot * (1 - c), z * c + cz * s + az * dot * (1 - c))


def read_vertices(path):
    """정점 목록 [(x, y, z)] (변환 명령 적용)"""
    builders = []
    with open(path, encoding='utf-8-sig', errors='ignore') as f:
        for raw in f:
            line = raw.split(';', 1)[0].strip()
            if not line:
                continue
            cmd = line.split(',', 1)[0].strip().lower()
            a = _args(line)
            if cmd == 'createmeshbuilder':
                builders.append([])
            elif cmd in ('addvertex', 'vertex'):
                if not builders:
                    builders.append([])
                builders[-1].append(tuple((a + [0, 0, 0])[:3]))
            elif cmd in ('translate', 'translateall'):
                d = (a + [0, 0, 0])[:3]
                for b in (builders if cmd == 'translateall' else builders[-1:]):
                    b[:] = [(x + d[0], y + d[1], z + d[2]) for x, y, z in b]
            elif cmd in ('scale', 'scaleall'):
                s = (a + [1, 1, 1])[:3]
                for b in (builders if cmd == 'scaleall' else builders[-1:]):
                    b[:] = [(x * s[0], y * s[1], z * s[2]) for x, y, z in b]
            elif cmd in ('rotate', 'rotateall'):
                axis, deg = (a + [0, 0, 0, 0])[:3], (a + [0, 0, 0, 0])[3]
                for b in (builders if cmd == 'rotateall' else builders[-1:]):
                    b[:] = [_rotate(v, axis, deg) for v in b]
    return [v for b in builders for v in b]


def bounds(vertices):
    xs, ys, zs = zip(*vertices)
    return (min(xs), max(xs)), (min(ys), max(ys)), (min(zs), max(zs))
