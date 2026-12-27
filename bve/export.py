"""BVE CSV 저장 — 트랙별 전주·전선, 정거장 묶음, 파라메트릭 오브젝트까지 한 폴더에 (GUI 없음)"""
import os

from bve.bracket350_files import write_bracket350_files, write_mast350_files
from bve.bvecsv import BVECSV
from bve.index_conflicts import find_conflicts, route_folder
from bve.missing_objects import find_missing, object_folder
from bve.station_csv import write_station_bundles
from bve.wire_parametric_files import prepare_wire_objects, write_wire_parametric_files
from core.tracks import csv_file_names, rail_index, track_keys, track_label
from file_io.filemanager import write_to_file
from xref_module.path_resolver import PathResolver


def export_csv(runner, folder):
    """runner 를 folder 에 BVE CSV 로 저장. 반환: 출력에서 빠진 항목, 노선에서 이미 쓰는 번호, 노선에 없는 오브젝트 (실행·재계산 오류는 runner.processing_errors()).
    파일을 쓰지 못하면 OSError. 메시는 BVE Object 폴더(사용자 설정)가 있으면 그 아래에 바로, 없으면 저장 폴더 아래"""
    has_object_root = bool(PathResolver.object_root()) and os.path.isdir(PathResolver.object_root())
    dp = runner.dataprocessor

    def mesh_dir(relative):
        return PathResolver.object_path(relative()) if has_object_root else None
    errors = []
    # 소수 경간 파라메트릭 전선: 전선 CSV 보다 먼저 (원본 메시가 없으면 반올림 길이 전선으로 바꿈)
    wire_objects, wire_object_errors = prepare_wire_objects(runner)
    errors += wire_object_errors
    # 정거장마다 '정거장명.txt' 하나 (단면 기둥·빔 + 그 정거장 다선 선로 전주·전선 — bve/station_csv)
    station = write_station_bundles(runner, folder, '정거장오브젝트.txt',
                                    mesh_dir(lambda: dp.get_station_settings()['custom_object_dir']))
    in_stations = station['tracks'] if station else set()
    outputs, object_lists = [], []            # 저장한 구문 파일, [(오브젝트 목록, 시작 번호 데이터셋 키, 시작 번호)]
    if station:
        outputs += [os.path.join(folder, name) for name in station['files']]
        object_lists.append((os.path.join(folder, '정거장오브젝트.txt'), 'station.custom_index_start',
                             dp.get_station_settings()['custom_index_start']))
    if station:
        errors += station['problems'] + station['mesh_problems']
        runner.log(f"정거장·터널 갱구 빔 {len(station['files'])}개 파일 → {', '.join(station['files'])}")
        if station['meshes']:
            runner.log(f"정거장 오브젝트 {station['meshes']}개 → {station['mesh_dir']}")
    # 나머지 트랙(본선 전주.txt·전차선.txt, 상선 상선전주.txt…)은 트랙마다 전주·전선 CSV
    for track in track_keys(runner):
        if track in in_stations:
            continue
        saver = BVECSV(runner.poledata[track], runner.wire_data[track], track_index=rail_index(runner, track))
        pole_name, wire_name = csv_file_names(track)
        write_to_file(os.path.join(folder, pole_name), saver.create_pole_csv())
        write_to_file(os.path.join(folder, wire_name), saver.create_wire_csv())
        outputs += [os.path.join(folder, pole_name), os.path.join(folder, wire_name)]
        prefix = '' if track == 'main' else f'[{track_label(track)}] '
        errors += [f'{prefix}{e}' for e in saver.errors]
    # 350급 파라메트릭 브래킷 (계산 제원 메시) 목록·메시 — 정거장과 같은 규칙으로 Object 폴더
    for write, settings, list_name, what, key in (
            (write_bracket350_files, dp.get_bracket_parametric, '가동브래킷오브젝트.txt', '가동브래킷',
             'bracket.parametric.index_start'),
            (write_mast350_files, dp.get_mast_parametric, '전주오브젝트.txt', 'H형강주',
             'mast.parametric.index_start')):
        written = write(runner, folder, list_name, mesh_dir(lambda: settings()['object_dir']))
        if written:
            object_lists.append((written['list'], key, settings()['index_start']))
            runner.log(f"350급 {what} 오브젝트 {written['objects']}개 → {written['mesh_dir']}")
    written = write_wire_parametric_files(runner, folder, wire_objects, '전선오브젝트.txt',
                                          mesh_dir(lambda: dp.get_wire_parametric()['object_dir']))
    if written:
        object_lists.append((written['list'], 'wire.parametric.index_start',
                             dp.get_wire_parametric()['index_start']))
        runner.log(f"소수 경간 전선 오브젝트 {written['objects']}개 → {written['mesh_dir']}")
    errors += _route_check(runner, folder, object_lists, outputs)
    runner.log("txt 저장 성공!")
    return errors


def _route_check(runner, folder, object_lists, outputs):
    """노선 폴더(…/Route/<노선>)를 저장 폴더·입력 파일 경로에서 찾아 번호 겹침과 빠진 오브젝트 확인.
    노선 폴더를 모르면 번호 겹침만 저장 폴더에서 (하위 폴더 제외)"""
    root = route_folder(folder, *(getattr(runner, name, None) for name in (
        'alignment_file_path', 'coord_file_path', 'structure_file_path')))
    messages = []
    if object_lists:
        runner.log(f'오브젝트 번호 겹침 확인: {root or folder}' + ('' if root else ' (노선 폴더를 몰라 저장 폴더만)'))
        messages += find_conflicts(object_lists, outputs, root or folder, recursive=root is not None)
    if root is None:
        runner.log('빠진 오브젝트는 확인하지 않음: 노선 폴더(Railway\\Route\\<노선>)를 모릅니다. 그 안에 저장하면 확인합니다')
        return messages
    objects = object_folder(root, PathResolver.object_root())
    missing = find_missing([path for path, _, _ in object_lists], outputs, root, objects,
                           getattr(runner, 'idxlib', None))
    if missing is None:
        runner.log(f'빠진 오브젝트는 확인하지 않음: {root} 에서 오브젝트 정의(.freeobj(번호) 경로)를 찾지 못했습니다')
        return messages
    runner.log(f'빠진 오브젝트 확인: {root}' + (f', Object 폴더 {objects}' if objects else
                                       ' (Object 폴더를 몰라 등록만 확인 — BVE Object 폴더를 지정하세요)'))
    return messages + missing
