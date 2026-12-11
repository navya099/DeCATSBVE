"""에어조인트·에어섹션 전선 공통 (본선·무효선·장간애자 생성 도우미)

평행 개소는 시점 쪽(시점·F 시점·중간1)과 끝 쪽(중간2·끝·F 끝) 오프셋이 선로 양쪽으로 갈린다.
하위 클래스는 OFFSET_GETTER(데이터셋 오프셋 표)와 PREFIX(AJ형/AS형)만 정한다.
"""
from core.alignment.alignment import as_alignment
from core.insulator.insulator_data import InsulatorData
from core.wire.common_processor import CommonWireProcessor
from core.parts.anchors import tension_geometry
from utils.comom_util import initialrize_tenstion_device


def anchor_gauge(pole):
    """장력장치 자리 (PoleDATA.anchor_gauge — 정거장 빔 지지 에어조인트는 빔 기둥, 없으면 건식게이지)"""
    value = getattr(pole, 'anchor_gauge', None)
    return pole.gauge if value is None else value


def anchor_dpos(pole):
    """장력장치 자리의 전주 측점에서 선로방향 거리 (PoleDATA.anchor_dpos — 터널 에어조인트 인류, 없으면 0)"""
    return float(getattr(pole, 'anchor_dpos', 0.0) or 0.0)


class SectionWireProcessor:
    OFFSET_GETTER = None    # 'get_airjoint_offset' | 'get_airsection_offset'
    PREFIX = None           # 'AJ형' | 'AS형'

    def __init__(self, compros: CommonWireProcessor, datap, al):
        self.common = compros
        self.datap = datap
        self.al = al

    # ── 공통 ────────────────────────────────────────
    def _offset(self, name):
        """데이터셋 오프셋 (x, y)"""
        value = getattr(self.datap, self.OFFSET_GETTER)(name)
        return value.get('x'), value.get('y')

    def _signed_offsets(self, pole, start_sign):
        """방향에 맞춘 x 오프셋과 F형 높이. 시점 쪽(시점·F 시점·중간1)에 start_sign, 끝 쪽(중간2·끝·F 끝)에 반대 부호"""
        end_sign = -start_sign
        p = self.PREFIX
        f_start_x, f_start_y = self._offset('F형_시점')
        return dict(
            start=self._offset(f'{p}_시점')[0] * start_sign,
            f_start=f_start_x * start_sign,
            middle1=self._offset(f'{p}_중간1')[0] * start_sign,
            middle2=self._offset(f'{p}_중간2')[0] * end_sign,
            end=self._offset(f'{p}_끝')[0] * end_sign,
            f_end=self._offset('F형_끝')[0] * end_sign,
            f_y=f_start_y,
        )

    def _heights(self, pole, next_pole):
        """(시작 전차선, 끝 전차선, 시작 가고, 끝 가고)"""
        d = self.datap
        return (d.get_contact_wire_height(pole.structure), d.get_contact_wire_height(next_pole.structure),
                d.get_system_height(pole.structure), d.get_system_height(next_pole.structure))

    def _wire(self, wire, index, pole, start, end, pitch_angle, label, station=None, end_station=None):
        if end_station is None:
            end_station, end_z = pole.next_pos, pole.next_z
        else:                   # 다음 전주에서 선로방향으로 떨어진 장력장치 — 그 측점의 계획고
            end_z = as_alignment(self.al).elevation(end_station)
        w = self.common.run(self.al, index, station if station is not None else pole.pos, end_station,
                            pole.z, end_z, start, end, pitch_angle, label=label)
        if station is not None:
            w.station = station
        if end_station != pole.next_pos:
            w.end_station = end_station
        wire.add_wire(w)

    def _insulators(self, wire, pole, dpos, x, mw_height, cw_height):
        """장간애자 (조가선·전차선 높이에 하나씩)"""
        index = self.datap.get_equipment_index('장간애자')
        for height in (mw_height, cw_height):
            wire.add_insulator(InsulatorData(pos=pole.pos + dpos, index=index, type='장간애자N-a',
                                             offset=(x, height), yaw=0, pitch=0, roll=0))

    def _rising_from_tension(self, wire, pole, pitch_angle, cut, end_x, h):
        """장력장치에서 출발해 다음 전주 end_x 로 오르는 무효 조가선·전차선 (기점 측점이 앞당겨짐).
        cut: 경간에서 뺀 무효선 길이. 장력장치가 선로방향으로 떨어져 있으면(anchor_dpos) 그만큼 길어진다"""
        scw, ecw, ssys, esys = h['heights']
        dpos = anchor_dpos(pole)
        length = pole.span - cut - dpos
        if dpos:
            length = round(length)      # 경간표는 정수 경간
        imw_index = self.datap.get_inactive_mw_span(length)
        icw_index = self.datap.get_inactive_cw_span(length)
        _, _, th1, th2, parallel_d, sta2 = initialrize_tenstion_device(
            pole.pos + dpos, anchor_gauge(pole), pole.span - dpos, scw, ssys, h['f_y'], **tension_geometry(pole))
        self._wire(wire, imw_index, pole, (parallel_d, th2), (end_x, ecw + esys), pitch_angle, '무효조가선',
                   station=sta2)
        self._wire(wire, icw_index, pole, (parallel_d, th1), (end_x, ecw + h['f_y']), pitch_angle, '무효전차선',
                   station=sta2)

    def _falling_to_tension(self, wire, pole, pitch_angle, cut, start_x, h, **tension):
        """start_x 에서 다음 전주 장력장치(다음 전주 게이지)로 내려가는 무효 조가선·전차선.
        끝 높이는 다음 전주 장치 포트 (core/parts/anchors.py), 장치가 카탈로그에 없으면 tension(상수)"""
        scw, _, ssys, _ = h['heights']
        tension = tension_geometry(pole.next_pole) or tension
        dpos = anchor_dpos(pole.next_pole) if pole.next_pole is not None else 0.0
        length = round(pole.span - cut + dpos) if dpos else pole.span - cut
        imw_index = self.datap.get_inactive_mw_span(length)
        icw_index = self.datap.get_inactive_cw_span(length)
        end_station = pole.next_pos + dpos if dpos else None
        _, _, th1, th2, _, _ = initialrize_tenstion_device(pole.pos, pole.gauge, pole.span, scw, ssys, h['f_y'],
                                                          **tension)
        end_x = anchor_gauge(pole.next_pole) if pole.next_pole is not None else pole.next_gauge
        self._wire(wire, imw_index, pole, (start_x, scw + ssys), (end_x, th2), pitch_angle, '무효조가선',
                   end_station=end_station)
        self._wire(wire, icw_index, pole, (start_x, scw + h['f_y']), (end_x, th1), pitch_angle,
                   '무효전차선', end_station=end_station)

    # ── 공통 전주 처리 ───────────────────────────────
    def wires_parallel_in(self, pole, next_pole, wire, cw_index, pitch_angle, o, insulators):
        """본선 시점 → 중간2, 무효선 F 시점 → 중간1 (+ 장간애자)"""
        scw, ecw, ssys, esys = self._heights(pole, next_pole)
        self._wire(wire, cw_index, pole, (o['start'], scw), (o['middle2'], ecw), pitch_angle, '본선전차선')
        inactive = self.datap.get_inactive_mw_span(pole.span)  # 이전 코드 그대로 전차선도 조가선 인덱스
        self._wire(wire, inactive, pole, (o['f_start'], scw + ssys), (o['middle1'], ecw + esys), pitch_angle,
                   '무효조가선')
        self._wire(wire, inactive, pole, (o['f_start'], scw + o['f_y']), (o['middle1'], ecw), pitch_angle,
                   '무효전차선')
        if insulators:
            self._insulators(wire, pole, +2, o['f_start'], scw + ssys, scw + o['f_y'])

    def wires_crossing(self, pole, next_pole, wire, cw_index, pitch_angle, o):
        """가운데: 본선 → 무효선 상승 (중간2 → F 끝), 무효선 → 본선 (중간1 → 끝)"""
        scw, ecw, ssys, esys = self._heights(pole, next_pole)
        inactive = self.datap.get_inactive_mw_span(pole.span)  # 이전 코드 그대로 전차선도 조가선 인덱스
        self._wire(wire, inactive, pole, (o['middle2'], scw), (o['f_end'], ecw + o['f_y']), pitch_angle,
                   '무효전차선')
        self._wire(wire, inactive, pole, (o['middle2'], scw + ssys), (o['f_end'], ecw + esys), pitch_angle,
                   '무효조가선')
        self._wire(wire, cw_index, pole, (o['middle1'], scw), (o['end'], ecw), pitch_angle, '무효->본선전차선')

    def wires_start(self, pole, next_pole, wire, cw_index, pitch_angle, o):
        """구간 시작 전주: 본선 → 시점, 장력장치에서 F 시점으로 오르는 무효선"""
        h = dict(heights=self._heights(pole, next_pole), f_y=o['f_y'])
        scw, ecw, _, _ = h['heights']
        self._wire(wire, cw_index, pole, (pole.brackets[0].stagger, scw), (o['start'], ecw), pitch_angle,
                   '본선전차선')
        self._rising_from_tension(wire, pole, pitch_angle, 7, o['f_start'], h)

    def wires_end(self, pole, next_pole, wire, cw_index, pitch_angle):
        """구간 끝 전주: 본선 (브래킷 편위 → 다음 전주 편위)"""
        scw, ecw, _, _ = self._heights(pole, next_pole)
        self._wire(wire, cw_index, pole, (pole.brackets[0].stagger, scw), (next_pole.brackets[0].stagger, ecw),
                   pitch_angle, '본선전차선')
