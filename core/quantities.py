"""물량표 — 구성품 역할(enums.component_role)로 전주 구성품·전선 수량 집계

    rows = bill_of_quantities(runner)          # [QuantityRow]
    write_bom_csv(rows, 'c:/temp/물량표.csv')  # 엑셀에서 열리는 UTF-8(BOM) CSV

구성품: (트랙, 분류, 역할, 형식, 오브젝트 이름, 인덱스) 별 개수
전선:   (트랙, '전선', 전선 이름, 구조물, 오브젝트 이름, 인덱스) 별 경간 수·총 길이(m, 경간 길이 합)
정거장: 정거장마다 ('정거장 <이름>', '정거장', 기둥/빔, 형식, 오브젝트 이름, 인덱스) 별 개수·총 길이
       — 이름·인덱스는 정거장 CSV 출력과 같다 (bve/station_csv.StationCSV, 정거장별 묶음 station_bundles)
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
    """전주 구성품·전선 물량 (트랙·분류·역할 순). 인덱스가 없는 자리(출력되지 않는 구성품)는 제외"""
    from core.parts.cantilever350_poles import pole_cantilevers, quantity_rows
    cantilevers = pole_cantilevers(runner)
    rows = []
    for track, poles in (runner.poledata or {}).items():
        counts = defaultdict(int)
        for pole in poles:
            for _, obj in iter_components(pole):
                if getattr(obj, 'index', None) is None or _name(obj).strip().lower() == 'null':
                    continue    # 인덱스 없는 자리, BVE 빈 오브젝트(null)
                role = getattr(obj, 'role', '') or ComponentRole.OTHER
                counts[(str(role), str(getattr(obj, 'spec', '') or ''), _name(obj), obj.index)] += 1
        track_name = track_label(track)
        for (role, spec, name, index), n in counts.items():
            category = CATEGORY.get(ComponentRole.parse(role), '설비')
            rows.append(QuantityRow(track_name, category, role, spec, name, index, n))
        for category, role, spec, name, n, length in quantity_rows([c for c in cantilevers if c.track == track]):
            rows.append(QuantityRow(track_name, category, role, spec, name, None, n, length))
        if include_wires:
            rows += _wire_rows(runner, track, track_name)
    rows += _station_rows(runner)
    order = {'정거장': 0, '전주': 0, '브래킷': 1, '금구': 2, '설비': 3, '전선': 4}
    rows.sort(key=lambda r: (r.track != '본선', r.track.startswith('정거장'), r.track, order.get(r.category, 9),
                             ROLE_ORDER.get(ComponentRole.parse(r.role), 99), str(r.role), str(r.spec), str(r.name),
                             _index_key(r.index)))
    return rows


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


def _station_rows(runner):
    """정거장 단면의 기둥·빔 (정거장마다): 형식·이름·인덱스별 개수, 총 길이(기둥 길이·빔 길이 합).
    홈겸용주(승강장 위, 기초 없음)는 형식에 표시해 따로 센다"""
    if not getattr(runner, 'station_portals', None):
        return []
    from bve.station_csv import StationCSV, station_bundles
    try:
        settings = runner.dataprocessor.get_station_settings()
    except (AttributeError, ValueError):
        return []
    bundles = station_bundles(runner)
    if not bundles:          # 범위 없이 단면만 있는 데이터 (구버전) — 한 묶음으로
        bundles = [('', None, list(runner.station_portals), {})]
    csv = StationCSV([p for _, _, portals, _ in bundles for p in portals], settings, getattr(runner, 'idxlib', None))
    csv.create_csv()        # CSV 출력과 같은 순서로 이름·인덱스를 정한다
    rows = []
    for name, _, portals, _ in bundles:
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
        track = f'정거장 {name}' if name else '정거장'
        for (role, spec, obj, index), (n, length) in groups.items():
            rows.append(QuantityRow(track, '정거장', role, spec, obj, index, n, round(length, 3)))
    return rows


def _wire_rows(runner, track, track_name):
    poles = {p.pos: p for p in runner.poledata.get(track, [])}
    groups = defaultdict(lambda: [0, 0.0])
    for wd in (runner.wire_data or {}).get(track, []):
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
        rows.append(QuantityRow(track_name, '전선', label, structure, name, index, n, round(length, 3)))
    return rows


def write_bom_csv(rows, path):
    """물량표 CSV (엑셀용 UTF-8 BOM)"""
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['트랙', '분류', '역할', '형식', '오브젝트', '인덱스', '수량', '길이(m)'])
        for r in rows:
            writer.writerow([r.track, r.category, r.role, r.spec, r.name, '' if r.index is None else r.index,
                             r.count, '' if r.length is None else r.length])
    return path
