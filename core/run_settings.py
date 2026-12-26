"""실행 설정 → runner (GUI 없음). 화면(실행 설정 창)과 헤드리스가 같은 규칙을 쓴다

설정은 두 모양이다.
- 화면 설정(SCREEN_DEFAULTS): 폴더·입력 글자 그대로, 사용자 설정 파일에 저장된다. prepare() 가 검사해 아래로 바꾼다.
- 실행 값(DEFAULTS, tools/headless 의 case.json 키): build_runner() 가 runner 를 만든다.
"""
import os

from core import section_layout
from core.manual_pole_runner import ManualRunner
from core.runner import AutoRunner
from core.tracks import configured_tracks
from dataset.dataset_getter import DatasetGetter
from dataset.dataset_manager import SUPPORTED_SPEEDS, load_dataset

AIRJOINT_TYPES = ('single', 'double_pole')
DEFAULTS = {
    'generate': 'auto',          # 'auto' 자동 배치 | 'manual' 빈 노선 (전주를 직접 추가)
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
# 화면의 처음 값 (Tk 화면과 같음). 빈칸: end = 선형 끝까지, double_pole_spacing = 데이터셋 값, sub_rail = 일정 간격
SCREEN_DEFAULTS = {
    'info_dir': '', 'structure': '', 'generate': 'auto', 'speed': 150, 'start': '0', 'end': '', 'brokenchain': '0',
    'mode': 'single', 'main_direction': 'L', 'tunnel_direction': 'R', 'track_distance': '4.3', 'sub_rail': '',
    'airjoint_type': 'single', 'double_pole_spacing': '1', 'double_pole_feeder': 'both', 'sections': [],
    'custom': False, 'custom_json': '', 'custom_spandata': '',
}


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


def info_files(folder):
    """BVEParser 출력 폴더 → {alignment | coord·curve·pitch, rail_info} (있는 파일만).
    bve_alignment.txt(좌표·곡선·구배 한 파일) 우선, 없으면 기존 3개 파일"""
    def path(name):
        full = os.path.join(folder, name)
        return full if folder and os.path.isfile(full) else None
    found = {'alignment': path('bve_alignment.txt'), 'rail_info': path('rail_info.txt')}
    if not found['alignment']:
        found.update(coord=path('bve_coordinates.txt'), curve=path('curve_info.txt'), pitch=path('pitch_info.txt'))
    return {k: v for k, v in found.items() if v}


def _number(settings, key, label, problems, blank=None):
    text = str(settings[key] if settings[key] is not None else '').strip()
    if not text and blank is not None:
        return blank[0]
    try:
        value = float(text)
        if value == value and abs(value) != float('inf'):
            return value
    except ValueError:
        pass
    problems.append(f'{label}을(를) 숫자로 입력하세요: {text or "빈칸"}')
    return None


def _options(settings, problems):
    """에어조인트·데이터셋 — 다시 배치하지 않고 지금 노선에도 적용할 수 있는 값"""
    cfg = {'airjoint_type': settings['airjoint_type'],
           'double_pole_feeder': settings['double_pole_feeder'] if settings['double_pole_feeder'] != 'dataset' else None,
           'double_pole_spacing': _number(settings, 'double_pole_spacing', '복주 쌍 전주 간격', problems, blank=(None,)),
           'custom_json': None, 'custom_spandata': None}
    if cfg['double_pole_spacing'] is not None and cfg['double_pole_spacing'] <= 0:
        problems.append('복주 쌍 전주 간격은 0보다 커야 합니다.')
    if settings['custom']:
        for key, label in (('custom_json', '커스텀 데이터셋(JSON)'), ('custom_spandata', '커스텀 경간표(xlsx)')):
            cfg[key] = str(settings[key] or '').strip()
            if not os.path.isfile(cfg[key]):
                problems.append(f'{label} 파일이 없습니다: {cfg[key] or "지정 안 됨"}')
    return cfg


def prepare(settings):
    """화면 설정 → 실행 값. 문제가 있으면 모두 모아 ValueError (실행 전에 알림)"""
    settings = {**SCREEN_DEFAULTS, **settings}
    problems = []
    folder = str(settings['info_dir'] or '').strip()
    files = info_files(folder)
    if not folder:
        problems.append('노선 파일 폴더(BVEParser 출력)를 지정하세요.')
    elif not os.path.isdir(folder):
        problems.append(f'노선 파일 폴더가 없습니다: {folder}')
    elif 'alignment' not in files and not {'coord', 'curve', 'pitch'} <= set(files):
        problems.append('노선 파일 폴더에 bve_alignment.txt (또는 bve_coordinates·curve_info·pitch_info.txt)가 없습니다.')
    structure = str(settings['structure'] or '').strip()
    if not os.path.isfile(structure):
        problems.append(f'구조물 파일(xlsx)이 없습니다: {structure or "지정 안 됨"}')
    cfg = {**DEFAULTS, **files, 'structure': structure, 'generate': settings['generate'],
           'speed': int(settings['speed']), 'mode': settings['mode'], 'main_direction': settings['main_direction'],
           'tunnel_direction': settings['tunnel_direction'], 'sections': settings['sections'] or None,
           'start': _number(settings, 'start', '시작 측점', problems),
           'end': _number(settings, 'end', '끝 측점', problems, blank=(None,)),
           'brokenchain': _number(settings, 'brokenchain', '파정', problems, blank=(0.0,)),
           **_options(settings, problems)}
    if None not in (cfg['start'], cfg['end']) and cfg['end'] <= cfg['start']:
        problems.append('끝 측점은 시작 측점보다 커야 합니다 (비우면 선형 끝까지).')
    if settings['mode'] == 'double':
        cfg['track_distance'] = _number(settings, 'track_distance', '선로중심간격', problems)
        rail = str(settings['sub_rail'] if settings['sub_rail'] is not None else '').strip()
        if rail:
            try:
                cfg['sub_rail'] = int(rail)
            except ValueError:
                problems.append(f'상선 레일번호는 정수로 입력하세요: {rail}')
            if folder and 'rail_info' not in files:
                problems.append('상선 레일번호를 쓰려면 노선 파일 폴더에 rail_info.txt 가 있어야 합니다.')
    try:
        section_layout.normalize(cfg['sections'] or [], cfg['airjoint_type'])
    except ValueError as e:
        problems.append(str(e))
    if problems:
        raise ValueError('\n'.join(problems))
    return cfg


def _set_options(r, cfg):
    if cfg['airjoint_type'] not in AIRJOINT_TYPES:
        raise ValueError(f"airjoint_type 은 {'/'.join(AIRJOINT_TYPES)} 중 하나: {cfg['airjoint_type']}")
    if cfg['double_pole_feeder'] not in (None, *DatasetGetter.DOUBLE_POLE_FEEDER):
        raise ValueError(f"double_pole_feeder 는 {'/'.join(DatasetGetter.DOUBLE_POLE_FEEDER)} 중 하나: "
                         f"{cfg['double_pole_feeder']}")
    spacing = cfg['double_pole_spacing']
    spacing = None if spacing is None else float(spacing)
    custom = bool(cfg['custom_json'])
    getter = DatasetGetter(load_dataset(r.designspeed, custom, cfg['custom_json'], cfg['custom_spandata']))
    r.airjoint_type = cfg['airjoint_type']
    r.double_pole_spacing, r.double_pole_feeder = spacing, cfg['double_pole_feeder']
    r.iscustommode = int(custom)
    r.custom_dataset_json, r.custom_spandata = cfg['custom_json'], cfg['custom_spandata']
    r.dataprocessor = getter


def build_runner(cfg, idxlib):
    """실행 값(DEFAULTS 에 없는 키는 structure) → 실행 전 runner"""
    cfg = {**DEFAULTS, **cfg}
    r = ManualRunner() if cfg['generate'] == 'manual' else AutoRunner()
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
    r.idxlib = idxlib
    _set_options(r, cfg)
    r.fixed_sections = section_layout.normalize(cfg['sections'] or [], r.airjoint_type)    # 형식 오류는 실행 전에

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


def execute(runner):
    """실행. 수동 배치면 전주가 없는 트랙 표를 만들어 화면에서 바로 추가할 수 있게 한다"""
    runner.run()
    if not runner.poledata:
        if not isinstance(runner, ManualRunner):
            raise ValueError('배치된 전주가 없습니다. 측점 범위와 노선 파일을 확인하세요.')
        runner.poledata = {track: [] for track in configured_tracks(runner)}
        runner.wire_data = {track: [] for track in configured_tracks(runner)}
    return runner


def apply_options(runner, settings):
    """다시 배치하지 않고 지금 노선에: 데이터셋, 에어조인트 방식·복주 설정 (이후 편집·재계산에 쓰임).
    문제가 있으면 아무것도 바꾸지 않고 ValueError. 반환: 안내 문구"""
    settings = {**SCREEN_DEFAULTS, **settings}
    problems = []
    cfg = _options(settings, problems)
    if int(settings['speed']) != int(runner.designspeed):
        problems.append(f'설계속도({runner.designspeed}km/h)를 바꾸려면 새로 배치해야 합니다.')
    if problems:
        raise ValueError('\n'.join(problems))
    try:
        _set_options(runner, cfg)
    except (OSError, KeyError) as e:
        raise ValueError(f'데이터셋을 읽을 수 없습니다: {e}') from e
    runner.apply_dataset_options()
    return []


def reload_dataset(runner):
    """.dat 를 연 뒤: 저장할 때의 데이터셋 대신 지금 표준(또는 지정한 커스텀) 파일을 쓴다. 읽을 수 없으면 저장된 것 그대로.
    반환: 알릴 글"""
    try:
        custom = bool(getattr(runner, 'iscustommode', False))
        dataset = load_dataset(runner.designspeed, custom, getattr(runner, 'custom_dataset_json', None),
                               getattr(runner, 'custom_spandata', None))
        getter = DatasetGetter(dataset)
    except Exception as e:  # noqa: BLE001 - 다른 PC 의 커스텀 경로 등: 저장된 데이터셋으로 계속
        return f'⚠️ 데이터셋 파일을 읽지 못해 노선에 저장된 데이터셋을 씁니다: {e}'
    runner.dataprocessor = getter
    runner.apply_dataset_options()
    return f'데이터셋({"커스텀" if custom else "표준"}): {dataset["_source"]["json"]}'


def _text(value):
    return '' if value is None else f'{value:.10g}' if isinstance(value, float) else str(value)


def from_runner(runner):
    """열린 노선을 만든 화면 설정 (구버전 .dat 는 없는 값을 기본값으로)"""
    def get(name, default=None):
        value = getattr(runner, name, None)
        return default if value is None else value
    alignment = get('alignment_file_path') or get('coord_file_path') or ''
    side = {-1: 'L', 1: 'R'}
    double = get('track_mode') == 'double'
    speed = int(get('designspeed', 150))
    return {**SCREEN_DEFAULTS,
            'info_dir': os.path.dirname(alignment), 'structure': get('structure_file_path', ''),
            'generate': 'manual' if isinstance(runner, ManualRunner) else 'auto',
            'speed': speed if speed in SUPPORTED_SPEEDS else SCREEN_DEFAULTS['speed'],
            'start': _text(float(get('start_station', 0.0))), 'end': _text(float(get('end_station', 0.0))),
            'brokenchain': _text(float(get('brokenchain', 0.0))),
            'mode': 'double' if double else 'single',
            'main_direction': side.get((get('track_direction') or {}).get('main'), 'L'),
            'tunnel_direction': SCREEN_DEFAULTS['tunnel_direction'] if double else
            side.get((get('tunnel_direction') or {}).get('main'), SCREEN_DEFAULTS['tunnel_direction']),
            'track_distance': _text(float(get('track_distance'))) if double else SCREEN_DEFAULTS['track_distance'],
            'sub_rail': _text(get('sub_rail_key')),
            'airjoint_type': get('airjoint_type', 'single'),
            'double_pole_spacing': _text(get('double_pole_spacing')),
            'double_pole_feeder': get('double_pole_feeder', 'dataset'),
            'sections': [dict(e) for e in get('fixed_sections', [])],
            'custom': bool(get('iscustommode', False)),
            'custom_json': get('custom_dataset_json', ''), 'custom_spandata': get('custom_spandata', '')}
