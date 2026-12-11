"""급전선(AF)·보호선(FPW) 시점·종점 오프셋 — 전주가 직접 지정한 값(PoleDATA.wire_offsets, 정거장 빔 지지점: 빔 위
전주대용물 AF·바깥 기둥 FPW), 없으면 AF 는 급전선설비 af 포트(core/parts/feeders.py, 3c), 보호선 타입 A 는 가동브래킷용
하부 밴드·타입 B 독립 밴드 fpw 포트(core/parts/feeders.fpw_port), 그것도 없으면 데이터셋 wire.offset × 전주 방향.

보호선은 이은 경간에서만 밴드를 따른다 — 첫 자동 실행(전주를 잇기 전, 밴드도 조립 전)은 시점·종점 모두 데이터셋 값,
rebuild 에서 이은 뒤 양 끝 모두 밴드 (한 끝만 바뀌지 않게)."""


def _dataset_offset(get_offset, structure, side, label='', wire_side=None):
    """데이터셋 wire.offset × 전주 방향. 터널은 측면 (wire_side: 측면 쪽, 없으면 전주 반대)"""
    value = get_offset(structure)
    if not value:
        raise ValueError(f'{label} 위치를 정할 수 없습니다: 설비 포트(카탈로그)도 데이터셋 wire.offset.{label}.{structure} 도 없음')
    x, y = value.get('x'), value.get('y')
    if structure == '터널':
        return x * (wire_side if wire_side is not None else -side), y
    return x * side, y


def _wire_side(pole):
    """터널 급전선·보호선 쪽 (core/pole/pole_side.tunnel_wire_side)"""
    from core.pole.pole_side import tunnel_wire_side
    return tunnel_wire_side(pole) if pole.structure == '터널' else None


def _port_offset(pole, label, fpw_mount='A'):
    """부품 포트에서 온 시점: AF = 급전선설비 af, FPW(타입 A) = 하부 밴드 fpw. 없으면 None"""
    if pole is None:
        return None
    if label == 'AF':
        from core.parts.feeders import feeder_af
        return feeder_af(pole)
    if label == 'FPW':
        from core.parts.feeders import fpw_port
        return fpw_port(pole, fpw_mount)
    return None


def wire_offsets(pole, label, get_offset, fpw_mount='A'):
    """(시점 (x, y), 종점 (x, y)). 다음 전주를 이었으면 그 전주의 지정값·설비 포트를 쓰고, 아니면 생성 때 값(next_*)"""
    nxt = pole.next_pole
    port_pole = pole if nxt is not None or label != 'FPW' else None      # 보호선: 이은 경간만 밴드를 따름
    own = (pole.wire_offsets or {}).get(label)
    start = tuple(own) if own is not None else (_port_offset(port_pole, label, fpw_mount)
                                                or _dataset_offset(get_offset, pole.structure, pole.side, label,
                                                                   _wire_side(pole)))
    other = (getattr(nxt, 'wire_offsets', None) or {}).get(label) if nxt is not None else None
    if other is None:
        other = _port_offset(nxt, label, fpw_mount)
    end = tuple(other) if other is not None else _dataset_offset(get_offset, pole.next_structure, pole.next_side, label,
                                                                 _wire_side(nxt) if nxt is not None else None)
    return start, end
