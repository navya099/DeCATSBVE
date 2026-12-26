"""BVE CSV 저장 — 트랙별 전주·전선, 정거장 묶음, 파라메트릭 오브젝트까지 한 폴더에 (GUI 없음)"""
import os

from bve.bracket350_files import write_bracket350_files, write_mast350_files
from bve.bvecsv import BVECSV
from bve.station_csv import write_station_bundles
from bve.wire_parametric_files import prepare_wire_objects, write_wire_parametric_files
from core.tracks import csv_file_names, rail_index, track_keys, track_label
from file_io.filemanager import write_to_file
from xref_module.path_resolver import PathResolver


def export_csv(runner, folder):
    """runner 를 folder 에 BVE CSV 로 저장. 반환: 출력에서 빠진 항목 (실행·재계산 오류는 runner.processing_errors()).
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
        prefix = '' if track == 'main' else f'[{track_label(track)}] '
        errors += [f'{prefix}{e}' for e in saver.errors]
    # 350급 파라메트릭 브래킷 (계산 제원 메시) 목록·메시 — 정거장과 같은 규칙으로 Object 폴더
    for write, settings, list_name, what in (
            (write_bracket350_files, dp.get_bracket_parametric, '가동브래킷오브젝트.txt', '가동브래킷'),
            (write_mast350_files, dp.get_mast_parametric, '전주오브젝트.txt', 'H형강주')):
        written = write(runner, folder, list_name, mesh_dir(lambda: settings()['object_dir']))
        if written:
            runner.log(f"350급 {what} 오브젝트 {written['objects']}개 → {written['mesh_dir']}")
    written = write_wire_parametric_files(runner, folder, wire_objects, '전선오브젝트.txt',
                                          mesh_dir(lambda: dp.get_wire_parametric()['object_dir']))
    if written:
        runner.log(f"소수 경간 전선 오브젝트 {written['objects']}개 → {written['mesh_dir']}")
    runner.log("txt 저장 성공!")
    return errors
