"""350급 파라메트릭 오브젝트 목록·메시 저장 — 가동브래킷(core/parts/cantilever350_mesh.py)·H형강주(core/parts/mast350_mesh.py)

전주 CSV 는 브래킷·기둥을 생성 인덱스(bracket.parametric / mast.parametric index_start 부터)로 놓는다. 그 인덱스의
오브젝트 목록('.freeobj(N) <object_dir>\\이름.csv' — 노선 Structure 에 $Include)과 메시 파일을 만든다.
메시는 BVE Object 폴더 아래 object_dir 에 두면 목록 경로와 맞는다.
"""
import os


def _write(objects, settings, mesh_lines, title, out_dir, list_name, mesh_dir):
    folder = settings['object_dir'].rstrip('\\/')
    lines = [f',;DeCATSBVE {title}\n']
    lines += [f'.freeobj({index}) {folder}\\{name}.csv\n' for index, (name, _) in objects.items()]
    list_path = os.path.join(out_dir, list_name)
    with open(list_path, 'w', encoding='utf-8') as f:
        f.writelines(lines)
    if mesh_dir is None:
        mesh_dir = os.path.join(out_dir, *folder.replace('\\', '/').split('/'))
    os.makedirs(mesh_dir, exist_ok=True)
    for name, geometry in objects.values():
        with open(os.path.join(mesh_dir, f'{name}.csv'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(mesh_lines(geometry, settings, name)) + '\n')
    return {'objects': len(objects), 'list': list_path, 'mesh_dir': mesh_dir}


def write_bracket350_files(runner, out_dir, list_name='bracket350_objects.txt', mesh_dir=None):
    """가동브래킷 오브젝트 목록 + 메시. 파라메트릭 브래킷이 없으면 None.
    mesh_dir: 메시 저장 폴더 (기본: out_dir 아래 object_dir). 반환 {'objects', 'list', 'mesh_dir'}"""
    from core.parts.cantilever350_mesh import collect, mesh_lines
    objects = collect(runner)
    if not objects:
        return None
    return _write(objects, runner.dataprocessor.get_bracket_parametric(), mesh_lines,
                  '350급 가동브래킷 (계산 제원 파라메트릭 메시)', out_dir, list_name, mesh_dir)


def write_mast350_files(runner, out_dir, list_name='mast350_objects.txt', mesh_dir=None):
    """H형강주 오브젝트 목록 + 메시. 파라메트릭 전주가 없으면 None (반환 형식은 write_bracket350_files 와 같음)"""
    from core.parts.mast350_mesh import collect, mesh_lines
    objects = collect(runner)
    if not objects:
        return None
    return _write(objects, runner.dataprocessor.get_mast_parametric(), mesh_lines,
                  '350급 H형강주 (계산 길이 파라메트릭 메시)', out_dir, list_name, mesh_dir)
