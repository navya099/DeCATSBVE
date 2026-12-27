"""구버전 .dat 의 350급 평행 개소(에어조인트·에어섹션 2·3·4호주)를 지금 방식으로 올린다 (코어, GUI 없이 동작)

예전 버전이 저장한 전주는 지금과 세 가지가 달라 가동브래킷 계산(core/parts/cantilever350_poles.py)에서 빠지거나 어긋난다:
    1. F형(무효선 인상) 브래킷에 형식(I/O)이 없음 → 짝을 못 찾아 라이브러리 오브젝트(578~583)로 남음
    2. 평행틀이 상·하부로 나뉘기 전의 한 덩어리(587~590) → 계산한 고리 높이에 맞출 수 없음
    3. 2·4호주 금구가 그때 데이터셋 자리 → 전선은 재계산 때 지금 자리로 만들어져 금구만 떨어짐
사용자가 고친 것은 두고 (한 덩어리 평행틀은 attach 'hinge_upper' 인 것만, 금구는 옛 기본값과 똑같은 것만) 여러 번 불러도 같다.
데이터셋을 지금 것으로 바꾼 뒤라야 하므로 normalize 가 아니라 assemble_cantilevers 에서 부른다.
"""
from enums.component_role import ComponentRole
from enums.section_type import SectionType, section_role

# 그때 350급 데이터셋 (편위 크기, 전차선 들림): 이 값 그대로인 금구만 지금 데이터셋 자리로 옮긴다
OLD_OFFSETS = {'f': (0.3, 0.32), 'run': (0.1, 0.0)}


def _spreader_length(dataset, pole, kind):
    role = section_role(pole.section)
    if kind == 'airjoint':
        return dataset.get_airjoint_middle_spreader() if role == SectionType.AJ_MIDDLE else '1m'
    return '1.6m' if role in (SectionType.AS1_3, SectionType.AS2_2) else '1m'


def _split_frame(dataset, idxlib, pole, kind):
    """한 덩어리 평행틀 → 상부·하부 (높이는 place_frames 가 계산 고리에 맞춘다). 바꿨으면 True"""
    from core.equipment.equipment_data import EquipmentDATA
    from core.parts.frames import SPLIT_FRAME_PARTS, frames, split_frame_parts
    length = _spreader_length(dataset, pole, kind)
    parts = split_frame_parts(idxlib, dataset.get_spreader_parts(length), length)
    old = [f for f in frames(pole) if getattr(f, 'attach', '') == 'hinge_upper'
           and getattr(f, 'spec', '') not in SPLIT_FRAME_PARTS.values()]
    if not parts or len(old) != 1:
        return False
    at = next(i for i, e in enumerate(pole.equipments) if e is old[0])
    pole.equipments[at:at + 1] = [
        EquipmentDATA(name=parts[key][1], index=parts[key][0], offset=old[0].offset, rotation=old[0].rotation,
                      type=old[0].type, role=ComponentRole.SPREADER, spec=SPLIT_FRAME_PARTS[key], attach=attach)
        for key, attach in (('upper', 'hinge_upper'), ('lower', 'hinge_lower'))]
    return True


def _move_fittings(dataset, pole, bracket, role, new):
    """옛 기본값 자리의 전차선·조가선·곡선당김금구를 데이터셋 자리로 (좌우 방향은 그대로)"""
    cw = float(dataset.get_contact_wire_height(pole.structure))
    old_x, old_lift = OLD_OFFSETS[role]
    x, lift = abs(float(new.get('x') or 0)), float(new.get('y') or 0)
    for fit in bracket.fittings or []:
        if str(getattr(fit, 'role', '')) not in (ComponentRole.FIT_CW, ComponentRole.FIT_MW, ComponentRole.FIT_STEADY) \
                or not isinstance(fit.offset, (tuple, list)):
            continue
        fx, fy = float(fit.offset[0]), float(fit.offset[1])
        if abs(abs(fx) - old_x) > 1e-6:
            continue
        if old_lift and abs(fy - (cw + old_lift)) < 1e-6:
            fy = round(cw + lift, 6)
        fit.offset = (x if fx > 0 else -x, fy)


def upgrade_legacy_sections(runner):
    """구버전 평행 개소 전주를 지금 방식으로. 반환: F형 브래킷 형식을 채운 수"""
    from core.parts.cantilever350 import SECTION_POLES
    from core.parts.cantilever350_poles import SECTION_KEYS, _section_name
    dataset, idxlib = runner.dataprocessor, getattr(runner, 'idxlib', None)
    filled = 0
    for poles in (getattr(runner, 'poledata', None) or {}).values():
        for pole in poles:
            key = SECTION_KEYS.get(pole.section.role) if getattr(pole, 'section', None) is not None else None
            if key is None or getattr(pole, 'support', 'mast') != 'mast':
                continue
            kind, pole_key = key
            _split_frame(dataset, idxlib, pole, kind)
            f_name, f_type = next(((n, t) for n, t, role in dict(SECTION_POLES[kind])[pole_key] if role == 'f'),
                                  (None, None))
            legacy = [b for b in pole.brackets or [] if str(getattr(b, 'role', '')) == ComponentRole.BRACKET_F
                      and not getattr(b, 'spec', '')]
            if f_type is None or len(legacy) != 1:
                continue
            legacy[0].spec = f_type
            filled += 1
            offset = dataset.get_airjoint_offset if kind == 'airjoint' else dataset.get_airsection_offset
            for bracket in pole.brackets:
                name = _section_name(bracket, kind, pole_key)
                if name is not None:
                    _move_fittings(dataset, pole, bracket, 'f' if name == f_name else 'run', offset(name))
    return filled
