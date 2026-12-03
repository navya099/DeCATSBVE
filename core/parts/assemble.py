"""포트 기반 조립 — 전주 (docs/port_assembly.md 9절 3a, 코어, GUI 없이 동작)

전주는 기초 접합부 하나로 선다 (사용자): 기초는 구조물별로 RL(레일 상면) 기준 정해진 높이(데이터셋
mast.foundation_level — 기초 상단)에 상단 포트 'top' 을 맞추고, 기둥은 바닥 포트 'base' 를 기초 'top' 에 맞춘다.
    기초 y = 기초 상단 높이 − 기초.top
    기둥 y = 기초 상단 높이 − 기둥.base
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


def mast_and_foundation_y(dataprocessor, idxlib, mast_index, foundation_index, structure, catalog=None):
    """(기둥 y, 기초 y) — 카탈로그로 정할 수 없으면 None"""
    from core.parts.catalog import load_catalog
    catalog = catalog or load_catalog()
    level = foundation_level(dataprocessor, structure)
    mast = catalog.get(_name(idxlib, mast_index))
    if level is None or mast is None or not mast.has('base'):
        return None
    mast_y = _clean(level - mast.port('base')[1])
    foundation = catalog.get(_name(idxlib, foundation_index))
    foundation_y = _clean(level - foundation.port('top')[1]) if foundation is not None and foundation.has('top') else 0
    return mast_y, foundation_y


def _clean(value):
    """부동소수 잡음 제거, 정수면 int (CSV 표기를 지금 출력과 같게 — 0 / 0.381)"""
    value = round(value, 6)
    return int(value) if value == int(value) else value
