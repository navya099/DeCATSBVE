from core.equipment.equipment_data import EquipmentDATA
from enums.component_role import ComponentRole
from core.mast.mast_builder import MASTBuilder
from core.pole.curve_section_processor import CurveSectionProcessor
from core.pole.pole_side import tunnel_wire_side
from core.pole.straight_section_processor import StraightSectionProcessor
from dataset.dataset_getter import DatasetGetter


class TunnelSectionProcessor:
    @staticmethod
    def process(pole, dataprocessor: DatasetGetter, idxlib):
        flip = (pole.side == 1)
        if flip:
            bracket_rotation = 180
            mast_raotation = 180
            feeder_rotation = 0
            stagger_flip = True
        else:
            bracket_rotation = 0
            mast_raotation = 0
            feeder_rotation = 180
            stagger_flip = False


        feeder_idx = dataprocessor.get_feeder_insulator_idx(pole.structure)
        feeder_name = idxlib.get_name(feeder_idx)

        if pole.radius == 0:
            StraightSectionProcessor.process(pole, dataprocessor, idxlib, bracket_rotation, stagger_flip=stagger_flip)
        else:
            CurveSectionProcessor.process(pole, dataprocessor, idxlib, bracket_rotation)

        # 터널 특수 규칙 적용
        # 전주 빌더 호출
        mast = MASTBuilder.build(pole, dataprocessor, idxlib, mast_raotation)

        # 급전선설비는 측면 (평소 전주 반대쪽, 측면 에어조인트 전주는 같은 쪽)
        feeder_side = tunnel_wire_side(pole)
        if feeder_side != -pole.side:
            feeder_rotation = 0 if feeder_side == -1 else 180
        equipment = EquipmentDATA(name=feeder_name, index=feeder_idx,
                                  offset=(abs(pole.gauge) * feeder_side, 0), rotation=feeder_rotation,
                                  type='급전선설비', role=ComponentRole.FEEDER)
        pole.mast = mast
        pole.equipments.append(equipment)