"""포트 기반 조립 — 전주 (docs/port_assembly.md 9절 3a, 코어, GUI 없이 동작)

전주는 기초 접합부 하나로 선다 (사용자): 기초는 구조물별로 RL(레일 상면) 기준 정해진 높이(데이터셋
mast.foundation_level — 기초 상단)에 상단 포트 'top' 을 맞추고, 기둥은 바닥 포트 'base' 를 기초 'top' 에 맞춘다.
접합점 = (건식게이지, 기초 상단 높이):
    기초 오프셋 = 접합점 − 기초.top        기둥 오프셋 = 접합점 − 기둥.base   (180° 반전이면 포트 x 부호 반대)
메시는 표현 형상일 뿐 — 조립은 카탈로그 값만 쓴다 (사용자 결정). 원형·삼각·사각·H형·조립철주 등 형태나 오브젝트 원점
위치(로컬·레일원점)와 관계없이 그 부품의 포트 값으로 이어진다.
카탈로그에 기둥(또는 기초 상단 높이)이 없으면 None → 호출 측이 지금 방식(MASTBuilder.get_yoffset).
"""


def _name(idxlib, index):
    try:
        return idxlib.get_name(index) if idxlib is not None and index is not None else None
    except Exception:  # noqa: BLE001 - 라이브러리에 없는 인덱스
        return None


def foundation_level(dataprocessor, structure):
    """RL 기준 기초 상단 높이 (데이터셋 mast.foundation_level). 없으면 None"""
    try:
        return dataprocessor.get_foundation_level(structure)
    except (KeyError, AttributeError, TypeError):
        return None


def mast_and_foundation_offsets(dataprocessor, idxlib, mast_index, foundation_index, structure, gauge,
                                rotation=0.0, catalog=None):
    """((기둥 x, 기둥 y), (기초 x, 기초 y)) — 카탈로그로 정할 수 없으면 None"""
    from core.parts.catalog import load_catalog
    catalog = catalog or load_catalog()
    level = foundation_level(dataprocessor, structure)
    mast = catalog.get(_name(idxlib, mast_index))
    if level is None or mast is None or not mast.has('base'):
        return None
    mirror = -1 if abs(float(rotation or 0) % 360 - 180) < 1e-6 else 1
    mast_offset = _attach(gauge, level, mast.port('base'), mirror)
    foundation = catalog.get(_name(idxlib, foundation_index))
    foundation_offset = (_attach(gauge, level, foundation.port('top'), mirror)
                         if foundation is not None and foundation.has('top') else (gauge, 0))
    return mast_offset, foundation_offset


def mast_and_foundation_y(dataprocessor, idxlib, mast_index, foundation_index, structure, catalog=None):
    """(기둥 y, 기초 y) — 카탈로그로 정할 수 없으면 None (높이만 필요한 곳)"""
    placed = mast_and_foundation_offsets(dataprocessor, idxlib, mast_index, foundation_index, structure, 0.0,
                                         catalog=catalog)
    return None if placed is None else (placed[0][1], placed[1][1])


def placed_port(spec, offset, rotation, name):
    """배치된 부품(오프셋·회전)의 포트를 레일 기준 (x, y) 로 — 예: base 로 세운 기둥의 top. 포트가 없으면 None"""
    if spec is None or not spec.has(name):
        return None
    mirror = -1 if abs(float(rotation or 0) % 360 - 180) < 1e-6 else 1
    px, py, _ = spec.port(name)
    return offset[0] + mirror * px, _clean(offset[1] + py)


def component_port(component, idxlib, name, catalog=None):
    """구성품(Mast·MastBase·BracketDATA … — index·offset·rotation)의 포트 레일 좌표. 카탈로그에 없으면 None"""
    from core.parts.catalog import load_catalog
    catalog = catalog or load_catalog()
    if component is None:
        return None
    spec = catalog.get(_name(idxlib, getattr(component, 'index', None)))
    offset = getattr(component, 'offset', None)
    if spec is None or not isinstance(offset, (tuple, list)):
        return None
    return placed_port(spec, offset, getattr(component, 'rotation', 0.0), name)


def _attach(gauge, level, port, mirror):
    """접합점 (gauge, level) 에 포트를 맞춘 오프셋. 포트 x 가 0 이면 건식게이지 그대로 (출력 표기 유지)"""
    px, py, _ = port
    x = gauge if px == 0 else gauge - mirror * px
    return x, _clean(level - py)


def _clean(value):
    """부동소수 잡음 제거, 정수면 int (CSV 표기를 지금 출력과 같게 — 0 / 0.381)"""
    value = round(value, 6)
    return int(value) if value == int(value) else value
