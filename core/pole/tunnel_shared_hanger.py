"""복선 터널: 두 선로 가운데 하수강 하나에 하선·상선 브래킷을 함께 단다 (코어, GUI 없이 동작)

사용자 결정 2026-12: 150·250급 복선 터널(tunnel_poles.shared_hanger)은 하수강을 선로 사이 가운데(궤도중심간격/2)에
하나만 세우고 두 선로 브래킷을 거기에 단다. 브래킷 메시는 고정 길이라 하수강을 따라 브래킷이 옮겨지지만 전차선 편위는
그대로 둔다 — 곡선당김금구 훅이 브래킷 곡선당김 파이프를 따라 밀려 같은 편위를 잡는다 (core/parts/brackets.py:
브래킷 지지금구 면 = 하수강 면, 훅이 지지관 구간 안이면 맞물림). 두 전주의 모든 브래킷이 걸릴 때만 합치고,
아니면 지금처럼 선로마다 하수강.

- 일반개소와 에어조인트·에어섹션(평행 개소 브래킷 2개, F형 브래킷 포함) 모두. 하수강은 일반개소·구간 시작·끝 전주는
  전주 기둥 자리(Mast), 평행 개소는 브래킷 금구(역할 HANGER) — 어느 쪽이든 같이 옮긴다
- 판정: 브래킷마다 곡선당김금구 훅이 곡선당김 파이프에, 또는 (곡선당김금구가 없는 F형) 조가선 지지금구가 상부 파이프에
  걸리는지 — 카탈로그(config/parts.json)에 그 포트가 없는 브래킷이 하나라도 있으면 합치지 않는다
- 하수강은 본선(하선) 전주에 (가운데로 옮김, PoleDATA.mast_shift), 상선 전주는 하수강 없이 브래킷·급전선설비만
  (빼낸 하수강은 PoleDATA.removed_hangers 에 원래 자리로 보관)
- 같은 측점의 본선·상선 터널 전주 쌍만 (복주, 350급 엇갈린 전주는 그대로)
- 자동 배치(AutoRunner.run)와 rebuild 때마다 되돌린 뒤 다시 판정한다. 그 사이 구성품을 새로 만든 전주(구간 추가,
  재생성 등)는 되돌리지 않고 기록만 버린다 — 옮긴 자리에 있는 하수강만 되돌리고, 뺀 하수강은 그 브래킷이 그대로일 때만
"""
from core.tracks import MAIN, SUB

_EPS = 1e-6
MAST, FITTING = 'mast', 'fitting'     # 뺀 하수강 자리: 전주 기둥 자리 / 브래킷 금구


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


def _is_hanger(item):
    from enums.component_role import ComponentRole
    return item is not None and getattr(item, 'role', '') == ComponentRole.HANGER


def _hangers(pole):
    """[(브래킷 또는 None(전주 기둥 자리), 하수강)]"""
    out = [(None, pole.mast)] if _is_hanger(pole.mast) else []
    for bracket in pole.brackets:
        out += [(bracket, f) for f in getattr(bracket, 'fittings', None) or [] if _is_hanger(f)]
    return out


def _undo(pole, idxlib, catalog):
    changed = False
    shift = getattr(pole, 'mast_shift', 0.0) or 0.0
    if shift:
        for _, item in _hangers(pole):              # 옮긴 자리에 있는 것만 (새로 만든 하수강은 원래 자리)
            if abs(item.offset[0] - (pole.gauge + shift)) < _EPS:
                _move(item, -shift)
                changed = True
        pole.mast_shift = 0.0
    for owner, item, slot in getattr(pole, 'removed_hangers', None) or []:
        if not any(b is owner for b in pole.brackets):  # 그 사이 구성품을 새로 만듦 → 버림
            continue
        if slot == MAST:
            if pole.mast is None:
                pole.mast = item
                changed = True
        elif not any(f is item for f in owner.fittings):
            owner.fittings.append(item)
            changed = True
    pole.removed_hangers = None
    legacy = getattr(pole, 'removed_mast', None)    # 이전 기록 (일반개소 전주 기둥 자리만 뺐던 때)
    if legacy is not None:
        if pole.mast is None and pole.section is None and len(pole.brackets) == 1:
            pole.mast = legacy
            changed = True
        pole.removed_mast = None
    if changed:
        _place(pole, idxlib, catalog)


def _candidate(pole):
    return (pole is not None and pole.structure == '터널' and getattr(pole, 'support', 'mast') == 'mast'
            and getattr(pole, 'twin', None) is None and bool(pole.brackets) and bool(_hangers(pole)))


def _shift(pole, center):
    """하수강을 선로 사이 가운데(center, 그 선로 기준 x)로 옮길 거리. 하수강이 선로 사이에 없으면 None"""
    if pole.gauge == 0 or (pole.gauge > 0) != (center > 0):
        return None
    if any(abs(item.offset[0] - pole.gauge) > _EPS for _, item in _hangers(pole)):
        return None                                  # 하수강이 전주 게이지 자리에 있지 않음 (수동 편집 등)
    return center - pole.gauge


def _judged(bracket, idxlib, catalog):
    """브래킷 전선 지지점이 카탈로그로 판정되는지: 곡선당김금구 훅 + 곡선당김 파이프,
    또는 (곡선당김금구가 없는 F형) 조가선 지지금구 + 상부 파이프"""
    from core.parts.assemble import component_port
    from core.parts.brackets import PIPE, hook, messenger_fittings, tube
    if hook(bracket, idxlib, catalog) is not None and tube(bracket, idxlib, catalog) is not None:
        return True
    return tube(bracket, idxlib, catalog, PIPE) is not None and any(
        component_port(f, idxlib, 'pipe', catalog) is not None for f in messenger_fittings(bracket))


def _fits(pole, idxlib, catalog):
    """모든 브래킷 지지금구가 하수강 면에, 훅(또는 조가선 지지금구)이 파이프에 걸리는지 (판정할 수 없으면 False)"""
    from core.parts.brackets import arm_misfits, messenger_misfits, tunnel_hanger, tunnel_misfits
    from core.parts.checks import TOLERANCE
    for bracket in pole.brackets:
        if tunnel_hanger(pole, bracket, idxlib, catalog) is None or not _judged(bracket, idxlib, catalog):
            return False
    return not (arm_misfits(pole, idxlib, catalog, TOLERANCE) or tunnel_misfits(pole, idxlib, catalog, TOLERANCE)
                or messenger_misfits(pole, idxlib, catalog, TOLERANCE))


def _remove_hangers(pole):
    """상선 전주 하수강을 빼서 보관 (전주 기둥 자리는 첫 브래킷을 표지로 — 그 브래킷이 그대로일 때만 되돌림)"""
    removed = []
    for owner, item in _hangers(pole):
        if owner is None:
            removed.append((pole.brackets[0], item, MAST))
            pole.mast = None
        else:
            owner.fittings = [f for f in owner.fittings if f is not item]
            removed.append((owner, item, FITTING))
    pole.removed_hangers = removed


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
        for pole, shift in zip((main, sub), shifts):       # 두 전주 하수강을 가운데로 → 브래킷을 하수강 면에
            for _, item in _hangers(pole):
                _move(item, shift)
            _place(pole, idxlib, catalog)
        if not all(_fits(p, idxlib, catalog) for p in (main, sub)):
            for pole, shift in zip((main, sub), shifts):   # 걸리지 않음 → 선로마다 하수강 (되돌림)
                for _, item in _hangers(pole):
                    _move(item, -shift)
                _place(pole, idxlib, catalog)
            continue
        main.mast_shift = shifts[0]
        for _, item in _hangers(sub):                       # 보관은 원래 자리로 (되돌릴 때 그대로 씀)
            _move(item, -shifts[1])
        _remove_hangers(sub)
        count += 1
    return count
