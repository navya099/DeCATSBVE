"""정거장 단면 구성 — 측점의 레일 위치로 기둥·빔을 정한다 (코어, GUI 없이 동작)

규칙 (docs/station_plan.md, 데이터셋 station)
    - 최외곽 레일 ± 건식게이지(station.gauge, 기본 3.5m)에 기둥
    - 이웃 레일 간격이 station.middle_pole_min_spacing(기본 6m) 이상이면 그 가운데에 중간 기둥 → 빔이 나뉜다
    - 빔 길이 = 기둥 중심 간 거리 (그 길이로 메시를 만든다)
    - 빔 형식은 상한 표(station.beam)에서 길이가 들어가는 첫 형식. 하수강을 달면 max_length_with_hanger
      (트러스빔 18m 초과 → 트러스라멘빔)
    - 가장 긴 형식의 상한도 넘으면 나뉜 빔이 가장 고르게 되는 레일 사이에 중간 기둥을 더 세운다
      (간격이 기준보다 좁으면 경고)
"""
import math

from core.station.station_data import StationBeam, StationColumn, StationPortal


def rail_offset(main_alignment, rail_alignment, pos):
    """측점 pos 에서 레일의 본선 기준 x (우측 +).
    BVE 처럼 블록 시작·끝 점에서 본선 블록 방향의 수직 거리를 구해 블록 안은 선형 보간한다."""
    block = main_alignment.block
    b0 = main_alignment.block_of(pos)
    b1 = min(b0 + block, main_alignment.end)

    def at(station):
        point, _, bearing = main_alignment.locate(station)
        rail = rail_alignment.point(station)
        rad = math.radians(bearing)
        return (rail[0] - point[0]) * math.sin(rad) - (rail[1] - point[1]) * math.cos(rad)

    x0 = at(b0)
    if b1 <= b0:
        return x0
    x1 = at(b1)
    return x0 + (x1 - x0) * (pos - b0) / (b1 - b0)


def track_offset(runner, track, pos):
    """트랙의 본선 기준 x (우측 +) — 본선 0, 그 밖은 트랙 선형과 본선의 거리 (상선 오프셋 방식도 같은 계산)"""
    if track == 'main':
        return 0.0
    from core.model_rebuilder import alignment_for
    return rail_offset(runner.polyline_with_sta, alignment_for(runner, track), pos)


TRACK_GRADE_RUN = 100.0        # 본선과 같은 높이로 이 길이(m) 이상 이어지면 선로 (사면·지형 레일은 잠깐만 같은 높이)
TRACK_CROSS_RUN = 400.0        # 본선 높이를 아래→위(위→아래)로 지나가는 구간은 이 길이 이상이어야 선로 (사면이 절·성토 경계를 지남)


def track_blocks(main, al, tolerance):
    """레일이 선로로 쓰이는 블록 집합: 본선과 높이 차가 tolerance 이내인 블록이 TRACK_GRADE_RUN 이상 이어지거나
    그려지는 구간 전체(짧은 건넘선·연결 레일)일 때. 사면·지형을 레일로 그린 것(서해선 레일 200·201 — 대부분 수 m 아래,
    성토·절토 경계에서만 50m 이하로 같은 높이)이나 다른 높이로 지나는 다른 노선 구간은 빠지고, 같은 높이로 정거장에
    들어오는 다른 노선(한국쾌속철도 레일 38~43)은 그 구간만 들어간다. 같은 높이 구간 앞뒤의 높이 차 부호가 반대면
    (본선 높이를 비스듬히 지나감 — 호남고속 사면 레일 200·201 이 74.3km 절·성토 경계에서 100~150m) TRACK_CROSS_RUN
    이상일 때만 선로. 결과는 레일 선형에 캐시"""
    key = ('_track_blocks', tolerance)
    cached = al.__dict__.get(key)
    if cached is not None:
        return cached
    BLOCK = getattr(al, 'block', 25)
    visible = sorted(getattr(al, 'visible_blocks', None) or [])
    result = set()

    def runs(blocks):
        out = []
        for b in blocks:
            if out and b - out[-1][-1] <= BLOCK + 1e-6:
                out[-1].append(b)
            else:
                out.append([b])
        return out
    for vrun in runs(visible):
        diff = {}
        for b in vrun:
            try:
                diff[b] = al.elevation(b) - main.elevation(b)
            except ValueError:
                diff[b] = None
        for grade in runs([b for b in vrun if diff[b] is not None and abs(diff[b]) <= tolerance]):
            if len(grade) == len(vrun):
                result.update(grade)
                continue
            length = grade[-1] - grade[0] + BLOCK
            before, after = diff.get(grade[0] - BLOCK), diff.get(grade[-1] + BLOCK)
            crossing = before is not None and after is not None and before * after < 0
            if length >= (TRACK_CROSS_RUN if crossing else TRACK_GRADE_RUN) - 1e-6:
                result.update(grade)
    al.__dict__[key] = result
    return result


def rails_at(runner, pos, rail_keys=None):
    """측점에서 레일이 그려지는 선로 {레일 인덱스: x} — 본선(0) + rail_info 레일 (runner.rail_alignments).
    본선과 같은 높이로 이어지는 블록만 선로 (track_blocks — 사면·지형 레일, 다른 높이로 지나는 다른 노선 제외)"""
    from core.alignment.rail_alignment import is_span_visible
    main = runner.polyline_with_sta
    from utils.comom_util import get_block_index
    tolerance = runner.dataprocessor.get_station_settings()['track_height_tolerance']
    block = get_block_index(pos)
    result = {0: 0.0} if is_span_visible(main, pos, None) else {}   # 본선이 보이지 않는 기준선이면 선로 아님
    for key, al in (getattr(runner, 'rail_alignments', None) or {}).items():
        if rail_keys is not None and key not in rail_keys:
            continue
        if is_span_visible(al, pos, None) and block in track_blocks(main, al, tolerance):
            result[key] = rail_offset(main, al, pos)
    if rail_keys is not None and 0 not in rail_keys:
        result.pop(0, None)
    return result


def connected_rails(rails, max_gap, anchor=0):
    """본선(anchor)에서 이웃 레일 간격이 max_gap 이하로 이어지는 레일만 {레일: x}.
    rail_info 에는 다른 노선처럼 수백 m~수 km 떨어진 레일도 있다 — 정거장 단면은 본선과 이어진 선로 무리만"""
    if anchor not in rails:
        if not rails:
            return {}
        anchor = min(rails, key=lambda k: abs(rails[k]))   # 본선이 보이지 않는 구간: 기준선에 가장 가까운 선로
    order = sorted(rails.items(), key=lambda kv: kv[1])
    i = next(k for k, (key, _) in enumerate(order) if key == anchor)
    lo = hi = i
    while lo > 0 and order[lo][1] - order[lo - 1][1] <= max_gap + 1e-9:
        lo -= 1
    while hi < len(order) - 1 and order[hi + 1][1] - order[hi][1] <= max_gap + 1e-9:
        hi += 1
    return dict(order[lo:hi + 1])


def station_rails(runner, pos, max_gap, merge=True, exclude=()):
    """정거장 단면에 넣을 선로 {레일: x} — 레일이 그려지고(rails_at), 본선과 이어진 무리만.
    merge=True 면 같은 위치(0.5m 이내) 레일은 대표 하나로 합친다 (빔 측점 판정·단면용).
    merge=False 는 합치지 않은 전체 (지지점용 — 분기 시작처럼 겹친 선로도 전선이 이어지도록)"""
    rails = connected_rails({k: x for k, x in rails_at(runner, pos).items() if k not in exclude}, max_gap)
    if not merge:
        return rails
    return merge_same_track(rails, runner.dataprocessor.get_station_settings()['same_track_gap'])[0]


def range_rails(runner, positions, max_gap, exclude=None):
    """정거장 범위의 측점별 선로 {측점: {레일: x}} (합치지 않음).
    정거장 선로 = 범위 안 어느 측점에서든 본선과 max_gap 이하로 이어진 선로. 측점마다 그 선로 중 레일이 그려지고
    간격 2 × max_gap 이하로 이어진 것을 넣는다 — 갈라지는 선로가 한 측점에서만 기준을 살짝 넘어 지지점이 빠지는 것을
    막는다 (빠지면 앞뒤 지지점이 이어져 긴 경간이 됨). 수 km 떨어진 다른 노선 레일은 어디서도 이어지지 않아 빠진다"""
    visible = {pos: {k: x for k, x in rails_at(runner, pos).items() if not exclude or k not in exclude(pos)}
               for pos in positions}
    tracks = set()
    for rails in visible.values():
        tracks.update(connected_rails(rails, max_gap))
    return {pos: connected_rails({k: x for k, x in rails.items() if k in tracks}, 2 * max_gap)
            for pos, rails in visible.items()}


def beam_table(settings):
    """빔 계열에 맞는 길이 상한 표: truss = station.beam, pipe = 강관빔 하나 (상한 = pipe_beam 의 가장 긴 것),
    portal = 350급 문형 조립 빔 형식별 SPAN 상한 (core/station/portal_beam.py)"""
    if settings.get('beam_family') == 'portal':
        from core.station.portal_beam import beam_table as portal_table
        return portal_table(settings)
    if settings.get('beam_family') == 'pipe':
        return [{'type': '강관빔', 'max_length': settings['pipe_beam'][-1]['max_length']}]
    return settings['beam']


def beam_type_for(length, beam_table, hanger=True):
    """빔 길이에 맞는 형식 (상한 표에서 처음 들어가는 것). 없으면 None"""
    for row in beam_table:
        limit = row.get('max_length_with_hanger') if hanger and row.get('max_length_with_hanger') else row['max_length']
        if length <= limit + 1e-9:
            return row['type']
    return None


SAME_TRACK_TOLERANCE = 0.5   # 기본값. 정거장은 station.same_track_gap (분기 목처럼 붙은 레일을 한 선로로)


def merge_same_track(rails, tolerance=SAME_TRACK_TOLERANCE):
    """tolerance 안에 붙은 레일 합치기 → ({대표 레일: x}, {대표 레일: [합친 레일]}). 대표는 번호가 작은 레일 (본선 0 우선).
    같은 위치에 겹친 레일과 분기 목처럼 아직 벌어지지 않은 레일 — 평행한 두 선로는 이렇게 가까울 수 없다"""
    kept, merged = {}, {}
    for key, x in sorted(rails.items()):
        same = next((k for k, kx in kept.items() if abs(kx - x) < tolerance), None)
        if same is None:
            kept[key] = x
        else:
            merged.setdefault(same, []).append(key)
    return kept, merged


def _column_spot(lo, hi, obstacles, clearance):
    """두 레일 lo·hi 사이 중간 기둥 자리: 가운데에 가장 가까우면서 모든 선로(lo·hi·obstacles)에서 clearance 이상
    떨어진 x. 그런 자리가 없으면 (선로에서 가장 먼 x, False)"""
    inside = sorted(o for o in obstacles if lo < o < hi)
    mid = (lo + hi) / 2
    edges = [lo, *inside, hi]
    spots = []
    for a, b in zip(edges, edges[1:]):
        left, right = a + clearance, b - clearance
        if left <= right + 1e-9:
            spots.append(min(max(mid, left), right))
    if spots:
        return min(spots, key=lambda x: abs(x - mid)), True
    a, b = max(zip(edges, edges[1:]), key=lambda e: e[1] - e[0])
    return (a + b) / 2, False


def compose_portal(pos, rails, settings, hanger=True, post_number='', obstacles=(), platforms=()):
    """레일 위치 {레일: x} → StationPortal (기둥·빔). settings = DatasetGetter.get_station_settings().
    station.same_track_gap(2.5m) 안에 붙은 레일은 한 선로로 합친다 (StationPortal.merged).
    obstacles: 단면 선로는 아니지만 기둥을 세우면 안 되는 선로의 x (건넘선 — 서해선 홍성 1020m 에서 레일 15·4 사이
    가운데 기둥이 그 사이를 지나는 건넘선 레일 19 위에 섰다).
    platforms: 승강장 범위 [(왼쪽 x, 오른쪽 x)] (core/station/platform.py) — 이웃 두 선로 사이 섬식 승강장이면 간격과
    관계없이 그 승강장 가운데에 중간 기둥(홈겸용주, VE 14). 승강장 위 기둥은 StationColumn.on_platform"""
    if not rails:
        raise ValueError(f'{pos}m: 지지할 선로가 없습니다.')
    all_x = list(rails.values())
    rails, merged = merge_same_track(rails, settings.get('same_track_gap', SAME_TRACK_TOLERANCE))
    order = sorted(rails.items(), key=lambda kv: kv[1])
    xs = [x for _, x in order]
    # 합친 레일(분기 목에서 아직 덜 벌어진 선로)도 기둥 자리를 피한다: 바깥 기둥은 가장 바깥 레일에서, 중간 기둥은 장애물로
    obstacles = list(obstacles) + [x for x in all_x if x not in xs]
    outer_lo, outer_hi = min(all_x), max(all_x)
    gauge = settings['gauge']
    min_gap = settings['middle_pole_min_spacing']
    table = beam_table(settings)
    max_beam = table[-1]['max_length']
    problems = []

    # 중간 기둥: 이웃 레일 간격이 기준 이상인 곳 (가운데 — 사이를 지나는 건넘선이 있으면 그 선로에서도
    # 기준의 절반 이상 떨어진 가운데에 가장 가까운 자리, 그런 자리가 없으면 세우지 않음)
    spot = {i: _column_spot(xs[i], xs[i + 1], obstacles, min_gap / 2) for i in range(len(xs) - 1)}

    def outer_column(edge, side):
        """바깥 기둥: 가장 바깥 레일에서 gauge. 그 자리 가까이(기준의 절반 안)에 다른 선로가 지나면 그 선로 바깥으로"""
        x = edge + side * gauge
        while True:
            near = [o for o in obstacles if abs(o - x) < min_gap / 2 - 1e-9 and (o - edge) * side > 0]
            if not near:
                return x
            x = (max(near) if side > 0 else min(near)) + side * gauge
    splits = {i for i in range(len(xs) - 1) if xs[i + 1] - xs[i] >= min_gap - 1e-9 and spot[i][1]}
    for i in range(len(xs) - 1):          # 섬식 승강장: 그 위에 중간 기둥 (홈겸용주)
        islands = [(lo, hi) for lo, hi in platforms if lo >= xs[i] - 1e-6 and hi <= xs[i + 1] + 1e-6]
        if islands:
            lo, hi = max(islands, key=lambda s: s[1] - s[0])
            spot[i] = ((lo + hi) / 2, True)
            splits.add(i)

    def columns_x(split_set):
        cols = [outer_column(outer_lo, -1)]
        cols += [spot[i][0] for i in sorted(split_set)]
        cols.append(outer_column(outer_hi, 1))
        return cols

    # 가장 긴 빔 상한을 넘으면 그 빔 안에서 가장 넓은 레일 사이에 기둥을 더 세운다
    while True:
        cols = columns_x(splits)
        bounds = [-1] + sorted(splits) + [len(xs) - 1]   # 빔 j 는 레일 bounds[j]+1 .. bounds[j+1]
        too_long = [j for j in range(len(cols) - 1) if cols[j + 1] - cols[j] > max_beam + 1e-9]
        if not too_long:
            break
        j = too_long[0]
        inner = [i for i in range(bounds[j] + 1, bounds[j + 1]) if i not in splits]
        if not inner:
            problems.append(f'{pos}m: 빔 {cols[j + 1] - cols[j]:.2f}m 가 최대 {max_beam:g}m 를 넘지만 '
                            '나눌 레일 사이가 없습니다.')
            break
        # 나뉜 두 빔 중 긴 쪽이 가장 짧아지는 레일 사이 (같으면 더 넓은 사이)
        left, right = cols[j], cols[j + 1]

        def longer_part(k):
            mid = spot[k][0]
            return not spot[k][1], max(mid - left, right - mid), -(xs[k + 1] - xs[k])

        i = min(inner, key=longer_part)
        if not spot[i][1] and xs[i + 1] - xs[i] >= min_gap:
            problems.append(f'{pos}m: 빔 길이 상한({max_beam:g}m) 때문에 레일 {order[i][0]}·{order[i + 1][0]} 사이 '
                            f'건넘선 옆({min_gap / 2:g}m 안)에 중간 기둥')
        if xs[i + 1] - xs[i] < min_gap:
            problems.append(f'{pos}m: 빔 길이 상한({max_beam:g}m) 때문에 간격 {xs[i + 1] - xs[i]:.2f}m 인 '
                            f'레일 {order[i][0]}·{order[i + 1][0]} 사이에 중간 기둥 (기준 {min_gap:g}m 미만)')
        splits.add(i)

    mast = settings['mast']
    split_list = sorted(splits)
    columns = []
    for k, x in enumerate(cols):
        position = 'outer' if k in (0, len(cols) - 1) else 'middle'
        columns.append(StationColumn(x=x, kind=mast['type'], spec=mast['spec'], length=mast['length'],
                                     position=position,
                                     on_platform=any(lo - 0.05 <= x <= hi + 0.05 for lo, hi in platforms)))
    beams = []
    bounds = [-1] + split_list + [len(xs) - 1]
    for j in range(len(cols) - 1):
        length = cols[j + 1] - cols[j]
        beam_type = beam_type_for(length, table, hanger)
        if beam_type is None:
            problems.append(f'{pos}m: 빔 길이 {length:.2f}m 에 맞는 빔 형식이 없습니다 (최대 {max_beam:g}m).')
            beam_type = table[-1]['type']
        if beam_type == '강관빔':      # 2단 강관빔: 받는 기둥을 위 강관이 들어가게 길게 (docs/decisions.md)
            from core.station.mesh import pipe_beam_pole_length, pipe_beam_row
            row = pipe_beam_row(length, settings['pipe_beam'])
            for k in (j, j + 1):
                columns[k].length = pipe_beam_pole_length(row, columns[k].length)
        supported = [order[i][0] for i in range(bounds[j] + 1, bounds[j + 1] + 1)]
        beams.append(StationBeam(start=j, end=j + 1, type=beam_type, length=round(length, 3),
                                 x=cols[j], rails=supported))
    from core.station import portal_beam
    lone = {}
    if any(portal_beam.is_portal(b.type) for b in beams):     # 350급: 포탈빔을 받는 기둥은 H형강주, 길이는 빔 윗면으로
        problems += portal_beam.size_columns(columns, beams, settings, pos)
        columns, beams, lone = drop_short_beams(columns, beams, dict(order), settings)
    return StationPortal(pos=pos, rails=dict(order), columns=columns, beams=beams,
                         post_number=post_number, problems=problems, merged=merged, lone=lone)


def drop_short_beams(columns, beams, rails, settings):
    """포탈빔 형식 최소 SPAN(min_span) 보다 짧고 한 선로만 지지하는 빔은 빼고 그 선로는 가까운 기둥에 바로 단다
    (사용자 결정 2026-12, 호남고속 공주 44035m: 본선 묶음 바깥 선로는 빔 없이 전주). 다른 빔이 남을 때만 —
    단선 단면은 그대로. 빔도 선로도 없게 된 기둥은 뺀다 (기둥 크기는 뺀 빔 기준 그대로).
    반환 (기둥, 빔, {레일: 기둥 번호})"""
    from core.station import portal_beam

    def short(b):
        row = portal_beam.portal_type(b.type, settings) if portal_beam.is_portal(b.type) else None
        return row is not None and len(b.rails) == 1 and b.length < float(row.get('min_span', 0)) - 1e-9
    drop = [b for b in beams if short(b)]
    if not drop or len(drop) == len(beams):
        return columns, beams, {}
    keep = [b for b in beams if not short(b)]
    lone = {}
    for b in drop:
        x = rails[b.rails[0]]
        lone[b.rails[0]] = min((b.start, b.end), key=lambda k: abs(columns[k].x - x))
    used = {k for b in keep for k in (b.start, b.end)} | set(lone.values())
    index = {}
    out = []
    for k, column in enumerate(columns):
        if k in used:
            index[k] = len(out)
            out.append(column)
    for b in keep:
        b.start, b.end = index[b.start], index[b.end]
    return out, keep, {rail: index[k] for rail, k in lone.items()}
