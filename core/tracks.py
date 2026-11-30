"""트랙 — 키·화면 이름·BVE 레일 인덱스를 한 곳에서

트랙 키:
    'main'   본선 (BVE 레일 0)
    'sub'    상선 (BVE 레일 = 상선 레일번호(sub_rail_key), 지정하지 않으면 1)
    'railN'  그 밖의 선로 — 정거장구간의 다선 선로 (BVE 레일 N). BVE 에는 선로 이름이 없으므로 레일 인덱스를 이름으로 쓴다.

runner.poledata / wire_data / alignment_by_track 은 트랙 키를 키로 쓴다. 트랙 순서는 main, sub, railN(번호 순).
코어 함수는 GUI 없이 동작한다 (tkinter import 금지).
"""
import re

MAIN = 'main'
SUB = 'sub'
SUB_DEFAULT_RAIL = 1

_RAIL_KEY = re.compile(r'^rail(\d+)$')


def rail_track(rail_index):
    """BVE 레일 인덱스 → 다선 선로 트랙 키 ('rail3')"""
    return f'rail{int(rail_index)}'


def parse_rail_track(track):
    """'railN' → N, 아니면 None"""
    m = _RAIL_KEY.match(str(track))
    return int(m.group(1)) if m else None


def rail_index(runner, track):
    """트랙이 BVE 에서 놓이는 레일 인덱스 (.freeobj 의 첫 값)"""
    if track == MAIN:
        return 0
    if track == SUB:
        key = getattr(runner, 'sub_rail_key', None)
        return SUB_DEFAULT_RAIL if key is None else int(key)
    n = parse_rail_track(track)
    if n is None:
        raise ValueError(f'알 수 없는 트랙: {track}')
    return n


def track_label(track):
    """화면·파일 이름: 본선 / 상선 / 선로 N"""
    if track == MAIN:
        return '본선'
    if track == SUB:
        return '상선'
    n = parse_rail_track(track)
    return f'선로 {n}' if n is not None else str(track)


def csv_file_names(track):
    """GUI 'CSV 저장' 파일 이름 (전주, 전선): 본선 전주.txt·전차선.txt, 상선 상선전주.txt·상선전차선.txt,
    선로 N 선로N전주.txt·선로N전차선.txt"""
    if track == MAIN:
        return '전주.txt', '전차선.txt'
    prefix = '상선' if track == SUB else track_label(track).replace(' ', '')
    return f'{prefix}전주.txt', f'{prefix}전차선.txt'


def track_sort_key(track):
    if track == MAIN:
        return (0, 0)
    if track == SUB:
        return (1, 0)
    n = parse_rail_track(track)
    return (2, n) if n is not None else (3, str(track))


def sort_tracks(tracks):
    return sorted(tracks, key=track_sort_key)


def track_keys(runner):
    """runner 에 있는 트랙 키 (전주 데이터 기준, 순서 정렬). 전주가 없는 트랙도 키가 있으면 포함"""
    return sort_tracks((getattr(runner, 'poledata', None) or {}).keys())


def configured_tracks(runner):
    """실행 설정의 트랙: 단선 [main], 복선 [main, sub]"""
    return [MAIN, SUB] if getattr(runner, 'track_mode', None) == 'double' else [MAIN]
