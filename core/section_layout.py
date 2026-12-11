"""자동 배치 입력: 에어조인트·에어섹션 위치 지정 (코어, GUI 없이 동작)

사용자 결정 2026-12: 실제 노선의 에어조인트·에어섹션은 절대 고정 위치(터널 갱문 전주처럼)다. 실행 설정에 구간 위치를
넣으면 그 구간 전주를 먼저 고정하고 나머지 전주는 고정점 사이를 경간 규칙으로 채운다 (다른 전차선 설계 프로그램 방식).
지정하지 않으면 지금처럼 1600m 배수 근처마다 에어조인트 (utils.comom_util.define_airjoint_section).

구간 하나 (runner.fixed_sections 의 항목, dict):
    kind       구간 종류 id (core.section_edit.SECTION_KINDS — airjoint_2span, airjoint_2span_double_pole,
               airsection_single, airsection_double). 없으면 실행 설정의 에어조인트 형식(단주/복주)
    pos        기준 측점 = 구간 중앙 — 전주가 홀수(5개)면 가운데 전주(3호주), 짝수(이중 에어섹션 8개)면 가운데 경간의 중점
    span       (선택) 구간 안 경간 하나 — 모든 경간을 이 값으로
    positions  (선택) 구간 전주 측점 전부 (시작 전주부터) — 주면 pos·span 은 보지 않음
span·positions 가 없으면 측점별 최대 경간(자동 배치와 같은 규칙)으로 중앙에서 양쪽으로.
"""
MODES = ('max', 'span', 'positions')
MIN_GAP = 10          # 구간 끝 전주와 이 거리 안의 터널 갱구 고정 전주는 뺀다 (짧은 경간 방지, tunnel_pole_ranges min_inner)


def _kinds():
    from core.section_edit import SECTION_KINDS
    return {k: v for k, v in SECTION_KINDS.items() if v.category in ('airjoint', 'airsection')}


def default_kind(airjoint_type):
    return 'airjoint_2span_double_pole' if airjoint_type == 'double_pole' else 'airjoint_2span'


def entry_mode(entry):
    if entry.get('positions'):
        return 'positions'
    if entry.get('span') not in (None, ''):
        return 'span'
    return 'max'


def normalize(entries, airjoint_type='single'):
    """입력 목록 검사·정리 → [dict(kind, pos, span, positions)] (중앙 측점 순). 형식이 틀리면 ValueError"""
    kinds = _kinds()
    out = []
    for n, raw in enumerate(entries or (), start=1):
        if not isinstance(raw, dict):
            raise ValueError(f'구간 위치 {n}번째: {{"kind", "pos", "span", "positions"}} 형식이어야 합니다.')
        kind = raw.get('kind') or default_kind(airjoint_type)
        if kind not in kinds:
            raise ValueError(f'구간 위치 {n}번째: 구간 종류 {kind!r} 는 {", ".join(kinds)} 중 하나여야 합니다.')
        entry = {'kind': kind, 'pos': None, 'span': None, 'positions': None}
        try:
            if raw.get('positions'):
                positions = [float(v) for v in raw['positions']]
                if len(positions) != kinds[kind].n_poles:
                    raise ValueError(f'구간 위치 {n}번째: {kinds[kind].label} 는 전주 {kinds[kind].n_poles}개 측점이 '
                                     f'필요합니다 (받은 값 {len(positions)}개).')
                if any(b <= a for a, b in zip(positions, positions[1:])):
                    raise ValueError(f'구간 위치 {n}번째: 전주 측점은 커지는 순서여야 합니다.')
                entry['positions'] = [_clean(v) for v in positions]
                entry['pos'] = _clean((positions[0] + positions[-1]) / 2)
            else:
                if raw.get('pos') in (None, ''):
                    raise ValueError(f'구간 위치 {n}번째: 중앙 측점(pos)이 필요합니다.')
                entry['pos'] = _clean(float(raw['pos']))
                if raw.get('span') not in (None, ''):
                    span = float(raw['span'])
                    if span <= 0:
                        raise ValueError(f'구간 위치 {n}번째: 경간은 0 보다 커야 합니다.')
                    entry['span'] = _clean(span)
        except (TypeError, ValueError) as e:
            if str(e).startswith('구간 위치'):
                raise
            raise ValueError(f'구간 위치 {n}번째: 측점·경간은 숫자로 입력하세요.') from None
        out.append(entry)
    out.sort(key=lambda e: e['pos'])
    return out


def _clean(value):
    value = float(value)
    return int(value) if value.is_integer() else round(value, 6)


def _max_back(pos, args):
    """pos 에서 끝나는 최대 경간 (경간이 걸치는 블록 모두의 한도 안)"""
    from utils.comom_util import get_max_span_at, get_max_span_between
    span = get_max_span_at(pos, *args)
    while True:
        limit = get_max_span_between(pos - span, pos, *args)
        if limit >= span:
            return span
        span = limit


def _max_middle(center, args):
    """center 를 가운데로 하는 최대 경간 (짝수 전주 구간의 가운데 경간) — 정수 측점이 되게 짝수로"""
    from utils.comom_util import get_max_span_at, get_max_span_between
    span = get_max_span_at(center, *args)
    while True:
        limit = get_max_span_between(center - span / 2, center + span / 2, *args)
        if limit >= span:
            break
        span = limit
    return max(2, int(span) - int(span) % 2)


def section_positions(entry, n_poles, design_speed, curvelist=None, structure_list=None):
    """구간 전주 측점 (시작 전주부터)"""
    from utils.comom_util import get_span_from
    if entry.get('positions'):
        return list(entry['positions'])
    center = entry['pos']
    if entry.get('span'):
        s = entry['span']
        return [_clean(center + (i - (n_poles - 1) / 2) * s) for i in range(n_poles)]
    args = (design_speed, curvelist, structure_list)
    if n_poles % 2:
        back, ahead = [center], [center]
    else:
        half = _max_middle(center, args) / 2
        back, ahead = [_clean(center - half)], [_clean(center + half)]
    for _ in range((n_poles - 1) // 2):
        ahead.append(_clean(ahead[-1] + get_span_from(ahead[-1], *args)))
        back.append(_clean(back[-1] - _max_back(back[-1], args)))
    return back[::-1] + ahead[1:] if n_poles % 2 else back[::-1] + ahead


def plan(entries, start_m, end_m, design_speed, curvelist=None, structure_list=None, span_check=None):
    """구간마다 (kind, 전주 측점 목록) — 배치 범위·겹침·경간 검사. 문제가 있으면 ValueError (모두 모아서).
    span_check(span, pos): 경간표에 없으면 ValueError 를 내는 함수 (데이터셋 전차선 경간표)"""
    from utils.comom_util import get_max_span_between
    kinds = _kinds()
    out, problems, notices = [], [], []
    for entry in entries:
        kind = kinds[entry['kind']]
        positions = section_positions(entry, kind.n_poles, design_speed, curvelist, structure_list)
        label = f'{kind.label} {entry["pos"]:g}m'
        if positions[0] <= start_m or positions[-1] >= end_m:
            problems.append(f'{label}: 구간 전주({positions[0]:g}~{positions[-1]:g}m)가 배치 범위'
                            f'({start_m:g}~{end_m:g}m) 안쪽이어야 합니다 (시작·끝 전주 제외).')
            continue
        if out and positions[0] <= out[-1][1][-1]:
            problems.append(f'{label}: 앞 구간({out[-1][1][0]:g}~{out[-1][1][-1]:g}m)과 겹칩니다.')
            continue
        bad = []
        for a, b in zip(positions, positions[1:]):
            span = _clean(b - a)
            if span_check is not None:
                try:
                    span_check(span, a)
                except ValueError:
                    bad.append(f'{a:g}~{b:g}m {span:g}m')
                    continue
            limit = get_max_span_between(a, b, design_speed, curvelist, structure_list)
            if span > limit:
                notices.append(f'{label}: {a:g}~{b:g}m 경간 {span:g}m 가 설계 최대 경간 {limit:g}m 를 넘습니다.')
        if bad:
            problems.append(f'{label}: 구간 안 경간이 전차선 경간표에 없습니다 — {", ".join(bad)}')
            continue
        out.append((entry['kind'], positions))
    if problems:
        raise ValueError('\n'.join(problems))
    return out, notices


def drop_conflicting_ranges(tunnel_ranges, sections, gap=MIN_GAP):
    """터널 갱구 고정 전주 중 구간 전주 범위(± gap) 안의 것은 뺀다 (구간 전주가 우선). 반환: (남은 범위, 안내 문구)"""
    def blocked(p):
        return any(pos[0] - gap < p < pos[-1] + gap for _, pos in sections)
    out, notices = [], []
    for a, b in tunnel_ranges:
        keep_a, keep_b = not blocked(a), not blocked(b)
        if keep_a and keep_b:
            out.append((a, b))
        elif keep_a or keep_b:
            p = a if keep_a else b
            out.append((p, p))
            notices.append(f'터널 갱구 고정 전주 {b if keep_a else a:g}m 는 지정한 구간과 겹쳐 빼고 구간 전주를 씁니다.')
        else:
            notices.append(f'터널 갱구 고정 전주 {a:g}·{b:g}m 는 지정한 구간과 겹쳐 빼고 구간 전주를 씁니다.')
    return out, notices


def section_list(sections):
    """[(전주 측점, 구간 값)] — PoleProcessor 의 airjoint_list 형식"""
    from core.section_edit import SECTION_KINDS
    out = []
    for kind, positions in sections:
        out += list(zip(positions, SECTION_KINDS[kind].sequence))
    return out


def airsection_modes(sections):
    """{측점: 'single'|'double'} — 에어섹션 전주 (AS1_1~3 은 단일·이중이 같은 값이라 측점으로 구분)"""
    modes = {}
    for kind, positions in sections:
        if kind in ('airsection_single', 'airsection_double'):
            for p in positions:
                modes[p] = 'single' if kind == 'airsection_single' else 'double'
    return modes


__all__ = ['MODES', 'normalize', 'entry_mode', 'default_kind', 'section_positions', 'plan', 'drop_conflicting_ranges',
           'section_list', 'airsection_modes']
