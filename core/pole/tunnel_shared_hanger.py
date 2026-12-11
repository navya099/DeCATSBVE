"""복선 터널 일반개소: 두 선로 가운데 하수강 하나에 하선·상선 브래킷을 함께 단다 (코어, GUI 없이 동작)

사용자 결정 2026-12: 150·250급 복선 터널은 하수강을 선로 사이 가운데(궤도중심간격/2)에 하나만 세우고 두 브래킷을 거기에
단다. 브래킷 메시는 하수강이 선로중심에서 건식게이지(터널 2.15m)에 있다고 보고 만든 고정 길이라, 가운데로 옮긴 만큼
(shift) 브래킷·곡선당김금구가 같이 옮겨지고 전차선 편위도 shift 만큼 바뀐다. 옮긴 편위가
tunnel_poles.shared_hanger.max_stagger(150·250급 0.3m) 이내일 때만 하나로 합치고, 넘으면 지금처럼 선로마다 하수강.

- 하수강은 본선(하선) 전주에 (가운데로 옮김), 상선 전주는 하수강 없이 브래킷·급전선설비만 (PoleDATA.removed_mast 에 보관)
- 같은 측점의 본선·상선 터널 일반개소 전주 쌍만 (에어조인트·에어섹션, 350급 엇갈린 전주는 그대로)
- PoleDATA.hanger_shift: 이 전주 브래킷을 옮긴 거리. 자동 배치(AutoRunner.run)와 rebuild 때마다 되돌린 뒤 다시 판정한다
"""
from core.tracks import MAIN, SUB

SAME_STATION = 0.01


def _shift_x(item, dx):
    x, *rest = item.offset
    item.offset = (round(x + dx, 6), *rest)


def _undo(pole):
    shift = getattr(pole, 'hanger_shift', 0.0) or 0.0
    if shift:
        for bracket in pole.brackets:
            _shift_x(bracket, -shift)
            bracket.stagger = round(bracket.stagger - shift, 6)
            for fitting in bracket.fittings:
                _shift_x(fitting, -shift)
        pole.hanger_shift = 0.0
    if getattr(pole, 'mast_shift', 0.0):
        _move_mast(pole.mast, -pole.mast_shift)
        pole.mast_shift = 0.0
    removed = getattr(pole, 'removed_mast', None)
    if removed is not None:
        if pole.mast is None:
            pole.mast = removed
        pole.removed_mast = None


def _move_mast(mast, dx):
    if mast is None:
        return
    _shift_x(mast, dx)
    for accessory in mast.accessories or []:
        if accessory:
            _shift_x(accessory, dx)


def _candidate(pole):
    return (pole is not None and pole.structure == '터널' and pole.section is None
            and getattr(pole, 'support', 'mast') == 'mast' and getattr(pole, 'twin', None) is None
            and pole.mast is not None and len(pole.brackets) == 1)


def _shift(pole, center):
    """전주 브래킷을 선로 사이 가운데(center, 그 선로 기준 x)로 옮길 거리. 하수강이 선로 사이에 없으면 None"""
    if pole.gauge == 0 or (pole.gauge > 0) != (center > 0):
        return None
    return center - pole.gauge


def share_tunnel_hangers(runner):
    """반환: 하수강을 하나로 합친 측점 수"""
    from core.station.portal import track_offset
    poles = runner.poledata or {}
    for track_poles in poles.values():
        for pole in track_poles:
            _undo(pole)
    if getattr(runner, 'track_mode', None) != 'double' or MAIN not in poles or SUB not in poles:
        return 0
    limit = runner.dataprocessor.get_tunnel_poles().get('shared_hanger_max_stagger')
    if limit is None:
        return 0
    subs = {round(p.pos, 2): p for p in poles[SUB]}
    count = 0
    for main in poles[MAIN]:
        sub = subs.get(round(main.pos, 2))
        if not (_candidate(main) and _candidate(sub)):
            continue
        offset = track_offset(runner, SUB, main.pos)       # 본선 기준 상선 x
        shifts = (_shift(main, offset / 2), _shift(sub, -offset / 2))
        if None in shifts:
            continue
        if any(abs(p.brackets[0].stagger + s) > limit + 1e-9 for p, s in zip((main, sub), shifts)):
            continue        # 옮긴 편위가 한도를 넘음 → 선로마다 하수강
        for pole, shift in zip((main, sub), shifts):
            shift = round(shift, 6)
            for bracket in pole.brackets:
                _shift_x(bracket, shift)
                bracket.stagger = round(bracket.stagger + shift, 6)
                for fitting in bracket.fittings:
                    _shift_x(fitting, shift)
            pole.hanger_shift = shift
        _move_mast(main.mast, shifts[0])
        main.mast_shift = round(shifts[0], 6)
        sub.removed_mast, sub.mast = sub.mast, None
        count += 1
    return count
