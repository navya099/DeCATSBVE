"""350급 평행틀 메시(고속철도/공통/평행틀-G3.0-1M·1.6M)를 상부·하부 메시로 나눈다 (사용자 결정 2026-12)

한 몸 평행틀은 상·하부 귀 간격이 고정(1M 2.1125, 1.6M 2.0125)이라 계산 고리 간격(2.26~2.66)과 맞출 수 없다.
상부·하부를 따로 두면 각각 계산 상부·하부 고리에 놓을 수 있다 (core/parts/cantilever350_poles.place_frames).
메시 원점: x·z 는 원본 그대로(기둥 축 기준), y 는 귀(브래킷 고리 핀 구멍) 중심이 0 이 되게 옮긴다.
    귀 중심 (메시 측정): 상부 (0.371, 7.325, ±z), 하부 1M (0.375, 5.2125, ±0.5), 1.6M (0.375, 5.3125, ±0.8)
G3.0 과 G3.5 메시는 같은 파일이라 한 벌만 만든다.

    python -m tools.split_spreader350 [메시 폴더]     (기본 assets/preview/전철전력/고속철도/공통)
"""
import os
import sys

SPLIT_Y = 6.3                   # 상부(7.25~7.40) · 하부(5.04~5.37) 사이
EAR_Y = {'1M': {'상부': 7.325, '하부': 5.2125}, '1.6M': {'상부': 7.325, '하부': 5.3125}}
OUT_NAMES = {('1M', '상부'): '평행틀상부-1M', ('1M', '하부'): '평행틀하부-1M',
             ('1.6M', '상부'): '평행틀상부-1.6M', ('1.6M', '하부'): '평행틀하부-1.6M'}


def _num(v):
    v = round(float(v), 6)
    return f'{v:g}'


def parse(path):
    """[{'header': [명령 줄], 'vertices': [(x, y, z, 법선…)], 'faces': [[i…]], 'tex': {i: (u, v)}, 'tail': [줄]}]"""
    builders, cur = [], None
    with open(path, encoding='utf-8-sig') as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith(';'):
                continue
            parts = [p.strip() for p in line.split(',')]
            cmd = parts[0].lower()
            if cmd == 'createmeshbuilder':
                cur = {'vertices': [], 'faces': [], 'tex': {}, 'tail': []}
                builders.append(cur)
            elif cmd == 'addvertex':
                cur['vertices'].append([float(p) for p in parts[1:] if p != ''])
            elif cmd in ('addface', 'addface2'):
                cur['faces'].append((parts[0], [int(p) for p in parts[1:] if p != '']))
            elif cmd == 'settexturecoordinates':
                i, u, v = int(parts[1]), float(parts[2]), float(parts[3])
                cur['tex'][i] = (u, v)
            else:
                cur['tail'].append(line.rstrip(','))
    return builders


def split(builders, upper, shift):
    """upper=True 면 y > SPLIT_Y 인 면만, y 를 shift 만큼 옮김"""
    out = []
    for b in builders:
        keep = [i for i, v in enumerate(b['vertices']) if (v[1] > SPLIT_Y) == upper]
        remap = {old: new for new, old in enumerate(keep)}
        faces = [(cmd, [remap[i] for i in idx]) for cmd, idx in b['faces'] if all(i in remap for i in idx)]
        if not faces:
            continue
        verts = []
        for i in keep:
            v = list(b['vertices'][i])
            v[1] += shift
            verts.append(v)
        out.append({'vertices': verts, 'faces': faces,
                    'tex': {remap[i]: uv for i, uv in b['tex'].items() if i in remap}, 'tail': b['tail']})
    return out


def write(builders, path, title):
    lines = [f';{title} — DeCATSBVE tools/split_spreader350.py (원본 고속철도/공통/평행틀, 귀 중심 y = 0)']
    for b in builders:
        lines.append('CreateMeshBuilder,')
        lines += ['AddVertex, ' + ', '.join(_num(c) for c in v) + ',' for v in b['vertices']]
        lines += [f'{cmd}, ' + ', '.join(str(i) for i in idx) + ',' for cmd, idx in b['faces']]
        lines += [line + ',' for line in b['tail']]
        lines += [f'SetTextureCoordinates, {i}, {_num(u)}, {_num(v)},' for i, (u, v) in sorted(b['tex'].items())]
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


def main(folder):
    for length in ('1M', '1.6M'):
        builders = parse(os.path.join(folder, f'평행틀-G3.0-{length}.csv'))
        for part, upper in (('상부', True), ('하부', False)):
            name = OUT_NAMES[(length, part)]
            write(split(builders, upper, -EAR_Y[length][part]), os.path.join(folder, name + '.csv'), name)
            print(name)


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join('assets', 'preview', '전철전력', '고속철도', '공통'))
