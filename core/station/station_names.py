"""정거장 이름 — BVEParser 의 bve_stationcoordinates.txt (측점, X, Y, 정거장명; 노선 Track.Sta) 에서

정거장구간 출력 파일 이름(정거장명.txt)에 쓴다. rail_info.txt 와 같은 폴더에서 읽는다 (form_info.txt 와 같은 규칙).
이름 고르기: StationRange.name(사용자 지정) → 범위 안의 정거장 → 범위에서 NEAR m 안의 가장 가까운 정거장 →
'정거장_<시작 측점>'. 같은 이름이 겹치면 '_2', '_3' 을 붙인다.
"""
import os
import re

STATION_FILE = 'bve_stationcoordinates.txt'
NEAR = 500.0
_BAD = re.compile(r'[\\/:*?"<>|\s]+')


def names_path_for(rail_info_path):
    """rail_info.txt 와 같은 폴더의 bve_stationcoordinates.txt"""
    return os.path.join(os.path.dirname(rail_info_path), STATION_FILE) if rail_info_path else None


def load_station_names(path):
    """[(측점, 이름)] — 파일이 없으면 []. 형식이 틀린 줄은 건너뛴다"""
    if not path or not os.path.isfile(path):
        return []
    out = []
    for encoding in ('utf-8-sig', 'cp949'):
        try:
            with open(path, encoding=encoding) as f:
                text = f.read()
            break
        except UnicodeDecodeError:
            continue
    else:
        return []
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(',')]
        if len(parts) < 4 or not parts[3]:
            continue
        try:
            out.append((float(parts[0]), ','.join(parts[3:])))
        except ValueError:
            continue
    return out


def safe_file_name(name):
    """파일 이름에 쓸 수 없는 문자·공백 → '_'"""
    return _BAD.sub('_', str(name)).strip('_.') or '정거장'


def station_name(rng, names):
    """정거장 범위 하나의 이름 (사용자 지정 → 정거장 파일 → 시작 측점)"""
    own = getattr(rng, 'name', '')
    if own:
        return own
    start, end = rng.bounds
    inside = [(abs(p - (start + end) / 2), n) for p, n in names if start <= p <= end]
    if inside:
        return min(inside)[1]
    near = [(min(abs(p - start), abs(p - end)), n) for p, n in names]
    near = [item for item in near if item[0] <= NEAR]
    if near:
        return min(near)[1]
    return f'정거장_{start:g}'


def station_file_names(ranges, names):
    """정거장 범위마다 파일 이름 (확장자 없음, 겹치면 _2 …) — ranges 순서"""
    used, out = {}, []
    for rng in ranges:
        base = safe_file_name(station_name(rng, names))
        used[base] = used.get(base, 0) + 1
        out.append(base if used[base] == 1 else f'{base}_{used[base]}')
    return out
