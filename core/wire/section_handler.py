from core.wire.aj_wire_processor import AirjointWireProcessor
from core.wire.as_wire_processor import AirSectionWireProcessor
from enums.section_type import SectionType


class WireSectionHandler:
    def __init__(self, commonprocessor ,dataprocseor, polyline_with_sta, curve_list):
        self.compros = commonprocessor
        self.datapro = dataprocseor
        self.al = polyline_with_sta
        self.airpro = AirjointWireProcessor(self.compros, self.datapro, self.al)
        self.aspro = AirSectionWireProcessor(self.compros, self.datapro, self.al)
        self.curve_list = curve_list
    def run(self, pole, next_pole, wire, pitch_angle):
        """일반개소 및 에어조인트개소 구분처리"""
        if pole.side == -1:
            sign = -1 if pole.base_type == 'I' else 1
            next_sign = -1 if pole.next_base_type == 'I' else 1
        else:
            sign = 1 if pole.base_type == 'I' else -1
            next_sign = 1 if pole.next_base_type == 'I' else -1

        start_offset = sign * 0.2
        end_offset = next_sign * 0.2
        # 전선 인덱스 얻기
        cw_index = self.datapro.get_contact_wire_span(wire.span, pole.structure)



        section = SectionType.parse(pole.section)  # 흐름방지 위치는 section 이 아님(PoleDATA.flowstop)
        if section is None:
            self.process_normal_section(pole,next_pole, wire, pitch_angle, start_offset, end_offset, cw_index)
        elif section.is_airjoint:
            self.process_airjoint_section(pole, next_pole,wire, pitch_angle, start_offset, cw_index)
        elif section.is_airsection:
            self.process_airsection(pole, next_pole,wire, pitch_angle, start_offset, cw_index)

    def process_normal_section(self, pole,next_pole,  wire, pitch_angle, offset1, offset2, index):
        # 전주가 전차선 편위를 직접 지정 (PoleDATA.wire_offsets['CW'] — 정거장 건넘선 지지점)
        own = (getattr(pole, 'wire_offsets', None) or {}).get('CW')
        nxt = (getattr(next_pole, 'wire_offsets', None) or {}).get('CW')
        # 브래킷에서 stagger 직접 가져오기
        if own is not None:
            start_offset = own[0]
            start_cw_height = self.datapro.get_contact_wire_height(pole.structure)
        elif pole.brackets and hasattr(pole.brackets[0], "stagger"):
            start_offset = pole.brackets[0].stagger
            start_cw_height = self.datapro.get_contact_wire_height(pole.structure)
        else:
            # fallback: 기본값
            print(f'[DEBUG]:return fallback start_offset at {pole.pos},{pole.section} in process_normal_section')
            start_offset = offset1
            start_cw_height = self.datapro.get_contact_wire_height(pole.structure)
        # 다음 pole도 동일하게 처리
        if nxt is not None:
            end_offset = nxt[0]
            end_cw_height = self.datapro.get_contact_wire_height(next_pole.structure)
        elif next_pole.brackets and hasattr(next_pole.brackets[0], "stagger"):
            end_offset = next_pole.brackets[0].stagger
            end_cw_height = self.datapro.get_contact_wire_height(next_pole.structure)
        else:
            print(f'[DEBUG]:return fallback end_offset at {pole.pos},{pole.section} in process_normal_section')
            end_offset = offset2
            end_cw_height = self.datapro.get_contact_wire_height(next_pole.structure)
        if start_cw_height == end_cw_height:
            wire.add_wire(self.compros.run(
                self.al, index,
                pole.pos, pole.next_pos, pole.z, pole.next_z,
                start=(start_offset, start_cw_height), end=(end_offset, end_cw_height),
                pitch_angle=pitch_angle, label='전차선'
            ))
        else:
            cw_idx = self.datapro.get_inactive_cw_span(pole.span)
            mw_idx = self.datapro.get_inactive_mw_span(pole.span)
            start_system_height = self.datapro.get_system_height(pole.structure)
            end_system_height = self.datapro.get_system_height(next_pole.structure)
            wire.add_wire(self.compros.run(
                self.al, cw_idx,
                pole.pos, pole.next_pos, pole.z, pole.next_z,
                start=(start_offset, start_cw_height), end=(end_offset, end_cw_height),
                pitch_angle=pitch_angle, label='전차선'
            ))
            wire.add_wire(self.compros.run(
                self.al, mw_idx,
                pole.pos, pole.next_pos, pole.z, pole.next_z,
                start=(start_offset, start_cw_height + start_system_height), end=(end_offset, end_cw_height + end_system_height),
                pitch_angle=pitch_angle, label='조가선'
            ))
    def process_airjoint_section(self, pole, next_pole, wire, pitch_angle , offset, index):
        self.airpro.run(pole, next_pole, wire, pitch_angle ,offset, index)

    def process_airsection(self, pole, next_pole, wire, pitch_angle , offset, index):
        self.aspro.run(pole, next_pole, wire, pitch_angle ,offset, index)