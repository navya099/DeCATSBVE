"""전주 데이터 변경 후 파생 데이터(전주 연결, 전선, 흐름방지장치) 재계산 — 단일 진입점

편집 동작(전주 이동/추가/삭제/값 수정, 에어조인트·에어섹션 추가/삭제, 엑셀 로드 등)은
runner.poledata 만 고친 뒤 rebuild(runner) 를 한 번 부른다. 화면 갱신은 호출 측에서
MODEL_CHANGED 이벤트로 알린다 (event/events.py).
"""
from core.equipment.anticreepingdevice.anticreeping_device_processor import AnticreepingDeviceProcessor
from core.pole.pole_updator import PoleUpdator
from core.pole.poledata import new_pole_uid
from core.wire import wire_overrides
from core.wire.wire_processor import WireProcessor
from enums.section_type import FlowStop, SectionType


def alignment_for(runner, track):
    """트랙 선형 (main: 본선, sub: 상선, railN: 다선 선로 — core/tracks.py)"""
    if runner.alignment_by_track and runner.alignment_by_track.get(track) is not None:
        return runner.alignment_by_track[track]
    if track == 'main':
        return runner.polyline_with_sta
    if track == 'sub':
        return runner.offset_line_with_25
    raise ValueError(f'트랙 {track} 의 선형이 없습니다.')


def normalize(runner):
    """구버전 데이터(.dat) 보정: 전주 uid·flowstop 필드 추가, 구간 문자열 → SectionType,
    section 에 들어 있던 흐름방지 위치 → flowstop. 여러 번 호출해도 안전."""
    from enums.component_role import fill_roles, known_indices
    known = known_indices(runner.dataprocessor) if getattr(runner, 'dataprocessor', None) is not None else {}
    for poles in (runner.poledata or {}).values():
        for pole in poles:
            fill_roles(pole, known)   # 구버전 .dat: 구성품 역할 추정
            if not getattr(pole, 'uid', None):
                pole.uid = new_pole_uid()
            flowstop = FlowStop.parse(getattr(pole, 'flowstop', None))
            legacy_flowstop = FlowStop.parse(pole.section)
            if legacy_flowstop is not None:
                flowstop = flowstop or legacy_flowstop
                pole.section = None
            pole.flowstop = flowstop
            pole.section = SectionType.parse(pole.section)
            _repair_mast_offset(runner, pole)
            _mark_legacy_bands(runner, pole)
            _mark_legacy_brackets(runner, pole)
            _mark_legacy_frames(pole)
    if not hasattr(runner, 'wire_overrides') or runner.wire_overrides is None:
        runner.wire_overrides = {}
    for wires in (getattr(runner, 'wire_data', None) or {}).values():
        for wire in wires or []:
            if getattr(wire, 'insulators', None) is None:   # 없으면 CSV 저장에서 그 측점 전선이 빠짐
                wire.insulators = []
    _normalize_alignments(runner)
    # 다음 전주 연결은 저장되지 않으므로(.dat) 불러온 뒤 다시 잇는다
    for track, poles in (runner.poledata or {}).items():
        PoleUpdator.update_all(poles, alignment_for(runner, track))


def _normalize_alignments(runner):
    """구버전 .dat: 선형이 [(측점, x, y, z)] 리스트로 저장된 경우 Alignment 로 변환 (본선·상선·트랙별 사전이 같은 객체 유지)"""
    from core.alignment.alignment import Alignment
    main = getattr(runner, 'polyline_with_sta', None)
    if main is None:
        return
    converted, repaired = {}, []

    def convert(points):
        if points is None or isinstance(points, Alignment):
            return points
        if id(points) not in converted:
            if isinstance(main, Alignment) and len(points) and len(points[0]) == 3:
                converted[id(points)] = _offset_from_legacy(main, points)
                repaired.append(points)
            elif isinstance(main, Alignment) and points is not main:
                converted[id(points)] = main.derived(points)   # 상선: 본선 곡선·구배 공유
            else:
                converted[id(points)] = Alignment.from_points(points, getattr(runner, 'curvelist', None),
                                                              getattr(runner, 'pitchlist', None))
        return converted[id(points)]

    runner.polyline_with_sta = main = convert(main)
    runner.offset_line_with_25 = convert(getattr(runner, 'offset_line_with_25', None))
    by_track = getattr(runner, 'alignment_by_track', None)
    if by_track:
        for track, points in list(by_track.items()):
            by_track[track] = convert(points)
    if getattr(runner, 'alignment', None) is None:
        runner.alignment = main
    if repaired:
        from core.pole.pole_geometry import place_track
        for track in runner.poledata or {}:      # 그때 상선 전주 좌표는 본선 기준으로 저장됨
            al = alignment_for(runner, track)
            if al is not main:
                place_track(runner, track, al)
        runner.log('구버전 노선 파일: 상선 선형에 계획고가 없고 측점이 밀려 있어 본선에서 다시 만들었습니다')
    # 구버전 .dat: 상선 실제 레일 선형에 본선 구배가 저장됨 → 상선 구배로 (전선 상하각이 상선 기울기 기준이 되도록)
    from core.alignment.rail_alignment import RailAlignment
    for al in {id(a): a for a in [runner.offset_line_with_25, *(by_track or {}).values()]
               if isinstance(a, RailAlignment)}.values():
        if al.ensure_rail_pitches(main):
            al.clear_cache()
            if getattr(runner, 'pitchlist_by_track', None) and al is runner.offset_line_with_25:
                runner.pitchlist_by_track['sub'] = al.pitchlist


def _offset_from_legacy(main, points):
    """아주 오래된 .dat 의 상선 [(측점, x, y)] → 본선을 같은 거리만큼 옮긴 선형.
    그때는 직선부 점을 빼고 저장한 뒤 측점을 25m 간격으로 새로 매겨 측점이 뒤로 갈수록 밀려 있다 (좌표만 맞음) → 점을 그대로 쓰지 않는다.
    첫 점은 늘 본선 첫 점의 옆이므로 거기서 거리·방향(우측 +)을 구한다"""
    import math
    _, x, y = points[0]
    (_, x0, y0, _), (_, x1, y1, _) = main[0], main[1]
    theta = math.atan2(y1 - y0, x1 - x0)
    return main.offset(round((x - x0) * math.sin(theta) - (y - y0) * math.cos(theta), 3))


def _mark_legacy_bands(runner, pole):
    """구버전 .dat (MastAccessory.attach 없음): 가동브래킷용 상·하부 밴드가 데이터셋 표 높이 그대로면 자동 생성된 것이므로
    브래킷을 따르게 표시한다 (core/parts/bands.py). 표와 다른 높이는 사용자가 고친 것으로 보고 고정 (attach='')"""
    from core.mast.mast_accessory.accessory_builder import BRACKET_HINGE
    from enums.component_role import ComponentRole
    mast = getattr(pole, 'mast', None)
    dp = getattr(runner, 'dataprocessor', None)
    if mast is None or dp is None:
        return
    for band in mast.accessories or []:
        if 'attach' in vars(band):
            continue
        band.attach = ''
        hinge = BRACKET_HINGE.get(str(getattr(band, 'spec', '')))
        offset = getattr(band, 'offset', None)
        if hinge is None or getattr(band, 'role', '') != ComponentRole.BAND_BRACKET or not isinstance(offset, (tuple, list)):
            continue
        try:
            table = dp.get_mast_band_offset(band_type='가동브래킷용', current_structure=pole.structure)[band.spec]
        except (KeyError, TypeError, AttributeError):
            continue
        if table is not None and abs(float(offset[1]) - float(table)) < 1e-6:
            band.attach = hinge


def _mark_legacy_frames(pole):
    """구버전 .dat (EquipmentDATA.attach 없음): 자동 생성 평행틀은 늘 (게이지, 0) 이었다 → 브래킷을 따르게 표시
    (core/parts/frames.py). 다른 위치는 사용자가 고친 것으로 보고 그대로 (attach='')"""
    for frame in getattr(pole, 'equipments', None) or []:
        if getattr(frame, 'type', '') != '평행틀' or 'attach' in vars(frame):
            continue
        offset = getattr(frame, 'offset', None)
        auto = isinstance(offset, (tuple, list)) and abs(float(offset[1])) < 1e-9 \
            and abs(float(offset[0]) - float(getattr(pole, 'gauge', 0) or 0)) < 1e-6
        frame.attach = 'hinge_upper' if auto else ''


def _mark_legacy_brackets(runner, pole):
    """구버전 .dat (BracketDATA.fixed 없음): 자동 생성 브래킷은 x 가 늘 0 이고 곡선당김금구 훅이 지지관 높이에 있었다.
    그렇지 않은 브래킷은 사용자가 고친 것으로 보고 고정 (포트 조립이 옮기지 않음, core/parts/brackets.py)"""
    from core.parts.brackets import hook, tube
    from core.parts.catalog import load_catalog
    catalog = None
    for bracket in getattr(pole, 'brackets', None) or []:
        if 'fixed' in vars(bracket):
            continue
        offset = getattr(bracket, 'offset', None)
        fixed = isinstance(offset, (tuple, list)) and abs(float(offset[0])) > 1e-9
        if not fixed:
            catalog = catalog or load_catalog()
            idxlib = getattr(runner, 'idxlib', None)
            point, line = hook(bracket, idxlib, catalog), tube(bracket, idxlib, catalog)
            fixed = point is not None and line is not None and abs(point[1] - line[2]) > 1e-6
        bracket.fixed = fixed


def _repair_mast_offset(runner, pole):
    """이전 전주 조립기 버그로 기둥 offset 이 숫자 하나(게이지)로 저장된 경우 (x, y) 로 복구
    (숫자 하나면 CSV 출력에서 그 전주의 기둥·밴드·기초·브래킷 줄이 빠졌음)"""
    mast = getattr(pole, 'mast', None)
    if mast is None or not isinstance(mast.offset, (int, float)):
        return
    y = 0
    if getattr(runner, 'dataprocessor', None) is not None:
        from core.mast.mast_builder import MASTBuilder
        try:
            from core.parts.assemble import mast_and_foundation_y
            placed = mast_and_foundation_y(runner.dataprocessor, getattr(runner, 'idxlib', None), mast.index,
                                           runner.dataprocessor.get_post_base(pole.structure), pole.structure)
            y = placed[0] if placed is not None else MASTBuilder.get_yoffset(runner.dataprocessor, pole.structure)
        except Exception:
            y = 0
    mast.offset = (mast.offset, y)  # 자동 생성과 같은 값 형식 유지 (CSV 표기 동일)


def hide_virtual_main(runner):
    """본선 레일 0 이 보이지 않는 기준선(빈 레일)인 구간의 본선 전주 → 전주 자리만 (support='wire', 오브젝트 없음).
    본선 선형 visible_blocks 때문에 이 구간 경간은 잇지 않으므로 전선도 없다. 반환: 바꾼 전주 수"""
    from core.alignment.rail_alignment import main_hidden
    from core.pole.pole_edit import regenerate
    from core.tracks import MAIN
    changed = 0
    for pole in (runner.poledata or {}).get(MAIN, []):
        if not main_hidden(runner, pole.pos) or getattr(pole, 'support', 'mast') == 'wire':
            continue
        pole.support = 'wire'
        pole.beam_mount = None
        regenerate(runner, pole, alignment_for(runner, MAIN))
        changed += 1
    return changed


def rebuild(runner):
    """runner.poledata 기준으로 전주 연결 → 전선 → 흐름방지장치를 처음부터 다시 계산"""
    if not runner.poledata:
        return
    normalize(runner)
    hide_virtual_main(runner)
    # 1) 선형 값(좌표·계획고·곡선·구배)을 측점에서 다시 계산하고, 인접 전주를 이음 (next_* 는 이은 전주에서 계산).
    #    레일 단절 구간은 잇지 않음
    from core.pole.pole_geometry import place_track
    from core.station.station_edit import station_link_rule
    for track, poles in runner.poledata.items():
        place_track(runner, track, alignment_for(runner, track))
        PoleUpdator.update_all(poles, alignment_for(runner, track), station_link_rule(runner, track))

    # 1-1) 정거장 단면(기둥·빔): 빔 지지 전주 위치에서 다시 구성
    from core.station.station_edit import build_portals
    build_portals(runner)
    # 1-2) 건넘선 전차선 인류: 모선 전주에 두 번째 브래킷·장력장치·지선과 건넘선 전선 위치 (KR DR E-03190-02)
    from core.station.crossover_anchor import attach_anchors
    for note in attach_anchors(runner):
        runner.log(f'⚠️ {note}')
    # 1-2b) 정거장 빔 지지 에어조인트 1·5호주: 장력장치·지선을 그 빔의 기둥에 (core/station/station_airjoint.py)
    from core.station.station_airjoint import attach_station_airjoint_anchors
    attach_station_airjoint_anchors(runner)
    # 1-2c) 복선 터널 에어조인트 1·5호주: 장력장치를 터널 측면에 (core/airjoint/tunnel_anchor.py — 위 단계가 anchor_gauge 를 지운 뒤)
    from core.airjoint.tunnel_anchor import attach_tunnel_airjoint_anchors
    attach_tunnel_airjoint_anchors(runner)
    # 1-2d) 복선 터널 일반개소: 선로 사이 가운데 하수강 하나에 두 브래킷 (곡선당김금구 훅이 파이프 안일 때, core/pole/tunnel_shared_hanger.py)
    from core.pole.tunnel_shared_hanger import share_tunnel_hangers
    share_tunnel_hangers(runner)
    # 1-3) 한 지지점(빔 기둥·하수강·전주)에 같은 방향 브래킷이 둘이면 에어조인트처럼 측점을 나누고 평행틀
    from core.station.bracket_frames import frame_shared_supports
    frame_shared_supports(runner)
    # 1-4) 승강장 위 기둥 전주 = 홈겸용주 (기초 없음, VE 14 — form_info.txt 가 있을 때만)
    from core.station.platform import mark_platform_masts
    mark_platform_masts(runner)
    # 1-5) 정거장 기둥에 직접 단 브래킷의 가동브래킷용밴드 (기둥마다 한 벌)
    from core.station.column_bands import band_station_columns
    band_station_columns(runner)
    # 1-6) 가동브래킷용 밴드는 브래킷 고리를 따른다 (시공 순서: 브래킷 → 전차선 높이 → 밴드, core/parts/bands.py)
    from core.parts.bands import follow_brackets
    follow_brackets(runner)
    # 1-6b) 350급 가동브래킷 계산: 상·하부 평행틀을 계산 고리에, 전주 길이·B 구멍 경고 (core/parts/cantilever350_poles.py)
    from core.parts.cantilever350_poles import assemble_cantilevers
    for message in assemble_cantilevers(runner)[:20]:
        runner.log(f'⚠️ {message}')
    # 1-7) 조립 점검: 기둥 범위(base~top)를 벗어난 밴드·브래킷 고리와 어긋난 밴드 (core/parts/checks.py)
    from core.parts.checks import check_assembly
    runner.assembly_errors = check_assembly(runner)
    for message in runner.assembly_errors[:20]:
        runner.log(f'⚠️ {message}')

    # 2) 전선 재생성
    runner.wire_processor = WireProcessor(runner.dataprocessor, runner.alignment_by_track,
                                          runner.poledata, runner.curvelist)
    runner.wire_data = runner.wire_processor.process_to_wire()
    runner.wire_errors = list(runner.wire_processor.errors)

    # 2-1) 전선 상세 편집 내용(경간 단위) 다시 적용. 흐름방지선이 편집된 전차선 기준으로 만들어지도록 흐름방지보다 먼저
    applied, pruned = wire_overrides.apply(runner, alignment_for)
    if applied or pruned:
        runner.log(f"전선 편집 내용 적용: 전선 {applied}개" + (f", 삭제된 전주 경간 {pruned}개 정리" if pruned else ""))

    # 3) 흐름방지장치: 사용자 추가/삭제 요청은 유지하고, 현재 배치에서 다시 계산
    anticreeping = getattr(runner, 'anticreeping_pr', None)
    if anticreeping is None:
        anticreeping = AnticreepingDeviceProcessor(runner.poledata, runner.wire_data,
                                                   runner.airjoint_list, runner.wire_processor)
        runner.anticreeping_pr = anticreeping
    anticreeping.set_data(runner.poledata, runner.wire_data, runner.wire_processor)
    anticreeping.idxlib = getattr(runner, 'idxlib', None)
    anticreeping.process()
    for note in getattr(anticreeping, 'notes', []):
        runner.log(f'⚠️ {note}')
    # 3-1) 소수 경간 파라메트릭 전선 종류 수 상한 (core/wire/parametric_wire.py)
    from core.wire.parametric_wire import limit_parametric_wires
    limit_parametric_wires(runner)
    # 4) 교량 지선 끝 기초 (core/parts/guy_foundation.py)
    from core.parts.guy_foundation import attach_guy_foundations
    attach_guy_foundations(runner)
