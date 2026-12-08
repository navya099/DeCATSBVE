"""포트 조립 3b — 평행틀: 평행 개소 브래킷 둘은 평행틀 귀에 걸린다 (docs/port_assembly.md 3절, 코어, GUI 없이 동작)

에어조인트·에어섹션 평행 개소, 건넘선 인류 구간 C·B, 정거장 지지점 나눔(core/station/bracket_frames.py)은 기둥에
평행틀을 달고 브래킷 둘을 틀 양 끝 귀에 단다. 카탈로그(kind 'spreader')의 귀 포트:

    ear_upper_front / ear_upper_rear  (x, 상부 고리 높이, ∓z)    ear_lower_*  (x, 하부 고리 높이, ∓z)

    브래킷 측점 = 전주 측점 ± |귀 z|     (1M 틀 0.528, 1.6M 틀 0.828 — 예전 상수 0.528·0.8, 사용자 결정으로 메시 값)
    브래킷 x    = 평행틀 귀 x − 브래킷 고리 x   (밴드 대신 평행틀이 기둥·고리 사이 거리를 정함, core/parts/brackets.place_x)
    평행틀 y    = 브래킷 hinge_upper 높이 − 귀 높이   (밴드처럼 브래킷을 따름 — EquipmentDATA.attach='hinge_upper')

카탈로그에 없는 평행틀(터널 G2.1 등)·평행틀이 없는 전주는 예전 상수와 지금 위치 그대로.
평행틀은 I·O(AJ)형 브래킷을 따르고, F형(인상) 브래킷은 F 취부 귀(ear_f_*, 150급 +0.3 — KR DR E-03100-16 A–B)에 건다.
F 취부는 50mm 간격 볼트 구멍으로 위아래 조정 (dims.f_adjust — 150급 에어섹션 인상 0.35 = F 귀 + 한 구멍).
브래킷 상·하부 고리 간격이 평행틀 귀 간격과 다르면(150급 레거시 OpG 1.0m·1.2m ↔ 일반철도용 평행틀 1.2m·1.4m) 평행틀을
옮기지 않는다 — 어느 메시가 맞는지 도면 확인 전 (docs/decisions.md 보류). 어긋남은 frame_misfits 가 보고.
"""
from core.parts.assemble import _clean, _name, component_port, placed_port

FRAME_TYPE = '평행틀'
EAR = 'ear_upper_rear'
EAR_LOWER = 'ear_lower_rear'
# F형(인상) 브래킷 취부 위치 (KR DR E-03100-16 평행틀 "가동브래키트의 취부도" A–B — I·O형 C–D 보다 300 위, 50mm 구멍으로 조정).
# 카탈로그에 이 포트가 없는 평행틀(250급 — CaKo250 F형 메시는 인상이 메시에 들어 있어 I·O 와 같은 귀)은 일반 귀
EAR_F = 'ear_f_upper_rear'
EAR_F_LOWER = 'ear_f_lower_rear'
PAIR_D = 0.528          # 카탈로그에 없는 1M 틀 (에어조인트 2·4호주, 인류 구간 B — 메시와 같음)
LEGACY_MIDDLE_D = 0.8   # 카탈로그에 없는 1.6M 틀 (메시 확인 전 — 예전 출력 그대로)


def frames(pole):
    """전주의 평행틀 (EquipmentDATA type '평행틀')"""
    return [e for e in getattr(pole, 'equipments', None) or [] if getattr(e, 'type', '') == FRAME_TYPE]


def frame_spec(frame, idxlib=None, catalog=None):
    """평행틀 카탈로그 항목 (귀 포트가 있는 것). 이름(EquipmentDATA.name) 또는 인덱스로 찾음. 없으면 None"""
    from core.parts.catalog import load_catalog
    catalog = catalog or load_catalog()
    for name in (getattr(frame, 'name', ''), _name(idxlib, getattr(frame, 'index', None))):
        spec = catalog.get(name) if name else None
        if spec is not None and spec.has(EAR):
            return spec
    return None


def half_spacing(pole, fallback, idxlib=None, catalog=None):
    """평행틀 귀 사이 거리의 절반 (브래킷 측점 보정). 카탈로그에 평행틀이 없으면 fallback"""
    for frame in frames(pole):
        spec = frame_spec(frame, idxlib, catalog)
        if spec is not None:
            return abs(spec.port(EAR)[2])
    return fallback


def spec_half_spacing(name, fallback, catalog=None):
    """평행틀 이름으로 귀 간격의 절반 (평행틀을 달기 전에 측점을 정할 때). 없으면 fallback"""
    from core.parts.catalog import load_catalog
    spec = (catalog or load_catalog()).get(name) if name else None
    return abs(spec.port(EAR)[2]) if spec is not None and spec.has(EAR) else fallback


def frame_ear(pole, idxlib, catalog):
    """브래킷이 걸릴 평행틀 귀의 레일 좌표 (x, y). 카탈로그에 평행틀이 없으면 None"""
    for frame in frames(pole):
        spec = frame_spec(frame, idxlib, catalog)
        if spec is not None and isinstance(getattr(frame, 'offset', None), (tuple, list)):
            return placed_port(spec, frame.offset, frame.rotation, EAR)
    return None


def is_f(bracket):
    """F형(인상) 브래킷인지"""
    from enums.component_role import ComponentRole
    return getattr(bracket, 'role', '') == ComponentRole.BRACKET_F or getattr(bracket, 'bracket_type', '') == 'F'


def ears_for(spec, bracket):
    """브래킷이 걸릴 평행틀 귀 (상부, 하부) — F형 브래킷은 F 취부 귀가 있으면 그것"""
    if is_f(bracket) and spec.has(EAR_F):
        return EAR_F, EAR_F_LOWER
    return EAR, EAR_LOWER


def f_hole_shift(spec, dy):
    """F 취부 귀의 구멍 조정 (KR DR E-03100-16: 50mm 간격 볼트 구멍) — dy(고리 − 기준 F 귀)에 가장 가까운 구멍 이동량.
    카탈로그 dims.f_adjust {pitch, up, down} 이 없으면 0 (조정 없음)"""
    adjust = (spec.dims or {}).get('f_adjust') if hasattr(spec, 'dims') else None
    if not adjust:
        return 0.0
    pitch = float(adjust['pitch'])
    k = max(-round(float(adjust.get('down', 0)) / pitch), min(round(float(adjust.get('up', 0)) / pitch), round(dy / pitch)))
    return k * pitch


def frame_reference(pole, idxlib, catalog):
    """평행틀이 따라갈 브래킷: I·O(AJ)형 — 인상되지 않은 쪽 (도면 C–D). 없으면 bands.reference_bracket"""
    from core.parts.bands import HINGES, reference_bracket
    for bracket in getattr(pole, 'brackets', None) or []:
        if getattr(bracket, 'on_twin', False) or is_f(bracket):
            continue
        spec = catalog.get(_name(idxlib, getattr(bracket, 'index', None)))
        if spec is not None and all(spec.has(h) for h in HINGES):
            return bracket
    return reference_bracket(pole, idxlib, catalog)


def same_spacing(spec, bracket, idxlib, catalog):
    """브래킷 상·하부 고리 간격 = 평행틀 상·하부 귀 간격인지 (한쪽이라도 포트가 없으면 True — 지금처럼 상부를 따름)"""
    upper = component_port(bracket, idxlib, 'hinge_upper', catalog)
    lower = component_port(bracket, idxlib, 'hinge_lower', catalog)
    if upper is None or lower is None or not spec.has(EAR_LOWER):
        return True
    return abs((upper[1] - lower[1]) - (spec.port(EAR)[1] - spec.port(EAR_LOWER)[1])) < 1e-6


def follow_frames(pole, idxlib, catalog):
    """브래킷을 따르는 평행틀(attach)의 높이를 기준 브래킷 hinge_upper 에 맞춘다. 반환: 바꾼 수"""
    changed = 0
    bracket = None
    for frame in frames(pole):
        if getattr(frame, 'attach', '') != 'hinge_upper' or not isinstance(getattr(frame, 'offset', None), (tuple, list)):
            continue
        spec = frame_spec(frame, idxlib, catalog)
        bracket = bracket or frame_reference(pole, idxlib, catalog)
        port = component_port(bracket, idxlib, 'hinge_upper', catalog) if bracket is not None else None
        if spec is None or port is None or not same_spacing(spec, bracket, idxlib, catalog):
            continue
        y = _clean(port[1] - spec.port(ears_for(spec, bracket)[0])[1])
        if y != frame.offset[1]:
            frame.offset = (frame.offset[0], y)
            changed += 1
    return changed


def frame_misfits(pole, idxlib, catalog, tolerance):
    """평행틀 귀와 브래킷 고리(상·하부)가 허용값 넘게 어긋난 브래킷 [(평행틀, 브래킷, 고리, dx, dy)]"""
    out = []
    for frame in frames(pole):
        spec = frame_spec(frame, idxlib, catalog)
        if spec is None:
            continue
        for bracket in getattr(pole, 'brackets', None) or []:
            if getattr(bracket, 'on_twin', False):
                continue
            ears = ears_for(spec, bracket)
            shift = None                          # F 귀 구멍 조정 — 상부 고리로 정하고 하부도 같은 만큼 (브래킷 한 몸)
            for hinge, ear in zip(('hinge_upper', 'hinge_lower'), ears):
                port = component_port(bracket, idxlib, hinge, catalog)
                if port is None or not spec.has(ear):
                    continue
                at = placed_port(spec, frame.offset, frame.rotation, ear)
                dx, dy = port[0] - at[0], port[1] - at[1]
                if ear in (EAR_F, EAR_F_LOWER):
                    shift = f_hole_shift(spec, dy) if shift is None else shift
                    dy -= shift
                if round(max(abs(dx), abs(dy)), 6) > tolerance:
                    out.append((frame.name or str(frame.index), getattr(bracket, 'bracket_name', '') or str(bracket.index),
                                hinge, dx, dy))
        break
    return out


def describe_frame(item):
    frame, bracket, hinge, dx, dy = item
    where = '상부' if hinge == 'hinge_upper' else '하부'
    return f'{bracket} {where} 고리와 {frame} 귀가 x {dx:+.3f}m · y {dy:+.3f}m 어긋남 (맞물림 오차)'


SPLIT_FRAME_PARTS = {'upper': '상부', 'lower': '하부'}


def split_frame_parts(idxlib, parts, length):
    """350급 상·하부 평행틀 {key: (인덱스, 이름)} (데이터셋 spreader_parts.<length>). 이름은 인덱스 라이브러리, 없으면
    생성 메시 이름 '평행틀상부-1M' 등 (tools/split_spreader350.py — 카탈로그 귀 포트를 찾을 수 있게). parts 가 None 이면 None"""
    if parts is None:
        return None
    out = {}
    for key, index in parts.items():
        try:
            name = idxlib.get_name(index) if idxlib is not None else None
        except Exception:  # noqa: BLE001 - 라이브러리 형식과 무관하게 없는 것으로
            name = None
        out[key] = (index, name or f'평행틀{SPLIT_FRAME_PARTS[key]}-{length.upper()}')
    return out
