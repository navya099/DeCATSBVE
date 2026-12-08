"""정거장 빔에 다는 선로별 지지 (하수강 + 가동브래킷) — 전주(PoleDATA, support='beam') 구성품 생성

일반개소와 같은 규칙(직선 편위 ±0.2, 곡선 당김금구)으로 브래킷·금구를 만든 뒤 브래킷 오브젝트만 정거장용
(데이터셋 station.bracket, 기본 G2.1-I/O)으로 바꾸고, 기둥 대신 빔에 매다는 하수강(station.hanger)을 둔다.
건식게이지 = 선로 중심 → 하수강 거리 (station.bracket_gauge, 기본 2.1m). 급전선설비(빔 위 전주대용물)와
AF·FPW 위치는 rebuild 의 단면 구성(build_portals → set_station_feeder)이 넣는다.
하수강은 원점 중심 모델(H하수강)을 건식게이지 위치에 놓는다. 처음에는 첫 빔 형식(트러스빔)의 하수강이고,
rebuild 의 단면 구성(build_portals)이 그 선로를 지지하는 빔 형식에 맞춰 바꾼다 (set_hanger_for_beam).

브래킷 설치 규칙(core/station/bracket_rules.py)에 따라 PoleDATA.beam_mount 가
    'hanger' 위와 같음 / 'shared' 짝 선로의 하수강에 정거장 브래킷만 (하수강 없음) /
    'column' 정거장 기둥에 일반개소 브래킷 (기둥은 단면 출력이 내므로 없음)
"""
from core.mast.mastdata import Mast
from core.pole.curve_section_processor import CurveSectionProcessor
from core.pole.straight_section_processor import StraightSectionProcessor
from enums.component_role import ComponentRole


class StationSectionProcessor:
    @staticmethod
    def process(pole, dataprocessor, idxlib):
        settings = dataprocessor.get_station_settings()
        flip = pole.side == 1
        rotation = 180 if flip else 0
        if pole.radius == 0:
            StraightSectionProcessor.process(pole, dataprocessor, idxlib, rotation, stagger_flip=flip)
        else:
            CurveSectionProcessor.process(pole, dataprocessor, idxlib, rotation)
        mount = getattr(pole, 'beam_mount', 'hanger')
        if mount in ('crossover', 'track', 'end'):   # 건넘선: 애자·지지금구는 build_portals 가 빔 높이에 맞춰 단다
            pole.brackets, pole.mast = [], None
            return
        if mount == 'column':
            pole.mast = None
            set_column_brackets(pole, dataprocessor, idxlib)
            set_airjoint_brackets(pole, dataprocessor, idxlib, mount)
            return
        for bracket in pole.brackets:
            kind = bracket.bracket_type if bracket.bracket_type in settings['bracket'] else pole.base_type
            index = settings['bracket'].get(kind)
            if index is not None:
                bracket.index = index
                bracket.bracket_name = idxlib.get_name(index) if idxlib is not None else ''
        if mount == 'shared':
            pole.mast = None
            set_airjoint_brackets(pole, dataprocessor, idxlib, mount)
            return
        beam_type = settings['beam'][0]['type']
        hanger = settings['hanger'][beam_type]
        pole.mast = Mast(name=idxlib.get_name(hanger) if idxlib is not None else '', index=hanger,
                         offset=(pole.gauge, hanger_y(settings, beam_type, hanger, idxlib)), rotation=rotation, base=None,
                         accessories=[], role=ComponentRole.HANGER, spec='빔하수강')
        set_airjoint_brackets(pole, dataprocessor, idxlib, mount)


def set_airjoint_brackets(pole, dataprocessor, idxlib, mount):
    """빔 지지 에어조인트 (사용자 결정 2026-12 — 정거장 안 빔 구간 에어조인트, 호남고속 익산 병행 구간):
    2·4호주는 F형(무효선 인상) + AJ형, 3호주는 AJ형 둘을 에어조인트 규칙(core/airjoint/aj_bracket_adder.py — 편위·높이
    데이터셋 airjoint.offset)으로 만들고, 브래킷 오브젝트만 지지점에 맞춘다: 하수강(hanger·shared)은 AJ형 = 정거장
    브래킷(station.bracket I/O), 기둥(column)은 기둥 거리에 맞는 구조물 에어조인트 브래킷, F형은 둘 다 기둥 거리에 맞는
    구조물 F브래킷 (건넘선 인류 C·B 와 같은 규칙). 지지점에 평행틀 (하수강 station.hanger_spreader, 기둥 구조물 평행틀 —
    3호주 airjoint 중앙 평행틀 길이, 2·4호주 1m). 1·5호주는 브래킷 그대로 — 장력장치·지선은 rebuild 가 그 빔의 기둥에
    (core/station/station_airjoint.py). 에어조인트가 아니면 아무것도 하지 않는다"""
    from core.airjoint.aj_bracket_adder import AirjointBracketAdder
    from core.airjoint.airjoint_processor import AirJointProcessor
    from core.equipment.equipment_data import EquipmentDATA
    from enums.section_type import SectionType, section_role
    role = section_role(pole.section) if pole.section is not None else None
    if role not in (SectionType.AJ_2, SectionType.AJ_MIDDLE, SectionType.AJ_4):
        return False
    context = AirJointProcessor.context(pole, dataprocessor, idxlib)
    adder = AirjointBracketAdder(context, dataprocessor, idxlib)
    if role == SectionType.AJ_MIDDLE:
        adder.add_middle_brackets(pole, ('AJ형_중간1', 'I'), ('AJ형_중간2', 'O'))
    else:
        adder.add_f_and_aj_brackets(pole, end=role == SectionType.AJ_4)
    settings = dataprocessor.get_station_settings()
    structure = column_bracket_structure(dataprocessor, pole.gauge, pole.structure)
    on_hanger = mount in ('hanger', 'shared')
    for bracket in pole.brackets:
        kind = bracket.spec if bracket.spec in ('I', 'O') else pole.base_type
        try:
            if bracket.bracket_type == 'F':
                index = dataprocessor.get_bracket_codes('F브래킷', structure, kind)
            elif on_hanger:
                index = settings['bracket'].get(kind)
            else:
                index = dataprocessor.get_bracket_codes('에어조인트', structure, kind)
        except (KeyError, ValueError):
            index = None
        if index is not None:
            bracket.index = index
            bracket.bracket_name = idxlib.get_name(index) if idxlib is not None else ''
    length = dataprocessor.get_airjoint_middle_spreader() if role == SectionType.AJ_MIDDLE else '1m'
    if on_hanger:
        index = settings['hanger_spreader'].get(length)
    else:
        try:
            index = dataprocessor.get_spreader_idx(structure, length)
        except (KeyError, ValueError):
            index = None
    if index is not None and pole.structure != '터널':
        pole.equipments.append(EquipmentDATA(name=idxlib.get_name(index) if idxlib is not None else '', index=index,
                                             offset=(pole.gauge, 0), rotation=180 if pole.gauge > 0 else 0,
                                             type='평행틀', role=ComponentRole.SPREADER, spec=STATION_AJ_SPREADER,
                                             attach='hinge_upper'))
    return True


STATION_AJ_SPREADER = '정거장에어조인트'


GAUGE_TOLERANCE = 0.1   # 브래킷 설계 건식게이지가 실제 기둥 거리보다 이만큼까지 짧아도 그 브래킷 (조정 범위)


def column_bracket_structure(dataprocessor, gauge, structure):
    """기둥에 직접 다는 브래킷: 실제 기둥 거리 |gauge| 에 맞는 구조물 브래킷 (mast.gauge 표에서 거리 이상인 가장 짧은
    설계 건식게이지, 없으면 가장 긴 것). 터널 브래킷은 터널에서만. 예: 정거장 기둥 3.5m → 교량 표(3.5) → OPG3.5"""
    table = ((getattr(dataprocessor, 'dataset', None) or {}).get('mast') or {}).get('gauge') or {}
    choices = {k: float(v) for k, v in table.items() if (k == '터널') == (structure == '터널')}
    if not choices:
        return structure
    fits = [k for k, g in choices.items() if g >= abs(gauge) - GAUGE_TOLERANCE]
    if fits:
        return min(fits, key=lambda k: choices[k])
    return max(choices, key=lambda k: choices[k])


def set_column_brackets(pole, dataprocessor, idxlib):
    """정거장 기둥에 직접 단 브래킷을 기둥 거리에 맞는 일반개소 브래킷으로 (구조물 기준이면 토공 3.0m 브래킷이
    3.5m 떨어진 정거장 기둥에 달렸다 — 서해선 홍성 686m)"""
    structure = column_bracket_structure(dataprocessor, pole.gauge, pole.structure)
    for bracket in pole.brackets:
        kind = bracket.bracket_type if bracket.bracket_type in ('I', 'O') else pole.base_type
        try:
            index = dataprocessor.get_bracket_codes('일반개소', structure, kind)
        except (KeyError, ValueError):
            continue
        bracket.index = index
        bracket.bracket_name = idxlib.get_name(index) if idxlib is not None else ''


def hanger_y(settings, beam_type, index=None, idxlib=None, length=None, catalog=None):
    """하수강 높이 — 포트 조립 (docs/port_assembly.md 3b): 하수강이 빔에 걸리는 점을 빔에 맞춘다.
        트러스빔·트러스라멘빔: 하수강 'beam' 포트 = 빔 윗면       강관빔: 하수강 'top'(위끝) = 빔 아랫면 (사용자 결정)
    하수강이 카탈로그에 없으면 데이터셋 표 (station.hanger_y — 모델마다 그려진 높이가 달라 위끝을 빔에 맞춘 값)"""
    from core.parts.assemble import _clean, _name
    from core.parts.catalog import load_catalog
    from core.station.mesh import beam_bottom, beam_top
    spec = (catalog or load_catalog()).get(_name(idxlib, index)) if index is not None else None
    port = 'top' if beam_type == '강관빔' else 'beam'
    if spec is not None and spec.has(port):
        try:
            at = beam_bottom(beam_type, length, settings) if port == 'top' else beam_top(beam_type, length, settings)
        except (KeyError, TypeError, IndexError):
            at = None
        if at is not None:
            return float(_clean(at - spec.port(port)[1]))
    return float((settings.get('hanger_y') or {}).get(beam_type, 0.0))


def set_hanger_for_beam(pole, beam_type, settings, idxlib, length=None, dataset=None):
    """빔 형식에 맞는 하수강(인덱스·높이)으로. 자동으로 붙인 하수강(데이터셋 하수강 중 하나, 350급 파라메트릭 하수강)만
    바꾼다 — 사용자가 고친 것은 유지. 350급 데이터셋의 포탈빔이면 파라메트릭 하수강 A12D01 (core/station/portal_beam —
    인덱스는 assemble_cantilevers 가 mast.parametric.index_start 부터 붙인다)"""
    from core.station.portal_beam import hanger_geometry, is_hanger_geom, is_portal
    mast = pole.mast
    hangers = settings['hanger']
    if mast is None or beam_type not in hangers:
        return False
    parametric = is_hanger_geom(getattr(mast, 'mesh', None))
    if mast.index not in hangers.values() and not parametric:
        return False
    offset = tuple(mast.offset) if isinstance(mast.offset, (tuple, list)) else (mast.offset, 0)
    if is_portal(beam_type) and dataset is not None and _is_350(dataset):
        geom, bottom, _ = hanger_geometry(beam_type, offset[0], settings, dataset, pole.structure)
        if parametric and tuple(mast.mesh) == geom and abs(float(offset[1]) - bottom) < 1e-9:
            return False
        if not parametric:
            mast.library_index = mast.index
        mast.mesh, mast.offset = geom, (offset[0], bottom)
        mast.spec = f'하수강 {geom[5]} MARK {geom[4]}'
        return True
    if parametric:                   # 포탈빔이 아니게 됨: 라이브러리 하수강으로 되돌림
        mast.mesh, mast.spec = (), '빔하수강'
    index = hangers[beam_type]
    y = hanger_y(settings, beam_type, index, idxlib, length)
    if mast.index == index and abs(float(offset[1]) - y) < 1e-9:
        return False
    mast.index = index
    mast.name = idxlib.get_name(index) if idxlib is not None else ''
    mast.offset = (offset[0], y)
    return True


def _is_350(dataset):
    from core.parts.cantilever350_poles import applies
    return applies(dataset)
