"""조립 점검 — 시공 불가 배치 차단 (docs/port_assembly.md, 코어, GUI 없이 동작)

기둥 범위: 기둥에 붙는 부속(밴드 등, Mast.accessories)의 높이는 그 기둥의 base ~ top 안이어야 한다 (사용자: top 을 알면
밴드가 전주 범위를 넘는지 알 수 있다 — 시공 불가 원천 차단). 기둥 base·top 은 카탈로그 포트를 배치에 적용한 값
(core/parts/assemble.component_port). 카탈로그에 기둥(또는 base·top)이 없으면 점검하지 않는다.
맞물림: 브래킷을 따르는 밴드(attach)의 ear 와 브래킷 고리가 2cm 넘게 떨어지면 보고 (core/parts/bands.closures),
곡선당김금구 훅이 브래킷 지지관(구간 포트)에 걸리지 않으면 보고 (core/parts/brackets.arm_misfits — 편위 조정 범위 초과),
평행틀 귀와 브래킷 고리가 2cm 넘게 떨어지면 보고 (core/parts/frames.frame_misfits).
조가선 지지금구: 'pipe' 포트가 브래킷 상부 파이프(구간 포트)에 걸리지 않으면 보고 (brackets.messenger_misfits).
터널: Tn 브래킷 지지금구 면이 터널 하수강 면에서 2cm 넘게 떨어지거나 하수강 bottom~top 밖이면 보고 (brackets.tunnel_misfits).
하수강: 정거장 하수강에 단 브래킷 고리가 하수강 base~top 밖이면 보고 (hanger_violations — 하수강은 빔이, 브래킷은 전차선이 정함).
급전선: 전주가 직접 지정한 AF 현수점(정거장 빔 지지점·사용자 지정)이 그 전주 급전선설비 현수점에서 2cm 넘게 떨어지면 보고 (feeders.feeder_misfits).
"""
TOLERANCE = 0.02     # 닫힘 오차 허용값 (사용자 결정 2cm)


def mast_range(mast, idxlib, catalog=None):
    """(base y, top y) 레일 기준 — 카탈로그로 알 수 없으면 None"""
    from core.parts.assemble import component_port
    base = component_port(mast, idxlib, 'base', catalog)
    top = component_port(mast, idxlib, 'top', catalog)
    if base is None or top is None:
        return None
    return base[1], top[1]


def mast_range_violations(mast, idxlib, catalog=None):
    """기둥 범위를 벗어난 부속 [(이름, 높이, base y, top y)]"""
    if mast is None:
        return []
    span = mast_range(mast, idxlib, catalog)
    if span is None:
        return []
    lo, hi = span
    out = []
    for acc in mast.accessories or []:
        offset = getattr(acc, 'offset', None)
        if not isinstance(offset, (tuple, list)):
            continue
        y = float(offset[1])
        if y < lo - TOLERANCE or y > hi + TOLERANCE:
            out.append((getattr(acc, 'name', '') or str(getattr(acc, 'index', '')), y, lo, hi))
    return out


def hanger_violations(pole, idxlib, catalog=None):
    """정거장 하수강(Mast role HANGER)에 단 브래킷 고리가 하수강 base~top 밖 [(브래킷, 고리, 높이, base y, top y)].
    브래킷 높이는 전차선(곡선당김금구)이, 하수강 높이는 빔이 정하므로 그 사이가 하수강 길이 안이어야 한다"""
    from core.parts.assemble import component_port
    from enums.component_role import ComponentRole
    mast = getattr(pole, 'mast', None)
    if mast is None or getattr(mast, 'role', '') != ComponentRole.HANGER:
        return []
    span = mast_range(mast, idxlib, catalog)
    if span is None:
        return []
    lo, hi = span
    out = []
    for bracket in getattr(pole, 'brackets', None) or []:
        for hinge in ('hinge_upper', 'hinge_lower'):
            port = component_port(bracket, idxlib, hinge, catalog)
            if port is not None and (port[1] < lo - TOLERANCE or port[1] > hi + TOLERANCE):
                out.append((getattr(bracket, 'bracket_name', '') or str(bracket.index), hinge, port[1], lo, hi))
    return out


def describe_hanger(violation):
    bracket, hinge, y, lo, hi = violation
    where = '상부' if hinge == 'hinge_upper' else '하부'
    side = f'아래끝 {lo:g}m 아래' if y < lo else f'위끝 {hi:g}m 위'
    return f'{bracket} {where} 고리 {y:g}m 가 하수강 {side} (시공 불가)'


def describe(violation):
    name, y, lo, hi = violation
    where = f'위끝 {hi:g}m 를 넘음' if y > hi else f'바닥 {lo:g}m 아래'
    return f'{name} 높이 {y:g}m 가 기둥 {where} (시공 불가)'


def check_assembly(runner):
    """모든 전주(복주 두 번째 전주 포함)의 기둥 범위·브래킷 맞물림 점검 → 메시지 목록 ('[트랙] 측점m 전주번호: …')"""
    from core.parts.bands import closures, describe_closure
    from core.parts.brackets import (arm_misfits, describe_arm, describe_messenger, describe_tunnel,
                                     messenger_misfits, tunnel_misfits)
    from core.parts.catalog import load_catalog
    from core.parts.feeders import describe_feeder, feeder_misfits
    from core.parts.frames import describe_frame, frame_misfits
    from core.tracks import sort_tracks
    catalog = load_catalog()
    idxlib = getattr(runner, 'idxlib', None)
    errors = []
    for track in sort_tracks(runner.poledata or {}):
        for pole in runner.poledata[track]:
            masts = [pole.mast] + ([pole.twin.mast] if getattr(pole, 'twin', None) is not None else [])
            for mast in masts:
                for v in mast_range_violations(mast, idxlib, catalog):
                    errors.append(f'[{track}] {pole.pos}m {pole.post_number}: {describe(v)}')
            for h in hanger_violations(pole, idxlib, catalog):
                errors.append(f'[{track}] {pole.pos}m {pole.post_number}: {describe_hanger(h)}')
            for c in closures(pole, idxlib, catalog, TOLERANCE):
                errors.append(f'[{track}] {pole.pos}m {pole.post_number}: {describe_closure(c)}')
            for a in arm_misfits(pole, idxlib, catalog, TOLERANCE):
                errors.append(f'[{track}] {pole.pos}m {pole.post_number}: {describe_arm(a)}')
            for t in tunnel_misfits(pole, idxlib, catalog, TOLERANCE):
                errors.append(f'[{track}] {pole.pos}m {pole.post_number}: {describe_tunnel(t)}')
            for m in messenger_misfits(pole, idxlib, catalog, TOLERANCE):
                errors.append(f'[{track}] {pole.pos}m {pole.post_number}: {describe_messenger(m)}')
            for f in frame_misfits(pole, idxlib, catalog, TOLERANCE):
                errors.append(f'[{track}] {pole.pos}m {pole.post_number}: {describe_frame(f)}')
            for f in feeder_misfits(pole, idxlib, catalog, TOLERANCE):
                errors.append(f'[{track}] {pole.pos}m {pole.post_number}: {describe_feeder(f)}')
    return errors
