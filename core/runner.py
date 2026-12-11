from core.base_runner import BaseRunner
from core.equipment.anticreepingdevice.anticreeping_device_processor import AnticreepingDeviceProcessor
from core.pole.pole_processor import PoleProcessor
from core.tracks import track_keys, track_label
from core.wire.wire_processor import WireProcessor
from enums.section_type import AIRJOINT_DOUBLE_POLE_SEQUENCE
from utils.comom_util import distribute_pole_spacing_flexible, define_airjoint_section

class AutoRunner(BaseRunner):
    def __init__(self):
        super().__init__()

    def run(self):
        """전체 작업을 관리하는 메인 함수"""
        self.base_info_load()
        self.apply_dataset_options()
        self.pole_positions = distribute_pole_spacing_flexible(self.start_station, self.end_station, curvelist=self.curvelist,structure_list=self.structure_list, design_speed=self.designspeed)
        self.create_dictionary_by_track()

        tags = AIRJOINT_DOUBLE_POLE_SEQUENCE if getattr(self, 'airjoint_type', 'single') == 'double_pole' else None
        self.airjoint_list = define_airjoint_section(self.pole_positions, airjoint_span=1600, tags=tags)
        self.pole_processor = PoleProcessor()

        self.poledata = self.pole_processor.process_pole_multitrack(
            self.positions_by_track, self.structure_list_by_track, self.curve_list_by_track, self.pitchlist_by_track,
            self.dataprocessor, self.airjoint_list, self.alignment_by_track, self.idxlib,
            self.track_mode, self.track_direction,tunnel_direction=self.tunnel_direction
        )

        # 전주 잇기 → 포트 조립(밴드·브래킷·평행틀 — core/parts): 편집 후(rebuild)와 같이, 전선 전에.
        # 밴드 높이·급전선·보호선·장력장치 끝을 데이터셋 표 대신 포트에서 (포트 조립 4단계)
        self.link_and_assemble()

        self.wire_processor = WireProcessor(self.dataprocessor, self.alignment_by_track, self.poledata, self.curvelist)
        self.wire_data = self.wire_processor.process_to_wire()
        self.pole_errors = list(self.pole_processor.errors)
        self.wire_errors = list(self.wire_processor.errors)

        #추가설비(흐름방지장치)
        self.anticreeping_pr = AnticreepingDeviceProcessor(self.poledata, self.wire_data, self.airjoint_list, self.wire_processor)
        self.anticreeping_pr.idxlib = self.idxlib   # 흐름방지장치·봉강지선 오브젝트 이름
        self.anticreeping_pr.process()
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
