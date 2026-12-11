from core.base_runner import BaseRunner
from core.equipment.anticreepingdevice.anticreeping_device_processor import AnticreepingDeviceProcessor
from core.pole.pole_processor import PoleProcessor
from core.tracks import configured_tracks, track_keys, track_label
from core.wire.wire_processor import WireProcessor
from enums.section_type import AIRJOINT_DOUBLE_POLE_SEQUENCE
from utils.comom_util import (distribute_pole_spacing_flexible, define_airjoint_section, shift_airjoints, shift_positions,
                               tunnel_pole_ranges)

class AutoRunner(BaseRunner):
    def __init__(self):
        super().__init__()

    def run(self):
        """전체 작업을 관리하는 메인 함수"""
        self.base_info_load()
        self.apply_dataset_options()
        # 터널 갱구 안쪽 고정 전주 → 구간별 배치 (모든 급). 복선 엇갈림(350급)은 터널 앞뒤 경간에 여유를 둔다
        tunnel = self.dataprocessor.get_tunnel_poles()
        stagger = {t: v for t, v in tunnel['stagger'].items() if t in configured_tracks(self)} \
            if self.track_mode == 'double' else {}
        self.tunnel_pole_ranges = tunnel_pole_ranges(self.structure_list, self.start_station, self.end_station,
                                                     tunnel['portal_distance'])
        # 구간 위치 지정(실행 설정): 그 구간 전주를 먼저 고정하고 사이를 채운다. 없으면 1600m 배수마다 에어조인트
        sections = self.plan_fixed_sections()
        self.pole_positions = distribute_pole_spacing_flexible(
            self.start_station, self.end_station, curvelist=self.curvelist, structure_list=self.structure_list,
            design_speed=self.designspeed, fixed_ranges=self.tunnel_pole_ranges,
            stagger_lead=max([-v for v in stagger.values()] + [0]), stagger_trail=max([v for v in stagger.values()] + [0]),
            fixed_sections=[positions for _, positions in sections])
        self.create_dictionary_by_track()

        if sections:
            from core.section_layout import section_list
            self.airjoint_list = section_list(sections)
        else:
            tags = AIRJOINT_DOUBLE_POLE_SEQUENCE if getattr(self, 'airjoint_type', 'single') == 'double_pole' else None
            self.airjoint_list = define_airjoint_section(self.pole_positions, airjoint_span=1600, tags=tags)
        # 트랙별 전주 측점: 엇갈린 트랙은 터널 안 전주를 옮기고 에어조인트 구간도 같이 옮긴다
        airjoint_by_track = {t: self.airjoint_list for t in self.positions_by_track}
        for track, offset in stagger.items():
            shifted = shift_positions(self.pole_positions, self.tunnel_pole_ranges, offset)
            self.positions_by_track[track] = shifted
            airjoint_by_track[track] = shift_airjoints(self.airjoint_list, self.pole_positions, shifted)
        self.pole_processor = PoleProcessor()

        self.poledata = self.pole_processor.process_pole_multitrack(
            self.positions_by_track, self.structure_list_by_track, self.curve_list_by_track, self.pitchlist_by_track,
            self.dataprocessor, airjoint_by_track, self.alignment_by_track, self.idxlib,
            self.track_mode, self.track_direction,tunnel_direction=self.tunnel_direction
        )

        # 전주 잇기 → 포트 조립(밴드·브래킷·평행틀 — core/parts): 편집 후(rebuild)와 같이, 전선 전에.
        # 밴드 높이·급전선·보호선·장력장치 끝을 데이터셋 표 대신 포트에서 (포트 조립 4단계)
        self.link_and_assemble()
        # 복선 터널 에어조인트 1·5호주 장력장치는 터널 측면에 (전선 전 — 무효선 끝이 따라감)
        from core.airjoint.tunnel_anchor import attach_tunnel_airjoint_anchors
        attach_tunnel_airjoint_anchors(self)
        # 복선 터널 일반개소: 가운데 하수강 하나에 두 브래킷 (편위 그대로, 금구 훅이 파이프 안 — core/pole/tunnel_shared_hanger.py)
        from core.pole.tunnel_shared_hanger import share_tunnel_hangers
        share_tunnel_hangers(self)

        self.wire_processor = WireProcessor(self.dataprocessor, self.alignment_by_track, self.poledata, self.curvelist)
        self.wire_data = self.wire_processor.process_to_wire()
        self.pole_errors = list(self.pole_processor.errors)
        self.wire_errors = list(self.wire_processor.errors)

        #추가설비(흐름방지장치)
        self.anticreeping_pr = AnticreepingDeviceProcessor(self.poledata, self.wire_data, self.airjoint_list, self.wire_processor)
        self.anticreeping_pr.idxlib = self.idxlib   # 흐름방지장치·봉강지선 오브젝트 이름
        self.anticreeping_pr.process()
        from core.wire.parametric_wire import limit_parametric_wires
        limit_parametric_wires(self)                # 소수 경간 파라메트릭 전선 종류 수 상한
        # 교량 지선 끝 기초 (core/parts/guy_foundation.py) — 장력 지선·봉강지선이 모두 달린 뒤
        from core.parts.guy_foundation import attach_guy_foundations
        attach_guy_foundations(self)

        # 최종 출력
        self.log("전주 개수: " + ", ".join(f"{track_label(t)}={len(self.poledata.get(t, []))}개"
                                         for t in track_keys(self)))
        self.log(f"마지막 전주 위치: {self.positions_by_track['main'][-1]}m (종점: {int(self.end_station)}m)")
        missing = list(self.pole_errors) + list(self.wire_errors)
        if missing:
            self.log(f'⚠️ 처리 오류 {len(missing)}건 — 아래 전주·전선이 출력에서 빠졌습니다:')
            for message in missing:
                self.log(f'  {message}')
        warnings = self.processing_errors()[len(missing):]   # 조립 점검·350급 브래킷 경고 (출력에는 들어감)
        if warnings:
            self.log(f'⚠️ 점검 경고 {len(warnings)}건 — 출력에는 들어갔지만 확인이 필요합니다:')
            for message in warnings:
                self.log(f'  {message}')
        self.log('모든 작업 완료')

    def plan_fixed_sections(self):
        """실행 설정의 구간 위치(fixed_sections) → [(종류, 전주 측점)]. 겹치는 터널 갱구 고정 전주는 뺀다.
        형식·범위·겹침·경간표 문제는 ValueError (실행 전에 알림), 설계 최대 경간 초과는 로그 경고"""
        from core import section_layout
        from core.structure.define_structure import isbridge_tunnel
        entries = section_layout.normalize(getattr(self, 'fixed_sections', None) or [],
                                           getattr(self, 'airjoint_type', 'single'))
        if not entries:
            return []

        def span_check(span, pos):
            self.dataprocessor.get_contact_wire_span(span, isbridge_tunnel(pos, self.structure_list))

        sections, notices = section_layout.plan(entries, self.start_station, self.end_station, self.designspeed,
                                                self.curvelist, self.structure_list, span_check=span_check)
        self.tunnel_pole_ranges, dropped = section_layout.drop_conflicting_ranges(self.tunnel_pole_ranges, sections)
        self.log(f'구간 위치 지정: {len(sections)}곳 (1600m 자동 에어조인트 대신)')
        for message in notices + dropped:
            self.log(f'  ⚠️ {message}')
        return sections

    def link_and_assemble(self):
        """트랙마다 전주를 잇고(PoleUpdator.update_all — 레일 단절 구간은 잇지 않음) 포트로 조립 (core/parts/bands.follow_brackets).
        정거장 단면·가상 본선 숨김 등 rebuild 의 나머지는 하지 않는다 (정거장 계획이 첫 실행 상태를 기준으로 함)"""
        from core.model_rebuilder import alignment_for
        from core.parts.bands import follow_brackets
        from core.pole.pole_updator import PoleUpdator
        for track, poles in (self.poledata or {}).items():
            PoleUpdator.update_all(poles, alignment_for(self, track))
        follow_brackets(self)
        from core.parts.cantilever350_poles import assemble_cantilevers
        assemble_cantilevers(self)      # 350급: 상·하부 평행틀을 계산 고리에, 경고
