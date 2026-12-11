"""GUI 없이 자동 배치 파이프라인 실행

입력 파일 → AutoRunner.run() → BVE CSV(전주/전선) + 검증용 wires.json + summary.json

사용 예:
    python -m tools.headless --config tests/regression_cases/synthetic_single/case.json --out out/single
    python -m tools.headless --info-dir c:/temp/info --structure c:/temp/info/구조물.xlsx \
        --speed 250 --end 90850 --out out/run1   (info-dir 에 bve_alignment.txt 가 있으면 그것을 사용)
    python -m tools.headless --info-dir D:/route/info --structure D:/route/구조물.xlsx \
        --speed 150 --mode double --track-distance 4.4 --sub-rail 1 --out out/double

설정 파일(case.json) 키 (경로는 case.json 이 있는 폴더 기준 상대경로 가능):
    alignment                        : BVEParser bve_alignment.txt (권장, 좌표·곡선·구배 한 파일)
    coord, curve, pitch              : alignment 가 없을 때 기존 3개 파일
    structure                        : 구조물 xlsx (필수)
    rail_info, sub_rail              : 상선을 rail_info.txt 실제 레일로 만들 때 (선택)
    idxlib                           : 인덱스 라이브러리 — CSV(인덱스,파일명,경로), 구글 드라이브 통합 인덱스 xlsx
                                       ('freeobj' 시트) 또는 .freeobj(N) 경로 목록 txt (선택, 없으면 이름 None)
    speed, start, end, brokenchain   : 설계속도, 시점/종점 측점, 파정
    mode                             : "single" | "double"
    main_direction                   : 본선 전주 위치 "L" | "R" (복선이면 상선은 반대)
    tunnel_direction                 : 단선 터널 전주 위치 "L" | "R" (복선은 GUI 와 같이 반전 규칙)
    track_distance                   : 복선 선로중심간격 (rail_info 미사용 시 상선 오프셋)
    custom_json, custom_spandata     : 커스텀 데이터셋 (지정 시 커스텀 모드)
    stations                         : 정거장 범위 [[시작, 끝], ...] (rail_info 필요). 브래킷 설치 규칙은 세 번째 항목
                                       {"pairing": "nearest"|"left", "single": "hanger"|"column", "feeder": "single"|"double",
                                       "middle_spacing": 이웃 선로 간격이 이 값(m) 이상이면 중간 기둥,
                                       "beams": "all"|"turnout" (빔 전 구간 / 분기구간만 — 평행 구간은 개별 전주)}
                                       (없으면 데이터셋). 실행 뒤 적용 →
                                       station.txt(기둥·빔), station_objects.txt(새 인덱스 오브젝트 목록),
                                       stations/<정거장명>.txt (GUI CSV 저장과 같은 정거장별 묶음),
                                       350급이면 bracket350_objects.txt + DeCATSBVE/브래킷/*.csv (파라메트릭 브래킷),
                                       mast350_objects.txt + DeCATSBVE/전주/*.csv (파라메트릭 H형강주)
                                       자동 판정: "auto" 또는 {"auto": {"min_positions": 3, "merge_gap": 1, "pairing": …}}
                                       → 노선 전체에서 찾은 후보 중 적용 가능한 것만 적용 (나머지는 plan_problems)
    tunnel_portal_beam               : true 면 정거장 적용 뒤 터널 진입·진출구 바로 앞 전주에 갱구 빔
                                       (core/station/tunnel_portal.py) → stations/터널갱구.txt, 알림은 tunnel_notes
"""
import argparse
import contextlib
import io
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pandas as pd  # noqa: E402

from bve.bvecsv import BVECSV  # noqa: E402
from core.runner import AutoRunner  # noqa: E402
from bve.station_csv import write_station_bundles, write_station_files  # noqa: E402
from core.tracks import rail_index, track_keys  # noqa: E402
from dataset.dataset_getter import DatasetGetter  # noqa: E402
from dataset.dataset_manager import load_dataset  # noqa: E402
from xref_module.index_libmgr import IndexLibrary  # noqa: E402

AIRJOINT_TYPES = ('single', 'double_pole')
DEFAULTS = {
    'speed': 150, 'start': 0.0, 'end': None, 'brokenchain': 0.0,
    'mode': 'single', 'main_direction': 'L', 'tunnel_direction': 'L',
    'track_distance': 4.3, 'sub_rail': None, 'rail_info': None, 'idxlib': None, 'alignment': None,
    'coord': None, 'curve': None, 'pitch': None,
    'custom_json': None, 'custom_spandata': None,
    'airjoint_type': 'single',   # 'single' 단주 | 'double_pole' 복주
    'double_pole_spacing': None,  # 복주 쌍 전주 간격(m), None = 데이터셋 값
    'double_pole_feeder': None,   # 복주 급전선설비 'both' | 'front', None = 데이터셋 값
    'stations': None,             # 정거장 범위 [[시작, 끝], ...]
    'tunnel_portal_beam': False,  # 터널 갱구 앞 전주 빔 (정거장 빔과 같은 형식)
    'sections': None,             # 구간 위치 지정 [{kind, pos(중앙), span, positions}] — 없으면 1600m 자동 (core/section_layout.py)
}
PATH_KEYS = ('alignment', 'coord', 'curve', 'pitch', 'structure', 'rail_info', 'idxlib', 'custom_json',
             'custom_spandata')
ERROR_PATTERN = re.compile(r'에러|오류|Error|error')


def load_config(path):
    """case.json 로드, 상대경로를 case.json 폴더 기준으로 변환"""
    with open(path, encoding='utf-8') as f:
        cfg = json.load(f)
    base = os.path.dirname(os.path.abspath(path))
    for key in PATH_KEYS:
        if cfg.get(key):
            cfg[key] = os.path.normpath(os.path.join(base, cfg[key]))
    return cfg


def load_index_library(path):
    """인덱스 라이브러리: CSV(인덱스,파일명,경로), 구글 드라이브에서 내려받은 통합 인덱스 xlsx('freeobj' 시트),
    또는 BVE '.freeobj(N) 경로' 목록"""
    if not path:
        return IndexLibrary(pd.DataFrame(columns=['인덱스', '파일명', '경로']))
    if path.lower().endswith('.csv'):
        return IndexLibrary(pd.read_csv(path))
    if path.lower().endswith(('.xlsx', '.xls')):
        return IndexLibrary(index_sheet_frame(pd.read_excel(path, sheet_name='freeobj')))
    rows = []
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            m = re.match(r'\s*\.freeobj\((\d+)\)\s*(.+?)\s*$', line, re.I)
            if m:
                obj_path = m.group(2)
                name = os.path.splitext(os.path.basename(obj_path.replace('\\', '/')))[0]
                rows.append({'인덱스': int(m.group(1)), '파일명': name, '경로': obj_path})
    return IndexLibrary(pd.DataFrame(rows, columns=['인덱스', '파일명', '경로']))


def index_sheet_frame(df):
    """통합 인덱스 시트(freeobj: 인덱스, 경로, 파일명, …) → IndexLibrary 형식 (인덱스, 파일명, 경로).
    경로는 '.freeobj(N) …' 취합 열이 있으면 그 값(파일 확장자 포함), 없으면 경로\\파일명.csv"""
    rows = []
    for _, r in df.iterrows():
        try:
            index = int(r['인덱스'])
        except (TypeError, ValueError):
            continue
        m = re.match(r'\s*\.freeobj\(\d+\)\s*(.+?)\s*$', str(r.get('취합', '')), re.I)
        obj_path = m.group(1) if m else f"{r['경로']}\\{r['파일명']}.csv"
        name = os.path.splitext(os.path.basename(obj_path.replace('\\', '/')))[0]
        rows.append({'인덱스': index, '파일명': name, '경로': obj_path})
    return pd.DataFrame(rows, columns=['인덱스', '파일명', '경로'])


def last_station(path):
    """선형 파일(bve_alignment.txt 또는 curve_info.txt)의 마지막 측점 (종점 미지정 시 사용)"""
    last = None
    with open(path, encoding='utf-8-sig') as f:
        for line in f:
            head = line.split(',')[0].strip()
            try:
                last = float(head)
            except ValueError:
                continue  # 머리글
    return last


def build_runner(cfg):
    """설정으로 AutoRunner 구성 (GUI maingui.update_inputs / _apply_track_settings 와 같은 규칙)"""
    cfg = {**DEFAULTS, **cfg}
    r = AutoRunner()
    r.alignment_file_path = cfg['alignment']
    r.coord_file_path = cfg['coord']
    r.curve_file_path = cfg['curve']
    r.pitch_file_path = cfg['pitch']
    r.structure_file_path = cfg['structure']
    r.designspeed = int(cfg['speed'])
    r.track_mode = cfg['mode']
    r.start_station = float(cfg['start'])
    r.end_station = float(cfg['end'] if cfg['end'] is not None else last_station(cfg['alignment'] or cfg['curve']))
    r.brokenchain = float(cfg['brokenchain'])
    r.idxlib = load_index_library(cfg['idxlib'])
    if cfg['airjoint_type'] not in AIRJOINT_TYPES:
        raise ValueError(f"airjoint_type 은 {'/'.join(AIRJOINT_TYPES)} 중 하나: {cfg['airjoint_type']}")
    r.airjoint_type = cfg['airjoint_type']
    from core.section_layout import normalize
    r.fixed_sections = normalize(cfg['sections'] or [], r.airjoint_type)    # 형식 오류는 실행 전에
    if cfg['double_pole_spacing'] is not None:
        r.double_pole_spacing = float(cfg['double_pole_spacing'])
    if cfg['double_pole_feeder'] is not None:
        if cfg['double_pole_feeder'] not in DatasetGetter.DOUBLE_POLE_FEEDER:
            raise ValueError(f"double_pole_feeder 는 {'/'.join(DatasetGetter.DOUBLE_POLE_FEEDER)} 중 하나: "
                             f"{cfg['double_pole_feeder']}")
        r.double_pole_feeder = cfg['double_pole_feeder']

    custom = bool(cfg['custom_json'])
    r.iscustommode = int(custom)
    r.dataprocessor = DatasetGetter(load_dataset(r.designspeed, custom, cfg['custom_json'], cfg['custom_spandata']))

    main_side = -1 if cfg['main_direction'] == 'L' else 1
    if r.track_mode == 'single':
        r.track_direction['main'] = main_side
        r.track_distance = 0.0
        r.tunnel_direction['main'] = -1 if cfg['tunnel_direction'] == 'L' else 1
    elif r.track_mode == 'double':
        r.track_direction.update(main=main_side, sub=-main_side)
        r.track_distance = float(cfg['track_distance'])
        r.tunnel_direction.update(main=-main_side, sub=main_side)  # 복선 터널은 방향 반전
        if cfg['sub_rail'] is not None:
            r.sub_rail_key = int(cfg['sub_rail'])
            info_dir = os.path.dirname(cfg['alignment'] or cfg['coord'])
            r.rail_info_file_path = cfg['rail_info'] or os.path.join(info_dir, 'rail_info.txt')
    else:
        raise ValueError(f"mode 는 single 또는 double: {r.track_mode}")
    if cfg['rail_info'] and not getattr(r, 'rail_info_file_path', None):
        r.rail_info_file_path = cfg['rail_info']   # 정거장구간 다선 선로 (상선은 sub_rail 이 있을 때만 rail_info)
    return r


def apply_stations(runner, ranges):
    """정거장 범위 적용 (GUI 정거장 편집기와 같은 코어 함수) → rebuild. 반환: 적용하지 못한 범위의 문제 목록"""
    from core.model_rebuilder import alignment_for, rebuild
    from core.station.station_edit import apply_station, plan_station
    problems = []
    if ranges == 'auto' or isinstance(ranges, dict):
        from core.station.station_edit import detect_stations
        opts = (ranges.get('auto') if isinstance(ranges, dict) else None) or {}
        if opts is True:
            opts = {}
        found = detect_stations(runner, opts.get('min_positions'), opts.get('merge_gap'), opts.get('pairing', ''),
                                opts.get('single', ''), opts.get('feeder', ''), opts.get('middle_spacing', 0.0),
                                opts.get('beams', ''))
        for plan in found.plans:
            if not plan.ok:
                problems += [f'정거장 {plan.start:g}~{plan.end:g}m: {m}' for m in plan.problems]
                continue
            try:
                apply_station(runner, plan, alignment_for)
            except ValueError as e:
                problems.append(f'정거장 {plan.start:g}~{plan.end:g}m: {e}')
        rebuild(runner)
        return problems
    for item in ranges or []:
        start, end = item[0], item[1]                 # [시작, 끝] 또는 [시작, 끝, {"pairing":…, "single":…}]
        rules = item[2] if len(item) > 2 else {}
        plan = plan_station(runner, start, end, rules.get('pairing', ''), rules.get('single', ''),
                            rules.get('feeder', ''), rules.get('middle_spacing', 0.0), rules.get('beams', ''))
        if not plan.ok:
            problems += [f'정거장 {start}~{end}m: {m}' for m in plan.problems]
            continue
        try:
            apply_station(runner, plan, alignment_for)
        except ValueError as e:
            problems.append(f'정거장 {start}~{end}m: {e}')
    rebuild(runner)
    return problems


def apply_tunnel_portal_beams(runner):
    """터널 갱구 빔 적용 (GUI 정거장 편집기와 같은 코어 함수) → rebuild. 반환: 알림 목록"""
    from core.model_rebuilder import alignment_for, rebuild
    from core.station.tunnel_portal import apply_tunnel_beams
    added, notes = apply_tunnel_beams(runner, alignment_for)
    rebuild(runner)
    return [f'갱구 빔 {len(added)}개'] + notes


def write_outputs(runner, out_dir, log_text):
    """BVE CSV, wires.json, summary.json 저장"""
    os.makedirs(out_dir, exist_ok=True)
    summary = {'tracks': {}, 'errors': [l for l in log_text.splitlines() if ERROR_PATTERN.search(l)]}
    wires_dump = {}
    from bve.wire_parametric_files import prepare_wire_objects, write_wire_parametric_files
    wire_objects, wire_object_errors = prepare_wire_objects(runner)   # 전선 CSV 전에 (원본이 없으면 반올림 전선으로)
    summary['errors'] += wire_object_errors
    for track in track_keys(runner):
        poles, wires = runner.poledata[track], runner.wire_data[track]
        csv = BVECSV(poles, wires, track_index=rail_index(runner, track))
        with contextlib.redirect_stdout(io.StringIO()):
            pole_lines, wire_lines = csv.create_pole_csv(), csv.create_wire_csv()
        with open(os.path.join(out_dir, f'{track}_pole.txt'), 'w', encoding='utf-8') as f:
            f.writelines(pole_lines)
        with open(os.path.join(out_dir, f'{track}_wire.txt'), 'w', encoding='utf-8') as f:
            f.writelines(wire_lines)

        by_pos = {p.pos: p for p in poles}
        rows = []
        for wire in wires:
            pole = by_pos[wire.pos]
            for w in wire.wires:
                end_station = getattr(w, 'end_station', None)     # 선로방향으로 옮긴 터널 인류에서 끝나는 무효선
                rows.append(dict(pos=pole.pos, next_pos=pole.next_pos if end_station is None else end_station,
                                 span=pole.span, label=w.label,
                                 start=list(w.offset), end=list(w.end_point), yaw=w.adjusted_angle,
                                 pitch=w.topdown_angle, radius=pole.radius, station=w.station))
        wires_dump[track] = rows
        summary['tracks'][track] = {'poles': len(poles), 'spans': len(wires),
                                    'first_pole': poles[0].pos if poles else None,
                                    'last_pole': poles[-1].pos if poles else None}
    with open(os.path.join(out_dir, 'wires.json'), 'w', encoding='utf-8') as f:
        json.dump(wires_dump, f, ensure_ascii=False)
    from bve.bracket350_files import write_bracket350_files, write_mast350_files
    brackets = write_bracket350_files(runner, out_dir)      # 350급 파라메트릭 브래킷 목록·메시
    if brackets:
        summary['bracket350'] = {'objects': brackets['objects']}
    masts = write_mast350_files(runner, out_dir)            # 350급 파라메트릭 H형강주 목록·메시
    if masts:
        summary['mast350'] = {'objects': masts['objects']}
    wires = write_wire_parametric_files(runner, out_dir, wire_objects)   # 소수 경간 파라메트릭 전선 목록·메시
    if wires:
        summary['wire_parametric'] = {'objects': wires['objects']}
    with open(os.path.join(out_dir, 'summary.json'), 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    return summary


def run(cfg, out_dir, quiet=True, drawings=None, bom=False):
    """설정으로 실행하고 out_dir 에 결과 저장. summary dict 반환.
    drawings: DrawingSettings 를 주면 평면도·종단면도(DXF)도 out_dir 에 저장 (summary['drawings'])"""
    runner = build_runner(cfg)
    buf = io.StringIO()
    t = time.time()
    with contextlib.redirect_stdout(buf) if quiet else contextlib.nullcontext():
        runner.run()
        station_problems = apply_stations(runner, cfg.get('stations')) if cfg.get('stations') else []
        tunnel_notes = apply_tunnel_portal_beams(runner) if cfg.get('tunnel_portal_beam') else []
    summary = write_outputs(runner, out_dir, buf.getvalue())
    has_beams = cfg.get('stations') or cfg.get('tunnel_portal_beam')
    if has_beams:
        summary['stations'] = write_station_files(runner, out_dir) or {}
        summary['stations']['plan_problems'] = station_problems
        if cfg.get('tunnel_portal_beam'):
            summary['stations']['tunnel_notes'] = tunnel_notes
        # GUI 'CSV 저장' 과 같은 정거장명.txt (단면 + 그 정거장 다선 선로 전주·전선) — stations/ 아래
        bundle_dir = os.path.join(out_dir, 'stations')
        os.makedirs(bundle_dir, exist_ok=True)
        bundles = write_station_bundles(runner, bundle_dir, 'station_objects.txt',
                                        os.path.join(bundle_dir, '_mesh')) or {}
        summary['stations']['files'] = bundles.get('files', [])
        summary['stations']['bundle_problems'] = bundles.get('problems', [])
    if drawings is not None:
        from core.drawing import export_drawings
        summary['drawings'] = export_drawings(runner, out_dir, drawings)
    if bom:
        from core.quantities import bill_of_quantities, write_bom_csv
        summary['bom'] = write_bom_csv(bill_of_quantities(runner), os.path.join(out_dir, '물량표.csv'))
    summary['elapsed_sec'] = round(time.time() - t, 2)
    if has_beams or drawings is not None or bom:   # 정거장·도면·물량표 결과도 summary.json 에
        with open(os.path.join(out_dir, 'summary.json'), 'w', encoding='utf-8') as f:
            json.dump({k: v for k, v in summary.items() if k != 'elapsed_sec'}, f, ensure_ascii=False, indent=2,
                      default=str)
    with open(os.path.join(out_dir, 'run.log'), 'w', encoding='utf-8') as f:
        f.write(buf.getvalue())
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description='DeCATSBVE 헤드리스 실행')
    ap.add_argument('--config', help='case.json (다른 인자보다 먼저 적용, 인자로 덮어쓰기 가능)')
    ap.add_argument('--info-dir', help='BVEParser 출력 폴더 (bve_alignment.txt 우선, 없으면 '
                                       'bve_coordinates/curve_info/pitch_info.txt, 복선은 rail_info.txt)')
    ap.add_argument('--alignment', help='bve_alignment.txt 경로')
    ap.add_argument('--structure', help='구조물 xlsx (교량/터널 시트)')
    ap.add_argument('--idxlib', help='인덱스 라이브러리 CSV, 통합 인덱스 xlsx 또는 .freeobj 목록 txt')
    ap.add_argument('--speed', type=int)
    ap.add_argument('--start', type=float)
    ap.add_argument('--end', type=float)
    ap.add_argument('--brokenchain', type=float)
    ap.add_argument('--mode', choices=['single', 'double'])
    ap.add_argument('--main-direction', choices=['L', 'R'])
    ap.add_argument('--tunnel-direction', choices=['L', 'R'])
    ap.add_argument('--track-distance', type=float)
    ap.add_argument('--sub-rail', type=int, help='상선 레일번호 (rail_info.txt 사용)')
    ap.add_argument('--rail-info', help='rail_info.txt 경로 (기본: info-dir/rail_info.txt)')
    ap.add_argument('--custom-json')
    ap.add_argument('--custom-spandata')
    ap.add_argument('--out', required=True, help='출력 폴더')
    ap.add_argument('--dxf', action='store_true', help='평면도·종단면도(DXF)도 저장 (ezdxf 필요)')
    ap.add_argument('--bom', action='store_true', help='물량표.csv 도 저장')
    ap.add_argument('--plan-scale', type=float, default=1000, help='평면 축척 1:N (기본 1000)')
    ap.add_argument('--profile-v-scale', type=float, default=100, help='종단 수직 축척 1:N (기본 100)')
    ap.add_argument('--verbose', action='store_true', help='처리 로그를 화면에도 출력')
    a = ap.parse_args(argv)

    cfg = load_config(a.config) if a.config else {}
    if a.info_dir:
        alignment = os.path.join(a.info_dir, 'bve_alignment.txt')
        if os.path.isfile(alignment):
            cfg['alignment'] = alignment
        else:
            cfg.update(coord=os.path.join(a.info_dir, 'bve_coordinates.txt'),
                       curve=os.path.join(a.info_dir, 'curve_info.txt'),
                       pitch=os.path.join(a.info_dir, 'pitch_info.txt'))
    for key in ('alignment', 'structure', 'idxlib', 'speed', 'start', 'end', 'brokenchain', 'mode', 'main_direction',
                'tunnel_direction', 'track_distance', 'sub_rail', 'rail_info', 'custom_json', 'custom_spandata'):
        value = getattr(a, key)
        if value is not None:
            cfg[key] = value
    needed = ('structure',) if cfg.get('alignment') else ('coord', 'curve', 'pitch', 'structure')
    missing = [k for k in needed if not cfg.get(k)]
    if missing:
        ap.error(f"입력 파일 지정 필요: {missing} (--config 또는 --info-dir/--alignment/--structure)")

    drawings = None
    if a.dxf:
        from core.drawing import DrawingSettings
        drawings = DrawingSettings(plan_scale=a.plan_scale, profile_v_scale=a.profile_v_scale)
    summary = run(cfg, a.out, quiet=not a.verbose, drawings=drawings, bom=a.bom)
    for track, s in summary['tracks'].items():
        print(f"[{track}] 전주 {s['poles']}개, 경간 {s['spans']}개 ({s['first_pole']} ~ {s['last_pole']})")
    print(f"처리 오류 {len(summary['errors'])}건, {summary['elapsed_sec']}초 → {a.out}")
    for line in summary['errors'][:10]:
        print('  ', line)
    for path in summary.get('drawings', []):
        print('도면:', path)
    if summary.get('bom'):
        print('물량표:', summary['bom'])
    return 0


if __name__ == '__main__':
    sys.exit(main())
