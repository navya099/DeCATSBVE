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
            return
        for bracket in pole.brackets:
            kind = bracket.bracket_type if bracket.bracket_type in settings['bracket'] else pole.base_type
            index = settings['bracket'].get(kind)
            if index is not None:
                bracket.index = index
                bracket.bracket_name = idxlib.get_name(index) if idxlib is not None else ''
        if mount == 'shared':
            pole.mast = None
            return
        beam_type = settings['beam'][0]['type']
        hanger = settings['hanger'][beam_type]
        pole.mast = Mast(name=idxlib.get_name(hanger) if idxlib is not None else '', index=hanger,
                         offset=(pole.gauge, hanger_y(settings, beam_type)), rotation=rotation, base=None,
                         accessories=[], role=ComponentRole.HANGER, spec='빔하수강')


def hanger_y(settings, beam_type):
    """빔 형식별 하수강 높이 (station.hanger_y — 하수강 모델마다 그려진 높이가 달라 위끝을 빔에 맞춤)"""
    return float((settings.get('hanger_y') or {}).get(beam_type, 0.0))


def set_hanger_for_beam(pole, beam_type, settings, idxlib):
    """빔 형식에 맞는 하수강(인덱스·높이)으로. 자동으로 붙인 하수강(데이터셋 하수강 중 하나)만 바꾼다 — 사용자가 고친 것은 유지"""
    mast = pole.mast
    hangers = settings['hanger']
    if mast is None or mast.index not in hangers.values() or beam_type not in hangers:
        return False
    index = hangers[beam_type]
    y = hanger_y(settings, beam_type)
    offset = tuple(mast.offset) if isinstance(mast.offset, (tuple, list)) else (mast.offset, 0)
    if mast.index == index and abs(float(offset[1]) - y) < 1e-9:
        return False
    mast.index = index
    mast.name = idxlib.get_name(index) if idxlib is not None else ''
    mast.offset = (offset[0], y)
    return True
