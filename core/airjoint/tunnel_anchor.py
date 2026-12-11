"""복선 터널 에어조인트 1·5호주 인류(장력장치)를 터널 측면에 (코어, GUI 없이 동작)

사용자 결정 2026-12: 복선 터널 전주(하수강·브래킷)는 두 선로 사이 가운데에 서지만, 에어조인트 무효선을 인류하는
장력장치는 실제처럼 터널 측면(급전선설비와 같은 쪽, 건식게이지 반대편)에 단다. 브래킷은 그대로 가운데.
무효선 끝도 그 자리로 가도록 PoleDATA.anchor_gauge 를 정한다 (core/wire/section_wire_base.anchor_gauge).
단선 터널은 그대로 (전주가 이미 측면).

자동 배치(AutoRunner.run, 전선 전)와 rebuild(정거장 에어조인트 인류 다음 — 그쪽이 anchor_gauge 를 지움) 때마다
다시 계산한다. 붙이기 전에 이 전주의 장력장치를 지우고 TUNNEL_ANCHOR_SPEC 으로 다시 단다.
"""
TUNNEL_ANCHOR_SPEC = '터널측면인류'


def _is_tunnel_anchor_pole(pole):
    from enums.section_type import SectionType, section_role
    return (pole.structure == '터널' and getattr(pole, 'support', 'mast') == 'mast'
            and section_role(pole.section) in (SectionType.AJ_START, SectionType.AJ_END))


def tunnel_anchor_x(pole):
    """측면 장력장치 자리 x — 건식게이지 반대편 (터널 급전선설비와 같은 쪽)"""
    return -pole.gauge


def attach_tunnel_airjoint_anchors(runner):
    """반환: 장력장치를 측면으로 옮긴 전주 수"""
    from core.airjoint.aj_bracket_adder import AirjointBracketAdder
    from core.airjoint.airjoint_processor import AirJointProcessor
    from core.alignment.alignment import as_alignment
    from core.model_rebuilder import alignment_for
    from enums.section_type import SectionType, section_role
    double = getattr(runner, 'track_mode', None) == 'double'
    count = 0
    for track, poles in (runner.poledata or {}).items():
        for i, pole in enumerate(poles):
            moved = any(getattr(e, 'spec', '') == TUNNEL_ANCHOR_SPEC for e in pole.equipments)
            if not (double and _is_tunnel_anchor_pole(pole)):
                if moved:       # 구간·구조물이 바뀐 전주: 측면 인류를 지우고 자리 되돌림
                    pole.equipments = [e for e in pole.equipments if getattr(e, 'spec', '') != TUNNEL_ANCHOR_SPEC]
                    pole.anchor_gauge = None
                continue
            at = tunnel_anchor_x(pole)
            pole.equipments = [e for e in pole.equipments if e.type != '장력장치']
            pole.anchor_gauge = at
            adder = AirjointBracketAdder(AirJointProcessor.context(pole, runner.dataprocessor, runner.idxlib),
                                         runner.dataprocessor, runner.idxlib)
            end = section_role(pole.section) == SectionType.AJ_END
            al = alignment_for(runner, track)
            adder.add_anchor(pole, al, end=end, flip_side=1, gauge=at, spec=TUNNEL_ANCHOR_SPEC)
            prev = poles[i - 1] if i > 0 else None
            if end and prev is not None and prev.next_pole is pole:
                # 끝 인류: 4호주 F형 끝에서 내려오는 무효선 방향으로 (측면으로 옮겨 경간 방향과 각도가 달라짐)
                x = adder.offset('F형_끝')[0] * -(-1 if prev.side == -1 else 1)
                pole.equipments[-1].rotation = 180 - as_alignment(al).wire_angle(prev.pos, pole.pos, x, at, start=False)
            count += 1
    return count
