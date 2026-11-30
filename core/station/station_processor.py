"""정거장 빔에 다는 선로별 지지 (하수강 + 가동브래킷) — 전주(PoleDATA, support='beam') 구성품 생성

일반개소와 같은 규칙(직선 편위 ±0.2, 곡선 당김금구)으로 브래킷·금구를 만든 뒤 브래킷 오브젝트만 정거장용
(데이터셋 station.bracket, 기본 G2.1-I/O)으로 바꾸고, 기둥 대신 빔에 매다는 하수강(station.hanger)을 둔다.
건식게이지 = 선로 중심 → 하수강 거리 (station.bracket_gauge, 기본 2.1m). 급전선설비는 빔 쪽이라 만들지 않는다.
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
        for bracket in pole.brackets:
            kind = bracket.bracket_type if bracket.bracket_type in settings['bracket'] else pole.base_type
            index = settings['bracket'].get(kind)
            if index is not None:
                bracket.index = index
                bracket.bracket_name = idxlib.get_name(index) if idxlib is not None else ''
        hanger = settings['hanger']
        pole.mast = Mast(name=idxlib.get_name(hanger) if idxlib is not None else '', index=hanger,
                         offset=(pole.gauge, 0), rotation=rotation, base=None,
                         accessories=[], role=ComponentRole.HANGER, spec='빔하수강')
