"""포트 조립 3d — 인류 전선 끝은 장력장치·인류장치·흐름방지장치 고리 포트에서 (docs/port_assembly.md 9절 3d, 코어, GUI 없이 동작)

무효 조가선·전차선은 장력장치(또는 인류장치) 고리에, 흐름방지선은 흐름방지장치 고리에 걸린다. 그래서 그 끝 높이·
장치 길이는 코드 상수(utils/comom_util.initialrize_tenstion_device 기본값 6.555·5.563936·6.04784, 에어섹션 짧은
장력 4·5.638094·6.237956, 흐름방지선 5.7)가 아니라 전선이 걸리는 전주에 단 장치의 포트에서 나온다:

    전차선 끝 높이 = 장치 오프셋 y + cw 포트 y,  조가선 = + mw 포트 y,  장치 길이 = cw 포트 z (선로 방향)
    흐름방지선 끝 높이 = 장치 오프셋 y + wire 포트 y

장치는 기둥 축 레일면에 두고 전선 방향으로 회전(yaw)하므로 높이·길이는 회전과 관계없다. 카탈로그에 없는 장치나
장치가 없는 전주는 지금처럼 상수.
"""
from core.parts.assemble import _clean


def _devices(pole, roles):
    return [e for e in getattr(pole, 'equipments', None) or [] if getattr(e, 'role', '') in roles]


def _with_ports(pole, roles, ports, x=None, catalog=None):
    """전주 장치 중 카탈로그에 ports 가 모두 있는 것 (x 를 주면 오프셋 x 가 가장 가까운 것 — 건넘선 여러 개). 없으면 (None, None)"""
    from core.parts.catalog import load_catalog
    catalog = catalog or load_catalog()
    found = []
    for item in _devices(pole, roles):
        spec = catalog.get(getattr(item, 'name', ''))
        offset = getattr(item, 'offset', None)
        if spec is not None and all(spec.has(p) for p in ports) and isinstance(offset, (tuple, list)):
            found.append((item, spec))
    if not found:
        return None, None
    if x is None:
        return found[0]
    return min(found, key=lambda f: abs(float(f[0].offset[0]) - float(x)))


def tension_geometry(pole, x=None, catalog=None):
    """전주 장력장치·인류장치의 {'tension_device_length', 'cw_height', 'mw_height'} (initialrize_tenstion_device 인자).
    장치가 없거나 카탈로그에 없으면 {} (호출하는 쪽 기본값)"""
    from enums.component_role import ComponentRole
    if pole is None:
        return {}
    item, spec = _with_ports(pole, (ComponentRole.TENSION, ComponentRole.DEAD_END), ('cw', 'mw'), x, catalog)
    if item is None:
        return {}
    base = float(item.offset[1])
    return {'tension_device_length': abs(spec.port('cw')[2]),
            'cw_height': float(_clean(base + spec.port('cw')[1])),
            'mw_height': float(_clean(base + spec.port('mw')[1]))}


def anticreep_height(pole, default, catalog=None):
    """전주 흐름방지장치 wire 포트 높이 (흐름방지선 끝). 없으면 default"""
    from enums.component_role import ComponentRole
    if pole is None:
        return default
    item, spec = _with_ports(pole, (ComponentRole.ANTICREEP,), ('wire',), None, catalog)
    if item is None:
        return default
    return float(_clean(float(item.offset[1]) + spec.port('wire')[1]))
