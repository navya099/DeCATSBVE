"""건넘선 전차선 인류 — KR DR E-03190-02 평면교차 건넘선장치 (코어, GUI 없이 동작)

원도 (본선과 건넘선·부본선 평행교차): 건넘선 전차선은 분기주축전주(D, 이론교점)를 지나 분기기 앞쪽(분기선이 모선에
합쳐지는 쪽)으로 모선을 따라 이어지다가 세 번째 전주(A)에서 인류한다.

    D  분기주축전주    건넘선 전차선 자기 지지 (두 전차선 사이 100mm 이상 — set_turnout_staggers)
    C  1경간          에어조인트 3호주(중간)처럼: AJ형 브래킷 둘 — 모선·건넘선 전차선 ±AJ형_중간 x
    B  2경간          에어조인트 2·4호주처럼: 모선 AJ형(AJ형_시점 x) + 건넘선 F형(F형 x·높이, 무효선)
    A  3경간          에어조인트 1·5호주처럼 인류: 장력장치 + 지선 (하수강 측점이면 그 빔의 가까운 기둥 — 사용자 결정)
브래킷 높이·간격은 에어조인트 규칙 그대로 (사용자 결정): 브래킷은 원점, F형만 airjoint.bracket_height 만큼 올림
(CAKO250 은 0, 150급은 0.3), 전선·금구 위치가 AJ형·F형 오프셋. 원도 값(C 편위 0, B 400·300) 대신 에어조인트 값.
C·B 의 모선 브래킷도 AJ형으로 바꾸고(원래 브래킷은 xo_saved_brackets 에 두었다 strip 때 되돌림) 모선 전차선 편위는
wire_offsets['CW'] (표시 'CW_XO').

연장 구간은 건넘선 레일이 아직 그려지지 않는 곳이라 BVE 에서 건넘선 레일(railN)에 오브젝트를 둘 수 없다 → 모선 전주에
붙인다: 두 번째 브래킷·장력장치·지선(spec=XO_SPEC)과 전선 위치 PoleDATA.wire_offsets['XO<레일><방향>'] = (x, 인상, 역할, 방향)
(한 모선 전주에 여러 건넘선의 인류 구간이 겹칠 수 있어 건넘선 끝마다 키가 따로 — 서해선 홍성 사다리꼴).
전선은 WireProcessor 가 모선 경간마다 만든다 (core/wire/crossover_anchor_wire.py).

정거장을 적용할 때 인류 위치만 StationRange.anchors 에 기록하고, rebuild 때마다 attach_anchors 가 다시 붙인다
(전주 구성품을 다시 만들면 지워지므로). 붙이기 전에 모든 전주에서 XO_SPEC 구성품과 'XO' 를 지운다.
"""
from enums.component_role import ComponentRole

XO_SPEC = '건넘선인류'
ROLES_BY_COUNT = {1: ('A',), 2: ('B', 'A'), 3: ('C', 'B', 'A')}
TURNOUT_MATCH = 60.0       # 건넘선 끝과 분기기 이론교점 사이 최대 거리 (m)
D_MATCH = 15.0             # 이론교점과 분기주축전주 사이 최대 거리 (m)
XO_MATCH = 10.0            # 분기주축전주와 건넘선 선로의 끝 지지점 사이 최대 거리 (m) — 빔을 같이 쓰는 분기 등


def junction(poles, d_pos):
    """분기주축 측점 d_pos 에서 건넘선 전차선이 모선 쪽 인류 구간으로 이어지는 건넘선 선로 지지점 (XO_MATCH 안), 없으면 None"""
    near = [p for p in poles if abs(p.pos - d_pos) <= XO_MATCH]
    return min(near, key=lambda p: abs(p.pos - d_pos)) if near else None


def _track_of(runner, key):
    from core.station.station_edit import sub_rail
    from core.tracks import MAIN, SUB, rail_track
    if key == 0:
        return MAIN
    if key == sub_rail(runner):
        return SUB
    return rail_track(key)


def _supported(pole):
    """오브젝트를 달 수 있는 모선 전주 (전선 지지점만인 전주·보이지 않는 본선 자리·다른 건넘선의 애자 지지점 제외)"""
    from core.station.crossover import CROSSOVER_MOUNTS
    return (getattr(pole, 'support', 'mast') in ('mast', 'beam', 'bracket')
            and getattr(pole, 'beam_mount', None) not in CROSSOVER_MOUNTS)


def plan_anchors(runner, crossover, turnouts, spans):
    """건넘선 양 끝의 인류 계획 [{parent, rail, dir, end, D, poles: [(측점, 역할)]}] (runner 는 바꾸지 않음).
    end: 그 끝의 건넘선 레일 끝 측점, dir: 연장 방향 (시작 끝 −1, 끝 끝 +1)"""
    if spans <= 0:
        return []
    out = []
    for end, key, direction in ((crossover.start, crossover.from_rail, -1), (crossover.end, crossover.to_rail, 1)):
        parent = _track_of(runner, key)
        poles = sorted(runner.poledata.get(parent, []), key=lambda p: p.pos)
        if not poles:
            continue
        near = [t for t in turnouts if t.rail == crossover.rail and t.parent == key and abs(t.center - end) <= TURNOUT_MATCH]
        center = min(near, key=lambda t: abs(t.center - end)).center if near else end
        i = min(range(len(poles)), key=lambda k: abs(poles[k].pos - center))
        if abs(poles[i].pos - center) > D_MATCH or not _supported(poles[i]):
            continue
        ext = []
        k = i + direction
        while 0 <= k < len(poles) and len(ext) < spans and _supported(poles[k]):
            ext.append(poles[k].pos)
            k += direction
        if not ext:
            continue
        roles = ROLES_BY_COUNT.get(len(ext), ROLES_BY_COUNT[3])
        out.append({'parent': parent, 'rail': crossover.rail, 'dir': direction, 'end': end, 'D': poles[i].pos,
                    'poles': list(zip(ext, roles))})
    return out


def strip_anchors(runner):
    """모든 전주에서 인류 구성품(XO_SPEC)과 wire_offsets['XO'] 를 지운다"""
    for poles in (runner.poledata or {}).values():
        for pole in poles:
            saved = pole.__dict__.pop('xo_saved_brackets', None)
            if saved is not None:
                pole.brackets = saved
            if any(getattr(b, 'spec', '') == XO_SPEC for b in pole.brackets):
                pole.brackets = [b for b in pole.brackets if getattr(b, 'spec', '') != XO_SPEC]
            if any(getattr(e, 'spec', '') == XO_SPEC for e in pole.equipments):
                pole.equipments = [e for e in pole.equipments if getattr(e, 'spec', '') != XO_SPEC]
            offsets = getattr(pole, 'wire_offsets', None)
            if offsets and (any(is_xo_key(k) for k in offsets) or 'CW_XO' in offsets):
                drop = {'CW', 'CW_XO'} if offsets.get('CW_XO') else set()
                offsets = {k: v for k, v in offsets.items() if not is_xo_key(k) and k not in drop}
                pole.wire_offsets = offsets or None


def xo_key(rail, direction):
    return f'XO{rail}{"+" if direction > 0 else "-"}'


def is_xo_key(key):
    return isinstance(key, str) and key.startswith('XO')


def _x_of(runner, track, pos):
    from core.model_rebuilder import alignment_for
    from core.station.portal import rail_offset
    from core.tracks import MAIN
    if track == MAIN:
        return 0.0
    return rail_offset(runner.polyline_with_sta, alignment_for(runner, track), pos)


def _crossover_offset(pole):
    """건넘선 선로 전주의 전차선 편위 (자기 선로 기준)"""
    own = (getattr(pole, 'wire_offsets', None) or {}).get('CW')
    if own is not None and own[0] is not None:
        return own[0]
    if pole.brackets:
        return getattr(pole.brackets[0], 'stagger', 0.0)
    return 0.0


def _anchor_x(runner, pole, px):
    """인류하는 곳의 모선 기준 x: 기둥(기둥 전주·기둥 지지)이면 그 자리, 하수강이면 그 빔의 가까운 기둥"""
    support = px + pole.gauge
    if getattr(pole, 'support', 'mast') == 'beam' and getattr(pole, 'beam_mount', 'hanger') in ('hanger', 'shared'):
        portal = next((p for p in getattr(runner, 'station_portals', None) or [] if p.pos == pole.pos), None)
        if portal is not None and portal.columns:
            support = min((c.x for c in portal.columns), key=lambda x: abs(x - support))
    return support - px


def _bracket_index(runner, pole, kind, flavor):
    """두 번째 브래킷 인덱스: 하수강이면 정거장 브래킷(F형은 기둥 거리 기준 F브래킷), 기둥·전주면 기둥 거리 기준"""
    from core.station.station_processor import column_bracket_structure
    dp = runner.dataprocessor
    structure = column_bracket_structure(dp, pole.gauge, pole.structure)
    on_hanger = getattr(pole, 'support', 'mast') == 'beam' and getattr(pole, 'beam_mount', 'hanger') in ('hanger', 'shared')
    if flavor == 'F':
        return dp.get_bracket_codes('F브래킷', structure, kind)
    if on_hanger:
        return dp.get_station_settings()['bracket'].get(kind)
    return dp.get_bracket_codes('에어조인트' if flavor == 'AJ' else '일반개소', structure, kind)


def attach_anchors(runner):
    """기록된 인류 계획을 모선 전주에 붙인다 (rebuild 가 build_portals 다음에 부른다). 반환: 알림 목록"""
    from core.equipment.equipment_data import EquipmentDATA
    from core.alignment.alignment import as_alignment
    from core.model_rebuilder import alignment_for
    from core.station.station_edit import station_ranges
    from core.tracks import rail_track

    strip_anchors(runner)
    notes = []
    dp = runner.dataprocessor
    def aj(name):
        v = dp.get_airjoint_offset(name)
        return float(v['x']), float(v.get('y') or 0.0)
    f_x, f_y = aj('F형_시점')
    mid_x, mid_y = aj('AJ형_중간1')
    start_x, start_y = aj('AJ형_시점')
    f_h = float(dp.get_airjoint_f_bracket_height() or 0.0)
    idxlib = getattr(runner, 'idxlib', None)

    def name(index):
        return idxlib.get_name(index) if idxlib is not None else ''

    for rng in station_ranges(runner):
        for plan in getattr(rng, 'anchors', None) or []:
            parent = plan['parent']
            by_pos = {p.pos: p for p in runner.poledata.get(parent, [])}
            d_pole = by_pos.get(plan['D'])
            xo = junction(runner.poledata.get(rail_track(plan['rail']), []), plan['D'])
            poles = [(by_pos.get(pos), role) for pos, role in plan['poles']]
            if d_pole is None or xo is None or any(p is None or not _supported(p) for p, _ in poles):
                notes.append(f"건넘선 레일 {plan['rail']} {plan['end']:g}m 인류: 모선 전주가 바뀌어 붙이지 못했습니다 "
                             '(정거장을 다시 적용하세요).')
                continue
            direction = plan['dir']
            px_d = _x_of(runner, parent, plan['D'])
            rx_d = _x_of(runner, rail_track(plan['rail']), xo.pos)
            key = xo_key(plan['rail'], direction)
            _set_xo(d_pole, key, rx_d - px_d + _crossover_offset(xo), 0.0, 'D', direction)
            a_pole = poles[-1][0]
            ax = _anchor_x(runner, a_pole, _x_of(runner, parent, a_pole.pos))
            side = 1 if ax > 0 else -1
            values = {}
            for pole, role in poles:
                if role == 'C':
                    values[pole.pos] = (side * mid_x, 0.0)
                elif role == 'B':
                    values[pole.pos] = (side * f_x, f_y)
                else:
                    values[pole.pos] = (ax, f_y)
            adder = _adder(runner)
            for pole, role in poles:
                x, lift = values[pole.pos]
                _set_xo(pole, key, x, lift, role, direction)
                if role in ('C', 'B'):
                    # 에어조인트 규칙: C = 3호주(AJ형 I·O), B = 2호주(시점 쪽, I)·4호주(끝 쪽, O) — 모선 AJ형 + 건넘선 F형
                    own_kind, xo_kind = ('I', 'O') if direction < 0 else ('O', 'I')
                    if role == 'B':
                        xo_kind = own_kind
                    own_x = -side * mid_x if role == 'C' else side * start_x
                    own_y = mid_y if role == 'C' else start_y
                    end = direction > 0
                    # 모선이 다른 분기기 목(붙은 선로와 지지점을 같이 씀)이면 모선 브래킷·편위는 그대로 (NOTE 1 편위 우선)
                    throat = _in_throat(runner, parent, pole.pos)
                    if not throat:
                        pole.xo_saved_brackets = list(pole.brackets)
                        pole.brackets = []
                        adder.add_paired_bracket(pole, own_kind, _bracket_index(runner, pole, own_kind, 'AJ'),
                                                 own_x, own_y, end=end)
                        pole.brackets[-1].stagger = own_x
                    if role == 'C':
                        adder.add_paired_bracket(pole, xo_kind, _bracket_index(runner, pole, xo_kind, 'AJ'),
                                                 x, mid_y, end=not end)
                    else:
                        # F형은 무효선 편위 방향으로 (에어조인트 규칙): 기둥 쪽(브래킷 로컬 −x)이면 F(S)=I, 바깥이면 F(L)=O.
                        # 모선 AJ 종류를 따르면 바깥 +0.3 에 짧은 F(S) 가 달려 조가선 지지금구가 상부 파이프 끝 밖 (포트 점검)
                        f_kind = 'I' if (-x if pole.side == 1 else x) < 0 else 'O'
                        adder.add_f_bracket(pole, _bracket_index(runner, pole, f_kind, 'F'), x, f_y, spec=f_kind)
                        pole.brackets[-1].offset = (0, f_h)
                    pole.brackets[-1].spec = XO_SPEC
                    if getattr(pole, 'support', 'mast') == 'mast' and pole.structure != '터널':
                        # 에어조인트처럼 브래킷 둘을 평행틀 귀 측점(C 1.6M·B 1M 틀)에 두는 평행틀 (pole_units.bracket_stations)
                        spreader = dp.get_spreader_idx(pole.structure, '1.6m' if role == 'C' else '1m')
                        if spreader is not None:
                            pole.equipments.append(EquipmentDATA(
                                name=name(spreader), index=spreader, offset=(pole.gauge, 0),
                                rotation=180 if pole.side == 1 else 0, type='평행틀', role=ComponentRole.SPREADER,
                                spec=XO_SPEC, attach='hinge_upper'))
                    if not throat:
                        offsets = dict(pole.wire_offsets or {})
                        offsets['CW'], offsets['CW_XO'] = (round(own_x, 6), None), True
                        pole.wire_offsets = offsets
                    continue
                # A: 장력장치 + 지선 (기둥 쪽, 무효선이 오는 방향으로)
                b_pos = poles[-2][0].pos if len(poles) >= 2 else plan['D']
                b_x = values.get(b_pos, (0.0,))[0]
                al = as_alignment(alignment_for(runner, parent))
                if b_pos > pole.pos:      # 인류가 앞(측점이 작은 쪽) — 무효선이 다음 전주로 오름
                    rot, guy = al.wire_angle(pole.pos, b_pos, ax, b_x), 0
                else:
                    rot, guy = 180 + al.wire_angle(b_pos, pole.pos, b_x, ax), 180
                tension = dp.get_equipment_index('장력장치')
                pole.equipments.append(EquipmentDATA(name=name(tension), index=tension, offset=(ax, 0), rotation=rot,
                                                     type='장력장치', role=ComponentRole.TENSION, spec=XO_SPEC))
                if pole.structure != '터널':
                    g = dp.get_equipment_index('지선')
                    pole.equipments.append(EquipmentDATA(name=name(g), index=g, offset=(ax, 0), rotation=guy,
                                                         type='지선설비', role=ComponentRole.GUY, spec=XO_SPEC))
    return notes


def _in_throat(runner, track, pos):
    """그 측점에서 다른 선로가 station.same_track_gap 안에 붙어 지지점을 같이 쓰는지 (분기기 목 — 두 번째 브래킷 편위)"""
    gap = runner.dataprocessor.get_station_settings().get('same_track_gap', 2.5)
    x = _x_of(runner, track, pos)
    for other, poles in (runner.poledata or {}).items():
        if other == track or not any(p.pos == pos and getattr(p, 'support', 'mast') == 'beam' for p in poles):
            continue
        try:
            if abs(_x_of(runner, other, pos) - x) < gap:
                return True
        except Exception:  # noqa: BLE001 - 좌표가 없는 선로
            continue
    return False


def _adder(runner):
    """에어조인트 브래킷·금구 만들기 (core/airjoint/aj_bracket_adder.py 와 같은 금구)"""
    from core.airjoint.aj_bracket_adder import AirjointBracketAdder
    from core.airjoint.aj_data_context import AirjointDataContext
    dp = runner.dataprocessor
    cw_fit, mw_fits, steady = dp.get_fittings()
    ctx = AirjointDataContext(contact_wire_fitting=cw_fit, messenger_wire_fittings=mw_fits, steady_arm_fitting=steady,
                              mast_type=None, mast_name='', aj_bracket_values={}, f_bracket_valuse={}, feeder_idx=None,
                              feeder_name='', spreader_name='', spreader_idx=None,
                              f_bracket_height=float(dp.get_airjoint_f_bracket_height() or 0.0))
    return AirjointBracketAdder(ctx, dp, runner.idxlib)


def _set_xo(pole, key, x, lift, role, direction):
    offsets = dict(getattr(pole, 'wire_offsets', None) or {})
    offsets[key] = (round(float(x), 6), round(float(lift), 6), role, direction)
    pole.wire_offsets = offsets
