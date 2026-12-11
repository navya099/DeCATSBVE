"""교량 지선 끝 기초 자동 생성 (코어, GUI 없이 동작)

지선 오브젝트(데이터셋 equipment.지선·봉강지선)는 기둥에서 선로 방향으로 내려가 지면 아래 토공용 콘크리트 앵커
블록에서 끝난다. 교량에서는 그 끝이 교면(RL)에 닿으므로, 지선이 닿는 자리에 교량기초를 세운다 (사용자 결정 2026-12):

    - 대상: 지선설비(장력·인류 지선)·봉강지선(흐름방지) 끝이 데이터셋 guy.structures(기본 교량) 구조물에 닿는 것
      (전주가 아니라 지선 끝 측점의 구조물 — 교량 끝 전주의 지선이 토공에 닿으면 지선 오브젝트의 토공 앵커 그대로)
    - 위치: 지선 설비와 같은 x, 선로 방향으로 guy.foundation_distance(6.9m — 지선 봉강이 RL 에 닿는 곳),
      방향은 지선 회전을 따른다 (회전 0 → 측점 뒤쪽, 180 → 앞쪽). 같은 자리의 지선 둘(장력 지선 + 봉강지선)은 기초 하나
    - 높이: 기초 상단을 그 구조물 기초 상단 높이(mast.foundation_level)에 (카탈로그 'top' 포트 — 전주 기초와 같음)
    - 기초 오브젝트: guy.foundation.<구조물> (없으면 mast.foundation 의 그 구조물 기초). 인덱스가 없으면 만들지 않음
    - 설비(EquipmentDATA, role 기초, spec '지선기초', dpos = 선로 방향 거리)로 달고, run·rebuild 마다 다시 계산한다
"""
from enums.component_role import ComponentRole

SPEC = '지선기초'
TYPE = '지선기초'
GUY_ROLES = (ComponentRole.GUY, ComponentRole.ANTICREEP_GUY)


def _settings(dataprocessor):
    try:
        return dataprocessor.get_guy_foundation()
    except AttributeError:
        return None


def _foundation_y(dataprocessor, idxlib, index, structure):
    """기초 상단을 구조물 기초 상단 높이에 맞춘 오프셋 y (카탈로그에 기초가 없으면 0)"""
    from core.parts.assemble import _clean, _name, foundation_level
    from core.parts.catalog import load_catalog
    level = foundation_level(dataprocessor, structure)
    spec = load_catalog().get(_name(idxlib, index))
    if level is None or spec is None or not spec.has('top'):
        return 0.0
    return float(_clean(level - spec.port('top')[1]))


def _guys(equipments):
    return [e for e in equipments or [] if getattr(e, 'role', '') in GUY_ROLES and isinstance(e.offset, (tuple, list))]


def _attach(equipments, pos, structure_at, settings, dataprocessor, idxlib):
    """설비 목록에서 예전 지선기초를 빼고 지선마다 다시 단다. structure_at(측점) → 구조물. 반환: 단 개수"""
    equipments[:] = [e for e in equipments if getattr(e, 'spec', '') != SPEC and getattr(e, 'type', '') != TYPE]
    from core.equipment.equipment_data import EquipmentDATA
    placed = set()
    for guy in _guys(equipments):
        # 지선 오브젝트는 회전 0 에서 −z(측점 뒤)로 내려간다
        direction = -1 if round(float(guy.rotation)) % 360 != 180 else 1
        dpos = round(direction * settings['distance'], 6)
        structure = structure_at(pos + dpos)
        index = settings['foundation'].get(structure) if structure in settings['structures'] else None
        key = (round(float(guy.offset[0]), 3), dpos)
        if not index or key in placed:
            continue
        placed.add(key)
        y = _foundation_y(dataprocessor, idxlib, index, structure)
        name = idxlib.get_name(index) if idxlib is not None else ''
        equipments.append(EquipmentDATA(name=name, index=index, offset=(guy.offset[0], y), rotation=guy.rotation,
                                         type=TYPE, role=ComponentRole.FOUNDATION, spec=SPEC, dpos=dpos))
    return len(placed)


def attach_guy_foundations(runner):
    """모든 트랙 전주(복주 두 번째 전주 포함)의 지선 끝 기초를 다시 단다. run·rebuild 가 흐름방지 뒤에 부른다.
    반환: 단 기초 수"""
    from core.structure.define_structure import isbridge_tunnel
    settings = _settings(runner.dataprocessor)
    if not settings:
        return 0
    idxlib = getattr(runner, 'idxlib', None)
    by_track = getattr(runner, 'structure_list_by_track', None) or {}
    count = 0
    for track, poles in (runner.poledata or {}).items():
        structures = by_track.get(track, getattr(runner, 'structure_list', None))

        def structure_at(pos, structures=structures, fallback=None):
            return isbridge_tunnel(pos, structures) if structures is not None else fallback
        for pole in poles:
            at = (lambda p, s=pole.structure: structure_at(p, fallback=s))
            if pole.equipments is not None:
                count += _attach(pole.equipments, pole.pos, at, settings, runner.dataprocessor, idxlib)
            twin = getattr(pole, 'twin', None)
            if twin is not None and getattr(twin, 'equipments', None) is not None:
                count += _attach(twin.equipments, pole.pos, at, settings, runner.dataprocessor, idxlib)
    return count
