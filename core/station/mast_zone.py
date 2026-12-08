"""정거장 평행 구간 개별 전주 — 빔은 분기구간에만 (코어, GUI 없이 동작)

사용자 결정 (2026-12, 호남고속 공주 운전실 영상): 고속선 정거장은 승강장 구간에 빔이 없고 선로마다 개별 전주.
빔은 분기·건넘선에서 갈라진 선로가 본선과 평행해질 때까지만.
    - 평행 판정 (parallel_positions): 측점의 정거장 선로(본선 말고) 모두가 앞뒤 PARALLEL_STEP(25m)에서 본선과의
      간격이 PARALLEL_TOLERANCE 안으로 같고, 분기주축·건넘선 빔 측점이 아니고, 건넘선이 지나지 않는 곳.
      MIN_RUN 개보다 짧게 이어진 평행 측점은 빔 그대로 (분기구간 안 잠깐 평행한 곳)
    - 평행 측점: 본선·상선은 원래 전주(기둥) 그대로, 다른 선로는 본선 전주와 엇갈린 측점(이웃 본선 전주 가운데)에
      개별 전주 (side_mast_positions) — 본선·부본선 사이 틈(6.5m)에 두 전주가 같은 측점에 설 수 없다.
      전주는 본선·상선 쪽(승강장 반대)에, 그 자리가 승강장이거나 다른 선로에서 MAST_CLEARANCE 안이면 반대쪽.
      어느 쪽에도 못 세우는 선로가 있는 측점과 정거장 양 끝 측점(다른 선로 전선의 끝 지지점)은 빔 그대로
"""
from core.station.portal import rails_at, rail_offset

PARALLEL_STEP = 25.0        # 앞뒤 이 거리에서 간격을 비교 (BVE 블록)
PARALLEL_TOLERANCE = 0.05   # 이 안이면 평행 (분기 곡선·직선 갈림은 블록마다 수십 cm 이상 벌어짐)
MIN_RUN = 2                 # 이보다 짧게 이어진 평행 측점은 빔 그대로
MAST_CLEARANCE = 2.5        # 개별 전주와 다른 선로 중심 최소 거리 — 안 되면 그 측점은 건너뜀 (갈라지기 시작한 선로)

BEAM_MODES = {'all': '빔 전 구간', 'turnout': '빔은 분기구간만'}


def check_beam_mode(mode):
    if mode and mode not in BEAM_MODES:
        raise ValueError(f'빔 범위는 {", ".join(BEAM_MODES)} 중 하나: {mode}')
    return mode or ''


def beams_at_turnouts_only(mode, settings):
    """정거장 빔 범위 ('' = 데이터셋 station.beams_at_turnouts_only)"""
    if mode:
        return mode == 'turnout'
    return bool(settings.get('beams_at_turnouts_only', False))


def _parallel(runner, key, pos):
    main = runner.polyline_with_sta
    al = runner.rail_alignments.get(key)
    if al is None:
        return False
    from core.alignment.rail_alignment import is_span_visible
    x = rail_offset(main, al, pos)
    for other in (pos - PARALLEL_STEP, pos + PARALLEL_STEP):
        if not is_span_visible(al, other, None):
            return False
        if abs(rail_offset(main, al, other) - x) > PARALLEL_TOLERANCE:
            return False
    return True


def parallel_positions(runner, positions, all_rails, crossovers=(), fixed=()):
    """빔 측점 중 빔 없이 개별 전주로 할 측점 집합 (평행 구간)"""
    fixed = set(fixed)
    ordered = sorted(positions)
    ends = set(ordered[:1] + ordered[-1:])        # 정거장 양 끝은 빔 — 다른 선로 전선의 시작·끝 지지점
    marks = []
    for pos in ordered:
        rails = all_rails.get(pos) or {}
        ok = (pos not in fixed and pos not in ends and not any(c.covers(pos) for c in crossovers)
              and all(_parallel(runner, key, pos) for key in rails if key != 0)
              and mast_possible(runner, pos, rails))
        marks.append((pos, ok))
    out, run = set(), []
    for pos, ok in marks + [(None, False)]:
        if ok:
            run.append(pos)
            continue
        if len(run) >= MIN_RUN:
            out.update(run)
        run = []
    return out


def side_mast_positions(main_positions, masts):
    """다른 선로 개별 전주 측점: 이웃 본선 전주 사이 가운데 (어느 한쪽이 평행 측점인 경간마다)"""
    ordered = sorted(main_positions)
    return [round((a + b) / 2) for a, b in zip(ordered, ordered[1:]) if a in masts or b in masts]


def mast_side(x, track_xs, platforms, gauge, others=()):
    """개별 전주 방향: 가까운 본선·상선 쪽(승강장 반대)부터, 그 자리가 승강장 위이거나 다른 선로(others 의 x)에서
    MAST_CLEARANCE 안이면 반대쪽. 둘 다 안 되면 None"""
    ref = min(track_xs, key=lambda t: abs(t - x)) if track_xs else 0.0
    first = 1 if ref > x else -1
    for side in (first, -first):
        at = x + side * gauge
        if any(lo - 0.05 <= at <= hi + 0.05 for lo, hi in platforms):
            continue
        if any(abs(o - at) < MAST_CLEARANCE - 1e-9 for o in others):
            continue
        return side
    return None


def _structure_gauge(runner, pos):
    from core.structure.define_structure import isbridge_tunnel
    structure = isbridge_tunnel(pos, runner.structure_list)
    return abs(float(runner.dataprocessor.get_pole_gauge(structure)))


def mast_possible(runner, pos, rails):
    """측점의 다른 선로(본선·상선 말고) 모두 개별 전주를 세울 자리가 있는지"""
    from core.station.platform import platform_spans
    from core.tracks import SUB, rail_index
    sub_key = rail_index(runner, SUB) if runner.poledata.get(SUB) else None
    track_xs = [x for k, x in rails.items() if k in (0, sub_key)]
    platforms = platform_spans(runner, pos)
    gauge = _structure_gauge(runner, pos)
    return all(mast_side(x, track_xs, platforms, gauge, [o for k2, o in rails.items() if k2 != k]) is not None
               for k, x in rails.items() if k not in (0, sub_key))


def add_side_masts(runner, positions, main_poles, masts, station_keys):
    """평행 구간의 다른 선로(railN) 개별 전주를 만든다. positions = 정거장 본선 전주 측점(빔 + 평행),
    main_poles = {측점: 본선 전주}. 반환: 만든 전주 수"""
    from core.pole.manual_pole_processor import ManualPoleProcessor
    from core.station.platform import platform_spans
    from core.tracks import SUB, rail_index, rail_track
    sub_key = rail_index(runner, SUB) if runner.poledata.get(SUB) else None
    made = 0
    for pos in side_mast_positions(positions, masts):
        rails = rails_at(runner, pos)
        track_xs = [x for k, x in rails.items() if k in (0, sub_key)]
        platforms = platform_spans(runner, pos)
        near = min((p for p in positions if p in main_poles), key=lambda p: abs(p - pos))
        for key, x in rails.items():
            if key in (0, sub_key) or key not in station_keys:
                continue
            if any(abs(ox - x) < MAST_CLEARANCE - 1e-9 for k, ox in rails.items() if k != key):
                continue          # 아직 갈라지는 중(분기 목) — 이 경간은 앞뒤 지지점으로
            track = rail_track(key)
            al = runner.rail_alignments[key]
            runner.alignment_by_track[track] = al
            poles = runner.poledata.setdefault(track, [])
            if any(abs(float(p.pos) - pos) < 1 for p in poles):
                continue
            pole = ManualPoleProcessor.create_pole(al, runner.dataprocessor, runner.idxlib, runner.curvelist,
                                                   runner.pitchlist, runner.structure_list, pos,
                                                   f'{main_poles[near].post_number}-{key}M', 0.0, None, 'I',
                                                   track, -1)
            gauge = abs(float(runner.dataprocessor.get_pole_gauge(pole.structure)))
            side = mast_side(x, track_xs, platforms, gauge, [ox for k, ox in rails.items() if k != key])
            if side is None:
                continue          # 다른 선로와 너무 가까움 (분기 목) — 이 경간은 앞뒤 지지점으로
            pole.gauge, pole.side = side * gauge, side
            pole.support = 'mast'
            poles.append(pole)
            made += 1
    return made
