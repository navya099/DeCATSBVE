from core.mast.base.mast_base import MastBase
from core.mast.mast_accessory.accessory_builder import AccessoryBuilder
from core.mast.mastdata import Mast
from enums.component_role import ComponentRole
from core.pole.poledata import PoleDATA
from dataset.dataset_getter import DatasetGetter


class MASTBuilder:
    """전주 관련 빌더(기둥, 기초, 악세서리)"""
    @staticmethod
    def build(pole: PoleDATA, dataprocessor: DatasetGetter, idxlib, rotation: float, as_normal: bool = False) -> Mast:
        """as_normal: 구간 전주라도 일반개소 기둥·밴드로 (복주 에어조인트의 쌍 전주 — 전주마다 브래킷 1개)"""
        section = None if as_normal else pole.section
        #기둥
        mast_index = dataprocessor.get_mast_index(pole.structure, section)
        mast_name = idxlib.get_name(mast_index)

        #기초
        foundation_idx = dataprocessor.get_post_base(pole.structure)
        foundation_name = idxlib.get_name(foundation_idx)

        # 기둥 높이: 포트 조립 — 기초 상단(RL 기준 mast.foundation_level)에 기둥 'base' (core/parts/assemble.py).
        # 카탈로그에 없는 기둥(H형주 등)은 지금 방식 (교량 0.381)
        from core.parts.assemble import mast_and_foundation_offsets
        placed = mast_and_foundation_offsets(dataprocessor, idxlib, mast_index, foundation_idx, pole.structure,
                                             pole.gauge, rotation)
        if placed is not None:
            mast_offset, foundation_offset = placed
        else:
            mast_offset = (pole.gauge, MASTBuilder.get_yoffset(dataprocessor, pole.structure))
            foundation_offset = (pole.gauge, 0)
        #전주용 밴드 2개
        # 밴드
        accessories = []
        speed = dataprocessor.get_design_speed()
        if section is None:

             size = 'P10' if speed == 150 or speed == 250 else 'H250'
             accessories += AccessoryBuilder.build(dataprocessor, idxlib, '가동브래킷용', size, pole.structure, rotation,
                                                   pole.gauge)
             accessories += AccessoryBuilder.build(dataprocessor, idxlib, '완철용', size, pole.structure, rotation,
                                                   pole.gauge)
             if dataprocessor.get_extra_band_index():
                 extra_band_dictionray = dataprocessor.get_extra_band_index()
                 for key, value in extra_band_dictionray.items():
                     accessories += AccessoryBuilder.build(dataprocessor, idxlib, key, size, pole.structure, rotation,
                                                           pole.gauge)
        else:
            size ='P12'if speed == 150 or speed == 250 else 'H300'
            accessories += AccessoryBuilder.build(dataprocessor, idxlib, '완철용', size, pole.structure, rotation,
                                               pole.gauge)

        # 보호선 타입 B 독립 밴드: 가동브래킷용 하부 밴드가 없는 구간 전주, 또는 데이터셋 wire.fpw_mount = 'B' (터널 제외)
        if pole.structure != '터널' and (section is not None or dataprocessor.get_fpw_mount() == 'B'):
            accessories += AccessoryBuilder.fpw_band(dataprocessor, idxlib, size, pole.structure, rotation, pole.gauge)

        base = MastBase(name=foundation_name, index=foundation_idx, offset=foundation_offset, rotation=rotation,
                        role=ComponentRole.FOUNDATION)


        tunnel = pole.structure == '터널'           # 터널은 기둥 대신 하수강 (규격 P10/P12 는 밴드용 구분이라 기록 안 함)
        return Mast(name=mast_name, index=mast_index, offset=mast_offset, rotation=rotation, base=base,
                    accessories=accessories, role=ComponentRole.HANGER if tunnel else ComponentRole.MAST,
                    spec='' if tunnel else size)

    @staticmethod
    def get_yoffset(dataprocessor, structure: str) -> float:
        speed = dataprocessor.get_design_speed()
        if speed == 150 or speed == 250:
            return 0.381 if structure == '교량' else 0
        else:
            return 0