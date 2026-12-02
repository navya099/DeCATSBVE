"""BVEParser rail_info.txt 기반 상선(부본선) 선형

rail_info.txt 형식 (BVEParser ApplyRouteData 출력):
    sta,rail_key,x,y,z[,visible[,drawn]]
    - x, y: 평면 좌표, z: 높이 (bve_coordinates.txt 와 같은 축 순서)
    - visible: 그 블록에서 레일이 그려지는지 (RailStarted, 1/0). 구버전 파서는 이 열이 없다.
    - drawn: 레일 오브젝트(RailType)가 무언가를 그리는지 (null.csv 같은 빈 오브젝트면 0). 이 열이 있는 파서는
      본선(레일 0)도 기록한다 — 본선이 길게 빈 레일인 구간은 보이지 않는 기준선 (virtual_main_blocks)

BVE 파서는 .RailEnd 이후에도 레일 항목과 마지막 오프셋을 다음 블록으로 복사하므로,
좌표는 레일이 보이지 않는 구간에도 계속 기록된다. 따라서 visible 열 없이는
'실제로 깔린 레일'과 '남아 있는 좌표'를 구분할 수 없다.

블록 b 의 visible=1 은 b → b+BLOCK 구간에 레일이 그려진다는 뜻이다.
"""
import math

from core.alignment.alignment import BLOCK, Alignment
from utils.comom_util import get_block_index



def rail_pitches(points, base, block=BLOCK):
    """상선 블록 구배 = BVE 가 레일 위 오브젝트를 기울이는 각도 (비율)

    BVE(openBVE ApplyRouteData)는 레일 j(≥1) 위 오브젝트를 본선 구배 프레임에서 다시
    updown = atan(Δy / 블록길이) 만큼 기울인다. Δy 는 블록 시작→끝의 레일 상대 높이(.rail y) 변화.
    그래서 상선이 본선과 다른 구배로 오르내리면 상선 전선의 상하각은 본선 구배가 아니라 이 각도를 빼야 한다.
    상대 높이가 일정한 블록(평행 구간·오프셋 방식)은 본선 구배를 그대로 쓴다 (출력 동일).
    """
    pitches = dict(getattr(base, 'pitches', None) or {})
    main_z = {float(sta): z for sta, _, _, z in base}
    rel = {float(sta): z - main_z[float(sta)] for sta, _, _, z in points if float(sta) in main_z}
    for sta, p in list(pitches.items()):
        a, b = rel.get(float(sta)), rel.get(float(sta) + block)
        if a is None or b is None:
            continue
        dy = b - a
        if abs(dy) < 1e-9:
            continue
        pitches[sta] = math.tan(math.atan(p) + math.atan(dy / block))
    return pitches


class RailAlignment(Alignment):
    """상선 선형 (Alignment) + 레일이 그려지는 블록 정보.

    곡선은 본선과 같은 측점 값을 쓴다 (상선은 본선과 측점을 공유).
    구배는 본선 구배 + 상선 상대 높이 변화 (rail_pitches).
    visible_blocks 가 None 이면 전 구간 표시로 간주한다.
    """

    def __init__(self, points, visible_blocks=None, rail_key=None, base=None):
        block = getattr(base, 'block', BLOCK)
        pitches = rail_pitches(points, base, block) if base is not None else None
        super().__init__(points, getattr(base, 'curves', None), pitches,
                         block=block, source=getattr(base, 'source', None))
        self.visible_blocks = visible_blocks
        self.rail_key = rail_key
        self.rail_pitch = True

    def ensure_rail_pitches(self, base):
        """구버전 .dat (본선 구배를 그대로 저장) → 상선 구배로 다시 계산. 이미 계산됐으면 그대로"""
        if getattr(self, 'rail_pitch', False) or base is None:
            return False
        self.pitches = rail_pitches(list(self), base, self.block)
        self.rail_pitch = True
        return True


def parse_rail_info(filepath, rail_key):
    """rail_info.txt 에서 rail_key 레일만 읽는다.

    :return: (points, has_visibility)
        points: {sta: (x, y, z, visible)}
        has_visibility: 파일에 visible 열이 있었는지
    """
    points = {}
    has_visibility = None
    with open(filepath, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            cols = line.split(',')
            if int(float(cols[1])) != rail_key:
                continue
            if has_visibility is None:
                has_visibility = len(cols) >= 6
            visible = int(float(cols[5])) == 1 if has_visibility else True
            points[float(cols[0])] = (float(cols[2]), float(cols[3]), float(cols[4]), visible)
    if not points:
        raise ValueError(f"rail_info 에 레일 {rail_key} 데이터가 없습니다: {filepath}")
    return points, bool(has_visibility)


VIRTUAL_MAIN_MIN_RUN = 200.0   # 본선 빈 레일(null)이 이 길이(m) 이상 이어져야 보이지 않는 기준선으로 본다
                               # (분기기 오브젝트로 그리는 짧은 null 구간은 선로 — 고속 분기기도 200m 안)


def virtual_main_blocks(filepath, min_run=VIRTUAL_MAIN_MIN_RUN):
    """본선(레일 0)이 빈 레일(drawn=0)로 min_run 이상 이어지는 블록 집합. drawn 열·본선 행이 없으면 빈 집합.
    예: 서해선 홍성 0~1825m — route.csv 가 .railtype 0;4(null.csv) 로 시작하고 실제 본선은 다른 레일"""
    null = []
    with open(filepath, 'r', encoding='utf-8') as f:
        for line in f:
            cols = line.strip().split(',')
            if len(cols) < 7 or int(float(cols[1])) != 0:
                continue
            if int(float(cols[6])) == 0:
                null.append(float(cols[0]))
    result = set()
    run = []
    for b in sorted(set(null)) + [None]:
        if b is not None and run and b - run[-1] <= BLOCK + 1e-6:
            run.append(b)
            continue
        if run and run[-1] + BLOCK - run[0] >= min_run - 1e-6:
            result.update(run)
        run = [b] if b is not None else []
    return result


def main_hidden(runner, pos):
    """측점에서 본선 레일 0 이 보이지 않는 기준선인지 (virtual_main_blocks → 본선 선형 visible_blocks 에서 빠짐)"""
    visible = getattr(getattr(runner, 'polyline_with_sta', None), 'visible_blocks', None)
    return visible is not None and get_block_index(pos) not in visible


def parse_all_rails(filepath):
    """rail_info.txt 의 모든 레일 (한 번에 읽기).

    :return: (rails, has_visibility)
        rails: {rail_key: {sta: (x, y, z, visible)}}  — 본선(레일 0)이 기록돼 있으면 그것도 포함
        has_visibility: 파일에 visible 열이 있었는지
    """
    rails = {}
    has_visibility = None
    with open(filepath, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            cols = line.split(',')
            if has_visibility is None:
                has_visibility = len(cols) >= 6
            visible = int(float(cols[5])) == 1 if has_visibility else True
            key = int(float(cols[1]))
            rails.setdefault(key, {})[float(cols[0])] = (float(cols[2]), float(cols[3]), float(cols[4]), visible)
    if not rails:
        raise ValueError(f"rail_info 에 레일 데이터가 없습니다: {filepath}")
    return rails, bool(has_visibility)


def build_all_rail_alignments(main_alignment, rails, has_visibility=True, start=None, end=None):
    """레일 키별 RailAlignment (본선 레일 0 제외). start~end 가 주어지면 그 안에서 한 번이라도 그려지는 레일만.
    그려지지 않는 블록 좌표는 본선 좌표로 채운다 (보간이 끊기지 않게, 이 구간은 쓰지 않음)."""
    result = {}
    for key in sorted(rails):
        if key == 0:
            continue
        alignment = build_rail_alignment(main_alignment, rails[key], main_alignment,
                                         rail_key=key, has_visibility=has_visibility)
        ranges = visible_ranges(alignment)
        if start is not None and end is not None and ranges is not None:
            if not any(a < end and b > start for a, b in ranges):
                continue
        result[key] = alignment
    return result


def rail_segments(rail_alignments, skip=()):
    """배치도용 {레일 키: [((x1, y1), (x2, y2)), ...]} — 레일이 그려지는 블록만 (그 블록 시작점 → 다음 블록 점)"""
    result = {}
    for key, al in rail_alignments.items():
        if key in skip:
            continue
        visible = getattr(al, 'visible_blocks', None)
        points = list(al)
        segments = [((a[1], a[2]), (b[1], b[2])) for a, b in zip(points, points[1:])
                    if visible is None or a[0] in visible]
        if segments:
            result[key] = segments
    return result


def build_rail_alignment(main_alignment, rail_points, fallback_alignment, rail_key=None, has_visibility=True):
    """본선 측점마다 상선 좌표를 만든다.

    - 레일이 그려지는 블록과 그 끝점(직전 블록이 그려진 점)은 rail_info 좌표 사용
    - 그 외(레일 시작 전/RailEnd 이후, 데이터 없음)는 fallback(일정 간격 오프셋) 좌표로 채워
      보간이 끊기지 않게 한다. 이 구간에는 상선 전주/전선을 만들지 않는다.
    """
    visible_blocks = {sta for sta, p in rail_points.items() if p[3]} if has_visibility else None
    points = []
    for (sta, *_), fb in zip(main_alignment, fallback_alignment):
        rp = rail_points.get(float(sta))
        drawn_here = rp is not None and (visible_blocks is None or sta in visible_blocks
                                         or (sta - BLOCK) in visible_blocks)
        if drawn_here:
            points.append((sta, rp[0], rp[1], rp[2]))
        else:
            points.append(fb)
    return RailAlignment(points, visible_blocks, rail_key, base=main_alignment)


def is_span_visible(alignment, pos, next_pos):
    """[pos, next_pos] 구간의 모든 블록에 레일이 그려지는지. 표시 정보가 없으면 True."""
    visible = getattr(alignment, 'visible_blocks', None)
    if visible is None:
        return True
    if next_pos is None:
        return get_block_index(pos) in visible
    first = get_block_index(pos)
    last = math.ceil(next_pos / BLOCK - 1e-9) * BLOCK - BLOCK  # next_pos 가 블록 경계면 그 직전 블록까지
    b = first
    while b <= max(first, last):
        if b not in visible:
            return False
        b += BLOCK
    return True


def visible_ranges(alignment):
    """레일이 그려지는 연속 구간 [(start, end), ...] (로그/표시용)"""
    visible = getattr(alignment, 'visible_blocks', None)
    if visible is None:
        return None
    ranges = []
    for b in sorted(visible):
        if ranges and b == ranges[-1][1]:
            ranges[-1][1] = b + BLOCK
        else:
            ranges.append([b, b + BLOCK])
    return [tuple(r) for r in ranges]
