from core.mast.mast_accessory.mast_accessory import MastAccessory
from enums.component_role import ComponentRole

BAND_ROLE = {"가동브래킷용": ComponentRole.BAND_BRACKET, "완철용": ComponentRole.BAND_ARM}
# 가동브래킷용 상·하부 밴드는 브래킷 상·하부 고리를 따른다 (core/parts/bands.py — 높이는 rebuild 에서 브래킷 포트로)
BRACKET_HINGE = {"상부": "hinge_upper", "하부": "hinge_lower"}


class AccessoryBuilder:
    @staticmethod
    def build(dataprocessor, idxlib, band_type, size, structure, rotation, gauge) -> list[MastAccessory]:
        accessories = []
        if band_type in ["가동브래킷용", "완철용"]:
            band_dict = dataprocessor.get_mast_band_index(band_type=band_type, size=size)
            offset_dict = dataprocessor.get_mast_band_offset(band_type=band_type, current_structure=structure)

            if structure != '터널':
                if isinstance(band_dict, dict):  # 상부/하부 존재
                    for pos in band_dict:
                        idx = band_dict[pos]
                        name = idxlib.get_name(idx)
                        offset = offset_dict[pos]
                        attach = BRACKET_HINGE.get(str(pos), '') if band_type == "가동브래킷용" else ''
                        accessories.append(MastAccessory(name=name, index=idx, rotation=rotation, offset=(gauge, offset),
                                                         role=BAND_ROLE[band_type], spec=str(pos), attach=attach))
                else:  # 단일 밴드
                    idx = band_dict
                    name = idxlib.get_name(idx)
                    offset = offset_dict
                    accessories.append(MastAccessory(name=name, index=idx, rotation=rotation, offset=(gauge, offset),
                                                     role=BAND_ROLE[band_type]))

            # 기타 밴드 타입 처리 (안전하게 확장)
        else:
            extra_band_dict = dataprocessor.get_extra_band_index() or {}
            extra_offset_dict = dataprocessor.get_extra_band_offset() or {}

            for sub_type, sub_dict in extra_band_dict.items():
                offset_sub = extra_offset_dict.get(sub_type, {})
                idx = sub_dict.get(size)# P10/P12 구조
                name = idxlib.get_name(idx)
                offset = offset_sub.get(structure, 0)
                accessories.append(
                    MastAccessory(name=name, index=idx, rotation=rotation, offset=(gauge, offset),
                                  role=ComponentRole.BAND, spec=str(sub_type)))

        return accessories

    @staticmethod
    def fpw_band(dataprocessor, idxlib, size, structure, rotation, gauge):
        """보호선 타입 B 독립 밴드 (KR DR E-03270-02 일반개소(강관주) 비절연보호선용 1호) — 기둥 축, 높이 = 데이터셋 보호선 높이
        (wire.offset.FPW). 보호선 x 는 밴드 fpw 포트를 따른다 (core/parts/feeders.fpw_port). 그 규격 밴드가 없으면 []"""
        index = dataprocessor.get_fpw_band_index(size)
        if index is None:
            return []
        y = dataprocessor.get_fpw_offset(structure).get('y')
        name = (idxlib.get_name(index) if idxlib is not None else None) or f'비절연보호선용밴드1호_{size}'   # 라이브러리에 아직 없을 때
        return [MastAccessory(name=name, index=index, rotation=rotation,
                              offset=(gauge, y), role=ComponentRole.BAND_FPW, spec=size)]
