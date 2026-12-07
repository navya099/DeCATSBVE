"""건넘선 전차선 인류 구간 전선 — 모선 경간 중 양 끝 전주에 wire_offsets['XO'] 가 있는 곳 (core/station/crossover_anchor.py)

    D–C, (높이 같은 경간)   건넘선 전차선 (그 경간 전차선 인덱스)
    C–B (인상 높이가 다름)  무효 전차선·조가선 (무효용 경간표 — 에어조인트 무효선과 같은 인덱스)
    B–A (인류)             장력장치에서 오르거나 장력장치로 내려가는 무효 전차선·조가선 (에어조인트 1·4호주와 같은 계산)
"""
from core.parts.anchors import tension_geometry
from utils.comom_util import initialrize_tenstion_device

TENSION_CUT = {True: 7, False: 6}     # 에어조인트와 같은 경간 보정 (오르는 쪽 7m, 내려가는 쪽 6m)


def add_xo_wires(datap, common, alignment, pole, next_pole, wire, pitch_angle):
    """두 전주에 같은 인류 구간 키('XO<레일><방향>')가 있으면 그 건넘선 인류 전선을 wire 에 더한다. 반환: 더한 구간 수"""
    own = getattr(pole, 'wire_offsets', None) or {}
    nxt = getattr(next_pole, 'wire_offsets', None) or {}
    keys = [k for k in own if isinstance(k, str) and k.startswith('XO') and k in nxt]
    return sum(_add_chain(datap, common, alignment, pole, next_pole, wire, pitch_angle, own[k], nxt[k]) for k in keys)


def _add_chain(datap, common, alignment, pole, next_pole, wire, pitch_angle, a, b):
    if a[3] != b[3]:
        return False
    if a[2] == 'D' and b[2] == 'D':
        return False
    scw = datap.get_contact_wire_height(pole.structure)
    ecw = datap.get_contact_wire_height(next_pole.structure)
    ssys = datap.get_system_height(pole.structure)
    esys = datap.get_system_height(next_pole.structure)

    def add(index, start, end, label, station=None):
        w = common.run(alignment, index, station if station is not None else pole.pos, pole.next_pos,
                       pole.z, pole.next_z, start, end, pitch_angle, label=label)
        if station is not None:
            w.station = station
        wire.add_wire(w)

    if 'A' in (a[2], b[2]):
        rising = a[2] == 'A'                  # 인류가 이 전주(앞) → 다음 전주로 오름
        anchor, other = (a, b) if rising else (b, a)
        cut = TENSION_CUT[rising]
        imw = datap.get_inactive_mw_span(pole.span - cut)
        icw = datap.get_inactive_cw_span(pole.span - cut)
        f_y = other[1]
        if rising:
            _, _, th1, th2, parallel_d, sta2 = initialrize_tenstion_device(pole.pos, anchor[0], pole.span, scw, ssys, f_y,
                                                                          **tension_geometry(pole, anchor[0]))
            add(imw, (parallel_d, th2), (other[0], ecw + esys), '건넘선 무효조가선', station=sta2)
            add(icw, (parallel_d, th1), (other[0], ecw + f_y), '건넘선 무효전차선', station=sta2)
        else:
            _, _, th1, th2, _, _ = initialrize_tenstion_device(pole.pos, other[0], pole.span, scw, ssys, f_y,
                                                          **tension_geometry(next_pole, anchor[0]))
            add(imw, (other[0], scw + ssys), (anchor[0], th2), '건넘선 무효조가선')
            add(icw, (other[0], scw + f_y), (anchor[0], th1), '건넘선 무효전차선')
        return True
    if abs(a[1] - b[1]) < 1e-9:
        index = datap.get_contact_wire_span(pole.span, pole.structure)
        add(index, (a[0], scw + a[1]), (b[0], ecw + b[1]), '건넘선 전차선')
        return True
    icw = datap.get_inactive_cw_span(pole.span)
    imw = datap.get_inactive_mw_span(pole.span)
    add(icw, (a[0], scw + a[1]), (b[0], ecw + b[1]), '건넘선 무효전차선')
    add(imw, (a[0], scw + ssys), (b[0], ecw + esys), '건넘선 무효조가선')
    return True
