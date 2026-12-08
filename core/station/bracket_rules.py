"""정거장 빔 브래킷 설치 규칙 — 단면(StationPortal)의 선로마다 브래킷을 어디에 다는지 정한다 (코어, GUI 없이 동작)

참고도면 KR DR E-03080-03·04·36 (역구내 트러스빔·트러스라멘빔·강관빔 + 하수강): 두 선로 가운데에 하수강 1개,
양쪽으로 가동브래킷 2개를 등을 맞대어 단다. 실무는 현장마다 달라 표준이 없으므로 짝짓기·남는 선로 처리는 옵션.

    pairing (짝짓기)        'outer' 바깥 선로(기둥 옆)는 기둥에 직접, 안쪽 선로끼리 가까운 쌍부터 (기본, 사용자 결정 —
                            실무는 바깥 선로를 기둥 브래킷으로, 하수강은 안쪽 짝 선로만) /
                            'nearest' 선로간격이 가까운 쌍부터 / 'left' 왼쪽부터 둘씩
    single  (남는 선로)     'hanger' 자기 하수강(가까운 기둥 쪽, station.bracket_gauge) /
                            'column' 이웃 기둥에 직접 (기둥 옆 선로만 — 아니면 하수강)

짝은 같은 빔(같은 두 기둥 사이) 안의 이웃 선로끼리만 짓는다 (하수강은 빔에 매달므로).
결과 Mount.kind: 'hanger'(하수강을 내는 지지점) / 'shared'(짝 선로의 하수강에 브래킷만) / 'column'(기둥에 브래킷)
"""
from dataclasses import dataclass

PAIRING_RULES = {'outer': '바깥 선로는 기둥, 안쪽은 가까운 쌍부터', 'nearest': '선로간격이 가까운 쌍부터',
                 'left': '왼쪽부터 둘씩'}
SINGLE_RULES = {'hanger': '하수강으로 지지', 'column': '기둥에 직접'}
FEEDER_MODES = {'single': '선로마다 1선용', 'double': '본선·상선 2선용 하나'}
DEFAULT_PAIRING = 'outer'
DEFAULT_SINGLE = 'hanger'
GAUGE_WARNING = 0.3     # 짝 선로간격의 절반이 정거장 브래킷 기준(bracket_gauge)과 이만큼 넘게 다르면 알림 (m)


@dataclass
class Mount:
    kind: str               # hanger / shared / column
    x: float                # 브래킷을 다는 곳(하수강·기둥)의 본선 기준 x
    partner: int | None = None   # 하수강을 같이 쓰는 레일

    def gauge(self, rail_x):
        """선로 중심 → 지지점 거리 (부호: 왼쪽 −, 오른쪽 +) = 전주 건식게이지"""
        return self.x - rail_x


def check_rules(pairing, single):
    if pairing not in PAIRING_RULES:
        raise ValueError(f'브래킷 짝짓기 규칙은 {", ".join(PAIRING_RULES)} 중 하나: {pairing}')
    if single not in SINGLE_RULES:
        raise ValueError(f'남는 선로 규칙은 {", ".join(SINGLE_RULES)} 중 하나: {single}')


def check_feeder_mode(mode):
    if mode not in FEEDER_MODES:
        raise ValueError(f'급전선 전주대용물 방식은 {", ".join(FEEDER_MODES)} 중 하나: {mode}')


def check_middle_spacing(value):
    """정거장별 중간 기둥 간격 (0 = 데이터셋 station.middle_pole_min_spacing). 음수·숫자 아님이면 ValueError"""
    try:
        value = float(value or 0)
    except (TypeError, ValueError):
        raise ValueError(f'중간 기둥 간격은 숫자여야 합니다: {value}')
    if value < 0:
        raise ValueError(f'중간 기둥 간격은 0(기본값) 이상이어야 합니다: {value:g}')
    return value


def with_middle_spacing(settings, value):
    """정거장 설정에 정거장별 중간 기둥 간격을 덮어씀 (0 이면 그대로). 원래 settings 는 바꾸지 않음"""
    if not value:
        return settings
    return {**settings, 'middle_pole_min_spacing': float(value)}


def pair_tracks(xs, pairing, barriers=()):
    """정렬된 선로 x 목록 → 짝 [(i, i+1), ...] (이웃끼리만). barriers: 사이에 있으면 짝짓지 않는 x (건넘선 —
    가운데에 건넘선 애자가 오므로 하수강을 같이 쓸 수 없다)"""
    def open_gap(i):
        return not any(xs[i] < b < xs[i + 1] for b in barriers)
    if pairing == 'left':
        pairs, i = [], 0
        while i < len(xs) - 1:
            if open_gap(i):
                pairs.append((i, i + 1))
                i += 2
            else:
                i += 1
        return pairs
    taken, pairs = set(), []
    for gap, i in sorted((xs[i + 1] - xs[i], i) for i in range(len(xs) - 1) if open_gap(i)):
        if i not in taken and i + 1 not in taken:
            taken.update((i, i + 1))
            pairs.append((i, i + 1))
    return sorted(pairs)


def assign_mounts(portal, pairing, single, bracket_gauge, barriers=(), column_gauge=None):
    """단면의 선로별 브래킷 지지점 → ({레일: Mount}, [알림]). 같은 위치라 합친 레일은 대표 레일과 같은 지지점.
    column_gauge: 'outer' 에서 기둥에 직접 다는 선로의 최대 기둥 거리 (그보다 멀거나 사이에 건넘선이 지나면 하수강)"""
    check_rules(pairing, single)
    mounts, notes = {}, []
    for beam in portal.beams:
        left, right = portal.columns[beam.start].x, portal.columns[beam.end].x
        keys = sorted(beam.rails, key=lambda k: portal.rails[k])
        xs = [portal.rails[k] for k in keys]
        paired = set()
        if pairing == 'outer':
            # 기둥 옆 선로: 기둥에서 column_gauge 안이고 사이에 건넘선이 없으면 기둥에 직접
            limit = column_gauge if column_gauge is not None else float('inf')
            for i, column in ((0, left), (len(xs) - 1, right)):
                if i in paired or abs(xs[i] - column) > limit + 1e-6:
                    continue
                if any(min(xs[i], column) < b < max(xs[i], column) for b in barriers):
                    continue
                mounts[keys[i]] = Mount('column', column)
                paired.add(i)
            inner = [i for i in range(len(xs)) if i not in paired]
            pairs = [(inner[a], inner[b]) for a, b in pair_tracks([xs[i] for i in inner], 'nearest', barriers)]
        else:
            pairs = pair_tracks(xs, pairing, barriers)
        for i, j in pairs:
            mid = (xs[i] + xs[j]) / 2
            mounts[keys[i]] = Mount('hanger', mid, keys[j])
            mounts[keys[j]] = Mount('shared', mid, keys[i])
            paired.update((i, j))
            half = (xs[j] - xs[i]) / 2
            if abs(half - bracket_gauge) > GAUGE_WARNING:
                notes.append(f'{portal.pos}m: 레일 {keys[i]}·{keys[j]} 하수강까지 {half:.2f}m '
                             f'(정거장 브래킷 기준 {bracket_gauge:g}m)')
        for i, key in enumerate(keys):
            if i in paired:
                continue
            x = xs[i]
            near_left = (x - left) <= (right - x)
            if single == 'column':
                # 기둥과 이 선로 사이에 다른 선로가 없어야 기둥에 바로 단다
                candidates = ([left] if i == 0 else []) + ([right] if i == len(keys) - 1 else [])
                if candidates:
                    column = min(candidates, key=lambda c: abs(c - x))
                    mounts[key] = Mount('column', column)
                    continue
                notes.append(f'{portal.pos}m: 레일 {key} 은(는) 기둥 옆 선로가 아니라 하수강으로 지지')
            mounts[key] = Mount('hanger', x - bracket_gauge if near_left else x + bracket_gauge)
    for key, k in (getattr(portal, 'lone', None) or {}).items():     # 빔 없이 기둥에 바로 (portal.drop_short_beams)
        mounts[key] = Mount('column', portal.columns[k].x)
    for rep, others in portal.merged.items():
        for key in others:
            if rep in mounts:        # 붙은 선로: 대표 선로 지지점에 두 번째 브래킷 (하수강은 대표 것)
                kind = 'column' if mounts[rep].kind == 'column' else 'shared'
                mounts[key] = Mount(kind, mounts[rep].x, rep)
    return mounts, notes


def describe_mounts(portal, mounts):
    """미리보기 문구: '0+1 하수강(+2.15) | 2 기둥(+9.50)'"""
    parts, done = [], set()
    for key, x in sorted(portal.rails.items(), key=lambda kv: kv[1]):
        if key in done or key not in mounts:
            continue
        m = mounts[key]
        if m.kind == 'column':
            parts.append(f'{key} 기둥({m.x:+.2f})')
        elif m.partner is not None:
            parts.append(f'{key}+{m.partner} 하수강({m.x:+.2f})')
            done.add(m.partner)
        else:
            parts.append(f'{key} 하수강({m.x:+.2f})')
        done.add(key)
    return ' | '.join(parts)
