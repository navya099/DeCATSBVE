"""저장한 CSV 가 쓰는 오브젝트가 노선에 등록돼 있고 파일이 있는지 확인 (GUI 없음)

등록되지 않았거나 파일이 없는 오브젝트는 BVE 화면에 아무 표시 없이 빠지고 RouteViewer 오류 기록에만 남는다.
CSV 를 저장한 뒤 노선 폴더의 구문 파일에서 .freeobj(번호) 경로 정의를 모아, 이번에 놓은 번호마다
    번호가 없음 / 번호는 있으나 경로가 비어 있음 / 경로의 파일이 Object 폴더에 없음
을 알린다. 우리가 만든 목록(가동브래킷오브젝트.txt 등)은 노선에 $Include 되었는지, 메시가 Object 폴더에 있는지 본다.
같은 번호를 여러 번 정의했으면 (어느 것이 쓰이는지 노선 구성에 달려 있어) 하나라도 파일이 있으면 있는 것으로 본다.
"""
import os
from collections import Counter

from bve.index_conflicts import _DEFINE, _PLACE, _lines, _route_files, _statements
from xref_module.path_resolver import _split, find_case_insensitive

# 확장자를 뺀 경로에서 BVE 가 찾아보는 오브젝트 확장자
OBJECT_EXTENSIONS = ('.csv', '.b3d', '.x', '.obj', '.animated')


def object_folder(route_folder, setting=None):
    """노선이 쓰는 Object 폴더: 노선 옆(…/Railway/Route/<노선> → …/Railway/Object), 없으면 사용자 설정. 둘 다 없으면 None"""
    if route_folder:
        railway = os.path.dirname(os.path.dirname(os.path.abspath(route_folder)))
        beside = find_case_insensitive(railway, ['Object'])
        if beside and os.path.isdir(beside):
            return beside
    return setting if setting and os.path.isdir(setting) else None


def _definitions(path):
    """[(번호, 경로)] — 구문 파일의 .freeobj(번호) 정의"""
    return [(int(n), target.strip()) for line in _lines(path) for n, target in _DEFINE.findall(_statements(line)[0])]


def _blank(target):
    """경로가 비었거나 이름 없이 확장자뿐 ('\\.csv' — 인덱스 표의 빈 행)"""
    parts = _split(target)
    return not parts or parts[-1].lower() in OBJECT_EXTENSIONS


def _exists(root, target):
    parts = _split(target)
    names = [parts[-1]] if os.path.splitext(parts[-1])[1].lower() in OBJECT_EXTENSIONS else \
        [parts[-1] + e for e in OBJECT_EXTENSIONS]
    folder = find_case_insensitive(root, parts[:-1])
    return folder is not None and any(
        found and os.path.isfile(found) for found in (find_case_insensitive(folder, [n]) for n in names))


def _uses(outputs):
    """{번호: (놓은 수, {파일 이름}, 줄 끝 설명)}"""
    count, files, names = Counter(), {}, {}
    for path in outputs:
        for line in _lines(path):
            statement, comment = _statements(line)
            for n in map(int, _PLACE.findall(statement)):
                count[n] += 1
                files.setdefault(n, {})[os.path.basename(path)] = True
                if comment.strip() and comment.strip().lower() != 'nan':      # 인덱스 표에 이름이 빈 번호
                    names.setdefault(n, comment.strip())
    return {n: (c, list(files[n]), names.get(n, '')) for n, c in count.items()}


def _library_line(idxlib, index):
    """인덱스 라이브러리로 만든 등록 줄 '.freeobj(번호) 경로.csv'. 모르면 None"""
    if idxlib is None:
        return None
    path, name = idxlib.get_path_by_index(index), idxlib.get_name(index)
    if not path:
        return None
    if os.path.splitext(path)[1].lower() not in OBJECT_EXTENSIONS:
        if not isinstance(name, str) or not name:
            return None
        path = path.rstrip('\\/') + f'\\{name}.csv'
    return f'.freeobj({index}) {path}'


def _check_list(path, route, included, root):
    """우리가 만든 목록 하나: 노선에 넣었는지, 메시 파일이 있는지"""
    name, wanted = os.path.basename(path), _definitions(path)
    messages = []
    pasted = all(target.lower() in {t.lower() for t in route.get(n, ())} for n, target in wanted)
    if not pasted and not any(name.lower() in line for line in included):
        messages.append(f'오브젝트 목록이 노선에 없음: {name} — 노선 Structure 에 $Include({name}) 를 넣어야 이 목록의 '
                        f'오브젝트 {len(wanted)}개가 보입니다')
    lost = [target for _, target in wanted if root and not _exists(root, target)]
    if lost:
        messages.append(f'메시 파일 없음: {name} 의 오브젝트 {len(lost)}개가 {root} 아래에 없습니다 (예: {lost[0]}) — '
                        f'함께 저장된 메시 폴더를 Object 폴더로 옮기세요')
    return messages


def find_missing(object_lists, outputs, folder, root=None, idxlib=None):
    """object_lists: 이번에 만든 오브젝트 목록 파일들, outputs: 이번에 저장한 구문 파일들, folder: 노선 폴더,
    root: Object 폴더 (None 이면 파일은 확인하지 않음), idxlib: 등록할 줄을 알려 줄 인덱스 라이브러리.
    반환: 안내 문구 목록. 노선 폴더에 오브젝트 정의가 하나도 없으면 비교할 수 없어 None"""
    ours = {os.path.basename(p).lower() for p in [*outputs, *object_lists]}
    route, included, unread = {}, [], []            # {번호: [경로]}, $Include 줄, 못 읽은 파일
    for path in _route_files(folder, True):
        if os.path.basename(path).lower() in ours:
            continue
        try:
            for n, target in _definitions(path):
                route.setdefault(n, []).append(target)
            included += [line.lower() for line in _lines(path, b'$include') if '$include' in _statements(line)[0].lower()]
        except OSError as e:
            unread.append(f'오브젝트 등록을 확인하지 못한 파일: {os.path.relpath(path, folder)} ({e.strerror or e})')
    if not route:
        return None
    generated = {n for path in object_lists for n, _ in _definitions(path)}
    messages = list(unread)
    for path in object_lists:
        messages += _check_list(path, route, included, root)
    for n, (count, files, name) in sorted(_uses(outputs).items(), key=lambda item: (-item[1][0], item[0])):
        if n in generated:
            continue
        targets = [t for t in route.get(n, []) if not _blank(t)]
        if targets and (root is None or any(_exists(root, t) for t in targets)):
            continue
        what = f'{n}번 {name}'.strip() + f' ({", ".join(files)} {count}곳)'
        if targets:
            messages.append(f'오브젝트 파일 없음: {what} → Object 폴더에 {targets[-1]} 이(가) 없습니다')
            continue
        line = _library_line(idxlib, n)
        reason = '노선에 번호는 있지만 경로가 비어 있습니다' if n in route else '노선에 등록되지 않은 번호입니다'
        messages.append(f'오브젝트 등록 안 됨: {what} → {reason}. '
                        + (f'추가할 줄: {line}' if line else '이 오브젝트의 경로를 노선 오브젝트 목록에 적으세요'))
    return messages
