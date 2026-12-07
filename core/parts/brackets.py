"""포트 조립 3b — 브래킷은 곡선당김금구(전차선)와 밴드(기둥) 사이에 놓인다 (docs/port_assembly.md 3절, 코어, GUI 없이 동작)

시공 순서 (사용자): 브래킷 조립 → 곡선당김금구 조립 → 전차선 높이에 맞춰 브래킷을 전주에 댄다 → 밴드 체결.

    곡선당김금구: registration = 전차선 지지점 (편위, h) — 기준 (지금처럼 전선 위치에 놓임)
                  clamp = 꼬리 훅 위끝 → 브래킷 수평 지지관(구간 포트 'steady_arm')에 걸린다
    브래킷 y   = 훅 높이 − 지지관 높이         (전차선 높이에서)
    브래킷 x   = 밴드 ear − 브래킷 고리 x      (기둥에서 — 기둥·고리 사이 거리는 밴드가 정함, 밴드가 있는 전주만)
                 평행틀이 있는 전주는 평행틀 귀 (core/parts/frames.py)
                 터널 Tn 브래킷은 지지금구 블록 면(hanger_upper/lower) = 터널 하수강 플랜지 면(face)
    편위는 클램프를 지지관을 따라 밀어 맞춘다 (150·250급) → 훅이 지지관 선분 안이면 맞물림, 밖이면 "편위 조정 범위 초과"
조가선 지지금구: 'pipe' 포트(조가선 아래 0.1)가 브래킷 상부 파이프(구간 포트 'messenger', 수평관 = 상부 고리 높이)에 걸린다.
    점검만 한다 — 브래킷 높이는 곡선당김금구(전차선)가, 지지금구 높이는 조가선(전차선 + 가고)이 정하므로
    높이가 어긋나면 가고·브래킷 불일치, 파이프 끝 밖이면 조가선 편위가 파이프 범위를 넘음.

옮기지 않는 브래킷: 사용자가 위치를 정한 것(BracketDATA.fixed), 카탈로그에 포트가 없는 것(지금 위치 그대로),
복주 두 번째 전주 브래킷(on_twin — 밴드가 없음). 밴드 높이는 그 다음 core/parts/bands.follow_pole 이 브래킷 고리에 맞춘다.
"""
from core.parts.assemble import _clean, _name, component_port

HOOK = 'clamp'
TUBE = 'steady_arm'
PIPE = 'messenger'      # 브래킷 상부 파이프 (구간 포트) — 조가선 지지금구 'pipe' 포트가 걸림


def _mirror(rotation):
    return -1 if abs(float(rotation or 0) % 360 - 180) < 1e-6 else 1


def steady_arm(bracket):
    """브래킷의 곡선당김금구 (역할 FIT_STEADY 또는 이름). 없으면 None"""
    from enums.component_role import ComponentRole
    for fitting in getattr(bracket, 'fittings', None) or []:
        if getattr(fitting, 'role', '') == ComponentRole.FIT_STEADY or '곡선당김' in str(getattr(fitting, 'label', '')):
            return fitting
    return None


def tube(bracket, idxlib, catalog, segment=TUBE):
    """브래킷 구간 포트(기본: 곡선당김금구 지지관, PIPE: 조가선 지지금구 상부 파이프)의 레일 좌표 (x 작은 쪽, x 큰 쪽, y).
    카탈로그에 없으면 None"""
    spec = catalog.get(_name(idxlib, getattr(bracket, 'index', None)))
    seg = spec.segment(segment) if spec is not None else None
    offset = getattr(bracket, 'offset', None)
    if seg is None or not isinstance(offset, (tuple, list)):
        return None
    m = _mirror(getattr(bracket, 'rotation', 0))
    (x1, y1, _), (x2, _, _) = seg
    a, b = offset[0] + m * x1, offset[0] + m * x2
    return min(a, b), max(a, b), offset[1] + y1


def hook(bracket, idxlib, catalog):
    """곡선당김금구 훅(clamp)의 레일 좌표. 금구가 없거나 카탈로그에 없으면 None"""
    return component_port(steady_arm(bracket), idxlib, HOOK, catalog)


def place_y(bracket, idxlib, catalog):
    """브래킷 높이를 곡선당김금구 훅에 맞춘다 (지지관 높이 = 훅 높이). 반환: 바꿨는지"""
    point, line = hook(bracket, idxlib, catalog), tube(bracket, idxlib, catalog)
    if point is None or line is None:
        return False
    y = _clean(bracket.offset[1] + point[1] - line[2])
    if y == bracket.offset[1]:
        return False
    bracket.offset = (bracket.offset[0], y)
    return True


def place_x(pole, idxlib, catalog):
    """전주 브래킷들의 고리를 평행틀 귀(평행 개소) 또는 밴드 ear 에 맞춘다 (x). 반환: 바꾼 브래킷 수"""
    from core.parts.bands import following_bands
    from core.parts.frames import frame_ear
    ear = frame_ear(pole, idxlib, catalog)
    for band in following_bands(pole) if ear is None else ():
        ear = component_port(band, idxlib, 'ear', catalog)
        if ear is not None:
            break
    if ear is None:
        return 0
    changed = 0
    for bracket in getattr(pole, 'brackets', None) or []:
        if getattr(bracket, 'on_twin', False) or getattr(bracket, 'fixed', False):
            continue
        spec = catalog.get(_name(idxlib, getattr(bracket, 'index', None)))
        if spec is None or not spec.has('hinge_upper'):
            continue
        x = _clean(ear[0] - _mirror(bracket.rotation) * spec.port('hinge_upper')[0])
        if x != bracket.offset[0]:
            bracket.offset = (x, bracket.offset[1])
            changed += 1
    return changed


TUNNEL_PORTS = ('hanger_upper', 'hanger_lower')     # Tn 브래킷 지지금구 블록의 하수강 쪽 면


def tunnel_hanger(pole, bracket, idxlib, catalog):
    """브래킷이 붙는 터널 하수강 (카탈로그에 'face' 포트가 있는 것): 에어조인트·에어섹션 터널은 브래킷 금구(역할 HANGER),
    일반 터널은 전주 기둥 자리(Mast, 역할 HANGER). 없으면 None"""
    from enums.component_role import ComponentRole
    items = [f for f in getattr(bracket, 'fittings', None) or [] if getattr(f, 'role', '') == ComponentRole.HANGER]
    mast = getattr(pole, 'mast', None)
    if mast is not None and getattr(mast, 'role', '') == ComponentRole.HANGER:
        items.append(mast)
    for item in items:
        spec = catalog.get(_name(idxlib, getattr(item, 'index', None)))
        if spec is not None and spec.has('face'):
            return item
    return None


def place_tunnel(pole, idxlib, catalog):
    """터널 브래킷(Tn)의 지지금구 면을 터널 하수강 플랜지 면에 맞댄다 (x — 하수강을 먼저 앵커, 사용자 결정).
    반환: 바꾼 브래킷 수"""
    changed = 0
    for bracket in getattr(pole, 'brackets', None) or []:
        if getattr(bracket, 'on_twin', False) or getattr(bracket, 'fixed', False):
            continue
        spec = catalog.get(_name(idxlib, getattr(bracket, 'index', None)))
        hanger = tunnel_hanger(pole, bracket, idxlib, catalog) if spec is not None and spec.has(TUNNEL_PORTS[0]) else None
        face = component_port(hanger, idxlib, 'face', catalog) if hanger is not None else None
        if face is None:
            continue
        x = _clean(face[0] - _mirror(bracket.rotation) * spec.port(TUNNEL_PORTS[0])[0])
        if x != bracket.offset[0]:
            bracket.offset = (x, bracket.offset[1])
            changed += 1
    return changed


def tunnel_misfits(pole, idxlib, catalog, tolerance):
    """터널 브래킷 지지금구가 하수강 면에서 떨어졌거나(x) 하수강 bottom~top 밖(y)인 것 [(브래킷, 하수강, 포트, dx, 높이, 아래끝, 위끝)]"""
    out = []
    for bracket in getattr(pole, 'brackets', None) or []:
        hanger = tunnel_hanger(pole, bracket, idxlib, catalog)
        face = component_port(hanger, idxlib, 'face', catalog) if hanger is not None else None
        if face is None:
            continue
        lo = component_port(hanger, idxlib, 'bottom', catalog)
        hi = component_port(hanger, idxlib, 'top', catalog)
        for name in TUNNEL_PORTS:
            port = component_port(bracket, idxlib, name, catalog)
            if port is None:
                continue
            dx = port[0] - face[0]
            low = lo is not None and port[1] < lo[1] - tolerance
            high = hi is not None and port[1] > hi[1] + tolerance
            if round(abs(dx), 6) > tolerance or low or high:
                out.append((getattr(bracket, 'bracket_name', '') or str(bracket.index),
                            getattr(hanger, 'name', '') or str(hanger.index), name, dx, port[1],
                            lo[1] if lo else None, hi[1] if hi else None))
    return out


def describe_tunnel(item):
    bracket, hanger, name, dx, y, lo, hi = item
    where = '상부' if name == 'hanger_upper' else '하부'
    if lo is not None and y < lo:
        return f'{bracket} {where} 지지금구 {y:g}m 가 {hanger} 아래끝 {lo:g}m 아래 (시공 불가)'
    if hi is not None and y > hi:
        return f'{bracket} {where} 지지금구 {y:g}m 가 {hanger} 위끝 {hi:g}m 위 (시공 불가)'
    return f'{bracket} {where} 지지금구가 {hanger} 면에서 x {dx:+.3f}m 떨어짐 (맞물림 오차)'


def place_pole(pole, idxlib, catalog):
    """전주 하나의 브래킷 위치 (y: 곡선당김금구, x: 평행틀·밴드·터널 하수강). 반환: 바꾼 브래킷 수"""
    changed = 0
    for bracket in getattr(pole, 'brackets', None) or []:
        if getattr(bracket, 'on_twin', False) or getattr(bracket, 'fixed', False):
            continue
        changed += place_y(bracket, idxlib, catalog)
    return changed + place_x(pole, idxlib, catalog) + place_tunnel(pole, idxlib, catalog)


def arm_misfits(pole, idxlib, catalog, tolerance):
    """곡선당김금구 훅이 브래킷 지지관에 걸리지 않는 브래킷 [(브래킷 이름, 금구 이름, 벗어난 x, 높이 차)]"""
    out = []
    for bracket in getattr(pole, 'brackets', None) or []:
        point, line = hook(bracket, idxlib, catalog), tube(bracket, idxlib, catalog)
        if point is None or line is None:
            continue
        lo, hi, y = line
        dx = point[0] - lo if point[0] < lo else point[0] - hi if point[0] > hi else 0.0
        dy = point[1] - y
        if round(abs(dx), 6) > tolerance or round(abs(dy), 6) > tolerance:
            out.append((getattr(bracket, 'bracket_name', '') or str(bracket.index),
                        str(getattr(steady_arm(bracket), 'label', '')), dx, dy))
    return out


def messenger_fittings(bracket):
    """브래킷의 조가선 지지금구들 (역할 FIT_MW)"""
    from enums.component_role import ComponentRole
    return [f for f in getattr(bracket, 'fittings', None) or [] if getattr(f, 'role', '') == ComponentRole.FIT_MW]


def messenger_misfits(pole, idxlib, catalog, tolerance):
    """조가선 지지금구가 브래킷 상부 파이프에 걸리지 않는 것 [(브래킷 이름, 금구 이름, 벗어난 x, 높이 차)]"""
    out = []
    for bracket in getattr(pole, 'brackets', None) or []:
        line = tube(bracket, idxlib, catalog, PIPE)
        if line is None:
            continue
        lo, hi, y = line
        for fitting in messenger_fittings(bracket):
            point = component_port(fitting, idxlib, 'pipe', catalog)
            if point is None:
                continue
            dx = point[0] - lo if point[0] < lo else point[0] - hi if point[0] > hi else 0.0
            dy = point[1] - y
            if round(abs(dx), 6) > tolerance or round(abs(dy), 6) > tolerance:
                out.append((getattr(bracket, 'bracket_name', '') or str(bracket.index),
                            str(getattr(fitting, 'label', '')), dx, dy))
    return out


def describe_messenger(item):
    bracket, fitting, dx, dy = item
    if abs(dx) > abs(dy):
        return f'{fitting} 가 {bracket} 상부 파이프 끝에서 {abs(dx):.3f}m 벗어남 (조가선 편위가 파이프 범위 초과)'
    return f'{fitting} 가 {bracket} 상부 파이프와 높이 {dy:+.3f}m 어긋남 (가고·브래킷 높이 불일치)'


def describe_arm(item):
    bracket, arm, dx, dy = item
    if abs(dx) > abs(dy):
        return f'{arm} 훅이 {bracket} 지지관 끝에서 {abs(dx):.3f}m 벗어남 (편위 조정 범위 초과)'
    return f'{arm} 훅이 {bracket} 지지관과 높이 {dy:+.3f}m 어긋남 (맞물림 오차)'
