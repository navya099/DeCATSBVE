"""소수 경간 파라메트릭 전선 오브젝트 목록·메시 저장 (core/wire/parametric_wire.py)

생성 인덱스 전선마다 같은 종류의 가까운 정수 길이 라이브러리 메시(인덱스 라이브러리 경로 → BVE Object 폴더, 없으면
저장소 assets/preview/전철전력)를 읽어 끝에 'ScaleAll, 1, 1, 비율' 을 붙인 CSV 메시를 만든다 (선로방향 z 만 늘림 —
모든 전선 메시는 z 0 ~ 길이). 텍스처 경로는 새 폴더 기준 상대 경로로 고친다.
목록은 '.freeobj(N) <object_dir>\\이름.csv' (노선 Structure 에 $Include), 메시는 Object 폴더 아래 object_dir.

원본 메시를 찾을 수 없거나 CSV 가 아니면 그 전선은 반올림 길이 라이브러리 전선으로 바꾸고 오류로 알린다 —
그래서 전선 CSV 를 쓰기 전에 prepare_wire_objects 를 먼저 부른다.
"""
import os
import re

_LENGTH_SUFFIX = re.compile(r'_?\d+(?:\.\d+)?m$', re.IGNORECASE)


def _source(runner, base_index):
    from xref_module.path_resolver import PathResolver
    idxlib = getattr(runner, 'idxlib', None)
    if idxlib is None or not hasattr(idxlib, 'get_path_by_index'):
        return None, '인덱스 라이브러리가 없음'
    relative = idxlib.get_path_by_index(base_index)
    path = PathResolver.library_object(relative)
    if path is None:
        return None, f'원본 메시 {relative or base_index} 를 찾을 수 없음'
    if not path.lower().endswith('.csv'):
        return None, f'원본 메시 {os.path.basename(path)} 가 CSV 가 아님 (늘릴 수 없음)'
    return path, ''


def _name(runner, key, length, base_index, taken):
    idxlib = getattr(runner, 'idxlib', None)
    stem = (idxlib.get_name(base_index) if idxlib is not None else None) or key
    stem = _LENGTH_SUFFIX.sub('', os.path.splitext(str(stem))[0]) or key
    name = f'{stem}_{length:g}m'
    while name in taken:
        name += '_'
    taken.add(name)
    return name


def prepare_wire_objects(runner):
    """생성 인덱스 전선의 오브젝트 {인덱스: (이름, 원본 경로, 비율)} 와 오류 목록.
    원본 메시를 쓸 수 없는 전선은 반올림 길이 라이브러리 전선으로 바꾼다 (runner.wire_data 수정)"""
    from core.wire.parametric_wire import replace, used
    objects, errors, taken, missing = {}, [], set(), set()
    for index, (key, length, base, base_index) in used(runner).items():
        path, problem = _source(runner, base_index)
        if path is None:
            missing.add(index)
            errors.append(f'소수 경간 전선 {key} {length:g}m: {problem} → {base:g}m 전선으로')
            continue
        objects[index] = (_name(runner, key, length, base_index, taken), path, length / base)
    if missing:
        replace(runner, missing)
    return objects, errors


def _read(path):
    for encoding in ('utf-8-sig', 'cp949'):
        try:
            with open(path, encoding=encoding) as f:
                return f.read().splitlines()
        except UnicodeDecodeError:
            continue
    with open(path, encoding='utf-8', errors='replace') as f:
        return f.read().splitlines()


def mesh_lines(source, factor, mesh_dir):
    """원본 CSV 메시 → 늘린 메시 줄 (텍스처 경로는 mesh_dir 기준)"""
    src_dir = os.path.dirname(os.path.abspath(source))
    out = [f';DeCATSBVE 소수 경간 전선 — {os.path.basename(source)} 를 선로방향 {factor:.6f} 배']
    for line in _read(source):
        cells = [c.strip() for c in line.split(',')]
        if cells and cells[0].lower() == 'loadtexture':
            paths = []
            for cell in cells[1:]:
                if not cell:
                    paths.append(cell)
                    continue
                target = os.path.join(src_dir, *cell.replace('\\', '/').split('/'))
                try:
                    paths.append(os.path.relpath(target, mesh_dir).replace('/', '\\'))
                except ValueError:                  # Windows: 다른 드라이브 → 절대 경로
                    paths.append(target)
            line = ', '.join([cells[0]] + paths)
        out.append(line)
    out.append(f'ScaleAll, 1, 1, {factor:.6f}')
    return out


def write_wire_parametric_files(runner, out_dir, objects, list_name='전선오브젝트.txt', mesh_dir=None):
    """prepare_wire_objects 의 오브젝트로 목록 + 메시 저장. 오브젝트가 없으면 None.
    반환 {'objects', 'list', 'mesh_dir'}"""
    if not objects:
        return None
    folder = runner.dataprocessor.get_wire_parametric()['object_dir'].rstrip('\\/')
    if mesh_dir is None:
        mesh_dir = os.path.join(out_dir, *folder.replace('\\', '/').split('/'))
    os.makedirs(mesh_dir, exist_ok=True)
    lines = [',;DeCATSBVE 소수 경간 전선 (라이브러리 메시를 선로방향으로 늘림)\n']
    lines += [f'.freeobj({index}) {folder}\\{name}.csv\n' for index, (name, _, _) in objects.items()]
    list_path = os.path.join(out_dir, list_name)
    with open(list_path, 'w', encoding='utf-8') as f:
        f.writelines(lines)
    for name, source, factor in objects.values():
        with open(os.path.join(mesh_dir, f'{name}.csv'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(mesh_lines(source, factor, mesh_dir)) + '\n')
    return {'objects': len(objects), 'list': list_path, 'mesh_dir': mesh_dir}
