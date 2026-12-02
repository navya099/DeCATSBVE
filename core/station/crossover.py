"""건넘선 (짧은 선로) — 정거장 구내로 보고 건넘선 한가운데에 빔을 세운다 (코어, GUI 없이 동작)

실무 (사용자): 건넘선 구간도 정거장 구내. 건넘선 한가운데에 빔을 설치하고, 가운데(건넘선) 선로에는 전차선을
지지하는 애자와 지지금구를 단다 (브래킷이 아님). 실제 노선 예: 호남고속철도 비상건넘선 — 건넘선 가운데 '건넘선빔'.

건넘선 판정 (find_crossovers): 본선·상선이 아닌 레일의 연속으로 그려지는 구간 하나가
    - 길이 station.crossover.max_length(기본 400m) 이하이고
    - 시작점·끝점이 각각 다른 선로 위(그 선로와 match_tolerance 0.6m 이내)이며 두 선로가 서로 다름
가운데(mid) = 레일 x 가 시작·끝 선로 x 의 가운데를 지나는 측점 (1m 단위로 반올림 — 경간표가 정수 m).

건넘선 선로(railN)의 지지점 (PoleDATA.beam_mount):
    'crossover'  빔 측점 — 빔에 매단 현수애자 + 조가선지지금구 (support='beam', 브래킷 없음)
    'track'      구간 안 일반 전주 측점 — 그 전주 브래킷 쪽에서 지지 (전선 지지점만, 오브젝트 없음, support='wire')
    'end'        건넘선 시작·끝 (분기점) — 전선 끝점 (오브젝트 없음, support='wire')
전차선 편위는 0 (PoleDATA.wire_offsets['CW']).
"""
from dataclasses import dataclass

CROSSOVER_MOUNTS = ('crossover', 'track', 'end')
BLOCK = 25


@dataclass
class Crossover:
    rail: int                 # BVE 레일 인덱스
    start: float              # 그려지기 시작하는 측점 (분기점)
    end: float                # 끝 측점
    x_start: float            # 본선 기준 x
    x_end: float
    from_rail: int            # 시작점이 놓인 선로
    to_rail: int              # 끝점이 놓인 선로
    mid: int                  # 가운데 측점 (빔)

    @property
    def length(self):
        return self.end - self.start

    def covers(self, pos):
        return self.start <= pos <= self.end

    @property
    def label(self):
        return f'건넘선 레일 {self.rail} ({self.from_rail}→{self.to_rail}, {self.start:g}~{self.end:g}m, 가운데 {self.mid}m)'


def _runs(visible):
    """그려지는 블록 → 연속 구간 [(시작, 끝)] (끝 = 마지막 블록 + 25)"""
    runs = []
    for b in sorted(visible):
        if runs and b - runs[-1][1] <= BLOCK + 1e-6:
            runs[-1][1] = b + BLOCK
        else:
            runs.append([b, b + BLOCK])
    return [tuple(r) for r in runs]


def _track_at(runner, pos, x, exclude, tolerance):
    """측점에서 x 와 tolerance 안에 있는 다른 선로 (가장 가까운 것). 없으면 None"""
    from core.station.portal import rails_at
    rails = {k: v for k, v in rails_at(runner, pos).items() if k != exclude}
    if not rails:
        return None
    key = min(rails, key=lambda k: abs(rails[k] - x))
    return key if abs(rails[key] - x) <= tolerance else None


def _middle(main, al, start, end, target):
    """레일 x 가 target 을 지나는 측점 (1m 간격으로 찾아 선형 보간, 정수 m)"""
    from core.station.portal import rail_offset
    prev_s, prev_v = None, None
    s = start
    while s <= end + 1e-9:
        v = rail_offset(main, al, s) - target
        if prev_v is not None and (prev_v == 0 or prev_v * v <= 0):
            t = prev_v / (prev_v - v) if prev_v != v else 0.0
            return int(round(prev_s + (s - prev_s) * t))
        prev_s, prev_v = s, v
        s += 1.0
    return int(round((start + end) / 2))


def find_crossovers(runner, start=None, end=None, settings=None):
    """노선(또는 [start, end] 와 겹치는 범위)의 건넘선 목록, 측점 순"""
    from core.station.portal import rail_offset
    if not getattr(runner, 'rail_alignments', None):
        return []
    settings = settings or runner.dataprocessor.get_station_settings()
    opts = settings['crossover']
    from core.station.station_edit import sub_rail
    sub_key = sub_rail(runner)
    main = runner.polyline_with_sta
    # 전주를 배치한 범위 안 건넘선만 (본선이 보이지 않는 구간에는 본선 전주가 없으므로 배치 측점 목록으로)
    poles = list(getattr(runner, 'pole_positions', None) or []) or [p.pos for p in (runner.poledata or {}).get('main', [])]
    lo, hi = (min(poles), max(poles)) if poles else (main.start, main.end)
    out = []
    for key, al in sorted(runner.rail_alignments.items()):
        if key in (0, sub_key) or getattr(al, 'visible_blocks', None) is None:
            continue
        for a, b in _runs(al.visible_blocks):
            if b - a > opts['max_length'] + 1e-9:
                continue
            if start is not None and (b < start or a > end):
                continue
            if a < lo or b > hi:
                continue
            try:
                xa, xb = rail_offset(main, al, a), rail_offset(main, al, b)
                from core.station.portal import track_blocks
                if a not in track_blocks(main, al, settings['track_height_tolerance']):
                    continue          # 본선과 높이가 다른 레일 (사면·지형) — 선로 아님
            except Exception:  # noqa: BLE001 - 끝점 좌표가 없는 레일 (rail_info 끝)
                continue
            fa = _track_at(runner, a, xa, key, opts['match_tolerance'])
            fb = _track_at(runner, min(b, main.end), xb, key, opts['match_tolerance'])
            if fa is None or fb is None or fa == fb:
                continue
            mid = _middle(main, al, a, b, (xa + xb) / 2)
            out.append(Crossover(key, a, b, xa, xb, fa, fb, mid))
    out.sort(key=lambda c: (c.start, c.rail))
    return out


def crossover_keys_at(crossovers, pos):
    """측점에서 건넘선으로 다루는 레일 (일반 정거장 선로·빔 측점 판정에서 뺀다)"""
    return {c.rail for c in crossovers if c.covers(pos)}


def cluster(crossovers, join):
    """구간이 겹치거나 join(m) 안으로 붙은 건넘선끼리 묶음 (가위 건넘선 등) → [[Crossover]]"""
    groups = []
    for c in sorted(crossovers, key=lambda c: c.start):
        if groups and c.start <= max(x.end for x in groups[-1]) + join:
            groups[-1].append(c)
        else:
            groups.append([c])
    return groups
