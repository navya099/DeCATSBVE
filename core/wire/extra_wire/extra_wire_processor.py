from core.pole.pole_side import tunnel_wire_side
from core.pole.poledata import PoleDATA
from core.wire.base_wire_procsseor import BaseWireProcessor


class ExtraWireProcessor(BaseWireProcessor):
    def collect_data(self, pole: PoleDATA):
        extra_wire_dict = self.pro.get_extra_wire_dictionary()
        for key, value in extra_wire_dict.items():
            x_offset, y_offset = value[pole.structure].get('x'), value[pole.structure].get('y')
            x_offset_next, y_offset_next = value[pole.next_structure].get('x'), value[pole.next_structure].get('y')
            idx = self.pro.get_feeder_span(pole.span)
            # 현재 구조물 처리
            if pole.structure == '터널':
                x_offset *= tunnel_wire_side(pole)  # 터널은 측면 (core/pole/pole_side.py)
            else:
                x_offset *= pole.side

            # 다음 구조물 처리
            if pole.next_structure == '터널':
                nxt = pole.next_pole
                x_offset_next *= tunnel_wire_side(nxt) if nxt is not None else -pole.next_side
            else:
                x_offset_next *= pole.next_side

            return idx, (x_offset, y_offset), (x_offset_next, y_offset_next), key