"""전선 기하 검증: 출력된 전선을 BVE 배치 방식으로 다시 놓았을 때 다음 지지점에 닿는지

BVE freeobj 배치 모델:
    - 트랙 위치 s 의 기준점 = 블록 시작점 + (s - 블록시작) × 블록 진행방향
      (블록 진행방향 = 이 블록 점 → 다음 블록 점, 레일 1 이상도 같은 방식)
    - x 오프셋은 진행방향의 우측(+)
    - yaw(+) 는 우회전
    - 상하(종단): 블록 프레임은 본선 구배 atan(Δz/블록) 만큼, 레일 1 이상은 여기에 레일 상대 높이 변화
      atan(Δy/블록) 만큼 더 기울어진다 (openBVE ApplyRouteData). pitch(+) 는 위로.
전선 시작점에서 yaw 방향으로 (시작점~끝 지지점 거리) 만큼 뻗은 끝점과, 다음 전주의 실제 지지점 사이의
횡방향 오차와 종단(높이) 오차를 계산한다. 상선은 rail_info.txt 의 실제 레일 좌표(BVE 계산값)를 기준으로 삼는다.

사용 예:
    python -m tools.verify out/double --coord D:/route/info/bve_coordinates.txt \
        --rail-info D:/route/info/rail_info.txt --sub-rail 1
"""
import argparse
import json
import math
import os
import sys

BLOCK = 25


class Line(list):
    """블록 시작점 평면 좌표 [(x, y)] + 첫 블록 측점 + 블록 높이 z (없으면 종단 검사 안 함).
    base: 레일 1 이상일 때 본선 Line (프레임 기울기 = 본선 구배 + 상대 높이 변화)"""

    def __init__(self, points, start=0.0, z=None, base=None):
        super().__init__(points)
        self.start = start
        self.z = z
        self.base = base


def load_main_line(path):
    """본선: bve_alignment.txt(측점 포함) 또는 bve_coordinates.txt(0m 부터)"""
    rows, zs, start = [], [], None
    with open(path, encoding='utf-8-sig') as f:
        for line in f:
            c = line.strip().split(',')
            if len(c) < 2:
                continue
            try:
                values = [float(v) for v in c[:3]]
            except ValueError:
                continue  # 머리글
            if len(c) >= 8:  # bve_alignment.txt: 측점,X,Y,Z,...
                start = values[0] if start is None else start
                rows.append((values[1], values[2]))
                zs.append(float(c[3]))
            else:            # bve_coordinates.txt: x, y, z
                rows.append((values[0], values[1]))
                zs.append(values[2])
    return Line(rows, start or 0.0, zs)


def load_rail_line(rail_info_path, rail_key, n_blocks, start=0.0, base=None):
    pts = {}
    with open(rail_info_path, encoding='utf-8') as f:
        for line in f:
            c = line.strip().split(',')
            if len(c) >= 5 and int(float(c[1])) == rail_key:
                pts[float(c[0])] = (float(c[2]), float(c[3]), float(c[4]))
    rows = [pts.get(start + i * float(BLOCK)) for i in range(n_blocks)]
    return Line([r[:2] if r else None for r in rows], start, [r[2] if r else None for r in rows], base)


def _block(line, s):
    s = s - getattr(line, 'start', 0.0)
    i = min(int(s // BLOCK), len(line) - 2)
    return i, s - i * BLOCK


def _height(line, s):
    """측점의 레일 높이 (블록 사이 선형 보간)"""
    i, t = _block(line, s)
    z1, z2 = line.z[i], line.z[i + 1]
    return z1 + (z2 - z1) * t / BLOCK


def _frame_pitch(line, s):
    """측점이 속한 블록의 오브젝트 상하 기울기 (rad)"""
    i, _ = _block(line, s)
    base = line.base
    if base is None:
        return math.atan((line.z[i + 1] - line.z[i]) / BLOCK)
    main = math.atan((base.z[i + 1] - base.z[i]) / BLOCK)
    rel = (line.z[i + 1] - base.z[i + 1]) - (line.z[i] - base.z[i])
    return main + math.atan(rel / BLOCK)


def has_heights(line):
    return line.z is not None and (line.base is None or line.base.z is not None)


def _frame(line, s):
    s = s - getattr(line, 'start', 0.0)
    i = min(int(s // BLOCK), len(line) - 2)
    (x1, y1), (x2, y2) = line[i], line[i + 1]
    th = math.atan2(y2 - y1, x2 - x1)
    t = s - i * BLOCK
    return (x1 + t * math.cos(th), y1 + t * math.sin(th)), th


def _world(line, s, x):
    (px, py), th = _frame(line, s)
    return (px + x * math.sin(th), py - x * math.cos(th)), th


def wire_errors(rows, line, vertical=False):
    """[(오차 m, row), ...] 오차 큰 순. vertical 이면 종단(높이) 오차, 아니면 횡방향 오차"""
    res = []
    for w in rows:
        if w['next_pos'] is None or w['station'] is not None:
            continue  # 별도 측점에 놓이는 장력장치 등은 제외
        a, th = _world(line, w['pos'], w['start'][0])
        b, _ = _world(line, w['next_pos'], w['end'][0])
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        if vertical:
            z_end = _height(line, w['pos']) + w['start'][1] + length * math.tan(
                _frame_pitch(line, w['pos']) + math.radians(w['pitch']))
            e = abs(z_end - (_height(line, w['next_pos']) + w['end'][1]))
        else:
            d = th - math.radians(w['yaw'])
            e = math.hypot(a[0] + length * math.cos(d) - b[0], a[1] + length * math.sin(d) - b[1])
        res.append((e, w))
    res.sort(key=lambda r: -r[0])
    return res


def _summary(errs, prefix=''):
    values = [e for e, _ in errs]
    return {
        f'{prefix}mean_cm': sum(values) / len(values) * 100 if values else 0.0,
        f'{prefix}max_cm': values[0] * 100 if values else 0.0,
        f'{prefix}worst': [{'error_cm': e * 100, 'pos': w['pos'], 'label': w['label'], 'radius': w['radius']}
                           for e, w in errs[:5]],
    }


def verify(out_dir, coord_path, rail_info_path=None, sub_rail=None):
    """트랙별 {'wires', 'mean_cm', 'max_cm', 'worst', 'v_mean_cm', 'v_max_cm', 'v_worst'} (상선·railN 은 rail_info 있을 때만).
    v_* 는 종단(높이) 오차 — 선형 파일에 높이가 있을 때만"""
    with open(os.path.join(out_dir, 'wires.json'), encoding='utf-8') as f:
        data = json.load(f)
    main_line = load_main_line(coord_path)
    result = {}
    for track, rows in data.items():
        if track == 'main':
            line = main_line
        else:
            # 상선 = sub_rail, 정거장 다선 선로 railN = 레일 N (예전에는 모두 상선 레일과 비교했음)
            key = sub_rail if track == 'sub' else (int(track[4:]) if track.startswith('rail') and track[4:].isdigit()
                                                   else None)
            if not rail_info_path or key is None:
                continue  # 기준 좌표 없음
            line = load_rail_line(rail_info_path, key, len(main_line), main_line.start, base=main_line)
        errs = wire_errors(rows, line)
        result[track] = {'wires': len(errs), **_summary(errs)}
        if has_heights(line):
            result[track].update(_summary(wire_errors(rows, line, vertical=True), 'v_'))
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description='DeCATSBVE 전선 기하 검증')
    ap.add_argument('out_dir', help='tools.headless 출력 폴더 (wires.json)')
    ap.add_argument('--coord', required=True, help='bve_alignment.txt 또는 bve_coordinates.txt')
    ap.add_argument('--rail-info', help='rail_info.txt (상선 검증용)')
    ap.add_argument('--sub-rail', type=int, help='상선 레일번호')
    a = ap.parse_args(argv)
    for track, r in verify(a.out_dir, a.coord, a.rail_info, a.sub_rail).items():
        print(f"[{track}] 전선 {r['wires']}개  횡방향 평균 {r['mean_cm']:.2f}cm  최대 {r['max_cm']:.2f}cm")
        for w in r['worst']:
            print(f"    {w['error_cm']:8.2f}cm  pos={w['pos']} R={w['radius']} {w['label']}")
        if 'v_max_cm' in r:
            print(f"[{track}] 종단(높이)   평균 {r['v_mean_cm']:.2f}cm  최대 {r['v_max_cm']:.2f}cm")
            for w in r['v_worst']:
                print(f"    {w['error_cm']:8.2f}cm  pos={w['pos']} R={w['radius']} {w['label']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
