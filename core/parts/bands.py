"""포트 조립 — 가동브래킷용 밴드는 브래킷을 따른다 (docs/port_assembly.md 3절·9절 3a, 코어, GUI 없이 동작)

시공 순서 (사용자): 브래킷 조립 → 곡선당김금구 조립 → 전차선 높이에 맞춰 브래킷을 전주에 댄다 (이때 밴드 위치가 정해짐)
→ 밴드 볼트 체결. 그래서 밴드 높이는 데이터셋 표(mast.band.yoffset)가 아니라 브래킷 고리 포트에서 나온다:

    밴드 y = 브래킷 hinge_upper / hinge_lower 의 레일 높이 − 밴드 ear 높이
    밴드 x = 기둥 축 (그대로) — 기둥과 브래킷 고리 사이 거리는 밴드 ear 가 정한다 (P10 0.234 / P12 0.254)

브래킷 x 는 아직 움직이지 않는다 (곡선당김금구가 브래킷에 붙는 3b 단계에서 함께). 대신 밴드 ear 와 브래킷 고리의
x 차이를 맞물림 오차로 점검한다 (closures — 허용 2cm, core/parts/checks.py).

따라가는 밴드 = attach 가 'hinge_upper'·'hinge_lower' 인 기둥 부속(MastAccessory, 자동 생성)과 정거장 기둥 밴드
(EquipmentDATA, core/station/column_bands.py). 사용자가 위치를 고친 밴드와
구버전 .dat 에서 표 값이 아닌 밴드는 attach='' 라 그대로 둔다. 기준 브래킷 = 그 전주(복주 두 번째 전주 제외)의
브래킷 중 카탈로그에 고리 포트가 있는 첫 브래킷. 브래킷이나 밴드가 카탈로그에 없으면 지금 높이 그대로.
"""
from core.parts.assemble import _clean, component_port

HINGES = ('hinge_upper', 'hinge_lower')


def reference_bracket(pole, idxlib, catalog):
    """밴드가 따라갈 브래킷 (카탈로그에 고리 포트가 있는 첫 브래킷, 복주 두 번째 전주 브래킷 제외). 없으면 None"""
    from core.parts.assemble import _name
    for bracket in getattr(pole, 'brackets', None) or []:
        if getattr(bracket, 'on_twin', False):
            continue
        spec = catalog.get(_name(idxlib, getattr(bracket, 'index', None)))
        if spec is not None and all(spec.has(h) for h in HINGES):
            return bracket
    return None


def band_offset(band, bracket, hinge, idxlib, catalog):
    """브래킷 고리(hinge)에 밴드 ear 를 맞춘 밴드 오프셋 (x 는 기둥 축 그대로). 정할 수 없으면 None"""
    from core.parts.assemble import _name
    spec = catalog.get(_name(idxlib, getattr(band, 'index', None)))
    port = component_port(bracket, idxlib, hinge, catalog)
    if spec is None or not spec.has('ear') or port is None:
        return None
    return band.offset[0], _clean(port[1] - spec.port('ear')[1])


def following_bands(pole):
    """브래킷 고리를 따르는 밴드 (기둥 부속 + 정거장 기둥 밴드)"""
    mast = getattr(pole, 'mast', None)
    items = list((mast.accessories or []) if mast is not None else []) + list(getattr(pole, 'equipments', None) or [])
    return [b for b in items if getattr(b, 'attach', '') in HINGES and getattr(b, 'type', '') != '평행틀']


def follow_pole(pole, idxlib, catalog=None):
    """전주 하나의 따라가는 밴드 높이를 기준 브래킷 고리에 맞춘다. 반환: 바꾼 밴드 수"""
    from core.parts.catalog import load_catalog
    catalog = catalog or load_catalog()
    bands = following_bands(pole)
    bracket = reference_bracket(pole, idxlib, catalog) if bands else None
    if bracket is None:
        return 0
    changed = 0
    for band in bands:
        hinge = band.attach
        if not isinstance(getattr(band, 'offset', None), (tuple, list)):
            continue
        offset = band_offset(band, bracket, hinge, idxlib, catalog)
        if offset is not None and tuple(offset) != tuple(band.offset):
            band.offset = offset
            changed += 1
    return changed


def assemble_pole(pole, idxlib, catalog=None):
    """전주 하나 조립: 브래킷(y 는 곡선당김금구, x 는 평행틀·밴드 — core/parts/brackets.py) → 평행틀·밴드 높이(브래킷 고리).
    반환: 바꾼 부품 수"""
    from core.parts.brackets import place_pole
    from core.parts.catalog import load_catalog
    from core.parts.frames import follow_frames
    catalog = catalog or load_catalog()
    return place_pole(pole, idxlib, catalog) + follow_frames(pole, idxlib, catalog) + follow_pole(pole, idxlib, catalog)


def follow_brackets(runner):
    """모든 전주 조립 (assemble_pole — rebuild 가 브래킷 확정 뒤에 부름). 반환: 바꾼 부품 수"""
    from core.parts.catalog import load_catalog
    catalog = load_catalog()
    idxlib = getattr(runner, 'idxlib', None)
    return sum(assemble_pole(pole, idxlib, catalog) for poles in (runner.poledata or {}).values() for pole in poles)


def closure(band, bracket, hinge, idxlib, catalog):
    """밴드 ear 와 브래킷 고리의 레일 좌표 차이 (dx, dy). 정할 수 없으면 None"""
    ear = component_port(band, idxlib, 'ear', catalog)
    port = component_port(bracket, idxlib, hinge, catalog)
    if ear is None or port is None:
        return None
    return port[0] - ear[0], port[1] - ear[1]


def closures(pole, idxlib, catalog, tolerance):
    """맞물림 오차가 허용값을 넘는 밴드 — 전주당 한 항목 [(밴드 이름들, 브래킷 이름, 고리들, dx, dy)] (가장 큰 오차)"""
    bands = following_bands(pole)
    bracket = reference_bracket(pole, idxlib, catalog) if bands else None
    if bracket is None:
        return []
    over = []
    for band in bands:
        gap = closure(band, bracket, band.attach, idxlib, catalog)
        if gap is not None and round(max(abs(gap[0]), abs(gap[1])), 6) > tolerance:   # 허용값과 같으면 통과 (P12 밴드 2cm)
            over.append((band, gap))
    if not over:
        return []
    _, (dx, dy) = max(over, key=lambda item: max(abs(item[1][0]), abs(item[1][1])))
    names = ', '.join(dict.fromkeys(getattr(b, 'name', '') for b, _ in over))
    hinges = tuple(b.attach for b, _ in over)
    return [(names, getattr(bracket, 'bracket_name', '') or str(bracket.index), hinges, dx, dy)]


def describe_closure(item):
    bands, bracket, hinges, dx, dy = item
    where = '·'.join('상부' if h == 'hinge_upper' else '하부' for h in hinges)
    return f'{bracket} {where} 고리와 {bands} 가 x {dx:+.3f}m · y {dy:+.3f}m 어긋남 (맞물림 오차)'
