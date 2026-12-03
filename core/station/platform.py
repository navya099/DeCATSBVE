"""승강장 (BVEParser form_info.txt — 노선의 .Form) → 승강장 위에 선 기둥·전주 = 홈겸용주 (코어, GUI 없이 동작)

VE 14 (전철주를 홈겸용주로, 사용자 결정): 승강장 위 기둥은 4각기초·원형기초 없이 승강장과 함께 시공한다.
    - 섬식 승강장(두 선로 사이)이 있으면 정거장 빔 가운데 기둥을 그 승강장 위에 세운다 (compose_portal platforms)
    - 승강장 위 기둥·전주는 기초 오브젝트를 빼고 '홈겸용주' 로 표시 (도면·물량표·CSV 주석)

form_info.txt: 측점(블록), 레일1, 레일2, 지붕, 승강장 구조 인덱스. 레일2:
    숫자    두 레일 사이 (섬식, 또는 승강장 끝을 나타내는 보조 레일)
    L / R   레일1 왼쪽 / 오른쪽 (상대식). 숫자 −1 = L, −2 = R (openBVE). 레일1 과 같으면 본선에서 먼 쪽
승강장 범위(본선 기준 x): 두 레일 사이면 [작은 x + edge, 큰 x − edge], L/R 이면 레일1 에서 edge ~ edge + side_width.
edge = 선로 중심에서 승강장 끝까지 (station.platform.edge), side_width = 상대식 승강장 폭 (오브젝트에서 알 수 없어 데이터셋)
"""
import os

from utils.comom_util import get_block_index

FORM_FILE = 'form_info.txt'
MARGIN = 0.05            # 승강장 끝에 걸친 기둥도 승강장 위로 (m)


def load_platforms(path):
    """form_info.txt → {블록 측점: [(레일1, 레일2 — 정수 또는 'L'/'R')]}. 파일이 없으면 None"""
    if not path or not os.path.isfile(path):
        return None
    out = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            cols = [c.strip() for c in line.strip().split(',')]
            if len(cols) < 3 or not cols[0]:
                continue
            try:
                sta, r1 = float(cols[0]), int(float(cols[1]))
            except ValueError:
                continue
            r2 = cols[2].upper()
            if r2 not in ('L', 'R'):
                try:
                    r2 = int(float(r2))
                except ValueError:
                    continue
                r2 = {-1: 'L', -2: 'R'}.get(r2, r2)
            out.setdefault(sta, []).append((r1, r2))
    return out


def form_path_for(rail_info_path):
    """rail_info.txt 와 같은 폴더의 form_info.txt"""
    return os.path.join(os.path.dirname(rail_info_path), FORM_FILE) if rail_info_path else None


def _rail_x(runner, key, pos):
    from core.station.portal import rail_offset
    if key == 0:
        return 0.0
    al = (getattr(runner, 'rail_alignments', None) or {}).get(key)
    if al is None:
        return None
    return rail_offset(runner.polyline_with_sta, al, pos)


def platform_spans(runner, pos):
    """측점의 승강장 범위 [(왼쪽 x, 오른쪽 x)] (본선 기준). 승강장 정보가 없으면 []"""
    blocks = getattr(runner, 'platform_blocks', None)
    if not blocks:
        return []
    forms = blocks.get(float(get_block_index(pos)))
    if not forms:
        return []
    opts = runner.dataprocessor.get_station_settings()['platform']
    edge, width = float(opts['edge']), float(opts['side_width'])
    spans = []
    for r1, r2 in forms:
        x1 = _rail_x(runner, r1, pos)
        if x1 is None:
            continue
        if r2 == r1:
            r2 = 'R' if x1 >= 0 else 'L'
        if r2 in ('L', 'R'):
            sign = -1 if r2 == 'L' else 1
            a, b = x1 + sign * edge, x1 + sign * (edge + width)
        else:
            x2 = _rail_x(runner, r2, pos)
            if x2 is None:
                continue
            a, b = min(x1, x2) + edge, max(x1, x2) - edge
        lo, hi = min(a, b), max(a, b)
        if hi > lo:
            spans.append((lo, hi))
    return spans


def on_platform(spans, x):
    return any(lo - MARGIN <= x <= hi + MARGIN for lo, hi in spans)


def mark_platform_masts(runner):
    """승강장 위에 선 기둥 전주(본선·상선·선로) → 홈겸용주: 기초 오브젝트를 빼고 전주 규격에 '홈겸용주'.
    rebuild 가 부른다. 승강장에서 벗어난 전주(승강장 정보가 바뀜)는 다시 만들어 기초를 되돌린다. 반환: 홈겸용주 수"""
    from core.model_rebuilder import alignment_for
    from core.pole.pole_edit import regenerate
    count = 0
    for track, poles in (runner.poledata or {}).items():
        for pole in poles:
            was = getattr(pole, 'on_platform', False)
            now = False
            if getattr(pole, 'support', 'mast') == 'mast' and pole.mast is not None:
                try:
                    x = _track_x(runner, track, pole.pos) + pole.gauge
                    now = on_platform(platform_spans(runner, pole.pos), x)
                except Exception:  # noqa: BLE001 - 좌표가 없는 선로
                    now = False
            if was and not now:
                pole.on_platform = False
                regenerate(runner, pole, alignment_for(runner, track))
                continue
            if now:
                pole.on_platform = True
                pole.mast.base = None
                if '홈겸용주' not in (pole.mast.spec or ''):
                    pole.mast.spec = f'{pole.mast.spec} 홈겸용주'.strip()
                count += 1
    return count


def _track_x(runner, track, pos):
    from core.station.crossover_anchor import _x_of
    return _x_of(runner, track, pos)
