"""급전선(AF)·보호선(FPW) 시점·종점 오프셋 — 전주가 직접 지정한 값(PoleDATA.wire_offsets, 정거장 빔 지지점: 빔 위
전주대용물 AF·바깥 기둥 FPW), 없으면 AF 는 급전선설비 af 포트(core/parts/feeders.py, 3c), 그것도 없으면 데이터셋
wire.offset × 전주 방향"""


def _dataset_offset(get_offset, structure, side):
    value = get_offset(structure)
    x, y = value.get('x'), value.get('y')
    # 터널은 항상 side 반대
    return x * (-side if structure == '터널' else side), y


def _port_offset(pole, label):
    """급전선설비 포트에서 온 AF 현수점 (보호선 등 다른 전선은 아직 데이터셋)"""
    if label != 'AF' or pole is None:
        return None
    from core.parts.feeders import feeder_af
    return feeder_af(pole)


def wire_offsets(pole, label, get_offset):
    """(시점 (x, y), 종점 (x, y)). 다음 전주를 이었으면 그 전주의 지정값·설비 포트를 쓰고, 아니면 생성 때 값(next_*)"""
    own = (pole.wire_offsets or {}).get(label)
    start = tuple(own) if own is not None else (_port_offset(pole, label)
                                                or _dataset_offset(get_offset, pole.structure, pole.side))
    nxt = pole.next_pole
    other = (getattr(nxt, 'wire_offsets', None) or {}).get(label) if nxt is not None else None
    if other is None:
        other = _port_offset(nxt, label)
    end = tuple(other) if other is not None else _dataset_offset(get_offset, pole.next_structure, pole.next_side)
    return start, end
