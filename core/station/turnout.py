"""분기기 — 이론교점(분기주축전주 자리) 찾기와 전주 맞추기 (코어, GUI 없이 동작)

참고도면 KR DR E-03190-02 (평면교차 건넘선장치) NOTE 2: 분기주축전주는 분기기 이론교점(Turnout Center)에 위치하여야
한다. 단, 이론교점에서 약 ±2/탄젠트값(tg) 만큼의 오차는 인정 — 표의 x(허용오차): F8(tg 0.1253) 1.6m, F12(0.0834)
2.3m, F15(0.0652) -2.92/+2.69m → 허용오차 = 0.2 / tg (m).
실무 (사용자): 분기기 이론교점에 무조건 전주를 배치하고 현장에 따라 전주 위치를 변경.

이론교점 찾기 (find_turnouts): 선로로 쓰이는 레일(track_blocks)의 그려지는 구간 양 끝이 다른 선로(모선) 위에 있으면
분기. 끝에서 안쪽으로 가며 모선과의 상대 오프셋 d(s) 가 1.0m·2.5m 가 되는 두 점으로 분기선의 직선부를 잡고, 그 직선을
모선(d=0)까지 늘인 점이 이론교점, 기울기가 tg(번수 = 1/tg). BVE 레일은 블록(25m)마다 꺾이는 꺾은선이라 곡선부는 이미
직선 몇 토막이다. tg 가 0.03~0.2 를 벗어나면(레일 번호가 바뀌어 이어지는 레일 등) 분기가 아님.
"""
from dataclasses import dataclass

TAN_RANGE = (0.03, 0.2)       # 분기기 tg 범위 (1/33 ~ 1/5). 밖이면 분기가 아님
NEAR, FAR = 1.0, 2.5          # 직선부를 잡는 상대 오프셋 (m)
TOLERANCE_FACTOR = 0.2        # 허용오차 = 0.2 / tg (도면 '±2/tg', 표 F8 1.6m·F12 2.3m·F15 ≈3m)
MIN_SPACING = 10.0            # 분기주축 전주끼리 이보다 가까우면 한 빔을 같이 씀 (분기가 몰린 사다리꼴 분기)


@dataclass
class Turnout:
    rail: int                 # 분기선 레일
    parent: int               # 모선 (분기기가 놓인 선로)
    center: int               # 이론교점 측점 (정수 m — 경간표가 정수)
    tan: float                # 분기 각 tg
    end: float                # 분기선 레일이 모선에서 떨어지기 시작하는 레일 끝 측점

    @property
    def number(self):
        return round(1 / self.tan)

    @property
    def tolerance(self):
        """이론교점 허용오차 (m)"""
        return TOLERANCE_FACTOR / self.tan

    @property
    def label(self):
        return f'분기 #{self.number} 레일 {self.rail}←{self.parent} 이론교점 {self.center}m (±{self.tolerance:.1f}m)'


def _offset_fn(runner, key, parent):
    from core.station.portal import rail_offset
    main = runner.polyline_with_sta
    al = runner.rail_alignments[key]
    pal = None if parent == 0 else runner.rail_alignments[parent]

    def d(s):
        return rail_offset(main, al, s) - (0.0 if pal is None else rail_offset(main, pal, s))
    return d


def _center(d, end, inward, limit):
    """레일 끝에서 inward(+1/-1) 방향으로 상대 오프셋을 따라가 직선부를 잡고 이론교점·tg. 못 찾으면 None"""
    near = far = None
    s = end
    while (s - end) * inward <= limit:
        try:
            v = d(s)
        except Exception:  # noqa: BLE001 - 선형 범위 밖
            return None
        if near is None and abs(v) >= NEAR:
            near = (s, v)
        elif near is not None and abs(v) >= FAR:
            far = (s, v)
            break
        s += inward
    if near is None or far is None or far[0] == near[0]:
        return None
    slope = (far[1] - near[1]) / (far[0] - near[0])
    if slope == 0:
        return None
    return near[0] - near[1] / slope, abs(slope)


def find_turnouts(runner, start=None, end=None, settings=None):
    """[start, end] 와 겹치는 분기기 목록 (이론교점 순). 전주를 배치한 범위 밖은 뺀다"""
    from core.station.crossover import _runs, _track_at
    from core.station.portal import track_blocks
    from core.station.station_edit import sub_rail
    if not getattr(runner, 'rail_alignments', None):
        return []
    settings = settings or runner.dataprocessor.get_station_settings()
    tolerance = settings['crossover']['match_tolerance']
    main = runner.polyline_with_sta
    poles = [p.pos for p in (runner.poledata or {}).get('main', [])]
    lo, hi = (min(poles), max(poles)) if poles else (main.start, main.end)
    sub_key = sub_rail(runner)
    found = []
    for key, al in sorted(runner.rail_alignments.items()):
        if key in (0, sub_key):
            continue
        blocks = track_blocks(main, al, settings['track_height_tolerance'])
        for a, b in _runs(blocks):
            for tip, inward in ((a, 1), (b, -1)):
                if not (lo <= tip <= hi):
                    continue
                if start is not None and not (start - 50 <= tip <= end + 50):
                    continue
                from core.station.portal import rail_offset
                try:
                    x = rail_offset(main, al, tip)
                except Exception:  # noqa: BLE001
                    continue
                parent = _track_at(runner, min(tip, main.end), x, key, tolerance)
                if parent is None:
                    continue
                got = _center(_offset_fn(runner, key, parent), tip, inward, b - a)
                if got is None:
                    continue
                center, tan = got
                if not (TAN_RANGE[0] <= tan <= TAN_RANGE[1]):
                    continue
                center = int(round(center))
                if start is not None and not (start <= center <= end):
                    continue
                if lo <= center <= hi:
                    found.append(Turnout(key, parent, center, round(tan, 4), tip))
    found.sort(key=lambda t: (t.center, t.rail))
    return found


def turnout_positions(turnouts, min_spacing=MIN_SPACING):
    """분기주축 전주 자리 → [(측점, [Turnout])]. 허용오차 안에 모이거나 min_spacing 보다 가까운 이론교점은 한 자리
    (전주 몇 m 간격으로 세울 수는 없으므로 — 홍성처럼 분기가 몰린 곳). 자리는 이론교점들의 가운데 (정수 m)"""
    groups = []
    for t in sorted(turnouts, key=lambda t: t.center):
        if groups and (t.center - groups[-1][0].center < min_spacing
                       or all(abs(t.center - g.center) <= min(t.tolerance, g.tolerance) for g in groups[-1])):
            groups[-1].append(t)
        else:
            groups.append([t])
    return [(int(round((g[0].center + g[-1].center) / 2)), g) for g in groups]


def out_of_tolerance(pos, group):
    """분기주축 자리가 허용오차를 넘는 분기 (가까운 분기와 빔을 같이 써서)"""
    return [t for t in group if abs(t.center - pos) > t.tolerance + 1e-9]


MIN_SPAN = 20.0               # 다시 배치할 때 이보다 짧은 경간이 생기면 그 사이 전주를 고르게 다시 놓음


def _free(pole, keep):
    """다시 배치해도 되는 전주: 일반개소 기둥 지지이고 고정 자리가 아님"""
    return pole.section is None and getattr(pole, 'support', 'mast') == 'mast' and pole.pos not in keep


def _limit(runner, a, b):
    from utils.comom_util import get_max_span_between
    try:
        return get_max_span_between(a, b, getattr(runner, 'designspeed', None), runner.curvelist,
                                    runner.structure_list)
    except (ValueError, TypeError):
        return 60


def _even(runner, a, b):
    """a~b 를 설계 최대 경간을 넘지 않는 가장 적은 경간 수로 고르게 나눈 안쪽 측점 (정수 m)"""
    n = 1
    while n < 50:
        pts = [a + (b - a) * k / n for k in range(n + 1)]
        pts = [int(round(x)) for x in pts]
        if all(_limit(runner, x, y) >= y - x for x, y in zip(pts, pts[1:])):
            return pts[1:-1]
        n += 1
    return pts[1:-1]


def relayout(runner, track, required, alignment_for, min_span=MIN_SPAN):
    """required 측점에 전주가 있게 하고 (고정 자리), 고정 자리·구간 전주 사이에 너무 짧거나 긴 경간이 생기면
    그 사이 일반 전주를 고르게 다시 놓는다 (실무: 분기기 이론교점에 전주를 두고 현장에 따라 전주 위치를 변경).
    반환: 바뀐 내용 목록"""
    from core.pole.pole_edit import add_pole, delete_pole
    poles = runner.poledata[track]
    al = alignment_for(runner, track)
    keep = set(required)
    notes = []

    def add(pos):
        idx = next((i for i, p in enumerate(poles) if p.pos > pos), len(poles))
        ref = poles[idx - 1] if idx > 0 else poles[idx]
        number = f'{ref.post_number}T'
        while any(p.post_number == number for p in poles):
            number += 'T'
        add_pole(runner, track, pos, number, ref.gauge, ref.base_type, al)
        return number
    for pos in sorted(keep):
        if not any(p.pos == pos for p in poles):
            notes.append(f'[{track}] 전주 {add(pos)} {pos:g}m 추가 (분기주축)')
    lo, hi = min(keep), max(keep)
    # 다시 놓는 범위 끝: 고정 자리에서 min_span 이상 떨어졌거나 움직일 수 없는 첫 전주 (붙어 있던 일반 전주는 다시 놓음)
    before = [p for p in poles if p.pos < lo and (lo - p.pos >= min_span or not _free(p, keep))]
    after = [p for p in poles if p.pos > hi and (p.pos - hi >= min_span or not _free(p, keep))]
    span_lo = before[-1].pos if before else lo
    span_hi = after[0].pos if after else hi
    anchors = sorted({span_lo, span_hi} | keep | {p.pos for p in poles if span_lo <= p.pos <= span_hi
                                                    and not _free(p, keep)})
    for a, b in zip(anchors, anchors[1:]):
        free = [p for p in poles if a < p.pos < b and _free(p, keep)]
        pts = [a] + [p.pos for p in free] + [b]
        spans_ok = all(min_span <= y - x <= _limit(runner, x, y) for x, y in zip(pts, pts[1:]))
        if spans_ok or (b - a < min_span and not free):
            continue
        target = _even(runner, a, b)
        old = [p.pos for p in free]
        if sorted(old) == sorted(target):
            continue
        for pos in target:
            if pos not in old:
                add(pos)
        for pole in [p for p in poles if a < p.pos < b and _free(p, keep) and p.pos not in target]:
            delete_pole(runner, pole)
        notes.append(f'[{track}] {a:g}~{b:g}m 전주 다시 배치: {", ".join(f"{x:g}" for x in old) or "-"} → '
                     f'{", ".join(f"{x:g}" for x in target) or "-"}')
    relayout.last_range = (span_lo, span_hi)
    return notes


def mirror(runner, track, source, lo, hi, alignment_for, visible=None):
    """track 의 lo~hi 전주를 source 트랙 전주 측점과 같게 (정거장 문형 빔은 본선·상선이 같은 측점).
    visible(pos) 가 False 인 측점(상선 레일이 없음)은 건너뜀. 반환: 바뀐 내용 목록"""
    from core.pole.pole_edit import add_pole, delete_pole
    poles = runner.poledata[track]
    al = alignment_for(runner, track)
    target = [p.pos for p in runner.poledata[source] if lo <= p.pos <= hi and (visible is None or visible(p.pos))]
    notes = []
    for pos in target:
        if any(p.pos == pos for p in poles):
            continue
        idx = next((i for i, p in enumerate(poles) if p.pos > pos), len(poles))
        if not poles:
            break
        ref = poles[idx - 1] if idx > 0 else poles[idx]
        number = f'{ref.post_number}T'
        while any(p.post_number == number for p in poles):
            number += 'T'
        add_pole(runner, track, pos, number, ref.gauge, ref.base_type, al)
        notes.append(f'[{track}] 전주 {number} {pos:g}m 추가 (본선과 같은 측점)')
    for pole in [p for p in poles if lo <= p.pos <= hi and p.pos not in target and _free(p, ())]:
        if visible is not None and not visible(pole.pos):
            continue
        try:
            delete_pole(runner, pole)
            notes.append(f'[{track}] 전주 {pole.post_number} {pole.pos:g}m 삭제 (본선과 같은 측점으로)')
        except ValueError:
            pass
    return notes
