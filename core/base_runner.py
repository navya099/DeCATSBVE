from core.structure.define_structure import apply_brokenchain_to_structure
import os

from core.alignment.alignment import BLOCK, Alignment
from file_io.filemanager import load_structure_data
from core.tracks import MAIN, SUB, configured_tracks
from core.alignment.rail_alignment import (RailAlignment, build_all_rail_alignments, build_rail_alignment,
                                          parse_all_rails, parse_rail_info, visible_ranges)

class BaseRunner:
    def __init__(self):
        self.polyline = None
        self.coord_file_path = None
        self.pitch_file_path = None
        self.curve_file_path = None
        self.structure_file_path = None
        self.alignment_by_track = None
        self.pitchlist_by_track = None
        self.curve_list_by_track = None
        self.structure_list_by_track = None
        self.positions_by_track = None
        self.anticreeping_pr = None
        self.polesaver_sub = None
        self.polesaver_main = None
        self.wire_path_sub = None
        self.pole_path_sub = None
        self.pole_path_main = None
        self.wire_path_main = None
        self.offset_line_with_25 = None
        self.rail_alignments = {}   # rail_info 모든 레일 {레일 키: RailAlignment} (core/alignment/rail_alignment.py)
        self.pole_positions = None
        self.tunnel_pole_ranges = []  # 터널 갱구 고정 전주 [(시점 고정, 종점 고정)] (AutoRunner.run)
        self.idxlib = None
        self.airjoint_list = None
        self.pitchlist = None
        self.curvelist = None
        self.structure_list = None
        self.polyline_with_sta = None
        self.pole_processor = None
        self.wire_processor = None
        self.polesaver = None
        self.wire_path = None
        self.pole_path = None
        self.dataprocessor = None
        self.designspeed = 0
        self.iscustommode = False
        self.custom_dataset_json = None   # 커스텀 모드 데이터셋 경로 (표준은 config/ 고정)
        self.custom_spandata = None
        self.is_create_dxf = False
        self.track_mode = None
        self.track_direction: dict[str, int | None] = {'main': None, 'sub': None}
        self.track_distance = 0.0
        self.log_widget = None
        self.poledata = None
        self.wire_data = None
        self._cached_df = None
        self.start_station = 0.0
        self.end_station = 0.0
        self.brokenchain = 0.0
        self.tunnel_direction: dict[str, int | None] = {'main': None, 'sub': None}
        # 상선 선형을 BVEParser rail_info.txt 의 실제 레일 좌표로 만들 때 사용 (None 이면 일정 간격 오프셋)
        self.rail_info_file_path = None
        # 선형: BVEParser bve_alignment.txt 경로 (없으면 coord/curve/pitch 3개 파일 사용)
        self.alignment_file_path = None
        # 자동 배치 에어조인트 방식: 'single' = 단주(전주 1개에 브래킷 2개), 'double_pole' = 복주(2·3·4호주 전주 2개)
        self.airjoint_type = 'single'
        # 자동 배치 구간 위치 지정 [{kind, pos(중앙), span, positions}] (core/section_layout.py). 비우면 1600m 배수마다 에어조인트
        self.fixed_sections = []
        # 복주 쌍 전주 간격(m). None 이면 데이터셋 airjoint.double_pole.spacing
        self.double_pole_spacing = None
        # 복주 급전선설비: 'both' 두 전주 | 'front' 앞 전주만 | None 데이터셋 airjoint.double_pole.feeder
        self.double_pole_feeder = None
        # 처리 중 빠진 전주·전선 (오류 메시지). 화면에 경고로 알림 — 출력만 하고 넘어가지 않도록
        self.pole_errors = []    # 자동 배치 전주 생성 실패 (실행 때)
        self.assembly_errors = []   # 조립 점검 — 기둥 범위를 벗어난 밴드 등 시공 불가 (rebuild 때, core/parts/checks.py)
        self.wire_errors = []    # 전선 생성 실패 (실행·재계산 때마다 갱신)
        self.cantilever_warnings = []   # 350급 가동브래킷 계산 경고 — 전주 길이 없음·교량 B 구멍 여유 부족 (core/parts/cantilever350_poles.py)
        self.alignment = None
        self.sub_rail_key: int | None = None
        # 전선 상세 편집 내용 (경간 단위 지지점 수정·전선 추가/삭제): core/wire/wire_overrides.py 참고
        self.wire_overrides = {}

    def processing_errors(self):
        """빠진 전주·전선 오류 메시지 목록 (구버전 .dat 에는 속성이 없을 수 있음)"""
        return (list(getattr(self, 'pole_errors', None) or []) + list(getattr(self, 'wire_errors', None) or [])
                + list(getattr(self, 'assembly_errors', None) or [])
                + list(getattr(self, 'cantilever_warnings', None) or []))

    def apply_dataset_options(self):
        """실행 설정 중 데이터셋 값을 덮어쓰는 항목을 데이터셋 겟터에 반영 (복주 쌍 전주 간격·급전선설비)"""
        if getattr(self, 'dataprocessor', None) is not None:
            self.dataprocessor.double_pole_spacing_override = getattr(self, 'double_pole_spacing', None)
            self.dataprocessor.double_pole_feeder_override = getattr(self, 'double_pole_feeder', None)

    def run(self):
        raise NotImplementedError("자식 클래스에서 구현하세요")

    def log(self, msg):
        recent = self.__dict__.setdefault('recent_logs', [])   # 되돌리기 설명용 (core/history.take_label)
        recent.append(str(msg))
        del recent[:-50]
        if self.log_widget:
            self.log_widget.insert("end", msg + "\n")
            self.log_widget.see("end")
        else:
            print(msg)

    def safe_load(self, loader_func, file_path, success_msg, empty_msg, fail_msg):
        try:
            data = loader_func(file_path)
            if data:
                self.log(success_msg)
            else:
                self.log(empty_msg)
            return data
        except Exception as e:
            self.log(f"{fail_msg} {e}")
            raise

    def base_info_load(self):
        # 파일 읽기 및 데이터 처리
        # 구조물 정보 로드
        self.structure_list = self.safe_load(
            load_structure_data,
            self.structure_file_path,
            "구조물 정보가 성공적으로 로드되었습니다.",
            "구조물 정보가 비어 있습니다.",
            "구조물 정보 로드에 실패했습니다."
        )
        if self.structure_list:
            self.structure_list = apply_brokenchain_to_structure(
                self.structure_list, self.brokenchain
            )

        # 선형 로드: bve_alignment.txt(BVEParser) 하나로 좌표·곡선·구배. 없으면 기존 3개 파일
        self.alignment = self._load_alignment()
        self.curvelist = self.alignment.curvelist
        self.pitchlist = self.alignment.pitchlist
        self.polyline = self.alignment.coordinates

    def _load_alignment(self):
        alignment_path = getattr(self, 'alignment_file_path', None)
        try:
            if alignment_path:
                alignment = Alignment.from_bve_alignment(alignment_path)
                source = os.path.basename(alignment_path)
            else:
                missing = [p for p in (self.coord_file_path, self.curve_file_path, self.pitch_file_path)
                           if not p or not os.path.isfile(p)]
                if missing:
                    raise FileNotFoundError(f"선형 파일이 없습니다: {missing} (bve_alignment.txt 또는 "
                                            "bve_coordinates/curve_info/pitch_info.txt 필요)")
                alignment = Alignment.from_legacy_files(self.coord_file_path, self.curve_file_path,
                                                        self.pitch_file_path)
                source = '좌표·곡선·구배 3개 파일'
        except Exception as e:
            self.log(f"선형 정보 로드에 실패했습니다. {e}")
            raise
        if alignment.block != BLOCK:
            raise ValueError(f"블록 간격이 {alignment.block}m 입니다. 현재 {BLOCK}m 블록만 지원합니다.")
        self.log(f"선형 정보가 로드되었습니다 ({source}): {alignment.start:g} ~ {alignment.end:g}m, "
                 f"블록 {len(alignment)}개, 곡선 블록 {sum(1 for r, _ in alignment.curves.values() if r)}개")
        if not (alignment.start <= float(self.start_station) <= alignment.end):
            self.log(f"⚠️ 시점 {self.start_station}m 가 선형 범위({alignment.start:g}~{alignment.end:g}m) 밖입니다.")
        return alignment

    def _build_sub_alignment(self, fallback):
        """rail_info 가 지정되면 실제 레일 좌표로, 아니면 일정 간격 오프셋으로 상선 선형 생성"""
        # 구버전 pickle 로 불러온 runner 에는 속성이 없을 수 있음
        rail_key = getattr(self, 'sub_rail_key', None)
        path = getattr(self, 'rail_info_file_path', None)
        if rail_key is None:
            self.log(f"상선 선형: 일정 간격 오프셋 ({abs(self.track_distance)}m)")
            return fallback
        if not path:
            raise ValueError("상선 레일번호가 지정됐지만 rail_info 파일 경로가 없습니다.")
        rail_points, has_visibility = parse_rail_info(path, rail_key)
        alignment = build_rail_alignment(self.polyline_with_sta, rail_points, fallback,
                                         rail_key=rail_key, has_visibility=has_visibility)
        if not has_visibility:
            self.log(f"⚠️ rail_info 에 visible 열이 없습니다(구버전 파서). 레일 {rail_key} 를 전 구간 표시로 간주합니다.")
        else:
            ranges = visible_ranges(alignment)
            self.log(f"상선 선형: rail_info 레일 {rail_key}, 표시 구간 {ranges}")
        return alignment

    def _load_rail_alignments(self):
        """rail_info.txt 의 모든 레일 선형 {레일 키: RailAlignment} (본선 제외, 시점~종점에서 그려지는 레일만).
        정거장구간(다선 선로)·배치도 표시용. 파일이 없거나 읽지 못하면 빈 사전 (실행은 계속)"""
        path = getattr(self, 'rail_info_file_path', None)
        if not path or not os.path.isfile(path):
            return {}
        try:
            rails, has_visibility = parse_all_rails(path)
            result = build_all_rail_alignments(self.polyline_with_sta, rails, has_visibility,
                                               float(self.start_station), float(self.end_station))
        except Exception as e:
            self.log(f"⚠️ rail_info 레일 목록을 읽지 못했습니다: {e}")
            return {}
        if result:
            self.log(f"rail_info 레일 {len(result)}개: " + ", ".join(
                f"{key}({self._ranges_text(al)})" for key, al in result.items()))
        return result

    def _load_platforms(self):
        """rail_info.txt 와 같은 폴더의 form_info.txt(BVEParser — 노선 .Form) → 승강장 블록 (홈겸용주 판정).
        없으면 None (승강장 정보 없이 동작)"""
        from core.station.platform import form_path_for, load_platforms
        try:
            self.platform_blocks = load_platforms(form_path_for(getattr(self, 'rail_info_file_path', None)))
        except Exception as e:  # noqa: BLE001 - 읽지 못하면 승강장 정보 없이
            self.log(f"⚠️ form_info.txt 를 읽지 못했습니다: {e}")
            self.platform_blocks = None
        if self.platform_blocks:
            self.log(f"승강장(form_info): 블록 {len(self.platform_blocks)}개")

    def _mark_virtual_main(self):
        """본선 레일 0 이 빈 레일(null)로 길게 이어지는 구간 → 본선 선형 visible_blocks 에서 뺀다.
        그 구간에는 본선 전주·전선을 만들지 않고 정거장 단면에서도 본선을 선로로 보지 않는다 (실제 선로는 다른 레일).
        drawn 열이 없는 rail_info(구버전 파서)면 그대로 (본선 전 구간 표시)"""
        from core.alignment.rail_alignment import virtual_main_blocks
        path = getattr(self, 'rail_info_file_path', None)
        main = self.polyline_with_sta
        if not path or not os.path.isfile(path) or main is None:
            return
        try:
            virtual = virtual_main_blocks(path)
        except Exception as e:  # noqa: BLE001 - 읽지 못하면 본선 전 구간 표시
            self.log(f"⚠️ rail_info 본선 표시 정보를 읽지 못했습니다: {e}")
            return
        if not virtual:
            return
        main.visible_blocks = {float(sta) for sta, *_ in main} - virtual
        self.log(f"본선 레일 0 이 빈 레일(null)인 구간 (보이지 않는 기준선 — 본선 전주·전선 없음): "
                 f"{self._ranges_text_blocks(virtual)}")

    @staticmethod
    def _ranges_text_blocks(blocks):
        from core.alignment.alignment import BLOCK
        runs = []
        for b in sorted(blocks):
            if runs and b - runs[-1][1] <= 1e-6:
                runs[-1][1] = b + BLOCK
            else:
                runs.append([b, b + BLOCK])
        return ' / '.join(f'{a:g}~{b:g}m' for a, b in runs)

    def _ranges_text(self, alignment):
        ranges = visible_ranges(alignment)
        if ranges is None:
            return '전 구간'
        start, end = float(self.start_station), float(self.end_station)
        inside = [(max(a, start), min(b, end)) for a, b in ranges if a < end and b > start]
        return ' / '.join(f'{a:g}~{b:g}' for a, b in inside)

    def create_dictionary_by_track(self):
        # 본선 선형 = Alignment ([(측점, x, y, z)] 리스트 + 측점별 곡선·구배)
        self.polyline_with_sta = self.alignment
        # rail_info 의 모든 레일 (정거장구간 다선 선로 후보, 배치도 표시)
        self.rail_alignments = self._load_rail_alignments()
        self._mark_virtual_main()
        self._load_platforms()

        if self.track_mode == 'double':
            # BVE 레일 오프셋과 같은 방식: 각 블록 진행방향의 수직으로 오프셋 (측점·고도 유지)
            # 본선 전주가 좌측(-1)이면 상선은 우측(+x)
            side = 1 if self.track_direction['main'] == -1 else -1
            fallback = self.polyline_with_sta.offset(side * abs(self.track_distance))
            self.offset_line_with_25 = self._build_sub_alignment(fallback)

        # 트랙별 표: 전주 측점·구조물·곡선은 본선과 공유하고 선형만 트랙별 (core/tracks.py)
        # 상선 선형 = offset_line_with_25 (기존 이름 유지, 구버전 .dat 호환)
        alignments = {MAIN: self.polyline_with_sta, SUB: self.offset_line_with_25}
        tracks = configured_tracks(self)
        self.alignment_by_track = {t: alignments[t] for t in tracks}
        self.positions_by_track = {t: self.pole_positions for t in tracks}
        self.structure_list_by_track = {t: self.structure_list for t in tracks}
        self.curve_list_by_track = {t: self.curvelist for t in tracks}
        # 실제 레일 선형(rail_info)이면 그 레일 자체 구배 (본선과 다른 구배로 오르내리는 구간), 오프셋이면 본선과 같음
        self.pitchlist_by_track = {
            t: al.pitchlist if isinstance(al, RailAlignment) else self.pitchlist
            for t, al in self.alignment_by_track.items()}