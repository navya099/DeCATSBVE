"""한 지지점에 같은 방향 브래킷 둘 → 평행틀로 측점을 나눠 단다 (코어, GUI 없이 동작)

에어조인트 단주 평행 개소처럼 (pole_units.bracket_stations): 브래킷 둘을 평행틀 귀 측점(1M 틀 ±0.528m, 인류 구간 C 는
1.6M 틀 ±0.828m — core/parts/frames.py, 카탈로그에 없는 틀은 ±0.528 / ±0.8)에 나누고 지지점에 평행틀을 단다. 사용자 결정 (서해선 34468m): 빔 기둥·하수강에 브래킷 둘이 같은 측점에 겹쳐
공중에 뜬 것처럼 보였다 — 분기 목·분기주축의 모선 + 붙은 선로 브래킷, 빔 지지 인류 구간 C·B.

지지점 = 선로 x + 건식게이지 (기둥 전주·빔 기둥·하수강 모두). 브래킷 방향 = 건식게이지 부호. 하수강 양쪽으로 등을
맞댄 짝(일반 하수강 짝)은 방향이 달라 그대로. 평행틀: 하수강 station.hanger_spreader(G2.1), 그 밖은 기둥 거리에
맞는 구조물 평행틀(spreader G3.0/G3.5). 기둥 전주의 인류 구간 C·B 는 crossover_anchor 가 이미 단다 (그대로 둠).
여러 선로가 지지점을 같이 쓰거나 건넘선 인류 브래킷일 때만 (사용자가 전주 편집기로 더한 브래킷은 건드리지 않음).
rebuild 가 attach_anchors 다음에 부른다. 붙이기 전에 이전 결과(spec=FRAME_SPEC, BracketDATA.dpos)를 지운다.
"""
from core.parts.frames import LEGACY_MIDDLE_D, PAIR_D, spec_half_spacing
from enums.component_role import ComponentRole

FRAME_SPEC = '브래킷평행틀'


def _support_x(runner, track, pole):
    from core.station.crossover_anchor import _x_of
    return _x_of(runner, track, pole.pos) + pole.gauge


def frame_shared_supports(runner):
    """반환: 평행틀을 단 지지점 수"""
    from core.equipment.equipment_data import EquipmentDATA
    from core.station.crossover_anchor import XO_SPEC, is_xo_key
    from core.station.station_processor import column_bracket_structure
    from core.tracks import sort_tracks
    dp = runner.dataprocessor
    groups = {}
    for track in sort_tracks(runner.poledata or {}):
        for pole in runner.poledata[track]:
            if any(getattr(e, 'spec', '') == FRAME_SPEC for e in pole.equipments):
                pole.equipments = [e for e in pole.equipments if getattr(e, 'spec', '') != FRAME_SPEC]
            for b in pole.brackets or []:
                if getattr(b, 'dpos', 0.0):
                    b.dpos = 0.0
            if getattr(pole, 'support', 'mast') not in ('mast', 'beam', 'bracket') or not pole.brackets:
                continue
            if getattr(pole, 'twin', None) is not None or pole.section is not None:
                continue                      # 복주·에어조인트·에어섹션은 자기 규칙
            if any(e.spec == XO_SPEC and e.type == '평행틀' for e in pole.equipments):
                continue                      # 기둥 전주 인류 구간 C·B (crossover_anchor 가 평행틀·측점을 정함)
            try:
                sx = _support_x(runner, track, pole)
            except Exception:  # noqa: BLE001 - 좌표가 없는 선로
                continue
            key = (pole.pos, round(sx, 1), 1 if pole.gauge > 0 else -1)
            groups.setdefault(key, []).append((track, pole))
    framed = 0
    settings = dp.get_station_settings()
    for (pos, _, side), members in groups.items():
        brackets = [(t, p, b) for t, p in members for b in p.brackets]
        if len(brackets) != 2:
            continue
        # 여러 선로가 지지점을 같이 쓰거나(분기 목) 건넘선 인류 브래킷일 때만 — 사용자가 전주에 더한 브래킷은 그대로
        if len(members) < 2 and not any(getattr(b, 'spec', '') == XO_SPEC for _, _, b in brackets):
            continue
        chains = [v for _, p in members for k, v in (p.wire_offsets or {}).items() if is_xo_key(k) and v[2] in ('C', 'B')]
        middle = any(c[2] == 'C' for c in chains)
        track, rep = next(((t, p) for t, p in members if p.mast is not None), members[0])
        length = '1.6m' if middle else '1m'
        on_hanger = getattr(rep, 'support', 'mast') == 'beam' and getattr(rep, 'beam_mount', 'hanger') in ('hanger', 'shared')
        if on_hanger:
            index = settings['hanger_spreader'].get(length)
        else:
            index = dp.get_spreader_idx(column_bracket_structure(dp, rep.gauge, rep.structure), length)
        name = runner.idxlib.get_name(index) if getattr(runner, 'idxlib', None) is not None and index is not None else ''
        d = spec_half_spacing(name, LEGACY_MIDDLE_D if middle else PAIR_D)     # 평행틀 귀
        if chains:                            # 인류 구간: 건넘선 브래킷이 인류(A) 쪽
            toward = -d if chains[0][3] < 0 else d
            for _, _, b in brackets:
                b.dpos = toward if getattr(b, 'spec', '') == XO_SPEC else -toward
        else:                                 # 분기 목: 대표(먼저 나온 선로) 앞, 붙은 선로 뒤
            brackets[0][2].dpos, brackets[1][2].dpos = -d, d
        if index is None or rep.structure == '터널':
            continue
        rep.equipments.append(EquipmentDATA(name=name, index=index, offset=(rep.gauge, 0),
                                            rotation=180 if rep.gauge > 0 else 0, type='평행틀',
                                            role=ComponentRole.SPREADER, spec=FRAME_SPEC, attach='hinge_upper'))
        framed += 1
    return framed
