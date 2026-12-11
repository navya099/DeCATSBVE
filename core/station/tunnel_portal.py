"""터널 갱구 빔 — 터널 진입·진출구 바로 앞 전주 1개를 정거장 빔과 같은 빔 지지로 (코어, GUI 없이 동작)

규칙 (사용자 결정)
    - 터널(본선 전주 structure == '터널')이 이어지는 묶음마다 진입구 = 첫 터널 전주 바로 앞 본선 전주,
      진출구 = 마지막 터널 전주 바로 뒤 본선 전주. 상선은 같은 측점(±0.01m)에 전주가 있을 때만 같은 빔에
    - 빔·기둥·하수강은 정거장 빔과 같은 데이터셋 설정 (station: 350급 포탈빔 + H형주 + 하수강, 150/250 트러스빔)
    - 단선도 설치 (선로 하나 — 기둥 두 개 사이 빔 한 개)
    - 정거장 범위 안, 구간(에어조인트·에어섹션 등) 전주, 쌍주, 이미 빔·전선 지지인 전주는 건너뛰고 알림
    - 적용 결과는 runner.tunnel_beams 에 StationRange(측점 하나짜리)로 기록 — 원래 건식게이지를 저장해 해제할 때 되돌린다.
      단면(기둥·빔)은 정거장과 같이 rebuild 의 build_portals 가 다시 구성하고, 출력은 정거장과 따로 '터널갱구' 묶음
편집 뒤에는 호출 측이 rebuild(runner) → MODEL_CHANGED.
"""
from dataclasses import dataclass, field

from core.tracks import MAIN, SUB

TUNNEL = '터널'
SAME_POS = 0.01
TUNNEL_BUNDLE = '터널갱구'


@dataclass
class TunnelGroup:
    """출력 묶음(bve/station_csv.station_bundles)에서 정거장 범위 자리에 쓰는 터널 갱구 빔 묶음"""
    positions: list = field(default_factory=list)
    kind: str = 'tunnel'

    @property
    def bounds(self):
        return (self.positions[0], self.positions[-1]) if self.positions else (0.0, 0.0)


def tunnel_beams(runner):
    """적용한 터널 갱구 빔 [StationRange] (구버전 .dat 는 빈 목록)"""
    if getattr(runner, 'tunnel_beams', None) is None:
        runner.tunnel_beams = []
    return runner.tunnel_beams


def tunnel_beam_positions(runner):
    return {rng.positions[0] for rng in tunnel_beams(runner) if rng.positions}


def find_tunnel_portals(runner):
    """터널 묶음마다 갱구 바로 앞 본선 전주 측점: [(측점, '진입'|'진출', 터널 시작, 터널 끝)]"""
    poles = sorted((runner.poledata or {}).get(MAIN) or [], key=lambda p: p.pos)
    found = []
    i = 0
    while i < len(poles):
        if poles[i].structure != TUNNEL:
            i += 1
            continue
        j = i
        while j + 1 < len(poles) and poles[j + 1].structure == TUNNEL:
            j += 1
        start, end = poles[i].pos, poles[j].pos
        if i > 0:
            found.append((poles[i - 1].pos, '진입', start, end))
        if j + 1 < len(poles):
            found.append((poles[j + 1].pos, '진출', start, end))
        i = j + 1
    return found


def _skip_reason(runner, pole):
    from core.station.station_edit import station_ranges
    if any(a <= pole.pos <= b for a, b in (r.bounds for r in station_ranges(runner))):
        return '정거장 범위 안'
    if getattr(pole, 'twin', None) is not None:
        return '쌍주'
    if getattr(pole, 'support', 'mast') != 'mast':
        return f"이미 {getattr(pole, 'support', '')} 지지"
    return None


def apply_tunnel_beams(runner, alignment_for):
    """모든 터널 갱구 앞 전주를 빔 지지로. 이미 설치한 측점은 그대로. 반환: (새로 설치한 StationRange 목록, 알림).
    중간에 실패하면 적용 전 상태로 되돌리고 예외를 다시 던진다"""
    import copy
    snapshot = copy.deepcopy(runner.poledata), list(tunnel_beams(runner))
    try:
        return _apply(runner, alignment_for)
    except Exception:
        runner.poledata.clear()
        runner.poledata.update(snapshot[0])
        runner.tunnel_beams = snapshot[1]
        raise


def _apply(runner, alignment_for):
    from core.pole.pole_edit import regenerate
    from core.pole.pole_geometry import place_on_alignment, track_lists
    from core.station.station_edit import StationRange, assign_station_mounts

    gauge = runner.dataprocessor.get_station_settings()['bracket_gauge']
    done = tunnel_beam_positions(runner)
    added, notes = [], []
    for pos, kind, start, end in find_tunnel_portals(runner):
        if any(abs(pos - d) < SAME_POS for d in done):
            continue
        where = f'터널 {start:g}~{end:g}m {kind}구 {pos:g}m'
        main = next(p for p in runner.poledata[MAIN] if p.pos == pos)
        reason = _skip_reason(runner, main)
        if reason:
            notes.append(f'{where}: {reason} — 갱구 빔을 세우지 않음')
            continue
        poles = {MAIN: main}
        sub = next((p for p in runner.poledata.get(SUB) or [] if abs(p.pos - pos) < SAME_POS), None)
        if sub is not None:
            reason = _skip_reason(runner, sub)
            if reason:
                notes.append(f'{where}: 상선 전주 {reason} — 본선만 빔에')
            elif sub.pos != pos:
                notes.append(f'{where}: 상선 전주 측점 {sub.pos:g}m 이 달라 본선만 빔에')
            else:
                poles[SUB] = sub
        elif runner.poledata.get(SUB):
            notes.append(f'{where}: 같은 측점 상선 전주가 없어 본선만 빔에')
        rng = StationRange(pos, pos, positions=[pos])
        for pole in poles.values():
            rng.saved_gauges[pole.uid] = pole.gauge
            pole.support = 'beam'
            pole.gauge = gauge * (1 if pole.gauge > 0 else -1)
        notes += assign_station_mounts(runner, rng, alignment_for, regenerate_poles=False)
        for track, pole in poles.items():
            al = alignment_for(runner, track)
            place_on_alignment(pole, al, *track_lists(runner, track))
            regenerate(runner, pole, al)
        tunnel_beams(runner).append(rng)
        done.add(pos)
        added.append(rng)
    return added, notes


def _restore(runner, rng, alignment_for):
    from core.pole.pole_edit import regenerate
    from core.pole.pole_geometry import place_on_alignment, track_lists
    for track in (MAIN, SUB):
        for pole in runner.poledata.get(track) or []:
            if pole.uid not in rng.saved_gauges:
                continue
            al = alignment_for(runner, track)
            pole.support = 'mast'
            pole.beam_mount = 'hanger'
            pole.wire_offsets = None
            pole.gauge = rng.saved_gauges[pole.uid]
            pole.side = 1 if pole.gauge > 0 else -1
            place_on_alignment(pole, al, *track_lists(runner, track))
            regenerate(runner, pole, al)


def remove_tunnel_beams(runner, alignment_for, start=None, end=None):
    """터널 갱구 빔 해제 (start~end 측점만, 없으면 모두): 전주를 원래 건식게이지의 기둥 지지로. 반환: 해제한 개수"""
    keep, removed = [], 0
    for rng in tunnel_beams(runner):
        pos = rng.positions[0] if rng.positions else rng.start
        if start is None or start <= pos <= end:
            _restore(runner, rng, alignment_for)
            removed += 1
        else:
            keep.append(rng)
    runner.tunnel_beams = keep
    return removed
