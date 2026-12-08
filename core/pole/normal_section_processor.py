from core.equipment.equipment_data import EquipmentDATA
from enums.component_role import ComponentRole
from core.mast.mast_builder import MASTBuilder
from core.pole.curve_section_processor import CurveSectionProcessor
from core.pole.poledata import PoleDATA
from core.pole.straight_section_processor import StraightSectionProcessor
from dataset.dataset_getter import DatasetGetter


class NormalSectionProcessor:
    @staticmethod
    def process(pole: PoleDATA, dataprocessor: DatasetGetter, idxlib):
        """노말구간 데이터 생성"""
        #공통변수
        flip = True if pole.side == 1 else False

        # 급전선 설비 인덱스 가져오기
        feeder_idx = dataprocessor.get_feeder_insulator_idx(pole.structure)
        feeder_name = idxlib.get_name(feeder_idx)

        #베이스타입 뒤집기
        if flip:
            rotation = 180
        else:
            rotation = 0

        #브래킷 빌더 호출
        if pole.radius == 0:
            StraightSectionProcessor.process(pole, dataprocessor, idxlib, rotation, stagger_flip=flip)
        else:
            CurveSectionProcessor.process(pole, dataprocessor, idxlib, rotation)


        #전주 빌더 호출
        mast = MASTBuilder.build(pole, dataprocessor, idxlib, rotation)

        #급전선 설비
        equipment = EquipmentDATA(name=feeder_name,index=feeder_idx, offset=(pole.gauge,0),rotation=rotation,type='급전선설비', role=ComponentRole.FEEDER)

        #pole에 기록
        pole.mast = mast
        # 급전선·보호선은 본선·상선 전주에만 — 다른 선로(railN) 개별 전주(정거장 평행 구간, core/station/mast_zone)는 없음
        from core.tracks import parse_rail_track
        if parse_rail_track(getattr(pole, 'track', '') or '') is None:
            pole.equipments.append(equipment)
