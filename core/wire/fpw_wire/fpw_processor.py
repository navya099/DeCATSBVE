from core.pole.poledata import PoleDATA
from core.wire.base_wire_procsseor import BaseWireProcessor
from core.wire.feeder_offset import wire_offsets


class FPWWireProcessor(BaseWireProcessor):
    def collect_data(self, pole: PoleDATA):
        idx = self.pro.get_protection_wire_span(pole.span)
        start, end = wire_offsets(pole, "FPW", self.pro.get_fpw_offset, fpw_mount=self.pro.get_fpw_mount())
        return idx, start, end, "FPW"
