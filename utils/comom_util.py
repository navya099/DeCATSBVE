import re
import math


from utils.math_util import return_new_point


def find_last_block(data):
    """
    데이터 리스트에서 마지막 블록 번호(첫 번째 숫자)를 반환.
    예: ['45676,500,0','4646,366,35'] → 4646
    """
    last_block = None

    for line in data:
        if isinstance(line, str):
            # 문자열 맨 앞의 숫자만 추출 (콤마 앞까지)
            match = re.match(r'(\d+)', line)
            if match:
                last_block = int(match.group(1))

    return last_block

def get_max_span_by_radius(radius):
    """곡선 반경(R)에 따른 최대 경간 (편위·풍압 기준, 설계속도와 무관). 직선(0)은 제한 없음 → 설계속도 한도 적용"""
    radius = abs(radius)
    if radius == 0 or radius >= 1500: return 60
    if radius >= 1000: return 55
    if radius >= 800: return 50
    if radius >= 600: return 45
    if radius >= 400: return 40
    return 35 # 급곡선


def get_max_span_at(pos, design_speed, curvelist=None, structure_list=None):
    """측점의 최대 경간 = min(설계속도 한도(직선 또는 터널), 곡선 반경 한도)

    곡선 한도는 설계속도와 무관하므로, 저속에서 완만한 곡선 경간이 직선 경간보다 길어지지 않도록
    설계속도 한도로 함께 제한한다. 터널 안 곡선도 반경 한도를 적용한다."""
    from core.alignment.define_funtion import iscurve
    from core.structure.define_structure import isbridge_tunnel
    if isbridge_tunnel(pos, structure_list) == '터널':
        limit = get_max_span_tunnel(design_speed)
    else:
        limit = get_max_span_straight(design_speed)
    curve_type, r, _ = iscurve(pos, curvelist)
    if curve_type == '곡선':
        limit = min(limit, get_max_span_by_radius(r))
    return limit


def span_check_points(start, end, block=25):
    """경간 한도를 확인할 측점: 시작점, 경간 안의 블록(25m) 경계, 끝점
    (곡선·구조물은 블록 단위라 블록마다 한 번씩 보면 경간이 걸치는 모든 구간을 본다)"""
    points = [start]
    k = math.floor(start / block) + 1
    while k * block < end:
        points.append(k * block)
        k += 1
    points.append(end)
    return points


def get_max_span_between(start, end, design_speed, curvelist=None, structure_list=None):
    """start~end 경간이 걸치는 모든 측점(시작·안쪽 블록·끝) 중 가장 엄격한 최대 경간"""
    return min(get_max_span_at(p, design_speed, curvelist, structure_list) for p in span_check_points(start, end))


def get_span_from(pos, design_speed, curvelist=None, structure_list=None):
    """pos 에서 시작하는 경간 길이: 경간이 걸치는 시작점·끝점·안쪽 모든 블록의 최대 경간을 넘지 않는 값
    (직선에서 시작해 급곡선·터널 안에서 끝나거나, 경간 가운데에만 짧은 급곡선이 있는 경우 포함)"""
    span = get_max_span_at(pos, design_speed, curvelist, structure_list)
    while True:
        limit = get_max_span_between(pos, pos + span, design_speed, curvelist, structure_list)
        if limit >= span:
            return span
        span = limit


def tunnel_pole_ranges(structure_list, start_m, end_m, portal_distance=5, merge_gap=20, min_inner=10):
    """터널마다 갱구 고정 전주 (시점 고정, 종점 고정) 측점 쌍 — 갱구에서 터널 안쪽 portal_distance(m)

    실무 배치: 터널 시·종점 안쪽에 전주 1개씩을 먼저 고정하고, 그 사이와 바깥은 최대 경간 안에서 배치한다.
    - 간격이 merge_gap 보다 짧은 터널은 한 터널로 본다 (사이 토공에 고정 전주가 겹치지 않게)
    - 길이가 portal_distance*2 보다 짧은 터널은 고정하지 않고, 두 고정 전주 사이가 min_inner 보다 짧으면 가운데 1개
    - 배치 범위(start_m~end_m)에 걸치거나 갱구가 범위 끝에서 portal_distance 안쪽이면 고정하지 않는다
    """
    tunnels = sorted((float(s), float(e)) for _name, s, e in (structure_list or {}).get('tunnel', []))
    merged = []
    for s, e in tunnels:
        if merged and s - merged[-1][1] < merge_gap:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    ranges = []
    for s, e in merged:
        if e - s < 2 * portal_distance or s < start_m + portal_distance or e > end_m - portal_distance:
            continue
        a, b = math.ceil(s + portal_distance), math.floor(e - portal_distance)
        if b - a < min_inner:
            a = b = math.floor((s + e) / 2)
        ranges.append((a, b))
    return ranges


def _fit_first_span(pos, lead, design_speed, curvelist, structure_list):
    """pos 에서 시작하는 첫 경간 최대 길이 l: 실제 경간(pos-lead ~ pos+l, 길이 l+lead)이 최대 경간 안"""
    span = get_max_span_at(pos - lead, design_speed, curvelist, structure_list) - lead
    while True:
        limit = get_max_span_between(pos - lead, pos + span, design_speed, curvelist, structure_list) - lead
        if limit >= span:
            return max(span, 1)
        span = limit


def _fit_last_span(pos, trail, design_speed, curvelist, structure_list):
    """pos 에서 끝나는 마지막 경간 최대 길이 l: 실제 경간(pos-l ~ pos+trail, 길이 l+trail)이 최대 경간 안"""
    span = get_max_span_at(pos + trail, design_speed, curvelist, structure_list) - trail
    while True:
        limit = get_max_span_between(pos - span, pos + trail, design_speed, curvelist, structure_list) - trail
        if limit >= span:
            return max(span, 1)
        span = limit


def _fill_between(a, b, design_speed, curvelist, structure_list):
    """a 다음부터 b 까지(b 포함) 최대 경간으로 배치해 b 에서 정확히 끝냄.
    마지막 경간이 앞 경간의 절반보다 짧으면 두 경간을 고르게 나눈다 (각 경간 한도 안일 때)"""
    points, cur = [], a
    while True:
        span = get_span_from(cur, design_speed, curvelist, structure_list)
        if cur + span >= b:
            break
        cur += span
        points.append(cur)
    if points:
        prev = points[-2] if len(points) > 1 else a
        before, last = cur - prev, b - cur
        if last * 2 < before:
            mid = prev + math.ceil((before + last) / 2)
            if (mid - prev <= get_max_span_between(prev, mid, design_speed, curvelist, structure_list)
                    and b - mid <= get_max_span_between(mid, b, design_speed, curvelist, structure_list)):
                points[-1] = mid
    points.append(b)
    return points


def _fill_open(a, end_m, lead, design_speed, curvelist, structure_list):
    """a 다음부터 end_m 을 넘지 않게 최대 경간으로 배치 (마지막 전주는 종점보다 앞일 수 있음).
    lead: 첫 경간을 이만큼 더 길게 쓰는 트랙이 있을 때(엇갈림) 그 트랙도 한도 안이 되게 줄임"""
    points, cur = [], a
    if lead:
        span = _fit_first_span(cur, lead, design_speed, curvelist, structure_list)
        if cur + span > end_m:
            return points
        cur += span
        points.append(cur)
    while cur < end_m:
        span = get_span_from(cur, design_speed, curvelist, structure_list)
        if cur + span > end_m:
            break
        cur += span
        points.append(cur)
    return points


def _fill_segment(a, b, lead, trail, design_speed, curvelist, structure_list):
    """고정 전주 a~b 사이 배치 (b 포함). lead/trail: 첫/마지막 경간을 엇갈림만큼 길게 쓰는 트랙의 여유"""
    head, tail, lo, hi = [], [], a, b
    if trail:
        span = _fit_last_span(b, trail, design_speed, curvelist, structure_list)
        if b - a > span:
            hi, tail = b - span, [b]
    if lead:
        span = _fit_first_span(a, lead, design_speed, curvelist, structure_list)
        if hi - a > span:
            lo, head = a + span, [a + span]
    body = _fill_between(lo, hi, design_speed, curvelist, structure_list) if hi > lo else []
    return head + body + tail


def distribute_pole_spacing_flexible(start_m, end_m, curvelist=None, structure_list=None, design_speed=0,
                                     fixed_ranges=None, stagger_lead=0, stagger_trail=0, fixed_sections=None):
    """
    시작점부터 측점별 최대 경간(get_span_from)으로 전주를 배치.
    마지막 전주는 종점보다 약간 앞에 위치할 수도 있음.

    fixed_ranges: 터널 갱구 고정 전주 [(시점 고정, 종점 고정)] (tunnel_pole_ranges). 고정 전주에서 정확히 끝나도록
    구간별로 배치하고 터널 안(두 고정 전주 사이)도 그 안에서 최대 경간으로 배치한다.
    stagger_lead/stagger_trail: 고정 범위 안 전주를 트랙별로 -lead/+trail 만큼 옮길 때(엇갈림) 터널 앞뒤 경간도
    옮긴 트랙에서 최대 경간을 넘지 않게 하는 여유 (터널 직전 경간 +trail, 직후 경간 +lead)
    fixed_sections: 지정 위치 구간의 전주 측점 [[측점, …], …] (core.section_layout.plan) — 그대로 놓고 그 사이는 채우지
    않는다 (구간 앞뒤는 고정점까지 정확히 끝나게 채움). 터널 고정 범위와 겹치는 것은 호출 측에서 뺀다

    :param design_speed: 설계속도
    :param structure_list:
    :param curvelist:
    :param start_m: 시작점 (m)
    :param end_m: 끝점 (m)
    :return: 전주 위치 리스트
    """
    start_m = int(start_m)
    end_m = int(end_m)
    args = (design_speed, curvelist, structure_list)
    # 고정점: (측점, 종류, 묶음). 'a' 터널 시점 고정, 'b' 터널 종점 고정, 'ab' 하나뿐인 터널 고정, 's' 구간 전주
    nodes = []
    for a, b in fixed_ranges or ():
        nodes += [(a, 'ab', None)] if b <= a else [(a, 'a', None), (b, 'b', None)]
    for n, group in enumerate(fixed_sections or ()):
        nodes += [(p, 's', n) for p in group]
    nodes.sort(key=lambda node: node[0])
    positions = [start_m]
    cur, lead, last = start_m, 0, None
    for pos, kind, group in nodes:
        if kind == 's' and last is not None and last[1] == 's' and last[2] == group:
            positions.append(pos)               # 같은 구간 전주 사이는 채우지 않음
        else:
            inside = last is not None and last[1] == 'a'      # 터널 고정 범위 안 (엇갈림 여유 없음)
            positions += _fill_segment(cur, pos, 0 if inside else lead,
                                       stagger_trail if kind in ('a', 'ab') else 0, *args)
        cur, last = pos, (pos, kind, group)
        lead = stagger_lead if kind in ('b', 'ab') else 0     # 엇갈림 여유는 터널 종점 직후 경간에만
    positions += _fill_open(cur, end_m, lead, *args)
    return positions


def shift_positions(positions, ranges, offset):
    """고정 범위 [(a, b)] 안(양 끝 포함)의 전주를 offset(m) 만큼 옮긴 목록 (터널 안 트랙별 엇갈림)"""
    if not offset:
        return list(positions)
    return [p + offset if any(a <= p <= b for a, b in ranges) else p for p in positions]


def shift_airjoints(airjoint_list, positions, shifted):
    """에어조인트 구간 [(측점, 구간)] 을 옮긴 트랙 전주 측점으로 (positions[i] → shifted[i])"""
    moved = dict(zip(positions, shifted))
    return [(moved.get(pos, pos), tag) for pos, tag in airjoint_list]


def define_airjoint_section(positions, airjoint_span, tags=None):
    """airjoint_span 배수 근처마다 에어조인트 구간(전주 5개)을 지정. tags: 전주별 구간 값 (기본 단주 2경간)"""
    from enums.section_type import AIRJOINT_SEQUENCE
    tags = tuple(tags or AIRJOINT_SEQUENCE)
    airjoint_list = []  # 결과 리스트

    def is_near_multiple_of_DIG(number, tolerance=100):
        """주어진 수가 1200의 배수에 근사하는지 판별하는 함수"""
        remainder = number % airjoint_span
        return number > airjoint_span and (remainder <= tolerance or remainder >= (airjoint_span - tolerance))

    i = 0  # 인덱스 변수
    while i < len(positions) - 1:  # 마지막 전주는 제외
        pos = positions[i]  # 현재 전주 위치

        if is_near_multiple_of_DIG(pos):  # 조건 충족 시
            next_values = positions[i + 1:min(i + 6, len(positions))]  # 다음 5개 값 가져오기
            # (전주 위치, 태그) 쌍을 리스트에 추가 (최대 5개까지만)
            airjoint_list.extend(list(zip(next_values, tags[:len(next_values)])))

            # 다음 5개의 값을 가져왔으므로 인덱스를 건너뛰기
            i += 5
        else:
            i += 1  # 조건이 맞지 않으면 한 칸씩 이동

    return airjoint_list

def generate_postnumbers(lst):
    postnumbers = []
    prev_km = -1
    count = 0

    for number in lst:
        km = number // 1000  # 1000으로 나눈 몫이 같은 구간
        if km == prev_km:
            count += 1  # 같은 구간에서 숫자 증가
        else:
            prev_km = km
            count = 1  # 새로운 구간이므로 count를 0으로 초기화

        postnumbers.append((number, f'{km}-{count}'))

    return postnumbers

def casting_key_str_to_int(dic):
    return {int(k): v for k, v in dic.items()}

def get_block_index(current_track_position, block_interval=25):
    """현재 트랙 위치를 블록 인덱스로 변환"""
    return math.floor(current_track_position / block_interval + 0.001) * block_interval

def find_post_number(lst, pos):
    for arg in lst:
        if arg[0] == pos:
            return arg[1]

def initialrize_tenstion_device(pos, gauge, currentspan, contact_height, system_heigh, y=0, tension_device_length=6.555, cw_height=5.563936, mw_height= 6.04784):
    """장력장치구간 전차선과 조가선 각도 높이를 반환
    Arguments:
        pos: 현재 측점
        gauge: 현재 건식게이지
        currentspan: 현재 스판
        contact_height: 전차선 높이
        system_heigh: 가고
        y: 보정 높이
        tension_device_length: 장력장치 길이
        cw_height: 전차선 높이
        mw_height: 조가선 높이
    Returns:
        slope_degree1: 전차선 종단각도
        slope_degree2: 조가선 종단각도
        h1: 장력장치 전차선 높이
        h2: 장력장치 조가선 높이
        pererall_d: 보정 거리
        sta2: 보정된 전선 측점

    """
    # 전선 각도
    pererall_d, vertical_offset = return_new_point(gauge, currentspan, tension_device_length)  # 선형 시작점에서 전선까지의 거리

    sta2 = pos + vertical_offset  # 전선 시작 측점

    slope_radian1 = math.atan((cw_height - (contact_height + y)) / currentspan)  # 전차선 각도(라디안)
    slope_radian2 = math.atan((mw_height - (contact_height + system_heigh)) / currentspan)  # 조가선 각도(라디안)

    slope_degree1 = math.degrees(slope_radian1)  # 전차선 각도(도)
    slope_degree2 = math.degrees(slope_radian2)  # 조가선 각도(도)

    return slope_degree1, slope_degree2, cw_height, mw_height ,pererall_d, sta2

def offsets(n, s):
    if n == 1:
        return [0.0]
    if n == 2:
        return [-s * 0.5, s * 0.5]
    return [(i - (n - 1) / 2) * s * 0.5 for i in range(n)]

MAX_SPAN_STRAIGHT = {150: 50, 250: 60, 350: 63}
MAX_SPAN_TUNNEL = {150: 40, 250: 45, 350: 50}


def get_max_span_straight(speed):
    try:
        return MAX_SPAN_STRAIGHT[speed]
    except KeyError:
        raise ValueError(f"지원하지 않는 설계속도입니다(직선 최대경간): {speed}") from None


def get_max_span_tunnel(speed):
    try:
        return MAX_SPAN_TUNNEL[speed]
    except KeyError:
        raise ValueError(f"지원하지 않는 설계속도입니다(터널 최대경간): {speed}") from None
