"""터널 에어조인트 1·5호주 인류(장력장치)를 복선은 터널 측면에, 150·250급은 선로방향 바깥쪽으로 (코어, GUI 없이 동작)

사용자 결정 2026-12: 복선 터널 전주(하수강·브래킷)는 두 선로 사이 가운데에 서지만, 에어조인트 무효선을 인류하는
장력장치는 측면 쪽(건식게이지 반대편)으로 선로중심에서 airjoint.tunnel_anchor.offset(기본 1m)에 두고,
공중에 뜨지 않게 그 자리에 터널 하수강(airjoint.tunnel_anchor.hanger, 없으면 터널 전주 하수강)을 달아 매단다.
150·250급은 KR DR E-03210-22 터널용 하수강 지지금구(H200 + 경사재 + 매달기 봉, 터널인류하수강 1127 —
tools/make_tunnel_anchor_hanger.py)를 장력장치와 같은 회전으로 (hanger_rotation 'anchor').
브래킷은 그대로 가운데.
무효선 끝도 그 자리로 가도록 PoleDATA.anchor_gauge 를 정한다 (core/wire/section_wire_base.anchor_gauge).
단선 터널은 측면으로는 옮기지 않는다 (전주가 이미 측면).
선로방향: 터널 안에서는 인류점과 브래킷 전주 측점이 다르다 (사용자 결정 2026-12) — airjoint.tunnel_anchor.along(m,
150·250급 5, 350급 0)만큼 에어조인트 바깥쪽(1호주 −, 5호주 +)에 장력장치·하수강(EquipmentDATA.dpos)을 두고,
무효선도 그 측점에서 시작·끝나게 PoleDATA.anchor_dpos 를 정한다 (단선·복선 모두).

자동 배치(AutoRunner.run, 전선 전)와 rebuild(정거장 에어조인트 인류 다음 — 그쪽이 anchor_gauge 를 지움) 때마다
다시 계산한다. 붙이기 전에 이 전주의 장력장치를 지우고 TUNNEL_ANCHOR_SPEC 으로 다시 단다.
"""
TUNNEL_ANCHOR_SPEC = '터널측면인류'


def _is_tunnel_anchor_pole(pole):
    from enums.section_type import SectionType, section_role
    return (pole.structure == '터널' and getattr(pole, 'support', 'mast') == 'mast'
            and section_role(pole.section) in (SectionType.AJ_START, SectionType.AJ_END))


def tunnel_anchor_x(pole, offset):
    """측면 장력장치 자리 x — 건식게이지 반대편으로 선로중심에서 offset(m)"""
    return -offset if pole.gauge > 0 else offset


def attach_tunnel_airjoint_anchors(runner):
    """반환: 장력장치를 옮긴 전주 수 (복선 측면, 또는 선로방향 along)"""
    from core.airjoint.aj_bracket_adder import AirjointBracketAdder
    from core.airjoint.airjoint_processor import AirJointProcessor
    from core.alignment.alignment import as_alignment
    from core.model_rebuilder import alignment_for
    from enums.section_type import SectionType, section_role
    from core.equipment.equipment_data import EquipmentDATA
    from enums.component_role import ComponentRole
    double = getattr(runner, 'track_mode', None) == 'double'
    settings = runner.dataprocessor.get_tunnel_airjoint_anchor()
    active = double or settings['along'] > 0       # 단선은 선로방향으로 옮길 때만
    count = 0
    for track, poles in (runner.poledata or {}).items():
        for i, pole in enumerate(poles):
            moved = any(getattr(e, 'spec', '') == TUNNEL_ANCHOR_SPEC for e in pole.equipments)
            if not (active and _is_tunnel_anchor_pole(pole)):
                if moved or getattr(pole, 'anchor_dpos', 0.0):     # 구간·구조물이 바뀐 전주: 옮긴 인류를 지우고 자리 되돌림
                    pole.equipments = [e for e in pole.equipments if getattr(e, 'spec', '') != TUNNEL_ANCHOR_SPEC]
                    pole.anchor_gauge = None
                    pole.anchor_dpos = 0.0
                continue
            end = section_role(pole.section) == SectionType.AJ_END
            at = tunnel_anchor_x(pole, settings['offset']) if double else pole.gauge
            dpos = float(settings['along'] if end else -settings['along'])     # 에어조인트 바깥쪽
            pole.equipments = [e for e in pole.equipments
                               if e.type != '장력장치' and getattr(e, 'spec', '') != TUNNEL_ANCHOR_SPEC]
            pole.anchor_gauge = at if double else None
            pole.anchor_dpos = dpos
            adder = AirjointBracketAdder(AirJointProcessor.context(pole, runner.dataprocessor, runner.idxlib),
                                         runner.dataprocessor, runner.idxlib)
            al = alignment_for(runner, track)
            adder.add_anchor(pole, al, end=end, flip_side=1, gauge=at, spec=TUNNEL_ANCHOR_SPEC, dpos=dpos)
            prev = poles[i - 1] if i > 0 else None
            if end and prev is not None and prev.next_pole is pole:
                # 끝 인류: 4호주 F형 끝에서 내려오는 무효선 방향으로 (측면·선로방향으로 옮겨 경간 방향과 각도가 달라짐)
                x = adder.offset('F형_끝')[0] * -(-1 if prev.side == -1 else 1)
                pole.equipments[-1].rotation = 180 - as_alignment(al).wire_angle(prev.pos, pole.pos + dpos, x, at,
                                                                                 start=False)
            hanger = settings['hanger']
            if hanger is not None and (double or dpos):     # 장력장치를 매다는 하수강 (전주 하수강에서 떨어진 자리)
                anchor = pole.equipments[-1]
                if settings['hanger_rotation'] == 'anchor':     # 장력장치와 같은 회전 (전선 방향 메시 — 터널인류하수강)
                    rotation = anchor.rotation
                else:                                           # 전주 하수강과 같은 방향
                    rotation = pole.mast.rotation if pole.mast is not None else (180 if pole.side == 1 else 0)
                pole.equipments.insert(len(pole.equipments) - 1, EquipmentDATA(
                    name=runner.idxlib.get_name(hanger), index=hanger, offset=(at, 0), rotation=rotation,
                    type='인류하수강', role=ComponentRole.HANGER, spec=TUNNEL_ANCHOR_SPEC, dpos=dpos))
            count += 1
    return count
