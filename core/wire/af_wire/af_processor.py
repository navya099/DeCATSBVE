from core.pole.poledata import PoleDATA
from core.wire.base_wire_procsseor import BaseWireProcessor
from core.wire.feeder_offset import wire_offsets


class AFWireProcessor(BaseWireProcessor):
    def collect_data(self, pole: PoleDATA):
        idx = self.pro.get_feeder_span(pole.span)
        start, end = wire_offsets(pole, "AF", self.pro.get_af_offset)
        return idx, start, end, "AF"
