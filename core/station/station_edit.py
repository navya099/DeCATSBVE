"""정거장구간 편집 — 범위 지정(수동) → 빔 단면 → 선로별 지지점 (코어, GUI 없이 동작)

규칙 (docs/station_plan.md, 사용자 결정)
    - 빔을 세울 측점 후보 = 범위 안 본선 전주 측점 (일반구간과 같은 경간 규칙)
    - 그 측점에서 레일이 그려지는 선로(같은 위치 레일은 합침)가 단선은 2개 이상, 복선은 상선을 빼고 2개 이상이면 빔 측점
    - 첫 빔 측점 ~ 마지막 빔 측점 사이의 본선·상선 전주는 모두 빔 지지(support='beam')로 바꾼다
      (기둥 대신 하수강 + 정거장 브래킷, core/station/station_processor.py)
    - 본선·상선 외 선로는 트랙 'railN' 을 만들어 빔 측점마다 지지점을 둔다 → 전선은 트랙별 전선 처리가 만든다
      (레일이 그려지는 측점에만 지지점 — 갈라지는 선로는 지지점이 시작·끝나는 단순 분기)
    - 기둥·빔(StationPortal)은 지지점 위치에서 rebuild 마다 다시 구성한다 (station_portals)
    - 선로별 브래킷 지지점(짝 선로와 하수강 공유 / 혼자 하수강 / 기둥에 직접)은 범위마다 고른 브래킷 설치 규칙으로
      적용할 때 정한다 (core/station/bracket_rules.py, set_station_rules 로 나중에 바꿈)
    - 건넘선(core/station/crossover.py)은 정거장 구내: 범위와 겹치는 건넘선은 정거장에 넣고, 건넘선 구간 안에 빔 측점이
      없으면 한가운데에 빔 (가까운 본선·상선 전주를 옮기거나 새로 세움). 건넘선 선로는 빔에서 현수애자 + 지지금구,
      일반 전주 측점에서는 그 전주 쪽 지지, 양 끝은 전선 끝점. 건넘선은 빔 측점 판정·브래킷 짝짓기에서 뺀다
    - 자동 판정(detect_stations): 노선 전체 본선 전주 측점에서 위 빔 측점 조건을 보고, 이어진 측점을 한 정거장 후보로 묶는다.
      빔 측점이 station.auto_min_positions(기본 3) 개 미만인 묶음은 짧은 측선 토막으로 보고 후보에서 뺀다.
      건넘선은 정거장 범위와 join_distance 안이면 그 정거장에, 아니면 건넘선끼리 묶어 따로 정거장 후보
편집 뒤에는 호출 측이 rebuild(runner) → MODEL_CHANGED.
"""
from dataclasses import dataclass, field
import uuid

from core.station.bracket_rules import (FEEDER_MODES, PAIRING_RULES, SINGLE_RULES, assign_mounts,
                                       check_middle_spacing, with_middle_spacing,
                                       check_feeder_mode, check_rules, describe_mounts)
from core.station.crossover import CROSSOVER_MOUNTS, cluster, crossover_keys_at, find_crossovers
from core.station.portal import compose_portal, merge_same_track, rail_offset, rails_at, range_rails, station_rails
from core.station.mast_zone import BEAM_MODES, beams_at_turnouts_only, check_beam_mode
from core.station.platform import platform_spans
from core.station.station_processor import set_hanger_for_beam
from core.tracks import MAIN, SUB, parse_rail_track, rail_index, rail_track, sort_tracks


@dataclass
class StationRange:
    """사용자가 지정한 정거장 범위 (수동). 적용 결과(빔 측점, 바꾼 전주의 원래 건식게이지)를 함께 기록"""
    start: float
    end: float
    positions: list[float] = field(default_factory=list)    # 빔 측점
    saved_gauges: dict[str, float] = field(default_factory=dict)   # 본선·상선 전주 uid → 원래 건식게이지
    uid: str = field(default_factory=lambda: uuid.uuid4().hex)
    moved: tuple = ()           # 적용할 때 정거장 밖으로 옮긴 구간 설명 (삭제해도 되돌리지 않음)
    # 브래킷 설치 규칙 (bracket_rules). 빈 값 = 데이터셋 기본값 (구버전 .dat 도 기본값)
    pairing: str = ''
    single: str = ''
    feeder: str = ''            # 급전선 전주대용물 방식 single/double (빈 값 = 데이터셋 station.feeder.mode)
    # 이웃 선로 간격이 이 값 이상이면 중간 기둥 (0 = 데이터셋 station.middle_pole_min_spacing). 공주역처럼 본선·부본선
    # 사이(6.5m)에 중간 기둥이 없는 정거장
    middle_spacing: float = 0.0
    # 빔 범위 '' (데이터셋 station.beams_at_turnouts_only) / 'all' / 'turnout' (평행 구간은 개별 전주 — mast_zone)
    beams: str = ''
    mast_positions: list = field(default_factory=list)   # 빔 없이 개별 전주로 둔 본선 전주 측점
    # 건넘선 전차선 인류 계획 (core/station/crossover_anchor.plan_anchors) — rebuild 가 모선 전주에 붙인다
    anchors: list = field(default_factory=list)

    @property
    def label(self):
        return f'정거장 {self.start:g}~{self.end:g}m'

    @property
    def bounds(self):
        """정거장이 차지하는 측점 범위 (지정 범위·건넘선 끝점·빔 측점 모두 포함)"""
        return (min([self.start] + list(self.positions[:1])), max([self.end] + list(self.positions[-1:])))

    def rules(self, settings):
        return self.pairing or settings['bracket_pairing'], self.single or settings['single_track_support']

    def feeder_mode(self, settings):
        return getattr(self, 'feeder', '') or settings['feeder']['mode']

    def settings(self, settings):
        """이 정거장에 쓰는 정거장 설정 (정거장별 중간 기둥 간격 반영)"""
        return with_middle_spacing(settings, getattr(self, 'middle_spacing', 0.0))

    @property
    def rules_label(self):
        spacing = getattr(self, 'middle_spacing', 0.0)
        return (f"{PAIRING_RULES.get(self.pairing, '기본값')} / 남는 선로 {SINGLE_RULES.get(self.single, '기본값')}"
                f" / 급전선 {FEEDER_MODES.get(getattr(self, 'feeder', ''), '기본값')}"
                f" / 중간 기둥 {f'{spacing:g}m 이상' if spacing else '기본값'}"
                f" / {BEAM_MODES.get(getattr(self, 'beams', ''), '빔 범위 기본값')}")


@dataclass
class StationPlan:
    start: float
    end: float
    positions: list[float] = field(default_factory=list)
    rails: dict[float, dict[int, float]] = field(default_factory=dict)   # 측점 → {레일: x} (합친 뒤)
    all_rails: dict[float, dict[int, float]] = field(default_factory=dict)   # 측점 → {레일: x} (합치지 않음, 지지점용)
    problems: list[str] = field(default_factory=list)
    mounts: dict[float, str] = field(default_factory=dict)    # 측점 → 브래킷 지지점 설명 (미리보기)
    moves: list[str] = field(default_factory=list)            # 적용할 때 정거장 밖으로 옮길 구간
    notes: list[str] = field(default_factory=list)            # 브래킷 규칙 알림 (적용은 가능)
    pairing: str = ''
    single: str = ''
    feeder: str = ''
    middle_spacing: float = 0.0                               # 0 = 데이터셋 middle_pole_min_spacing
    beams: str = ''                                           # 빔 범위 ('' = 데이터셋, 'all', 'turnout')
    crossovers: list = field(default_factory=list)            # 정거장에 넣는 건넘선 (Crossover)
    crossover_beams: list = field(default_factory=list)       # 건넘선 한가운데에 새로 세울 빔 측점
    turnouts: list = field(default_factory=list)              # 범위 안 분기기 (Turnout)
    turnout_beams: list = field(default_factory=list)         # 분기주축 빔 측점 [(측점, 허용오차, [Turnout])]

    @property
    def ok(self):
        return bool(self.positions or self.crossovers) and not self.problems

    @property
    def beam_positions(self):
        return sorted(set(self.positions) | set(self.crossover_beams) | {p for p, _, _ in self.turnout_beams})


def station_ranges(runner):
    if getattr(runner, 'station_ranges', None) is None:
        runner.station_ranges = []
    return runner.station_ranges


def sub_rail(runner):
    """복선이면 상선의 BVE 레일 인덱스, 단선이면 None"""
    if getattr(runner, 'track_mode', None) != 'double':
        return None
    return rail_index(runner, SUB)


def track_of_rail(runner, key):
    """BVE 레일 인덱스 → 트랙 키"""
    if key == 0:
        return MAIN
    if key == sub_rail(runner):
        return SUB
    return rail_track(key)


def plan_station(runner, start, end, pairing='', single='', feeder='', middle_spacing=0.0, beams=''):
    """범위 안에서 빔을 세울 측점과 측점별 선로. 적용 전 확인용 (runner 는 바꾸지 않음).
    pairing·single = 브래킷 설치 규칙, feeder = 급전선 전주대용물 방식 (빈 값이면 데이터셋 기본값),
    middle_spacing = 이 정거장의 중간 기둥 간격 (0 이면 데이터셋 station.middle_pole_min_spacing)"""
    start, end = float(min(start, end)), float(max(start, end))
    if pairing or single:
        check_rules(pairing or 'outer', single or 'hanger')
    if feeder:
        check_feeder_mode(feeder)
    middle_spacing = check_middle_spacing(middle_spacing)
    beams = check_beam_mode(beams)
    plan = StationPlan(start, end, pairing=pairing, single=single, feeder=feeder, middle_spacing=middle_spacing,
                       beams=beams)
    if not getattr(runner, 'rail_alignments', None):
        plan.problems.append('rail_info 의 선로 정보가 없습니다 (info 폴더에 rail_info.txt 가 있어야 합니다).')
        return plan
    settings = with_middle_spacing(runner.dataprocessor.get_station_settings(), middle_spacing)
    # 범위와 겹치는 건넘선은 정거장에 넣는다 (범위를 건넘선 끝까지 넓힘)
    plan.crossovers = find_crossovers(runner, start, end, settings)
    if plan.crossovers:
        plan.start = min([start] + [c.start for c in plan.crossovers])
        plan.end = max([end] + [c.end for c in plan.crossovers])
    for other in station_ranges(runner):
        lo, hi = other.bounds
        if lo <= plan.end and plan.start <= hi:
            plan.problems.append(f'{other.label} 과(와) 겹칩니다.')

    def exclude(pos):
        return crossover_keys_at(plan.crossovers, pos)
    candidates = [p.pos for p in runner.poledata.get(MAIN, []) if start <= p.pos <= end]
    sub_key = sub_rail(runner)
    max_gap = settings['max_track_gap']
    qualified = []
    for pos in candidates:
        rails = station_rails(runner, pos, max_gap, exclude=exclude(pos))
        if len([k for k in rails if k != sub_key]) >= 2:
            qualified.append(pos)
    if not qualified and not plan.crossovers:
        plan.problems.append('범위 안에 빔을 세울 측점이 없습니다 '
                             '(단선은 선로 2개 이상, 복선은 상선을 빼고 2개 이상이어야 합니다).')
        return plan
    if qualified:
        plan.positions = [pos for pos in candidates if qualified[0] <= pos <= qualified[-1]]
    # 건넘선 구간 안에 빔 측점이 없으면 한가운데에 빔
    for c in plan.crossovers:
        if not any(c.start < p < c.end for p in plan.positions + plan.crossover_beams):
            plan.crossover_beams.append(c.mid)
    plan.crossover_beams.sort()
    main_positions = [p.pos for p in runner.poledata.get(MAIN, [])]
    # 분기주축: 이론교점 ± 허용오차 안에 본선 전주가 있으면 그 전주, 없으면 이론교점에 빔 (적용할 때 전주를 옮기거나 세움)
    from core.station.turnout import find_turnouts, out_of_tolerance, turnout_positions
    plan.turnouts = find_turnouts(runner, plan.start, plan.end, settings)
    positions_ = turnout_positions(plan.turnouts, settings['turnout_min_spacing'])
    # 분기주축 빔과 가까운 건넘선 가운데 빔은 분기주축 빔이 대신함
    plan.crossover_beams = [m for m in plan.crossover_beams
                            if all(abs(m - c) >= settings['turnout_min_spacing'] for c, _ in positions_)]
    for center, group in positions_:
        tol = min(t.tolerance for t in group)
        near = [p for p in main_positions if abs(p - center) <= tol + 1e-9]
        pos = min(near, key=lambda p: abs(p - center)) if near else center
        plan.turnout_beams.append((center, tol, group))
        plan.notes += [f'{t.label}: 가까운 분기와 빔을 같이 써서 분기주축 {center}m 가 허용오차를 넘음'
                       for t in out_of_tolerance(pos, group)]
    for mid in plan.crossover_beams:
        if not any(p < mid for p in main_positions) or not any(p > mid for p in main_positions):
            plan.problems.append(f'건넘선 빔 {mid:g}m 앞뒤에 본선 전주가 없습니다 (전주 배치 범위 밖).')
    plan.all_rails = range_rails(runner, plan.beam_positions, max_gap, exclude)      # 지지점용 (합치지 않음)
    plan.rails = {pos: merge_same_track(rails, settings['same_track_gap'])[0] for pos, rails in plan.all_rails.items()}
    first, last = plan.beam_positions[0], plan.beam_positions[-1]
    # 겹치는 에어섹션(과 분기·건넘선에 걸친 에어조인트)은 적용할 때 옮긴다 (section_relocate). 에어조인트는
    # station.airjoint_in_station 이면 빔 지지 에어조인트로 그 자리에, 아니면 정거장 밖으로
    from core.station.section_relocate import busy_zones, overlapping_sections, sections_to_move
    _, broken = overlapping_sections(runner, (MAIN, SUB), first, last)
    movable = sections_to_move(runner, (MAIN, SUB), first, last, busy_zones(plan), settings['airjoint_in_station'])
    plan.moves = [f'[{inst.track}] {inst.kind.label} {inst.start_pos:g}m' for inst, _ in movable]
    for inst in broken:
        plan.problems.append(f'[{inst.track}] {inst.start_pos:g}~{inst.end_pos:g}m 은(는) {inst.label} 입니다. '
                             '먼저 구간 편집기에서 정리하세요.')
    rules = (pairing or settings['bracket_pairing'], single or settings['single_track_support'])
    masts = set()
    if beams_at_turnouts_only(beams, settings):          # 평행 구간은 빔 없이 개별 전주 (적용할 때 다시 판정)
        from core.station.mast_zone import parallel_positions
        fixed = set(plan.crossover_beams) | {p for p, _, _ in plan.turnout_beams}
        masts = parallel_positions(runner, plan.beam_positions, plan.all_rails, plan.crossovers, fixed)
        if masts:
            plan.notes.append(f'빔은 분기구간만: 평행 구간 {len(masts)}개 측점({min(masts):g}~{max(masts):g}m)은 빔 없이 '
                              '본선·상선 전주 + 다른 선로 개별 전주 (본선 전주와 엇갈림)')
    for pos in plan.beam_positions:
        if pos in masts:
            plan.mounts[pos] = '빔 없음 — 개별 전주'
            continue
        barriers = [_crossover_x(runner, c, pos) for c in plan.crossovers if c.covers(pos)]
        portal = compose_portal(pos, plan.rails[pos], settings, obstacles=column_obstacles(runner, pos, plan.rails[pos]),
                               platforms=platform_spans(runner, pos))
        mounts, notes = assign_mounts(portal, *rules, settings['bracket_gauge'], barriers, settings['gauge'])
        plan.mounts[pos] = describe_mounts(portal, mounts)
        plan.notes += notes
    return plan


def column_obstacles(runner, pos, rails):
    """기둥을 세우면 안 되는 선로 x: 측점에서 레일이 그려지는 선로(rails_at) 중 단면 선로(rails)가 아닌 것 —
    건넘선(지지점이 없는 측점 포함), 분기 목에서 합친 레일, 정거장 선로가 아닌 이웃 선로"""
    return [x for key, x in rails_at(runner, pos).items() if key not in rails]


def _crossover_x(runner, crossover, pos):
    return rail_offset(runner.polyline_with_sta, runner.rail_alignments[crossover.rail], pos)


def _qualifies(runner, pos, sub_key, max_gap, exclude=()):
    """빔 측점 조건: 레일이 그려지는 선로(같은 위치는 합침, 본선과 이어진 무리, 건넘선 제외)가 단선 2개 이상 /
    복선은 상선 빼고 2개 이상"""
    rails = station_rails(runner, pos, max_gap, exclude=exclude)
    return len([k for k in rails if k != sub_key]) >= 2


@dataclass
class StationDetection:
    """자동 판정 결과: 후보(StationPlan, 적용 가능 여부는 plan.ok) + 짧아서 뺀 묶음 [(시작, 끝, 빔 측점 수)]"""
    plans: list[StationPlan] = field(default_factory=list)
    short: list[tuple[float, float, int]] = field(default_factory=list)
    min_positions: int = 3


def detect_stations(runner, min_positions=None, merge_gap=None, pairing='', single='', feeder='', middle_spacing=0.0,
                    beams=''):
    """노선 전체에서 정거장 구간 자동 판정 (runner 는 바꾸지 않음). 이미 지정한 정거장 범위 안은 건너뛴다.
    min_positions: 정거장으로 볼 최소 빔 측점 수 (없으면 데이터셋 station.auto_min_positions)
    merge_gap: 빔 측점 조건이 안 되는 전주가 이 개수 이하로 끼어 있으면 앞뒤를 한 정거장으로 (station.auto_merge_gap)"""
    settings = runner.dataprocessor.get_station_settings()
    if min_positions is None:
        min_positions = settings['auto_min_positions']
    if merge_gap is None:
        merge_gap = settings['auto_merge_gap']
    min_positions, merge_gap = int(min_positions), int(merge_gap)
    if min_positions < 1:
        raise ValueError(f'최소 빔 측점 수는 1 이상이어야 합니다: {min_positions}')
    if merge_gap < 0:
        raise ValueError(f'합칠 전주 수는 0 이상이어야 합니다: {merge_gap}')
    result = StationDetection(min_positions=min_positions)
    if not getattr(runner, 'rail_alignments', None):
        return result
    sub_key = sub_rail(runner)
    taken = [r.bounds for r in station_ranges(runner)]
    crossovers = [c for c in find_crossovers(runner, settings=settings)
                  if not any(a <= c.end and c.start <= b for a, b in taken)]
    groups, current, gap = [], [], 0      # current: 빔 측점 조건이 되는 측점들 (사이에 낀 전주는 plan 이 채움)
    for pole in sorted(runner.poledata.get(MAIN, []), key=lambda p: p.pos):
        pos = pole.pos
        inside = any(a <= pos <= b for a, b in taken)
        if not inside and _qualifies(runner, pos, sub_key, settings['max_track_gap'],
                                     crossover_keys_at(crossovers, pos)):
            current.append(pos)
            gap = 0
            continue
        gap += 1
        if current and (inside or gap > merge_gap):
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    ranges = []
    for group in groups:
        if len(group) < min_positions:
            result.short.append((group[0], group[-1], len(group)))
            continue
        ranges.append([group[0], group[-1]])
    # 건넘선: 정거장 범위와 join_distance 안이면 그 정거장에, 아니면 가까운 건넘선끼리 묶어 따로 정거장
    join = settings['crossover']['join_distance']
    alone = []
    for c in crossovers:
        near = next((r for r in ranges if r[0] - join <= c.end and c.start <= r[1] + join), None)
        if near is None:
            alone.append(c)
        else:
            near[0], near[1] = min(near[0], c.start), max(near[1], c.end)
    ranges += [[min(c.start for c in g), max(c.end for c in g)] for g in cluster(alone, join)]
    # 정거장 목(분기기): 범위와 join_distance 안의 분기주축(이론교점)까지 범위를 넓힘 — 붙은 레일을 한 선로로 보므로
    # 분기 목 측점은 빔 측점 조건이 안 되지만 분기주축 빔은 정거장 구내
    from core.station.turnout import find_turnouts
    for t in find_turnouts(runner, settings=settings):
        if any(a <= t.center <= b for a, b in taken):
            continue
        near = next((r for r in ranges if r[0] - join <= t.center <= r[1] + join), None)
        if near is not None:
            near[0], near[1] = min(near[0], t.center), max(near[1], t.center)
    # join_distance 안으로 붙은 후보는 한 정거장 (사이를 지나는 선로가 두 정거장으로 끊기지 않게)
    # 두 후보 사이를 정거장 선로(본선·상선 말고)가 끊기지 않고 지나면(400m 안) 역시 한 정거장 — 그 선로 지지점이
    # 두 정거장으로 나뉘면 서로 잇지 않아 전선이 끊긴다
    from core.alignment.rail_alignment import is_span_visible
    from core.station.portal import track_blocks
    main = runner.polyline_with_sta

    def bridged(a_end, b_start):
        if b_start - a_end > 400:
            return False
        for key, al in runner.rail_alignments.items():
            if key in (0, sub_key) or not is_span_visible(al, a_end, b_start):
                continue
            blocks = track_blocks(main, al, settings['track_height_tolerance'])
            b0 = a_end // 25 * 25
            if all(b in blocks for b in range(int(b0), int(b_start), 25)):
                return True
        return False
    # 사이 본선 전주가 건넘선 인류 경간 수(anchor_spans) 이하면 한 정거장 — 따로 두면 앞 정거장 건넘선 인류 3경간이
    # 뒤 정거장 전주까지 들어가 뒤 정거장을 적용할 때 인류 전주가 바뀐다 (호남고속 공주 43200 → 43334m, 전주 2개)
    spans = int(settings['crossover'].get('anchor_spans', 3))
    main_positions = [p.pos for p in runner.poledata.get(MAIN, [])]

    def near(a_end, b_start):
        return sum(1 for pos in main_positions if a_end < pos < b_start) <= spans
    merged = []
    for a, b in sorted(ranges):
        if merged and (a - merged[-1][1] <= join or near(merged[-1][1], a) or bridged(merged[-1][1], a)):
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    for a, b in merged:
        result.plans.append(plan_station(runner, a, b, pairing, single, feeder, middle_spacing, beams))
    return result


def apply_station(runner, plan, alignment_for):
    """계획대로 적용: 본선·상선 전주를 빔 지지로 바꾸고 다른 선로 트랙·지지점을 만든다. 반환: StationRange.
    중간에 실패하면(구간 이동 자리 없음, 건넘선 빔 전주를 세울 수 없음 등) 적용 전 상태로 되돌리고 ValueError"""
    import copy
    from core.station.tunnel_portal import remove_tunnel_beams, tunnel_beams
    snapshot = copy.deepcopy(runner.poledata), dict(runner.alignment_by_track or {}), list(tunnel_beams(runner))
    try:
        # 정거장 범위 안 터널 갱구 빔은 해제하고 정거장 빔으로 (core/station/tunnel_portal.py)
        start, end = plan.start, plan.end
        if plan.beam_positions:
            start, end = min(start, plan.beam_positions[0]), max(end, plan.beam_positions[-1])
        remove_tunnel_beams(runner, alignment_for, start, end)
        return _apply_station(runner, plan, alignment_for)
    except Exception:
        # 다른 곳(전선 처리·흐름방지 등)이 같은 dict 를 참조하므로 내용만 되돌림
        runner.poledata.clear()
        runner.poledata.update(snapshot[0])
        if runner.alignment_by_track is not None:
            runner.alignment_by_track.clear()
            runner.alignment_by_track.update(snapshot[1])
        runner.tunnel_beams = snapshot[2]
        raise


def _apply_station(runner, plan, alignment_for):
    from core.pole.manual_pole_processor import ManualPoleProcessor
    from core.pole.pole_edit import regenerate
    from core.pole.pole_geometry import place_on_alignment, track_lists
    from core.pole.pole_updator import PoleUpdator

    if not plan.ok:
        raise ValueError('\n'.join(plan.problems) or '적용할 빔 측점이 없습니다.')
    settings = runner.dataprocessor.get_station_settings()
    gauge = settings['bracket_gauge']
    rng = StationRange(plan.start, plan.end, positions=plan.beam_positions, pairing=plan.pairing,
                       single=plan.single, feeder=plan.feeder, middle_spacing=getattr(plan, 'middle_spacing', 0.0),
                       beams=getattr(plan, 'beams', ''))
    first, last = plan.beam_positions[0], plan.beam_positions[-1]

    # 0) 겹치는 에어섹션·(분기·건넘선에 걸친) 에어조인트를 옮김 — 나머지 에어조인트는 빔 지지 에어조인트로 그대로
    from core.station.section_relocate import anchor_extents, busy_zones, relocate_sections
    others = [r.bounds for r in station_ranges(runner)] + anchor_extents(station_ranges(runner))
    moves = relocate_sections(runner, (MAIN, SUB), first, last, alignment_for, others, busy_zones(plan),
                              settings['airjoint_in_station'])
    rng.moved = tuple(m.describe() for m in moves)
    failed = [m for m in moves if m.new_start is None and not m.optional]
    if failed:
        raise ValueError('정거장 밖으로 옮길 자리가 없는 구간이 있습니다:\n' + '\n'.join(m.describe() for m in failed))

    # 0-1) 건넘선 한가운데 빔: 본선·상선 전주를 그 측점으로 옮기거나 새로 세움
    from core.alignment.rail_alignment import is_span_visible
    for mid in plan.crossover_beams:
        crossover = next(c for c in plan.crossovers if c.covers(mid))
        for track in (MAIN, SUB):
            # 상선은 그 측점에 레일이 그려질 때만 (정거장 안에서 상선 레일이 끊긴 노선 — 서해선 홍성)
            if runner.poledata.get(track) and (track == MAIN or is_span_visible(alignment_for(runner, track), mid, None)):
                note = _pole_at(runner, track, mid, crossover, alignment_for)
                if note:
                    rng.moved += (note,)

    # 0-2) 분기주축: 이론교점(가까운 분기끼리는 가운데)에 본선 전주를 두고 그 사이 전주를 다시 배치, 상선은 같은 측점 → 빔
    from core.station.turnout import mirror, relayout
    extra = set(plan.crossover_beams)
    required = {center for center, _, _ in plan.turnout_beams}
    if required and runner.poledata.get(MAIN):
        rng.moved += tuple(relayout(runner, MAIN, required | extra, alignment_for))
        if runner.poledata.get(SUB):
            lo = min(required | extra | set(plan.positions or []) | {relayout.last_range[0]})
            hi = max(required | extra | set(plan.positions or []) | {relayout.last_range[1]})
            sub_al = alignment_for(runner, SUB)
            rng.moved += tuple(mirror(runner, SUB, MAIN, lo, hi, alignment_for,
                                      lambda pos: is_span_visible(sub_al, pos, None)))
        extra |= required

    # 1) 본선·상선: 첫~마지막 빔 측점 사이(건넘선·분기주축 빔은 그 측점) 전주를 빔 지지로
    # 전주를 옮기거나 다시 놓아 측점이 바뀌었으므로, 첫~마지막 빔 자리(정거장 무리·분기주축·건넘선 가운데) 사이 전주는 모두 빔
    group = (plan.positions[0], plan.positions[-1]) if plan.positions else None
    marks = set(extra) | (set(group) if group else set())
    span = (min(marks), max(marks)) if required else group

    def in_span(pos):
        return (span is not None and span[0] <= pos <= span[1]) or pos in extra
    station_positions = sorted({p.pos for p in runner.poledata.get(MAIN, []) if in_span(p.pos)} | extra)
    all_rails = range_rails(runner, station_positions, settings['max_track_gap'],
                            lambda pos: crossover_keys_at(plan.crossovers, pos))
    # 빔은 분기구간에만 (mast_zone): 선로가 평행한 측점은 빔 없이 본선·상선 원래 전주 + 다른 선로 개별 전주
    masts = set()
    if beams_at_turnouts_only(rng.beams, settings):
        from core.station.mast_zone import parallel_positions
        masts = parallel_positions(runner, station_positions, all_rails, plan.crossovers, extra)
    rng.mast_positions = sorted(masts)

    def is_beam(pos):
        return in_span(pos) and pos not in masts
    beam_positions = [p for p in station_positions if p not in masts]
    rng.positions = beam_positions
    from core.alignment.rail_alignment import main_hidden
    for track in (MAIN, SUB):
        for pole in runner.poledata.get(track, []):
            if not is_beam(pole.pos) or (track == MAIN and main_hidden(runner, pole.pos)):
                continue          # 본선이 보이지 않는 기준선인 측점: 본선 지지점 없음 (전주 자리만)
            rng.saved_gauges[pole.uid] = pole.gauge
            pole.support = 'beam'
            pole.gauge = gauge * (1 if pole.gauge > 0 else -1)   # 지지점은 아래 브래킷 설치 규칙이 정함

    # 2) 다른 선로: 레일이 그려지는 빔 측점마다 지지점
    main_poles = {p.pos: p for p in runner.poledata.get(MAIN, [])}
    sub_key = sub_rail(runner)
    for pos in beam_positions:
        # 같은 위치라 합친 선로도 지지점을 둔다 (단면은 대표 선로로 구성, 브래킷 지지점은 대표와 같음)
        rails = all_rails[pos]
        if not rails:
            continue
        xs = list(rails.values())
        middle = (min(xs) + max(xs)) / 2
        for key, x in rails.items():
            if key == 0 or key == sub_key:
                continue
            track = rail_track(key)
            al = runner.rail_alignments[key]
            runner.alignment_by_track[track] = al
            poles = runner.poledata.setdefault(track, [])
            if any(float(p.pos) == float(pos) for p in poles):
                continue
            side = -1 if x < middle else 1       # 하수강은 가까운 바깥 기둥 쪽
            main_pole = main_poles.get(pos)
            post_number = f'{main_pole.post_number}-{key}' if main_pole else f'{pos:g}-{key}'
            pole = ManualPoleProcessor.create_pole(al, runner.dataprocessor, runner.idxlib, runner.curvelist,
                                                   runner.pitchlist, runner.structure_list, pos, post_number,
                                                   side * gauge, None, 'I', track, side)
            pole.support = 'beam'
            poles.append(pole)
    if masts:
        from core.station.mast_zone import add_side_masts
        keys = {k for pos in station_positions for k in (all_rails.get(pos) or {})}
        add_side_masts(runner, station_positions, main_poles, masts, keys)
    # 2-1) 건넘선 선로: 빔 측점(애자·지지금구), 구간 안 일반 전주 측점(그 전주 쪽), 양 끝(전선 끝점)
    from core.station.crossover_anchor import junction, plan_anchors
    spans = settings['crossover'].get('anchor_spans', 3)
    for crossover in plan.crossovers:
        _crossover_supports(runner, crossover, set(rng.positions), main_poles)
        track = rail_track(crossover.rail)
        for anchor in plan_anchors(runner, crossover, plan.turnouts, spans):
            joint = junction(runner.poledata.get(track, []), anchor['D'])
            if joint is None:
                continue              # 분기주축 가까이 건넘선 지지점이 없음 → 인류 없이 레일 끝에서 끝냄
            # 인류하는 끝: 분기주축 바깥(모선 위에 겹친 곳)의 전선 끝점은 지운다 — 건넘선 전차선은 모선 전주를 따라 인류
            # (그 건넘선의 레일 끝 ~ 분기주축 사이만 — 같은 레일 번호를 다른 곳에서 쓰는 건넘선의 끝점은 그대로)
            beyond = (lambda p, a=anchor, j=joint: p is not j and p.beam_mount == 'end'
                      and (p.pos - a['D']) * a['dir'] > 0 and abs(p.pos - a['end']) < 1e-6)
            runner.poledata[track] = [p for p in runner.poledata[track] if not beyond(p)]
            if joint.pos == anchor['D']:
                _junction_bracket(runner, joint, anchor, alignment_for)
            rng.anchors.append(anchor)
    assign_station_mounts(runner, rng, alignment_for, regenerate_poles=False)
    for track in (MAIN, SUB):
        al = alignment_for(runner, track) if runner.poledata.get(track) else None
        for pole in runner.poledata.get(track, []):
            if is_beam(pole.pos):
                place_on_alignment(pole, al, *track_lists(runner, track))
                regenerate(runner, pole, al)
    for track in sort_tracks(runner.poledata):
        if parse_rail_track(track) is None:
            continue
        poles = runner.poledata[track]
        poles.sort(key=lambda p: p.pos)
        al = alignment_for(runner, track)
        lo, hi = rng.bounds
        # 기본 타입 I/O 교대 — 이 정거장 지지점만 (같은 레일 번호를 쓰는 다른 정거장의 편위를 건드리지 않음)
        for i, pole in enumerate(p for p in poles if lo <= p.pos <= hi):
            pole.base_type = 'I' if i % 2 == 0 else 'O'
            place_on_alignment(pole, al, *track_lists(runner, track))
            regenerate(runner, pole, al)
        PoleUpdator.update_all(poles, al)
    set_turnout_staggers(runner, rng, alignment_for)
    station_ranges(runner).append(rng)
    return rng


def _pole_at(runner, track, pos, crossover, alignment_for):
    """트랙에 pos 전주가 있게 한다: 건넘선 구간 안 가장 가까운 일반 전주를 옮기고, 경간표 때문에 안 되면 새로 세움.
    반환: 바꾼 내용 (없으면 None)"""
    from core.pole.pole_edit import add_pole, move_pole
    poles = runner.poledata[track]
    if any(float(p.pos) == float(pos) for p in poles):
        return None
    al = alignment_for(runner, track)
    near = sorted((p for p in poles if crossover.start < p.pos < crossover.end and p.section is None
                   and getattr(p, 'support', 'mast') == 'mast'), key=lambda p: abs(p.pos - pos))
    for pole in near[:1]:
        old = pole.pos
        try:
            move_pole(runner, pole, pos, al)
            return f'[{track}] 전주 {pole.post_number} {old:g}m → {pos:g}m (건넘선 빔)'
        except ValueError:
            pass
    ref = min(poles, key=lambda p: abs(p.pos - pos))
    number = f'{ref.post_number}X'
    while any(p.post_number == number for p in poles):
        number += 'X'
    add_pole(runner, track, pos, number, ref.gauge, ref.base_type, al)
    return f'[{track}] 전주 {number} {pos:g}m 추가 (건넘선 빔)'


def _crossover_supports(runner, crossover, beam_positions, main_poles):
    """건넘선 선로(railN) 지지점: 구간 안 본선 전주 측점마다 (빔이면 'crossover', 아니면 'track'), 양 끝 'end'"""
    from core.pole.manual_pole_processor import ManualPoleProcessor
    key = crossover.rail
    track = rail_track(key)
    al = runner.rail_alignments[key]
    runner.alignment_by_track[track] = al
    poles = runner.poledata.setdefault(track, [])
    points = [(p, 'crossover' if p in beam_positions else 'track') for p in sorted(main_poles)
              if crossover.start < p < crossover.end]
    inner = [p for p, _ in points]
    for end in (crossover.start, crossover.end):
        if all(abs(end - p) >= 1 for p in inner):
            points.append((end, 'end'))
    for pos, kind in sorted(points):
        if any(float(p.pos) == float(pos) for p in poles):
            continue
        main_pole = main_poles.get(pos)
        number = f'{main_pole.post_number}-{key}' if main_pole else f'{pos:g}-{key}'
        pole = ManualPoleProcessor.create_pole(al, runner.dataprocessor, runner.idxlib, runner.curvelist,
                                               runner.pitchlist, runner.structure_list, pos, number,
                                               0.0, None, 'I', track, -1)
        pole.gauge = 0.0
        pole.support = 'beam' if kind == 'crossover' else 'wire'
        pole.beam_mount = kind
        pole.wire_offsets = {'CW': (0.0, None)}     # 건넘선 전차선은 편위 없이 선로 중심
        if kind == 'track':
            _second_bracket_on_mast(runner, pole, pos, al)
        poles.append(pole)


def _junction_bracket(runner, pole, anchor, alignment_for):
    """분기주축전주(D)의 건넘선 지지점 → 모선 지지점에 두 번째 브래킷 (KR DR E-03190-02: 분기주축전주에 브래킷 둘).
    모선이 빔 지지면 일반 빔 지지점으로 두어 단면에서 모선과 합쳐지게(같은 하수강·기둥에 두 번째 브래킷, 편위는
    set_turnout_staggers 가 두 궤도 사이로), 기둥 전주면 그 기둥에 브래킷 (support='bracket')"""
    from core.pole.pole_edit import regenerate
    from core.pole.pole_geometry import place_on_alignment, track_lists
    parent = next((p for p in runner.poledata.get(anchor['parent'], []) if p.pos == anchor['D']), None)
    if parent is None:
        return
    pole.wire_offsets = None                   # 편위는 브래킷대로
    pole.equipments = []
    if getattr(parent, 'support', 'mast') == 'beam':
        pole.support, pole.beam_mount = 'beam', 'shared'      # 지지점은 assign_station_mounts 가 정함
        return
    main = runner.polyline_with_sta
    al = alignment_for(runner, pole.track)
    px = 0.0 if anchor['parent'] == MAIN else rail_offset(main, alignment_for(runner, anchor['parent']), pole.pos)
    gauge = px + parent.gauge - rail_offset(main, al, pole.pos)
    pole.gauge = gauge if abs(gauge) > 1e-6 else parent.gauge
    pole.side = 1 if pole.gauge > 0 else -1
    pole.base_type = 'O' if parent.base_type == 'I' else 'I'
    pole.support, pole.beam_mount = 'bracket', 'hanger'
    place_on_alignment(pole, al, *track_lists(runner, pole.track))
    regenerate(runner, pole, al)


def _second_bracket_on_mast(runner, pole, pos, alignment):
    """빔이 아닌 전주 측점의 건넘선: 가장 가까운 본선·상선 전주(기둥)에 두 번째 브래킷 (support='bracket').
    기둥 위치 = 그 선로 x + 그 전주 건식게이지. 가까운 기둥 전주가 없으면 전선 지지점만 (support='wire')"""
    from core.pole.pole_geometry import place_on_alignment, track_lists
    from core.pole.pole_edit import regenerate
    main = runner.polyline_with_sta
    x = rail_offset(main, alignment, pos)
    near = []
    for track in (MAIN, SUB):
        other = next((p for p in runner.poledata.get(track, []) if p.pos == pos
                      and getattr(p, 'support', 'mast') == 'mast'), None)
        if other is not None:
            tx = 0.0 if track == MAIN else rail_offset(main, alignment_for_track(runner, track), pos)
            near.append((abs(tx - x), tx + other.gauge, other))
    if not near:
        return
    _, mast_x, other = min(near, key=lambda n: n[0])
    pole.gauge = mast_x - x
    pole.side = 1 if pole.gauge > 0 else -1
    pole.base_type = other.base_type
    pole.support = 'bracket'
    pole.wire_offsets = None                   # 편위는 브래킷대로
    place_on_alignment(pole, alignment, *track_lists(runner, pole.track))
    regenerate(runner, pole, alignment)


def alignment_for_track(runner, track):
    from core.model_rebuilder import alignment_for
    return alignment_for(runner, track)


def _beam_poles(runner, first=None, last=None):
    """빔 지지 전주 {측점: {트랙: 전주}} (first~last 범위만)"""
    by_pos = {}
    for track, poles in (runner.poledata or {}).items():
        for pole in poles:
            if getattr(pole, 'support', 'mast') != 'beam':
                continue
            if first is not None and not (first <= pole.pos <= last):
                continue
            by_pos.setdefault(pole.pos, {})[track] = pole
    return by_pos


def _rails_of(runner, tracks, pos, alignment_for):
    """측점의 빔 지지 트랙들 → {레일 인덱스: 본선 기준 x}"""
    main = runner.polyline_with_sta
    return {rail_index(runner, track): 0.0 if track == MAIN else rail_offset(main, alignment_for(runner, track), pos)
            for track in tracks}


def _split_crossovers(tracks):
    """{트랙: 전주} → (일반 선로, 건넘선 선로)"""
    normal = {t: p for t, p in tracks.items() if getattr(p, 'beam_mount', 'hanger') not in CROSSOVER_MOUNTS}
    return normal, {t: p for t, p in tracks.items() if t not in normal}


def assign_station_mounts(runner, rng, alignment_for, regenerate_poles=True):
    """범위의 빔 측점마다 브래킷 설치 규칙으로 선로별 지지점(건식게이지·방향·beam_mount)을 정한다. 반환: 알림 목록"""
    from core.pole.pole_edit import regenerate
    from core.pole.pole_geometry import place_on_alignment, track_lists

    settings = rng.settings(runner.dataprocessor.get_station_settings())
    rules = rng.rules(settings)
    if not rng.positions:
        return []
    notes = []
    by_pos = _beam_poles(runner, *rng.bounds)
    for pos in sorted(by_pos):
        tracks, crossings = _split_crossovers(by_pos[pos])
        if not tracks:
            continue
        rails = _rails_of(runner, tracks, pos, alignment_for)
        barriers = list(_rails_of(runner, crossings, pos, alignment_for).values())
        portal = compose_portal(pos, rails, settings, obstacles=column_obstacles(runner, pos, rails),
                               platforms=platform_spans(runner, pos))
        mounts, n = assign_mounts(portal, *rules, settings['bracket_gauge'], barriers, settings['gauge'])
        notes += n
        joined = {k: rep for rep, others in portal.merged.items() for k in others}
        for track, pole in tracks.items():
            key = rail_index(runner, track)
            if key in joined:
                # 분기 목처럼 이웃 선로에 붙은 선로: 이웃(대표) 선로 지지점(하수강·기둥)에 두 번째 브래킷
                # (KR DR E-03190-02 평면교차 — 전차선마다 자기 브래킷, 하수강은 대표 선로 것 하나)
                rep_mount = mounts.get(joined[key])
                if rep_mount is None:
                    continue
                gauge = rep_mount.x - rails[key]
                pole.gauge = gauge if abs(gauge) > 1e-6 else -settings['bracket_gauge']
                pole.side = 1 if pole.gauge > 0 else -1
                pole.beam_mount = 'column' if rep_mount.kind == 'column' else 'shared'
                if regenerate_poles:
                    al = alignment_for(runner, track)
                    place_on_alignment(pole, al, *track_lists(runner, track))
                    regenerate(runner, pole, al)
                continue
            mount = mounts.get(key)
            if mount is None:
                continue
            gauge = mount.gauge(rails[key])
            if abs(gauge) < 1e-6:          # 지지점이 선로 바로 위 (있을 수 없지만 0 건식게이지는 피함)
                gauge = -settings['bracket_gauge']
            pole.gauge = gauge
            pole.side = 1 if gauge > 0 else -1
            pole.beam_mount = mount.kind
            if regenerate_poles:
                al = alignment_for(runner, track)
                place_on_alignment(pole, al, *track_lists(runner, track))
                regenerate(runner, pole, al)
    return notes


def set_turnout_staggers(runner, rng, alignment_for):
    """분기 목(같은 지지점에 브래킷 두 개)의 두 전차선 편위를 두 궤도 중심 사이로 (KR DR E-03190-02 NOTE 1:
    통과·분기 궤도 중심 사이, 서로 100mm 이상). 직선에서만 — 곡선은 곡선 당김 방향을 따른다.
    대표 선로는 붙은 선로 쪽으로, 붙은 선로는 대표 선로 쪽으로 편위가 가도록 기본 타입(I/O)을 고른다. 반환: 바꾼 전주 수"""
    from core.pole.pole_edit import regenerate
    settings = runner.dataprocessor.get_station_settings()
    changed = 0
    for pos, tracks in sorted(_beam_poles(runner, *rng.bounds).items()):
        tracks, _ = _split_crossovers(tracks)
        if len(tracks) < 2:
            continue
        rails = _rails_of(runner, tracks, pos, alignment_for)
        _, merged = merge_same_track(rails, settings['same_track_gap'])
        by_key = {rail_index(runner, t): (t, p) for t, p in tracks.items()}
        for rep, others in merged.items():
            for other in others[:1]:
                pair = ((rep, 1 if rails[other] > rails[rep] else -1), (other, 1 if rails[rep] > rails[other] else -1))
                for key, want in pair:
                    track, pole = by_key[key]
                    if pole.radius != 0:
                        continue
                    al = alignment_for(runner, track)
                    for base in (pole.base_type, 'O' if pole.base_type == 'I' else 'I'):
                        pole.base_type = base
                        regenerate(runner, pole, al)
                        if pole.brackets and pole.brackets[0].stagger * want > 0:
                            break
                    changed += 1
    return changed


def set_station_rules(runner, uid, pairing, single, alignment_for, feeder=None, middle_spacing=None):
    """정거장 범위의 브래킷 설치 규칙(과 급전선 전주대용물 방식·중간 기둥 간격)을 바꾸고 지지점을 다시 정한다.
    반환: (StationRange, 알림). 호출 측이 rebuild (전주대용물은 rebuild 의 build_portals 가 다시 단다)"""
    check_rules(pairing, single)
    if feeder is not None:
        check_feeder_mode(feeder)
    if middle_spacing is not None:
        middle_spacing = check_middle_spacing(middle_spacing)
    rng = next((r for r in station_ranges(runner) if r.uid == uid), None)
    if rng is None:
        raise ValueError('정거장 범위를 찾을 수 없습니다.')
    rng.pairing, rng.single = pairing, single
    if feeder is not None:
        rng.feeder = feeder
    if middle_spacing is not None:
        rng.middle_spacing = middle_spacing
    notes = assign_station_mounts(runner, rng, alignment_for)
    set_turnout_staggers(runner, rng, alignment_for)
    return rng, notes


def station_link_rule(runner, track):
    """다선 선로(railN) 지지점은 같은 정거장 범위 안에서만 잇는다 — 한 선로가 두 정거장에 걸쳐 그려져도
    정거장 사이(빔이 없는 구간)를 건너는 전선을 만들지 않는다. 본선·상선은 None (제한 없음)"""
    if parse_rail_track(track) is None:
        return None
    ranges = [r.bounds for r in station_ranges(runner)]

    def same_station(pole, next_pole):
        return any(a <= pole.pos <= b and a <= next_pole.pos <= b for a, b in ranges)
    return same_station


def remove_station(runner, uid, alignment_for):
    """정거장 범위 삭제: 본선·상선 전주를 원래 건식게이지의 기둥 지지로 되돌리고 그 범위의 다른 선로 지지점을 지운다"""
    from core.pole.pole_edit import regenerate
    from core.pole.pole_geometry import place_on_alignment, track_lists
    from core.pole.pole_updator import PoleUpdator

    ranges = station_ranges(runner)
    rng = next((r for r in ranges if r.uid == uid), None)
    if rng is None:
        raise ValueError('정거장 범위를 찾을 수 없습니다.')
    for track in (MAIN, SUB):
        al = alignment_for(runner, track) if runner.poledata.get(track) else None
        for pole in runner.poledata.get(track, []):
            if pole.uid in rng.saved_gauges:
                pole.support = 'mast'
                pole.beam_mount = 'hanger'
                pole.wire_offsets = None
                pole.side = 1 if rng.saved_gauges[pole.uid] > 0 else -1
                pole.gauge = rng.saved_gauges[pole.uid]
                place_on_alignment(pole, al, *track_lists(runner, track))
                regenerate(runner, pole, al)
    if rng.positions:
        first, last = rng.bounds
        for track in list(runner.poledata):
            if parse_rail_track(track) is None:
                continue
            runner.poledata[track] = [p for p in runner.poledata[track] if not (first <= p.pos <= last)]
            if not runner.poledata[track]:
                del runner.poledata[track]
                (runner.alignment_by_track or {}).pop(track, None)
                (runner.wire_data or {}).pop(track, None)
            else:
                PoleUpdator.update_all(runner.poledata[track], alignment_for(runner, track))
    ranges.remove(rng)
    return rng


def build_portals(runner):
    """빔 지지 전주 위치마다 정거장 단면(기둥·빔). rebuild 가 부른다 → runner.station_portals
    (터널 갱구 빔 core/station/tunnel_portal.py 도 같은 단면 — 출력에서 station_bundles 가 따로 묶는다)"""
    from core.model_rebuilder import alignment_for
    from core.station.tunnel_portal import tunnel_beams
    portals = []
    ranges = station_ranges(runner) + tunnel_beams(runner)
    if not ranges:
        runner.station_portals = portals
        return portals
    settings = runner.dataprocessor.get_station_settings()
    by_pos = _beam_poles(runner)
    # 본선·상선 원래 전주 방향 (급전선·보호선 쪽) = 적용 전 건식게이지 부호
    sides = {uid: (1 if g > 0 else -1) for rng in ranges for uid, g in rng.saved_gauges.items()}
    modes = {uid: rng.feeder_mode(settings) for rng in ranges for uid in rng.saved_gauges}
    for pos in sorted(by_pos):
        tracks, crossings = _split_crossovers(by_pos[pos])
        if not tracks:
            continue
        rails = _rails_of(runner, tracks, pos, alignment_for)
        main_pole = tracks.get(MAIN)
        owner = next((r for r in ranges if r.bounds[0] <= pos <= r.bounds[1]), None)
        portal = compose_portal(pos, rails, owner.settings(settings) if owner else settings,
                                post_number=main_pole.post_number if main_pole else '',
                                obstacles=column_obstacles(runner, pos, rails), platforms=platform_spans(runner, pos))
        portals.append(portal)
        # 건넘선: 그 위치를 지나는 빔에 현수애자 + 조가선지지금구
        for track, pole in crossings.items():
            x = _rails_of(runner, {track: pole}, pos, alignment_for)[rail_index(runner, track)]
            beam = next((b for b in portal.beams if portal.columns[b.start].x <= x <= portal.columns[b.end].x),
                        portal.beams[0])
            set_crossover_support(pole, beam, settings, runner.dataprocessor, runner.idxlib)
        # 하수강을 그 선로를 지지하는 빔 형식에 맞춤 (같은 위치라 합친 레일은 대표 레일의 빔)
        representative = {k: rep for rep, others in portal.merged.items() for k in others}
        beam_by_rail = {key: beam for beam in portal.beams for key in beam.rails}
        feeders = {}                     # 본선·상선 {트랙: (전주, x, 빔)}
        for track, pole in tracks.items():
            key = rail_index(runner, track)
            beam = beam_by_rail.get(representative.get(key, key))
            if beam is not None:
                set_hanger_for_beam(pole, beam.type, settings, runner.idxlib, beam.length, runner.dataprocessor)
                if track in (MAIN, SUB):
                    feeders[track] = (pole, rails[key], beam)
        double = (len(feeders) == 2 and feeders[MAIN][2] is feeders[SUB][2]
                  and modes.get(feeders[MAIN][0].uid, settings['feeder']['mode']) == 'double'
                  and not _portal350(feeders[MAIN][2], runner.dataprocessor))    # 포탈빔은 선로마다 (장주도)
        if double:
            set_station_feeder_double(feeders[MAIN], feeders[SUB], portal, sides, settings,
                                      runner.dataprocessor, runner.idxlib)
        else:
            for pole, x, beam in feeders.values():
                set_station_feeder(pole, x, portal, beam, sides.get(pole.uid, pole.side or -1),
                                   settings, runner.dataprocessor, runner.idxlib)
    runner.station_portals = portals
    return portals


FEEDER_FRAME_SPEC = '전주대용물'
CROSSOVER_SPEC = '건넘선'


def set_crossover_support(pole, beam, settings, dataprocessor, idxlib):
    """건넘선 빔 지지점: 빔 아래에 현수애자, 그 아래 조가선 높이에 조가선지지금구 (선로 중심, 편위 0).
    자동으로 단 것만 바꾸고 사용자가 단 설비는 둔다"""
    from core.equipment.equipment_data import EquipmentDATA
    from core.station.mesh import beam_bottom
    from enums.component_role import ComponentRole

    opts = settings['crossover']
    pole.equipments = [e for e in (pole.equipments or []) if getattr(e, 'spec', '') != CROSSOVER_SPEC]
    pole.brackets, pole.mast = [], None

    def add(index, y, role):
        if index:
            pole.equipments.append(EquipmentDATA(name=idxlib.get_name(index) if idxlib is not None else '',
                                                 index=index, offset=(0.0, round(y, 6)), type='건넘선지지',
                                                 role=role, spec=CROSSOVER_SPEC))
    add(opts['insulator'], beam_bottom(beam.type, beam.length, settings) - INSULATOR_TOP, ComponentRole.INSULATOR)
    fitting = opts['fitting']
    if fitting is None:
        try:
            fitting = (dataprocessor.get_fittings()[1] or {}).get('일반용')
        except Exception:  # noqa: BLE001 - 데이터셋에 금구 항목이 없음
            fitting = None
    system, cw = dataprocessor.get_contact_wire_and_massanger_wire_info(pole.structure)
    add(fitting, cw + system, ComponentRole.FIT_MW)


INSULATOR_TOP = 0.082       # 현수애자 T-s 오브젝트 원점 위 높이 (assets/preview/전철전력/공통/애자/현수애자T-s.csv)


def _frame(index, x, dy, idxlib):
    from core.equipment.equipment_data import EquipmentDATA
    from enums.component_role import ComponentRole
    return EquipmentDATA(name=idxlib.get_name(index) if idxlib is not None else '', index=index,
                         offset=(round(x, 6), round(dy, 6)), type='급전선설비',
                         role=ComponentRole.FEEDER, spec=FEEDER_FRAME_SPEC)


def _frame_ports(index, idxlib, base, hangs):
    """전주대용물 바닥 높이·현수점 [(x, y) 왼쪽부터] — 카탈로그 포트(beam, af·af_left·af_right, 3c), 없으면 데이터셋 값"""
    from core.parts.catalog import load_catalog
    from core.parts.feeders import frame_ports
    name = idxlib.get_name(index) if idxlib is not None and index else None
    ports = frame_ports(load_catalog().get(name))
    if ports is None:
        return base, hangs
    return ports['beam'], ports['af']


def _without_frame(pole):
    """자동으로 단 전주대용물만 뺀 설비 (사용자가 단 설비는 둔다)"""
    return [e for e in (pole.equipments or []) if getattr(e, 'spec', '') != FEEDER_FRAME_SPEC]


def _fpw(pole, x, portal, side, dataprocessor):
    """보호선: 원래 전주 쪽(side) 바깥 기둥, 높이는 데이터셋"""
    column = portal.columns[0] if side < 0 else portal.columns[-1]
    return round(column.x - x, 6), dataprocessor.get_fpw_offset(pole.structure).get('y')


def set_station_feeder(pole, x, portal, beam, side, settings, dataprocessor, idxlib):
    """본선·상선 빔 지지점의 급전선·보호선 (참고도면 KR DR E-03080 "B" 절연보호방식, feeder.mode single):
    원래 전주 쪽(side) 선로 중심 ± feeder.offset 의 빔 위에 전주대용물-1선용(AF), 그쪽 바깥 기둥에 보호선(FPW).
    전주대용물은 빔 윗면에 맞춰 올리고 내린다. 자동으로 단 전주대용물만 바꾸고 사용자가 단 설비는 둔다"""
    from core.station.mesh import beam_top

    feeder = settings['feeder']
    side = 1 if side > 0 else -1
    if _portal350(beam, dataprocessor):
        return _set_portal_feeder(pole, x, portal, beam, side, settings, dataprocessor, idxlib)
    index = feeder['frame'].get(beam.type)
    base, hangs = _frame_ports(index, idxlib, feeder['frame_base'], [(0.0, feeder['af_height'])])
    dy = beam_top(beam.type, beam.length, settings) - base
    frame_x = side * feeder['offset']
    pole.equipments = _without_frame(pole)
    if index:
        pole.equipments.append(_frame(index, frame_x, dy, idxlib))
    hang_x, hang_y = hangs[0]
    pole.wire_offsets = {'AF': (round(frame_x + hang_x, 6), round(hang_y + dy, 6)),
                         'FPW': _fpw(pole, x, portal, side, dataprocessor)}


def _portal350(beam, dataprocessor):
    from core.station.portal_beam import is_portal
    from core.station.station_processor import _is_350
    return is_portal(beam.type) and dataprocessor is not None and _is_350(dataprocessor)


def _set_portal_feeder(pole, x, portal, beam, side, settings, dataprocessor, idxlib):
    """350급 포탈빔 (docs/station_plan.md 5단계, 호남고속 역구내 표준장주도): 원래 전주 쪽(side) 선로 중심 + offset 에
    파라메트릭 전주대용물(고정 하수강 A04D49 + 팔 + 현수애자), 급전선 = 팔 끝 아래. 보호선 = 그쪽 바깥 기둥 지지크램프
    (일반 350급 H형강주와 같은 높이·이격 — 기둥 메시에 크램프, 인덱스는 assemble_cantilevers 가 붙인다)"""
    from core.equipment.equipment_data import EquipmentDATA
    from core.station.portal_beam import column_fpw, column_fpw_point, frame_af, frame_geometry
    from enums.component_role import ComponentRole
    f = settings['portal_beam']['feeder']
    geom, foot, _ = frame_geometry(settings)
    frame_x = side * f['offset']
    library = settings['feeder']['frame'].get(beam.type)
    pole.equipments = _without_frame(pole)
    pole.equipments.append(EquipmentDATA(
        name='', index=library, offset=(round(frame_x, 6), foot), rotation=180 if side > 0 else 0, type='급전선설비',
        role=ComponentRole.FEEDER, spec=FEEDER_FRAME_SPEC, mesh=geom))
    offsets = {'AF': frame_af(settings, frame_x, side)}
    column = portal.columns[0] if side < 0 else portal.columns[-1]
    clamp = column_fpw(settings, dataprocessor)
    if clamp is not None:
        column.fpw = side
        offsets['FPW'] = column_fpw_point(column, x, settings, clamp)
    else:
        offsets['FPW'] = _fpw(pole, x, portal, side, dataprocessor)
    pole.wire_offsets = offsets


def set_station_feeder_double(main, sub, portal, sides, settings, dataprocessor, idxlib):
    """feeder.mode double: 같은 빔의 본선·상선 가운데에 전주대용물-2선용 하나 (본선 지지점이 낸다).
    AF 는 가운데 ± af_spacing/2 — 왼쪽 선로가 왼쪽 현수점. 보호선은 1선용과 같이 각자 원래 쪽 바깥 기둥.
    main, sub = (전주, x, 빔)"""
    from core.station.mesh import beam_top

    feeder = settings['feeder']
    beam = main[2]
    index = feeder['frame_double'].get(beam.type)
    half = feeder['af_spacing'] / 2
    base, hangs = _frame_ports(index, idxlib, feeder['frame_base'],
                               [(-half, feeder['af_height_double']), (half, feeder['af_height_double'])])
    dy = beam_top(beam.type, beam.length, settings) - base
    mid = (main[1] + sub[1]) / 2
    for k, (pole, x, _) in enumerate((main, sub)):
        side = 1 if sides.get(pole.uid, pole.side or -1) > 0 else -1
        hang_x, hang_y = hangs[0] if x < mid else hangs[-1]
        af_x = mid + hang_x - x
        pole.equipments = _without_frame(pole)
        if k == 0 and index:
            pole.equipments.append(_frame(index, mid - x, dy, idxlib))
        pole.wire_offsets = {'AF': (round(af_x, 6), round(hang_y + dy, 6)),
                             'FPW': _fpw(pole, x, portal, side, dataprocessor)}
