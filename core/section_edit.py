"""구간 편집 — 에어조인트·에어섹션·흐름방지 구간 조회·추가·삭제 (GUI 없이 동작)

구간 = 연속한 여러 전주를 묶는 설비 단위.
    에어조인트: 인류구간(장력 구간) 구분용. 2경간 단주(전주 5개) / 2경간 복주(지지점 5개, 전주 8개)
    에어섹션:   변전소(SS·SP 등) 위상 구분용. 단일(전주 5개) / 이중(전주 8개)
    흐름방지:   장력 구간 가운데의 흐름방지장치 (전주 3개)

구간 종류는 SECTION_KINDS 등록표로 관리한다. 새 에어조인트 타입(예: 3경간)을 지원하려면
SectionType 에 전주별 구간 값을 추가하고 register_kind() 로 등록하면 된다 (처리 방식이 다르면 processor 지정).
기존 구간은 전주 구간 값의 순서가 등록된 종류와 일치하는지로 찾는다.

기준 전주는 모든 종류에서 '구간 시작 전주'. 편집 함수는 전주 데이터만 바꾸고, 호출 측에서 rebuild 한다.
"""
from dataclasses import dataclass, field
from typing import Callable

from core.airjoint.airjoint_processor import AirJointProcessor
from core.airsection.airsection_processor import AirSectionProcessor
from enums.section_type import (AIRJOINT_DOUBLE_POLE_SEQUENCE, AIRJOINT_SEQUENCE, AIRSECTION_DOUBLE,
                                AIRSECTION_SINGLE, FlowStop, SectionType)

CATEGORY_TEXT = {'airjoint': '에어조인트', 'airsection': '에어섹션', 'flowstop': '흐름방지'}


# ── 구간 종류 등록표 ─────────────────────────────────
@dataclass(frozen=True)
class SectionKind:
    id: str
    label: str                    # 화면 표시 이름
    category: str                 # 'airjoint' | 'airsection' | 'flowstop'
    purpose: str                  # 용도 설명
    sequence: tuple               # 전주별 구간 값 (시작 전주부터)
    processor: Callable | None = field(default=None, compare=False)  # (runner, pole, alignment) → 구성품 생성

    @property
    def n_poles(self):
        return len(self.sequence)


def _airjoint_processor(runner, pole, alignment):
    if hasattr(runner, 'apply_dataset_options'):
        runner.apply_dataset_options()  # 실행 설정의 복주 쌍 전주 간격·급전선설비
    AirJointProcessor.process(pole, alignment, runner.dataprocessor, runner.idxlib)


def _airsection_processor(mode):
    def process(runner, pole, alignment):
        AirSectionProcessor.process(pole, alignment, runner.dataprocessor, runner.idxlib, mode=mode)
    return process


SECTION_KINDS = {}


def register_kind(kind: SectionKind):
    """구간 종류 등록 (새 에어조인트 타입 등). 같은 순서를 쓰는 종류가 이미 있으면 거부"""
    for other in SECTION_KINDS.values():
        if other.sequence == kind.sequence and other.id != kind.id:
            raise ValueError(f'{kind.id}: {other.id} 와 전주 구간 순서가 같아 구분할 수 없습니다.')
    SECTION_KINDS[kind.id] = kind
    return kind


register_kind(SectionKind('airjoint_2span', '에어조인트 (2경간, 전주 5개)', 'airjoint',
                          '인류구간(장력 구간) 구분', AIRJOINT_SEQUENCE, _airjoint_processor))
register_kind(SectionKind('airjoint_2span_double_pole', '복주 에어조인트 (2경간, 지지점 5개·전주 8개)', 'airjoint',
                          '인류구간(장력 구간) 구분 — 2·3·4호주에 전주 2개(브래킷 1개씩), 레거시 방식',
                          AIRJOINT_DOUBLE_POLE_SEQUENCE, _airjoint_processor))
register_kind(SectionKind('airsection_single', '에어섹션 단일 (전주 5개)', 'airsection',
                          '변전소(SS·SP 등) 위상 구분', AIRSECTION_SINGLE, _airsection_processor('single')))
register_kind(SectionKind('airsection_double', '에어섹션 이중 (전주 8개)', 'airsection',
                          '변전소(SS·SP 등) 위상 구분', AIRSECTION_DOUBLE, _airsection_processor('double')))
register_kind(SectionKind('flowstop', '흐름방지 (전주 3개)', 'flowstop',
                          '장력 구간 가운데 흐름방지장치', (FlowStop.START, FlowStop.MIDDLE, FlowStop.END)))


# ── 조회 ────────────────────────────────────────────
@dataclass
class SectionInstance:
    kind: SectionKind | None      # None = 불완전 구간 (순서가 깨진 구간 값)
    track: str
    poles: list

    @property
    def start_pos(self):
        return self.poles[0].pos

    @property
    def end_pos(self):
        return self.poles[-1].pos

    @property
    def label(self):
        return self.kind.label if self.kind else '불완전 구간 (구간 값 순서 불일치)'


def _linked(poles):
    """연속 전주가 실제로 이어져 있는지 (레일 단절 등으로 끊기지 않음)"""
    return all(a.next_pos == b.pos for a, b in zip(poles, poles[1:]))


def _section_kinds():
    """에어조인트·에어섹션 종류 (긴 것 먼저 → 접두가 같은 단일/이중도 정확히 구분)"""
    return sorted((k for k in SECTION_KINDS.values() if k.category != 'flowstop'), key=lambda k: -k.n_poles)


def find_sections(runner, track=None):
    """트랙별 기존 구간 목록 (에어조인트·에어섹션·흐름방지·불완전 구간), 측점 순"""
    out = []
    for t, poles in (runner.poledata or {}).items():
        if track is not None and t != track:
            continue
        i = 0
        while i < len(poles):
            if poles[i].section is None:
                i += 1
                continue
            for kind in _section_kinds():
                group = poles[i:i + kind.n_poles]
                if (len(group) == kind.n_poles and tuple(p.section for p in group) == kind.sequence
                        and _linked(group)):
                    out.append(SectionInstance(kind, t, group))
                    i += kind.n_poles
                    break
            else:  # 어떤 종류와도 맞지 않는 구간 값 → 불완전 구간으로 묶음
                j = i
                while j < len(poles) and poles[j].section is not None:
                    j += 1
                out.append(SectionInstance(None, t, poles[i:j]))
                i = j
        flow = SECTION_KINDS['flowstop']
        for k in range(len(poles) - 2):
            group = poles[k:k + 3]
            if tuple(getattr(p, 'flowstop', None) for p in group) == flow.sequence:
                out.append(SectionInstance(flow, t, group))
    out.sort(key=lambda s: (s.track, s.start_pos))
    return out


# ── 추가 계획(미리보기·검증) ────────────────────────────
@dataclass
class AddPlan:
    kind: SectionKind
    track: str
    poles: list                   # 대상 전주 (시작 전주부터)
    problems: list                # 문제가 있으면 추가 불가

    @property
    def ok(self):
        return not self.problems

    @property
    def assignments(self):
        """[(전주, 현재 구간 표시, 새 구간 값)]"""
        return [(p, p.section or getattr(p, 'flowstop', None), tag) for p, tag in zip(self.poles, self.kind.sequence)]


def plan_add(runner, track, start_pos, kind_id):
    """start_pos 전주부터 kind 구간을 추가할 때 바뀌는 전주와 문제점"""
    kind = SECTION_KINDS[kind_id]
    poles = (runner.poledata or {}).get(track)
    if not poles:
        return AddPlan(kind, track, [], [f'{track} 트랙에 전주가 없습니다.'])
    idx = next((i for i, p in enumerate(poles) if p.pos == start_pos), None)
    if idx is None:
        return AddPlan(kind, track, [], [f'{start_pos}m 에 전주가 없습니다.'])
    group = poles[idx:idx + kind.n_poles]
    problems = []
    if len(group) < kind.n_poles:
        problems.append(f'시작 전주 뒤로 전주가 부족합니다 ({len(group)}/{kind.n_poles}개).')
    if not _linked(group):
        problems.append('대상 전주 사이에 끊긴 경간이 있습니다 (레일 단절 등).')
    if kind.category == 'flowstop':
        busy = [p for p in group if getattr(p, 'flowstop', None) is not None or p.section is not None]
        if busy:
            problems.append('흐름방지는 일반개소에만 설치할 수 있습니다: '
                            + ', '.join(f'{p.post_number}({p.section or p.flowstop})' for p in busy))
    else:
        busy = [p for p in group if p.section is not None]
        if busy:
            problems.append('이미 다른 구간에 속한 전주가 있습니다: '
                            + ', '.join(f'{p.post_number}({p.section})' for p in busy))
    return AddPlan(kind, track, group, problems)


def plan_add_tracks(runner, tracks, start_pos, kind_id):
    """여러 트랙에 같은 측점부터 추가할 때의 계획 목록"""
    return [plan_add(runner, t, start_pos, kind_id) for t in tracks]


# ── 적용 ────────────────────────────────────────────
def apply_add(runner, plan, alignment_for):
    """계획대로 구간 추가 (문제가 있으면 ValueError). 호출 측에서 rebuild"""
    if not plan.ok:
        raise ValueError('\n'.join(plan.problems))
    kind = plan.kind
    if kind.category == 'flowstop':
        start, mid, end = plan.poles
        runner.anticreeping_pr.add_manual_section(plan.track, start.pos, end.pos, mid.pos)
        return
    for pole, tag in zip(plan.poles, kind.sequence):
        pole.section = tag
        pole.flowstop = None
    alignment = alignment_for(runner, plan.track)
    for pole in plan.poles:
        pole.brackets, pole.mast, pole.equipments = [], None, []
        pole.twin = None
        kind.processor(runner, pole, alignment)


def remove(runner, instance, alignment_for):
    """구간 삭제: 전주를 일반개소로 되돌리고 구성품을 자동 재생성 (흐름방지는 장치 제거). 호출 측에서 rebuild"""
    from core.pole import pole_edit
    if instance.kind is not None and instance.kind.category == 'flowstop':
        start, mid, end = instance.poles
        runner.anticreeping_pr.remove_manual_section(instance.track, start.pos, end.pos, mid.pos)
        return
    alignment = alignment_for(runner, instance.track)
    for pole in instance.poles:
        pole.section = None
        pole_edit.regenerate(runner, pole, alignment)


# ── 구간 이동 ────────────────────────────────────────
MOVABLE_CATEGORIES = ('airjoint', 'airsection')


def section_of(runner, pole):
    """전주가 속한 에어조인트·에어섹션 구간 (SectionInstance). 없으면 None"""
    for inst in find_sections(runner, pole.track):
        if inst.kind is not None and inst.kind.category != 'flowstop' and any(p is pole for p in inst.poles):
            return inst
    return None


def shifted_positions(instance, pole, new_pos):
    """경간 유지: 구간 전주 하나(pole)를 new_pos 로 옮길 때 구간 전주 모두의 새 측점 (같은 거리만큼)"""
    from core.pole.pole_edit import _clean_pos
    if not any(p is pole for p in instance.poles):
        raise ValueError(f'{pole.post_number}: 이 구간의 전주가 아닙니다.')
    delta = float(new_pos) - float(pole.pos)
    return [_clean_pos(p.pos + delta) for p in instance.poles]


def _section_moves(instance, positions):
    if instance.kind is None or instance.kind.category not in MOVABLE_CATEGORIES:
        raise ValueError('에어조인트·에어섹션 구간만 통째로 옮길 수 있습니다 '
                         '(흐름방지는 삭제 후 다시 추가, 불완전 구간은 삭제 후 다시 추가).')
    if len(positions) != len(instance.poles):
        raise ValueError(f'측점 {len(instance.poles)}개가 필요합니다 (받은 값 {len(positions)}개).')
    from core.pole.pole_edit import _clean_pos
    try:
        positions = [_clean_pos(v) for v in positions]
    except (TypeError, ValueError):
        raise ValueError('측점은 숫자로 입력하세요.') from None
    moves = [(p, v) for p, v in zip(instance.poles, positions) if v != p.pos]
    if not moves:
        raise ValueError('바뀐 측점이 없습니다.')
    return moves


def check_move(runner, instance, positions, alignment_for):
    """구간 이동 검증 (반영 안 함): 문제 문구 목록 — 비어 있으면 이동 가능"""
    from core.pole.pole_edit import check_moves
    try:
        check_moves(runner, _section_moves(instance, positions), alignment_for(runner, instance.track))
    except ValueError as e:
        return [str(e)]
    return []


def move_section(runner, instance, positions, alignment_for):
    """구간 전주를 한꺼번에 옮긴다. positions: 구간 전주마다 새 측점 (시작 전주부터).
    - 경간 유지(통째 이동): shifted_positions 로 만든 값 — 구간 안 경간 그대로, 바깥 앞뒤 경간만 바뀜
    - 경간 변경: 전주마다 지정한 값
    옮긴 뒤 배치로 한꺼번에 검증 (전주 순서·복주 겹침·경간표 — 중간 단계는 보지 않으므로 순서 걱정 없음).
    구간 소속·구간 브래킷은 그대로, 장력장치 회전각은 새 자리로. 호출 측에서 rebuild. 반환: 안내 문구 목록"""
    from core.pole.pole_edit import move_poles
    return move_poles(runner, _section_moves(instance, positions), alignment_for(runner, instance.track))


@dataclass
class FarMovePlan:
    """구간 멀리 옮기기 미리보기: 구간 전주를 새 측점으로 옮기고, 앞뒤 고정 전주(lo, hi) 사이의 일반 전주를
    최대 경간으로 다시 나눈다 (옛 자리는 채우고, 새 자리에 걸리는 일반 전주는 빠짐). problems 가 있으면 적용 불가"""
    instance: object
    positions: list               # 구간 전주 새 측점
    lo: object                    # 앞쪽 그대로 두는 전주 (다른 구간·흐름방지 등 고정 전주, 선로 끊김·트랙 처음)
    hi: object                    # 뒤쪽 그대로 두는 전주
    old: list                     # 지금 lo~hi 사이 전주 (구간 전주 포함)
    left: list                    # lo ~ 구간 첫 전주 사이 새 일반 전주 측점
    right: list                   # 구간 끝 전주 ~ hi 사이 새 일반 전주 측점
    problems: list
    notices: list

    @property
    def ok(self):
        return not self.problems

    @property
    def normals(self):
        return [p for p in self.old if all(p is not q for q in self.instance.poles)]

    @property
    def layout(self):
        """새 사이 배치 [(전주 또는 None, 측점)] — 기존 일반 전주를 앞에서부터 다시 씀"""
        normals = iter(self.normals)
        def take(pos):
            return next(normals, None), pos
        head = [take(pos) for pos in self.left]
        body = list(zip(self.instance.poles, self.positions))
        return head + body + [take(pos) for pos in self.right]

    @property
    def removed(self):
        used = [p for p, _ in self.layout if p is not None]
        return [p for p in self.normals if all(p is not q for q in used)]

    @property
    def added(self):
        return sum(1 for p, _ in self.layout if p is None)


def _far_end(poles, index, step):
    """index 전주에서 step 방향으로 이어진 일반 전주를 지나 처음 만나는 고정 전주(또는 선로 끊김·트랙 끝 전주)"""
    from core.pole.pole_edit import _respan_fixed
    k = index
    while 0 <= k + step < len(poles):
        a, b = (poles[k + step], poles[k]) if step < 0 else (poles[k], poles[k + step])
        if a.next_pole is not b:
            break
        k += step
        if _respan_fixed(poles[k]):
            break
    return k


def plan_far_move(runner, instance, positions, alignment_for):
    """구간 멀리 옮기기 미리보기 (반영 안 함). positions: 구간 전주마다 새 측점 (shifted_positions 또는 직접 지정).
    앞뒤로 가장 가까운 고정 전주(다른 구간·흐름방지·복주·정거장 빔, 선로 끊김·트랙 끝) 사이에서만 옮길 수 있다.
    반환: FarMovePlan"""
    from core.alignment.alignment import as_alignment
    from core.pole import pole_edit as pe
    _section_moves(instance, positions)                  # 종류·개수·숫자·바뀐 값 검사
    positions = [pe._clean_pos(v) for v in positions]
    group = instance.poles
    poles = runner.poledata[instance.track]
    a = next(i for i, p in enumerate(poles) if p is group[0])
    b = next(i for i, p in enumerate(poles) if p is group[-1])
    problems, notices = [], []
    if any(getattr(p, 'support', 'mast') != 'mast' for p in group):
        problems.append('정거장 빔 지지 구간 전주는 정거장 편집에서 옮기세요.')
    lo_i, hi_i = _far_end(poles, a, -1), _far_end(poles, b, 1)
    lo, hi = poles[lo_i], poles[hi_i]
    plan = FarMovePlan(instance, positions, lo, hi, poles[lo_i + 1:hi_i], [], [], problems, notices)
    if lo is group[0] or hi is group[-1]:
        problems.append(f'구간 {"앞" if lo is group[0] else "뒤"}쪽에 이어진 전주가 없어 주변을 다시 나눌 수 없습니다.')
        return plan
    al = as_alignment(alignment_for(runner, instance.track))
    if not (al.start <= positions[0] and positions[-1] <= al.end):
        problems.append(f'선형 범위({al.start:g}~{al.end:g}m) 밖입니다.')
    edges = [(pos + pe._half_twin(p)[0], pos + pe._half_twin(p)[1]) for p, pos in zip(group, positions)]
    if any(x[1] >= y[0] for x, y in zip(edges, edges[1:])):
        problems.append('구간 전주 측점은 순서대로 커져야 합니다 (복주는 전주끼리 겹치지 않게).')
    if lo.pos + pe._half_twin(lo)[1] >= edges[0][0]:
        problems.append(f'앞쪽 고정 전주 {lo.post_number}({lo.pos:g}m{_why_fixed(lo)})를 넘어갈 수 없습니다 '
                        f'— {lo.pos:g}m 보다 뒤로.')
    if hi.pos + pe._half_twin(hi)[0] <= edges[-1][1]:
        problems.append(f'뒤쪽 고정 전주 {hi.post_number}({hi.pos:g}m{_why_fixed(hi)})를 넘어갈 수 없습니다 '
                        f'— {hi.pos:g}m 보다 앞으로.')
    if problems:
        return plan
    plan.left = pe._respan_positions(runner, instance.track, lo.pos, positions[0], pe.RESPAN_MAX, None)
    plan.right = pe._respan_positions(runner, instance.track, positions[-1], hi.pos, pe.RESPAN_MAX, None)
    points = [lo.pos, *plan.left, *positions, *plan.right, hi.pos]
    problems += pe._chain_span_problems(runner, points, lo.structure, notices)
    return plan


def _why_fixed(pole):
    if pole.section is not None:
        return f', {pole.section}'
    if getattr(pole, 'flowstop', None) is not None:
        return f', {pole.flowstop}'
    if pole.twin is not None:
        return ', 복주'
    if getattr(pole, 'support', 'mast') != 'mast':
        return ', 정거장 빔'
    return ', 선로 끝'


def far_move_section(runner, plan, alignment_for):
    """plan_far_move 미리보기를 반영 (구간 전주 이동 + 앞뒤 일반 전주 다시 나눔). 호출 측에서 rebuild. 반환: 안내 문구"""
    from core.pole.pole_edit import apply_layout
    if not plan.ok:
        raise ValueError('\n'.join(plan.problems))
    return apply_layout(runner, plan.lo, plan.hi, plan.old, plan.layout,
                        alignment_for(runner, plan.instance.track)) + plan.notices


def kind_of_pole(runner, pole):
    """전주가 속한 구간 종류 (에어조인트·에어섹션). 없으면 None"""
    for inst in find_sections(runner, pole.track):
        if inst.kind is not None and inst.kind.category != 'flowstop' and any(p is pole for p in inst.poles):
            return inst.kind
    return None


def section_tag_label(tag):
    return str(tag) if tag else '일반개소'


__all__ = ['SECTION_KINDS', 'SectionKind', 'register_kind', 'SectionInstance', 'find_sections', 'AddPlan',
           'plan_add', 'plan_add_tracks', 'apply_add', 'remove', 'kind_of_pole', 'CATEGORY_TEXT',
           'section_of', 'shifted_positions', 'check_move', 'move_section', 'FarMovePlan', 'plan_far_move',
           'far_move_section',
           'SectionType']
