"""포트 조립 3c — 급전선(AF) 현수점은 급전선설비 포트에서 (docs/port_assembly.md 9절 3c, 코어, GUI 없이 동작)

급전선은 전주에 단 급전선설비(급전선현수조립체·터널 급전선지지조립체, 정거장 빔 위 전주대용물)의 클램프에 걸린다.
그래서 AF 시점·종점은 데이터셋 표(wire.offset.AF, station.feeder.frame_base·af_height·af_spacing)가 아니라
그 설비의 포트에서 나온다:

    AF (x, y) = 급전선설비 오프셋 + 미러 × af 포트      (토공·교량: 기둥 축, 터널: 선로 반대쪽 건식게이지)
    전주대용물: 바닥 = beam 포트 (빔 윗면에 놓음), 현수점 = af (1선용) / af_left·af_right (2선용)

카탈로그에 없는 설비(전주대용물-강관빔 등, 메시 없음)나 급전선설비가 없는 전주는 지금처럼 데이터셋 값.
"""
from core.parts.assemble import _clean, _name, component_port, placed_port

AF_PORTS = ('af', 'af_left', 'af_right')


def feeders(pole):
    """전주의 급전선설비 (역할 FEEDER — 현수조립체·터널 지지조립체·전주대용물)"""
    from enums.component_role import ComponentRole
    return [e for e in getattr(pole, 'equipments', None) or [] if getattr(e, 'role', '') == ComponentRole.FEEDER]


def _spec(item, catalog, idxlib=None):
    return catalog.get(getattr(item, 'name', '') or _name(idxlib, getattr(item, 'index', None)))


def feeder_af(pole, catalog=None):
    """전주 급전선설비의 af 포트 레일 좌표 (x, y) — 급전선 시점·종점. 카탈로그에 af 포트가 있는 설비가 없으면 None.
    설비 이름(EquipmentDATA.name)으로 찾는다 (전선 계산에는 인덱스 라이브러리가 없음)"""
    from core.parts.catalog import load_catalog
    catalog = catalog or load_catalog()
    for item in feeders(pole):
        offset = getattr(item, 'offset', None)
        if not isinstance(offset, (tuple, list)):
            continue
        port = placed_port(_spec(item, catalog), offset, getattr(item, 'rotation', 0.0), 'af')
        if port is not None:
            return float(_clean(port[0])), float(port[1])
    return None


def frame_ports(spec):
    """전주대용물 포트 {'beam': y, 'af': [(x, y) …]} (왼쪽부터). 카탈로그에 beam·현수점이 없으면 None"""
    if spec is None or not spec.has('beam'):
        return None
    hangs = [spec.port(p)[:2] for p in AF_PORTS if spec.has(p)]
    return {'beam': spec.port('beam')[1], 'af': sorted(hangs)} if hangs else None


def feeder_misfits(pole, idxlib, catalog, tolerance):
    """전주가 직접 지정한 급전선 시점(PoleDATA.wire_offsets['AF'] — 정거장 빔 지지점·사용자 지정)이 그 전주
    급전선설비의 현수점 어디에도 걸리지 않은 것 [(설비, 지정 (x, y), 가장 가까운 현수점 (x, y), 거리)].
    현수점 포트가 있는 설비가 없으면 점검하지 않는다 (정거장 2선용은 본선 지지점에만 있음)"""
    own = (getattr(pole, 'wire_offsets', None) or {}).get('AF')
    if own is None:
        return []
    points = []
    for item in feeders(pole):
        for port in AF_PORTS:
            p = component_port(item, idxlib, port, catalog) if idxlib is not None else None
            if p is None and isinstance(getattr(item, 'offset', None), (tuple, list)):
                p = placed_port(_spec(item, catalog, idxlib), item.offset, getattr(item, 'rotation', 0.0), port)
            if p is not None:
                points.append((getattr(item, 'name', '') or str(item.index), p))
    if not points:
        return []
    x, y = float(own[0]), float(own[1])
    name, best = min(points, key=lambda t: (t[1][0] - x) ** 2 + (t[1][1] - y) ** 2)
    gap = ((best[0] - x) ** 2 + (best[1] - y) ** 2) ** 0.5
    return [(name, (x, y), best, gap)] if round(gap, 6) > tolerance else []


def describe_feeder(item):
    name, own, best, gap = item
    return (f'급전선 현수점 ({own[0]:g}, {own[1]:g}) 이 {name} 클램프 ({best[0]:g}, {best[1]:g}) 에서 '
            f'{gap:.3f}m 떨어짐 (맞물림 오차)')


def fpw_port(pole, mount='A', catalog=None):
    """보호선이 걸린 밴드의 fpw 포트 레일 좌표 (x, y) (기둥 뒤 0.239):
    타입 B 독립 밴드(보호선용밴드 — 높이 = 데이터셋 보호선 높이)가 있으면 그것, 타입 A(mount 'A')면 가동브래킷용 하부
    밴드 (밴드가 브래킷 하부 고리를 따르므로 보호선도 따라감). 350급 파라메트릭 H형강주는 바깥 플랜지의 지지크램프
    (core/parts/mast350_mesh.fpw_point). 없거나(터널) 카탈로그에 없으면 None → 데이터셋"""
    from core.parts.catalog import load_catalog
    from core.parts.mast350_mesh import fpw_point
    from enums.component_role import ComponentRole
    mast = getattr(pole, 'mast', None)
    point = fpw_point(mast) if mast is not None else None
    if point is not None:
        return point
    catalog = catalog or load_catalog()
    bands = (getattr(mast, 'accessories', None) or []) if mast is not None else []
    roles = (ComponentRole.BAND_FPW, ComponentRole.BAND_BRACKET) if mount == 'A' else (ComponentRole.BAND_FPW,)
    for role in roles:
        for band in bands:
            if getattr(band, 'role', '') != role or not isinstance(band.offset, (tuple, list)):
                continue
            port = placed_port(catalog.get(getattr(band, 'name', '')), band.offset, getattr(band, 'rotation', 0.0), 'fpw')
            if port is not None:
                return float(_clean(port[0])), float(port[1])
    return None
