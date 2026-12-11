"""복선 터널 일반개소: 두 선로 가운데 하수강 하나에 하선·상선 브래킷을 함께 단다 (코어, GUI 없이 동작)

사용자 결정 2026-12: 150·250급 복선 터널(tunnel_poles.shared_hanger)은 하수강을 선로 사이 가운데(궤도중심간격/2)에
하나만 세우고 두 브래킷을 거기에 단다. 브래킷 메시는 고정 길이라 하수강을 따라 브래킷이 옮겨지지만 전차선 편위는
그대로 둔다 — 곡선당김금구 훅이 브래킷 곡선당김 파이프를 따라 밀려 같은 편위를 잡는다 (core/parts/brackets.py:
브래킷 지지금구 면 = 하수강 면, 훅이 지지관 구간 안이면 맞물림). 두 브래킷 모두 훅이 파이프 범위 안일 때만 합치고,
아니면 지금처럼 선로마다 하수강.

- 하수강은 본선(하선) 전주에 (가운데로 옮김, PoleDATA.mast_shift), 상선 전주는 하수강 없이 브래킷·급전선설비만
  (빼낸 하수강은 PoleDATA.removed_mast 에 원래 자리로 보관)
- 같은 측점의 본선·상선 터널 일반개소 전주 쌍만 (에어조인트·에어섹션, 350급 엇갈린 전주는 그대로).
  판정에는 부품 카탈로그(config/parts.json)의 브래킷 지지금구·지지관 포트와 곡선당김금구 훅 포트가 있어야 한다
- 자동 배치(AutoRunner.run)와 rebuild 때마다 되돌린 뒤 다시 판정한다
"""
from core.tracks import MAIN, SUB


def _move(item, dx):
    if item is None or not dx:
        return
    x, *rest = item.offset
    item.offset = (round(x + dx, 6), *rest)
    for accessory in getattr(item, 'accessories', None) or []:
        if accessory:
            _move(accessory, dx)


def _place(pole, idxlib, catalog):
    from core.parts.brackets import place_tunnel
    place_tunnel(pole, idxlib, catalog)


def _undo(pole, idxlib, catalog):
    changed = False
    shift = getattr(pole, 'mast_shift', 0.0) or 0.0
    if shift:
        _move(pole.mast, -shift)
        pole.mast_shift = 0.0
        changed = True
    removed = getattr(pole, 'removed_mast', None)
    if removed is not None:
        if pole.mast is None:
            pole.mast = removed
        pole.removed_mast = None
        changed = True
    if changed:
        _place(pole, idxlib, catalog)


def _candidate(pole):
    return (pole is not None and pole.structure == '터널' and pole.section is None
            and getattr(pole, 'support', 'mast') == 'mast' and getattr(pole, 'twin', None) is None
            and pole.mast is not None and len(pole.brackets) == 1)


def _shift(pole, center):
    """하수강을 선로 사이 가운데(center, 그 선로 기준 x)로 옮길 거리. 하수강이 선로 사이에 없으면 None"""
    if pole.gauge == 0 or (pole.gauge > 0) != (center > 0):
        return None
    return center - pole.gauge


def _fits(pole, idxlib, catalog):
    """브래킷 지지금구가 하수강 면에, 곡선당김금구 훅이 곡선당김 파이프에 걸리는지 (카탈로그로 판정할 수 없으면 False)"""
    from core.parts.brackets import arm_misfits, hook, tube, tunnel_hanger, tunnel_misfits
    from core.parts.checks import TOLERANCE
    bracket = pole.brackets[0]
    if hook(bracket, idxlib, catalog) is None or tube(bracket, idxlib, catalog) is None \
            or tunnel_hanger(pole, bracket, idxlib, catalog) is None:
        return False
    return not arm_misfits(pole, idxlib, catalog, TOLERANCE) and not tunnel_misfits(pole, idxlib, catalog, TOLERANCE)


def share_tunnel_hangers(runner):
    """반환: 하수강을 하나로 합친 측점 수"""
    from core.parts.catalog import load_catalog
    from core.station.portal import track_offset
    catalog = load_catalog()
    idxlib = getattr(runner, 'idxlib', None)
    poles = runner.poledata or {}
    for track_poles in poles.values():
        for pole in track_poles:
            _undo(pole, idxlib, catalog)
    if getattr(runner, 'track_mode', None) != 'double' or MAIN not in poles or SUB not in poles:
        return 0
    if not runner.dataprocessor.get_tunnel_poles().get('shared_hanger'):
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
        shifts = tuple(round(s, 6) for s in shifts)
        for pole, shift in zip((main, sub), shifts):       # 두 하수강을 가운데로 → 브래킷을 하수강 면에
            _move(pole.mast, shift)
            _place(pole, idxlib, catalog)
        if not all(_fits(p, idxlib, catalog) for p in (main, sub)):
            for pole, shift in zip((main, sub), shifts):   # 훅이 파이프 밖 → 선로마다 하수강 (되돌림)
                _move(pole.mast, -shift)
                _place(pole, idxlib, catalog)
            continue
        main.mast_shift = shifts[0]
        _move(sub.mast, -shifts[1])                         # 보관은 원래 자리로 (되돌릴 때 그대로 씀)
        sub.removed_mast, sub.mast = sub.mast, None
        count += 1
    return count
