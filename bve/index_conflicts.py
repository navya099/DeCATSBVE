"""생성 인덱스가 노선에서 이미 쓰는 번호인지 확인 (GUI 없음)

정거장·350급 전주·브래킷·소수 경간 전선은 데이터셋의 시작 번호부터 새 인덱스를 붙인다. 노선이 같은 번호를 km 표지 같은
다른 오브젝트에 쓰고 있으면 우리 목록이 그 번호를 덮어써서 엉뚱한 자리에 브래킷 등이 보인다.
CSV 를 저장한 뒤 노선 폴더의 구문 파일에서 그 번호를 놓거나(.freeobj 레일;번호;…) 정의한(.freeobj(번호) 경로) 줄을 찾는다.
우리가 만든 줄은 이번에 저장한 파일 이름, 오브젝트 폴더, 줄 끝 설명의 종류 이름으로 가려낸다 (노선에 복사해 둔 예전 출력 포함).
"""
import os
import re

ROUTE_EXTENSIONS = ('.csv', '.txt', '.include')
SHOWN = 3                                  # 파일마다 보여 줄 줄 번호 수

_DEFINE = re.compile(r'freeobj\s*\(\s*(\d+)\s*\)(?:\s*\.load)?\s*([^,]*)', re.IGNORECASE)
_PLACE = re.compile(r'freeobj\s*\(?\s*-?\d*\s*;\s*(\d+)', re.IGNORECASE)
_COMMENT = re.compile(r',\s*;')


def _lines(path, word=b'freeobj'):
    """word 가 들어 있는 구문 파일의 줄들 (없으면 빈 목록)"""
    with open(path, 'rb') as f:
        data = f.read()
    if word not in data.lower():
        return []
    try:
        return data.decode('utf-8-sig').splitlines()
    except UnicodeDecodeError:
        return data.decode('cp949', errors='replace').splitlines()


def _kind(comment):
    """줄 끝 설명의 종류 이름 ('가동브래킷350-I-57515f7c' → '가동브래킷')"""
    return re.split(r'[-_\d(]', comment.strip(), maxsplit=1)[0].strip()


def _statements(line):
    """(구문, 줄 끝 설명). 줄 전체가 설명이면 구문은 빈 문자열"""
    if line.lstrip().startswith(';'):
        return '', ''
    parts = _COMMENT.split(line, maxsplit=1)
    return parts[0], parts[1] if len(parts) > 1 else ''


def _folder(path):
    return path.strip().replace('/', '\\').rpartition('\\')[0].lower()


def route_folder(*paths):
    """BVE 노선 폴더 (…/Route/<노선>) — 주어진 파일·폴더 경로에서 처음 찾은 것. 없으면 None"""
    for path in paths:
        if not path:
            continue
        parts = str(path).replace('\\', '/').split('/')
        for i in range(len(parts) - 1, -1, -1):
            if parts[i].lower() == 'route' and i + 1 < len(parts):
                folder = '/'.join(parts[:i + 2])
                if os.path.isdir(folder):
                    return folder
    return None


def _route_files(folder, recursive):
    for root, dirs, names in os.walk(folder):
        dirs.sort()
        if not recursive:
            dirs.clear()
        for name in sorted(names):
            if name.lower().endswith(ROUTE_EXTENSIONS):
                yield os.path.join(root, name)


def _ranges(numbers):
    runs = []
    for n in sorted(numbers):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ', '.join(str(a) if a == b else f'{a}~{b}' for a, b in runs)


def find_conflicts(object_lists, outputs, folder, recursive=True):
    """object_lists: [(목록 파일, 시작 번호를 정하는 데이터셋 키, 지금 시작 번호)], outputs: 이번에 저장한 구문 파일들,
    folder: 찾아볼 폴더. 반환: 안내 문구 목록 (겹치지 않으면 빈 목록)"""
    owner, folders = {}, set()              # {생성 번호: 데이터셋 키}, 우리 오브젝트 폴더
    for path, key, _ in object_lists:
        for line in _lines(path):
            for number, target in _DEFINE.findall(_statements(line)[0]):
                owner[int(number)] = key
                folders.add(_folder(target))
    if not owner:
        return []
    kinds = set()
    for path in outputs:
        for line in _lines(path):
            statement, comment = _statements(line)
            if any(int(n) in owner for n in _PLACE.findall(statement)):
                kinds.add(_kind(comment))
    kinds.discard('')
    ours = {os.path.basename(p).lower() for p in [*outputs, *(p for p, _, _ in object_lists)]}
    starts = {key: start for _, key, start in object_lists}
    messages = []
    for path in _route_files(folder, recursive):
        if os.path.basename(path).lower() in ours:
            continue
        shown = os.path.relpath(path, folder)
        try:
            lines = _lines(path)
        except OSError as e:
            messages.append(f'번호 겹침을 확인하지 못한 파일: {shown} ({e.strerror or e})')
            continue
        found = {}                           # {데이터셋 키: [(줄, 번호)]}
        for row, line in enumerate(lines, 1):
            statement, comment = _statements(line)
            if 'freeobj' not in statement.lower():
                continue
            numbers = [int(n) for n, target in _DEFINE.findall(statement) if _folder(target) not in folders]
            if _kind(comment) not in kinds:
                numbers += [int(n) for n in _PLACE.findall(statement)]
            for n in numbers:
                if n in owner:
                    found.setdefault(owner[n], []).append((row, n))
        for key, uses in found.items():
            where = ', '.join(f'{row}줄 {n}번' for row, n in uses[:SHOWN])
            rest = f' 외 {len(uses) - SHOWN}곳' if len(uses) > SHOWN else ''
            if min(n for _, n in uses) < starts[key]:
                remedy = (f'예전 시작 번호로 저장한 노선입니다. 전주를 하나라도 편집하면 다시 계산되어 {starts[key]}번부터 '
                          f'새로 붙습니다 (그 뒤 CSV 를 다시 저장)')
            else:
                remedy = f'데이터셋 {key} 를 노선에서 안 쓰는 번호로 바꾸세요'
            messages.append(f'번호 겹침: {shown} 이(가) 이번에 만든 오브젝트와 같은 번호 {_ranges({n for _, n in uses})} 을(를) '
                            f'다른 오브젝트에 씁니다 ({where}{rest}) → {remedy}')
    return messages
