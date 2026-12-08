"""정거장 범위와 겹치는 에어조인트·에어섹션을 정거장 밖으로 옮긴다 (코어, GUI 없이 동작)

정거장이 최우선 (사용자 결정): 자동 배치는 1600m 마다 에어조인트를 두므로 정거장과 겹칠 수 있다.
정거장을 적용할 때 범위 [first, last] 에 전주가 하나라도 걸친 구간은 지우고, 정거장 바로 앞(끝 전주가 first 앞)
또는 바로 뒤(시작 전주가 last 뒤) 중 원래 시작 측점에 가까운 쪽에 같은 종류로 다시 단다.
그 자리가 다른 구간·정거장과 겹치면 한 전주씩 더 바깥으로 (최대 MAX_SHIFT 전주). 에어조인트는 이웃 에어조인트와
MIN_TENSION 이상 떨어진 자리를 먼저 고른다 (짧은 장력 구간 방지 — 둘 다 짧으면 더 긴 쪽).
트랙(본선·상선)마다 따로 옮긴다. 순서가 깨진 불완전 구간은 옮기지 않는다 (정거장 적용 불가).

정거장 안 에어조인트 (station.airjoint_in_station, 사용자 결정 2026-12 — 호남고속 익산 병행 구간처럼 빔 구간 안에서
에어조인트가 자유롭게 이루어진다): 에어조인트는 빔 지지 에어조인트로 그 자리에 둔다. 분기주축 재배치·건넘선 빔·건넘선
인류가 전주를 옮기거나 브래킷을 더하는 곳(분기 이론교점·건넘선 범위 ± ZONE_MARGIN)에 전주가 걸친 것만, 그 곳을 피해
원래 자리에서 가장 가까운 자리(정거장 안이어도 됨)로 옮긴다. 에어섹션은 늘 정거장 밖으로.
"""
from dataclasses import dataclass

MAX_SHIFT = 20          # 정거장 앞뒤로 이 전주 수까지 자리를 찾음
STATION_GAP = 20.0      # 옮긴 구간 전주는 정거장 첫·마지막 빔에서 이만큼(m) 떨어져야 함 (빔 옆에 붙은 짧은 경간 방지)
MIN_TENSION = 800.0     # 옮긴 에어조인트와 이웃 에어조인트 시작 측점 간격이 이보다 짧은 자리는 뒤로 미룸 (자동 1600m 의 절반)
ZONE_MARGIN = 200.0     # 정거장 안 에어조인트를 두지 않는 곳: 분기 이론교점·건넘선 범위에서 이만큼(m) — 재배치·인류 3경간
INSIDE_SHIFT = 60       # 정거장 안 에어조인트를 옮길 때 원래 자리에서 이 전주 수까지 찾음


@dataclass
class SectionMove:
    track: str
    kind_id: str
    label: str
    old_start: float
    new_start: float | None        # None = 자리를 못 찾음 (지우지 않음)
    optional: bool = False         # 정거장 범위 밖(분기·건넘선 근처)이라 못 옮겨도 정거장은 적용

    def describe(self):
        where = (f'{self.new_start:g}m 로' if self.new_start is not None
                 else '— 옮길 자리 없어 그대로 (건넘선 인류와 겹침)' if self.optional else '— 옮길 자리 없음')
        return f'[{self.track}] {self.label} {self.old_start:g}m {where}'


def overlapping_sections(runner, tracks, first, last):
    """범위 [first, last] 에 전주가 걸친 구간 (흐름방지 제외). 반환: (옮길 구간, 불완전 구간)"""
    from core.section_edit import find_sections
    movable, broken = [], []
    for track in tracks:
        for inst in find_sections(runner, track):
            if inst.kind is not None and inst.kind.category == 'flowstop':
                continue
            if not any(first <= p.pos <= last for p in inst.poles):
                continue
            (movable if inst.kind is not None else broken).append(inst)
    return movable, broken


def _blocked(runner, poles, ranges):
    """새 자리 전주가 다른 정거장 범위(빔 지지 포함)에 걸치는지"""
    return any(getattr(p, 'support', 'mast') == 'beam' or any(a <= p.pos <= b for a, b in ranges) for p in poles)


def busy_zones(plan, margin=ZONE_MARGIN):
    """정거장 안 에어조인트를 두지 않는 곳 [(시작, 끝)]: 분기 이론교점·건넘선 빔·건넘선 범위 ± margin
    (분기주축 재배치·건넘선 빔 전주 이동·건넘선 인류 3경간이 전주를 옮기거나 브래킷을 더하는 곳)"""
    zones = [(c - margin, c + margin) for c, _, _ in getattr(plan, 'turnout_beams', None) or []]
    zones += [(m - margin, m + margin) for m in getattr(plan, 'crossover_beams', None) or []]
    zones += [(c.start - margin, c.end + margin) for c in getattr(plan, 'crossovers', None) or []]
    return zones


def stays_inside(inst, zones):
    """정거장 안에 그대로 둘 에어조인트인지 (busy_zones 에 전주가 걸치지 않음)"""
    return (inst.kind is not None and inst.kind.category == 'airjoint'
            and not any(a <= p.pos <= b for p in inst.poles for a, b in zones))


def _find_slot(runner, inst, first, last, ranges, inside=False):
    """정거장 앞·뒤 자리 중 원래 시작 측점에 가까운 것 (구간 추가 계획이 문제없는 곳). 없으면 None.
    inside=True: 정거장 안이어도 되는 자리 — ranges(두지 않는 곳)를 피해 원래 자리에서 가까운 순"""
    from core.section_edit import plan_add
    poles = runner.poledata[inst.track]
    n = inst.kind.n_poles
    candidates = []
    if inside:
        here = min(range(len(poles)), key=lambda i: abs(poles[i].pos - inst.start_pos))
        candidates = [i for i in range(max(0, here - INSIDE_SHIFT), min(len(poles) - n, here + INSIDE_SHIFT) + 1)]
    else:
        before_end = max((i for i, p in enumerate(poles) if p.pos <= first - STATION_GAP), default=None)
        after_start = min((i for i, p in enumerate(poles) if p.pos >= last + STATION_GAP), default=None)
        for shift in range(MAX_SHIFT + 1):
            if before_end is not None and before_end - n + 1 - shift >= 0:
                candidates.append(before_end - n + 1 - shift)
            if after_start is not None and after_start + shift + n <= len(poles):
                candidates.append(after_start + shift)
    from core.section_edit import find_sections
    neighbors = [s.start_pos for s in find_sections(runner, inst.track)
                 if s.kind is not None and s.kind.category == inst.kind.category]

    def order(i):
        pos = poles[i].pos
        gap = min((abs(pos - other) for other in neighbors), default=float('inf'))
        short = gap < MIN_TENSION
        return short, -gap if short else abs(pos - inst.start_pos)
    candidates.sort(key=order)
    for i in candidates:
        group = poles[i:i + n]
        if _blocked(runner, group, ranges):
            continue
        plan = plan_add(runner, inst.track, poles[i].pos, inst.kind.id)
        if plan.ok:
            return plan
    return None


def sections_to_move(runner, tracks, first, last, zones, keep):
    """옮길 구간 [(구간, 정거장 밖이라 못 옮겨도 되는지)]: 범위 [first, last] 에 걸친 구간(keep 이면 zones 에 걸치지 않은
    에어조인트는 그대로) + 범위 밖이어도 zones(분기·건넘선 ± ZONE_MARGIN — 건넘선 인류 3경간이 정거장 범위 밖으로
    나감)에 전주가 걸친 구간 (공주 44792m: 자동 에어조인트가 건넘선 인류 C·B 전주와 겹쳐 브래킷이 넷)"""
    from core.section_edit import find_sections
    movable, _ = overlapping_sections(runner, tracks, first, last)
    if keep:
        movable = [inst for inst in movable if not stays_inside(inst, zones)]
    out = [(inst, False) for inst in movable]
    for track in tracks:
        for inst in find_sections(runner, track):
            if inst.kind is None or inst.kind.category == 'flowstop' or any(inst is m for m in movable):
                continue
            if any(first <= p.pos <= last for p in inst.poles):
                continue
            if any(a <= p.pos <= b for p in inst.poles for a, b in zones):
                out.append((inst, True))
    return out


def anchor_extents(ranges):
    """정거장들의 건넘선 인류 구간 [(시작, 끝)] (분기주축 D ~ 인류 A) — 정거장 범위 밖으로 3경간 나간다"""
    out = []
    for rng in ranges:
        for a in getattr(rng, 'anchors', None) or []:
            positions = [a['D'], *(pos for pos, _ in a['poles'])]
            out.append((min(positions), max(positions)))
    return out


def relocate_sections(runner, tracks, first, last, alignment_for, other_ranges=(), zones=(), keep=False):
    """겹치는 구간을 옮긴다. 반환: [SectionMove]. 호출 측에서 rebuild.
    other_ranges: 새 자리로 쓰면 안 되는 곳 [(시작, 끝)] (다른 정거장 범위·그 건넘선 인류 구간).
    zones: 이 정거장의 분기·건넘선 ± ZONE_MARGIN (busy_zones). keep: 정거장 안 에어조인트를 두는지
    (station.airjoint_in_station) — 그러면 zones 에 걸치지 않은 에어조인트는 그대로, 걸친 에어조인트는 zones 를 피해
    가까운 자리로 (정거장 안 가능). 아니면 예전처럼 정거장 밖으로. 범위 밖 zones 에만 걸친 구간은 자리가 없으면 그대로"""
    from core.section_edit import apply_add, remove
    zones = list(zones)
    moves = []
    for inst, optional in sections_to_move(runner, tracks, first, last, zones, keep):
        kind = inst.kind
        old = inst.start_pos
        inside = keep and kind.category == 'airjoint'
        ranges = [*zones, *other_ranges] if inside else [(first, last), *zones, *other_ranges]
        remove(runner, inst, alignment_for)
        plan = _find_slot(runner, inst, first, last, ranges, inside)
        if plan is None:              # 자리가 없으면 원래대로 되돌림
            from core.section_edit import plan_add
            apply_add(runner, plan_add(runner, inst.track, old, kind.id), alignment_for)
            moves.append(SectionMove(inst.track, kind.id, kind.label, old, None, optional))
            continue
        apply_add(runner, plan, alignment_for)
        moves.append(SectionMove(inst.track, kind.id, kind.label, old, plan.poles[0].pos))
    return moves
