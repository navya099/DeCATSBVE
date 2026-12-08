"""정거장 빔 지지 에어조인트의 1·5호주 장력장치·지선 (코어, GUI 없이 동작)

사용자 결정 2026-12: 정거장 안 빔 구간에서도 에어조인트를 둔다 (호남고속 익산 — 고속선 본선과 기존선이 합류해 약 3.5km
병행하고, 현장은 이 병행 구간의 빔 구간 안에서 에어조인트가 자유롭게 이루어짐). 2·3·4호주 브래킷·평행틀은 전주 구성
(core/station/station_processor.set_airjoint_brackets), 1·5호주(무효선 인류)의 장력장치·지선은 여기서 단다:
하수강(hanger·shared)이면 그 빔의 가까운 기둥, 기둥(column)이면 그 기둥 (건넘선 인류와 같은 규칙 — 장력장치는 기둥에).
무효선 끝도 그 자리로 가도록 PoleDATA.anchor_gauge 를 정한다 (core/wire/section_wire_base.anchor_gauge).

기둥 위치는 정거장 단면(build_portals)에서 나오므로 rebuild 가 build_portals 다음에 부른다. 붙이기 전에 이전 결과
(spec=AJ_ANCHOR_SPEC 구성품, anchor_gauge)를 지운다.
"""
AJ_ANCHOR_SPEC = '정거장에어조인트인류'


def _clear(pole):
    if any(getattr(e, 'spec', '') == AJ_ANCHOR_SPEC for e in pole.equipments):
        pole.equipments = [e for e in pole.equipments if getattr(e, 'spec', '') != AJ_ANCHOR_SPEC]
    pole.anchor_gauge = None


def attach_station_airjoint_anchors(runner):
    """반환: 장력장치를 단 전주 수"""
    from core.airjoint.aj_bracket_adder import AirjointBracketAdder
    from core.airjoint.airjoint_processor import AirJointProcessor
    from core.model_rebuilder import alignment_for
    from core.station.crossover_anchor import _anchor_x, _x_of
    from enums.section_type import SectionType, section_role
    count = 0
    for track, poles in (runner.poledata or {}).items():
        for pole in poles:
            if getattr(pole, 'anchor_gauge', None) is not None or pole.equipments:
                _clear(pole)
            if getattr(pole, 'support', 'mast') != 'beam' or pole.section is None:
                continue
            role = section_role(pole.section)
            if role not in (SectionType.AJ_START, SectionType.AJ_END):
                continue
            if getattr(pole, 'beam_mount', 'hanger') not in ('hanger', 'shared', 'column'):
                continue
            try:
                px = _x_of(runner, track, pole.pos)
            except Exception:  # noqa: BLE001 - 좌표가 없는 선로
                continue
            at = _anchor_x(runner, pole, px)
            if abs(at - pole.gauge) > 1e-9:
                pole.anchor_gauge = at
            adder = AirjointBracketAdder(AirJointProcessor.context(pole, runner.dataprocessor, runner.idxlib),
                                         runner.dataprocessor, runner.idxlib)
            end = role == SectionType.AJ_END
            adder.add_anchor(pole, alignment_for(runner, track), end=end, flip_side=1, gauge=at,
                             spec=AJ_ANCHOR_SPEC)
            count += 1
    return count
