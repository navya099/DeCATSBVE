"""물량표 — 구성품 역할(enums.component_role)로 전주 구성품·전선 수량 집계

    rows = bill_of_quantities(runner)          # [QuantityRow]
    write_bom_csv(rows, 'c:/temp/물량표.csv')  # 엑셀에서 열리는 UTF-8(BOM) CSV

구성품: (트랙, 분류, 역할, 형식, 오브젝트 이름, 인덱스) 별 개수
전선:   (트랙, '전선', 전선 이름, 구조물, 오브젝트 이름, 인덱스) 별 경간 수·총 길이(m, 경간 길이 합)
정거장: 정거장마다 ('정거장 <이름>', '정거장', 기둥/빔, 형식, 오브젝트 이름, 인덱스) 별 개수·총 길이
       — 이름·인덱스는 정거장 CSV 출력과 같다 (bve/station_csv.StationCSV, 정거장별 묶음 station_bundles).
       그 정거장 다선 선로 구성품·전선은 '정거장 <이름> / 선로 N' (같은 레일 번호를 여러 정거장이 쓰면 측점으로 나눔)
350급: 전주마다 계산한 가동브래킷 기하(core/parts/cantilever350_poles.py)로 전주 길이 표시별 개수·총 길이,
       브래킷 파이프 종류별 개수·총 길이 (인덱스 없음 — BVE 오브젝트가 아닌 계산 물량)
"""
import csv
from collections import defaultdict
from dataclasses import dataclass

from enums.component_role import ComponentRole, iter_components
from core.tracks import track_label

CATEGORY = {
    ComponentRole.MAST: '전주', ComponentRole.HANGER: '전주', ComponentRole.FOUNDATION: '전주', ComponentRole.BEAM: '전주',
    ComponentRole.BAND_BRACKET: '전주', ComponentRole.BAND_ARM: '전주', ComponentRole.BAND_FPW: '전주', ComponentRole.BAND: '전주',
    ComponentRole.BRACKET: '브래킷', ComponentRole.BRACKET_F: '브래킷', ComponentRole.BRACKET_AJ: '브래킷',
    ComponentRole.FIT_CW: '금구', ComponentRole.FIT_MW: '금구', ComponentRole.FIT_STEADY: '금구',
}
ROLE_ORDER = {role: i for i, role in enumerate(ComponentRole)}


@dataclass
class QuantityRow:
    track: str
    category: str       # 전주 · 브래킷 · 금구 · 설비 · 전선
    role: str
    spec: str
    name: str
    index: int | None
    count: int
    length: float | None = None   # 전선 총 길이 (m)


def _name(obj):
    return str(getattr(obj, 'name', None) or getattr(obj, 'bracket_name', None) or getattr(obj, 'label', None) or '')


def bill_of_quantities(runner, include_wires=True):
    """전주 구성품·전선 물량 (트랙·분류·역할 순). 인덱스가 없는 자리(출력되지 않는 구성품)는 제외.
    정거장 다선 선로(railN)는 정거장마다 '정거장 <이름> / 선로 N' 으로 나눠 그 정거장 기둥·빔('정거장 <이름>') 뒤에
    (정거장 CSV 묶음 bve/station_csv.station_bundles 와 같은 기준 — 같은 레일 번호를 여러 정거장이 써도 섞이지 않음)"""
    from core.parts.cantilever350_poles import pole_cantilevers, quantity_rows
    from core.tracks import track_keys
    cantilevers = pole_cantilevers(runner)
    bundles = _bundles(runner)
    in_stations = {track for _, _, _, tracks in bundles for track in tracks}
    groups = []          # (표의 트랙 이름, 트랙 키, 전주, 전선) — 표 순서
    for track in track_keys(runner):
        if track not in in_stations:
            groups.append((track_label(track), track, runner.poledata.get(track) or [],
                           (runner.wire_data or {}).get(track) or []))
    station_groups = []
    for name, rng, portals, tracks in bundles:
        station_groups.append((_station_label(name, rng), portals))
        for track in sorted(tracks, key=_rail_key):
            poles, wires = tracks[track]
            groups.append((f'{_station_label(name, rng)} / {track_label(track)}', track, poles, wires))
    rows = []
    for track_name, track, poles, wires in groups:
        counts = defaultdict(int)
        for pole in poles:
            for _, obj in iter_components(pole):
                if getattr(obj, 'index', None) is None or _name(obj).strip().lower() == 'null':
                    continue    # 인덱스 없는 자리, BVE 빈 오브젝트(null)
                role = getattr(obj, 'role', '') or ComponentRole.OTHER
                counts[(str(role), str(getattr(obj, 'spec', '') or ''), _name(obj), obj.index)] += 1
        for (role, spec, name, index), n in counts.items():
            category = CATEGORY.get(ComponentRole.parse(role), '설비')
            rows.append(QuantityRow(track_name, category, role, spec, name, index, n))
        mine = {id(p) for p in poles}
        for category, role, spec, name, n, length in quantity_rows(
                [c for c in cantilevers if c.track == track and id(c.pole) in mine]):
            rows.append(QuantityRow(track_name, category, role, spec, name, None, n, length))
        if include_wires:
            rows += _wire_rows(runner, poles, wires, track_name)
    rows += _station_rows(runner, station_groups)
    # 표 순서: 본선·상선·(정거장 밖 다선 선로) → 정거장마다 기둥·빔, 그 정거장 선로들
    track_order = {}
    for track_name, *_ in groups[:len(groups) - sum(len(t) for *_, t in bundles)]:
        track_order.setdefault(track_name, len(track_order))
    for name, rng, _, tracks in bundles:
        track_order.setdefault(_station_label(name, rng), len(track_order))
        for track in sorted(tracks, key=_rail_key):
            track_order.setdefault(f'{_station_label(name, rng)} / {track_label(track)}', len(track_order))
    order = {'정거장': 0, '전주': 0, '브래킷': 1, '금구': 2, '설비': 3, '전선': 4}
    rows.sort(key=lambda r: (track_order.get(r.track, len(track_order)), r.track, order.get(r.category, 9),
                             ROLE_ORDER.get(ComponentRole.parse(r.role), 99), str(r.role), str(r.spec), str(r.name),
                             _index_key(r.index)))
    return rows


def _station_label(name, rng=None):
    from bve.station_csv import bundle_label
    return bundle_label(name, rng)


def _rail_key(track):
    from core.tracks import track_sort_key
    return track_sort_key(track)


def _bundles(runner):
    """정거장 묶음 [(이름, 범위, 단면, {트랙: (전주, 전선)})]. 범위 없이 단면만 있는 데이터(구버전)는 단면만 한 묶음"""
    from bve.station_csv import station_bundles
    bundles = station_bundles(runner)
    if not bundles and getattr(runner, 'station_portals', None):
        bundles = [('', None, list(runner.station_portals), {})]
    return bundles


def _text(value):
    """표 칸 문자열 — 엑셀·인덱스 라이브러리의 빈 칸(None·NaN)은 '' (숫자와 문자열이 섞이면 정렬이 깨진다)"""
    if value is None or (isinstance(value, float) and value != value):
        return ''
    return str(value)


def _index_key(index):
    """인덱스 정렬 키: 숫자 먼저(작은 순), 숫자가 아니면 뒤에 문자열 순"""
    try:
        return (0, float(index), '')
    except (TypeError, ValueError):
        return (0, -1.0, '') if index is None else (1, 0.0, str(index))


def _station_rows(runner, station_groups):
    """정거장 단면의 기둥·빔 (정거장마다): 형식·이름·인덱스별 개수, 총 길이(기둥 길이·빔 길이 합).
    station_groups: [(표의 트랙 이름 '정거장 <이름>'·'터널 갱구 빔', 단면 목록)]. 홈겸용주(승강장 위, 기초 없음)는 형식에 표시해 따로 센다"""
    if not station_groups:
        return []
    from bve.station_csv import StationCSV
    try:
        settings = runner.dataprocessor.get_station_settings()
    except (AttributeError, ValueError):
        return []
    csv = StationCSV([p for _, portals in station_groups for p in portals], settings, getattr(runner, 'idxlib', None))
    csv.create_csv()        # CSV 출력과 같은 순서로 이름·인덱스를 정한다
    rows = []
    for name, portals in station_groups:
        groups = defaultdict(lambda: [0, 0.0])
        for portal in portals:
            for column in portal.columns:
                spec = f'{column.kind} {column.spec}' + (' 홈겸용주' if getattr(column, 'on_platform', False) else '')
                key = (str(column.role), spec, _text(column.name), column.index)
                groups[key][0] += 1
                groups[key][1] += float(column.length)
            for beam in portal.beams:
                key = (str(beam.role), _text(beam.type), _text(beam.name), beam.index)
                groups[key][0] += 1
                groups[key][1] += float(beam.length)
        for (role, spec, obj, index), (n, length) in groups.items():
            rows.append(QuantityRow(name, '정거장', role, spec, obj, index, n, round(length, 3)))
    return rows


def _wire_rows(runner, poles, wires, track_name):
    poles = {p.pos: p for p in poles}
    groups = defaultdict(lambda: [0, 0.0])
    for wd in wires:
        pole = poles.get(wd.pos)
        if pole is None or pole.next_pos is None:
            continue
        for w in wd.wires:
            if w.index is None:
                continue
            start = w.station if w.station is not None else pole.pos
            key = (str(w.label), _text(pole.structure), w.index)
            groups[key][0] += 1
            groups[key][1] += pole.next_pos - start
    lib = getattr(runner, 'idxlib', None)
    rows = []
    for (label, structure, index), (n, length) in groups.items():
        name = _text(lib.get_name(index) if lib is not None and hasattr(lib, 'get_name') else None)
        if not name:
            name = _parametric_wire_name(runner, index) or name
        rows.append(QuantityRow(track_name, '전선', label, structure, name, index, n, round(length, 3)))
    return rows


def _parametric_wire_name(runner, index):
    """소수 경간 파라메트릭 전선 이름 (종류 길이m). 아니면 None"""
    from core.wire.parametric_wire import decode
    dataset = getattr(runner, 'dataprocessor', None)
    info = decode(dataset, index) if dataset is not None else None
    return f'{info[0]} {info[1]:g}m (파라메트릭)' if info else None


def write_bom_csv(rows, path):
    """물량표 CSV (엑셀용 UTF-8 BOM)"""
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['트랙', '분류', '역할', '형식', '오브젝트', '인덱스', '수량', '길이(m)'])
        for r in rows:
            writer.writerow([r.track, r.category, r.role, r.spec, r.name, '' if r.index is None else r.index,
                             r.count, '' if r.length is None else r.length])
    return path
