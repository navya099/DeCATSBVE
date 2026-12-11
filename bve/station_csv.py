"""정거장 단면(기둥·빔) BVE CSV — 본선(레일 0) 기준 x 로 놓는다

기둥·빔은 길이마다 오브젝트가 다르다 (빔 길이 = 실제 기둥 간 거리). 이름은 BeamAssembler 규칙:
    기둥 '강관주-P12-9m', 빔 '트러스빔-15.8m'
인덱스 라이브러리에 같은 이름이 있으면 그 인덱스, 없으면 데이터셋 station.custom_index_start 부터 차례로 붙이고
오브젝트 목록('.freeobj(N) <custom_object_dir>\\이름.csv')을 함께 만든다.
새 인덱스 오브젝트는 메시(core/station/mesh.py)를 만들어 mesh_dir 에 저장하고, 쓰는 텍스처를 라이브러리에서 복사한다.
"""
import os


def _fmt(value):
    value = round(float(value), 3)
    return f'{value:g}'


def column_name(column):
    fpw = getattr(column, 'fpw', 0)          # 350급 포탈빔 바깥 기둥 보호선 크램프 (왼쪽 L / 오른쪽 R)
    return f'{column.kind}-{column.spec}-{_fmt(column.length)}m' + (f'-FPW{"L" if fpw < 0 else "R"}' if fpw else '')


def beam_name(beam):
    return f'{beam.type}-{_fmt(beam.length)}m'


class StationCSV:
    def __init__(self, portals, settings, idxlib=None):
        self.portals = portals
        self.settings = settings
        self.idxlib = idxlib
        self.custom = {}          # 이름 → 인덱스 (라이브러리에 없어 새로 붙인 것)
        self.custom_objects = {}  # 이름 → StationColumn / StationBeam (메시 생성용)
        self.errors = []

    def index_of(self, name, obj=None):
        if self.idxlib is not None:
            try:
                index = self.idxlib.get_index(name)
            except Exception:  # noqa: BLE001 - 라이브러리 형식과 무관하게 없는 것으로
                index = None
            if index is not None:
                return int(index)
        if name not in self.custom:
            self.custom[name] = self.settings['custom_index_start'] + len(self.custom)
            self.custom_objects[name] = obj
        return self.custom[name]

    def create_csv(self):
        lines = [',;정거장 단면 (기둥·빔) — DeCATSBVE\n']
        for portal in self.portals:
            lines += self.portal_lines(portal)
        return lines

    def portal_lines(self, portal):
        """단면 하나의 기둥·빔 구문 (인덱스는 이 StationCSV 안에서 이름마다 하나)"""
        lines = [f',;{portal.post_number} {portal.pos}m 레일 {",".join(str(k) for k in portal.rails)}\n']
        for column in portal.columns:
            name = column_name(column)
            column.name, column.index = name, self.index_of(name, column)
            note = ' 홈겸용주' if getattr(column, 'on_platform', False) else ''
            lines.append(f'{portal.pos},.freeobj 0;{column.index};{_fmt(column.x)};0;0;,;{name}{note}\n')
        for beam in portal.beams:
            name = beam_name(beam)
            beam.name, beam.index = name, self.index_of(name, beam)
            lines.append(f'{portal.pos},.freeobj 0;{beam.index};{_fmt(beam.x)};0;0;,;{name}\n')
        for problem in portal.problems:
            self.errors.append(problem)
        return lines

    def create_object_list(self):
        """새로 붙인 인덱스의 오브젝트 목록 (노선 Structure 에 $Include 할 것)"""
        folder = self.settings['custom_object_dir'].rstrip('\\/')
        lines = [',;DeCATSBVE 정거장 오브젝트 (길이별 기둥·빔)\n']
        for name, index in sorted(self.custom.items(), key=lambda kv: kv[1]):
            lines.append(f'.freeobj({index}) {folder}\\{name}.csv\n')
        return lines


    def write_meshes(self, mesh_dir):
        """새 인덱스 오브젝트의 메시 파일 + 텍스처. 반환: (만든 파일, 문제 목록)"""
        from core.station.mesh import beam_mesh, column_mesh
        from core.station.station_data import StationBeam
        os.makedirs(mesh_dir, exist_ok=True)
        written, problems, textures = [], [], set()
        by_problem = {}                      # 같은 문제(템플릿 없음 등)는 한 줄로
        for name, obj in self.custom_objects.items():
            result = beam_mesh(obj, self.settings) if isinstance(obj, StationBeam) else column_mesh(obj, self.settings)
            for message in result.problems:
                by_problem.setdefault(message, []).append(name)
            if result.lines is None:
                continue
            path = os.path.join(mesh_dir, f'{name}.csv')
            with open(path, 'w', encoding='utf-8') as f:
                f.write('\n'.join(result.lines) + '\n')
            written.append(path)
            textures.update(result.textures)
        for message, names in by_problem.items():
            shown = ', '.join(names[:3]) + (f' 외 {len(names) - 3}개' if len(names) > 3 else '')
            problems.append(f'{message} ({shown})')
        for texture in sorted(textures):
            source = find_texture(texture)
            if source is None:
                problems.append(f'텍스처 {texture} 를 찾지 못함 (BVE Object 폴더·저장소 assets/preview) — {mesh_dir} 에 넣어 주세요')
            elif not os.path.exists(os.path.join(mesh_dir, texture)):
                import shutil
                shutil.copyfile(source, os.path.join(mesh_dir, texture))
        return written, problems


_TEXTURES = {}


def find_texture(name):
    """텍스처 파일: 정거장 템플릿 폴더 → BVE Object 폴더의 전철전력 라이브러리 → 저장소 assets/preview
    (이름, 대소문자 무시)"""
    from core.station.mesh import TEMPLATE_DIR
    from xref_module.path_resolver import PathResolver
    key = name.lower()
    for root in (TEMPLATE_DIR, PathResolver.library_root(), PathResolver.BUNDLED_LIBRARY):
        if root not in _TEXTURES:
            found = {}
            if os.path.isdir(root):
                for folder, _, files in os.walk(root):
                    for f in files:
                        found.setdefault(f.lower(), os.path.join(folder, f))
            _TEXTURES[root] = found
        if key in _TEXTURES[root]:
            return _TEXTURES[root][key]
    return None


def write_station_files(runner, out_dir, names=('station.txt', 'station_objects.txt'), mesh_dir=None):
    """정거장 단면 CSV, 새 인덱스 오브젝트 목록, 그 오브젝트 메시. 정거장이 없으면 None.
    mesh_dir: 메시 저장 폴더 (기본: out_dir 아래 custom_object_dir — BVE Object 폴더에 그대로 복사하면 목록 경로와 맞음)"""
    portals = getattr(runner, 'station_portals', None)
    if not portals:
        return None
    csv = StationCSV(portals, runner.dataprocessor.get_station_settings(), runner.idxlib)
    with open(os.path.join(out_dir, names[0]), 'w', encoding='utf-8') as f:
        f.writelines(csv.create_csv())
    with open(os.path.join(out_dir, names[1]), 'w', encoding='utf-8') as f:
        f.writelines(csv.create_object_list())
    settings = csv.settings
    if mesh_dir is None:
        mesh_dir = os.path.join(out_dir, *settings['custom_object_dir'].replace('\\', '/').split('/'))
    meshes, mesh_problems = csv.write_meshes(mesh_dir) if csv.custom else ([], [])
    return {'portals': len(portals), 'columns': sum(len(p.columns) for p in portals),
            'beams': sum(len(p.beams) for p in portals), 'new_objects': len(csv.custom), 'problems': csv.errors,
            'mesh_dir': mesh_dir, 'meshes': len(meshes), 'mesh_problems': mesh_problems}


def _nearest_range(pos, bounds):
    """측점이 들어가는(없으면 가장 가까운) 정거장 범위 번호"""
    return min(range(len(bounds)), key=lambda i: max(bounds[i][0] - pos, pos - bounds[i][1], 0.0))


def station_bundles(runner):
    """정거장마다 한 파일로 묶을 내용: [(파일 이름, 범위, 단면 목록, {트랙: (전주, 전선)})].
    다선 선로(railN)의 전주·전선은 측점이 들어가는(없으면 가장 가까운) 정거장으로 나눈다 — 같은 레일 번호를 여러
    정거장이 쓸 수 있다. 본선·상선은 노선 전체 파일 그대로.
    터널 갱구 빔(core/station/tunnel_portal.py) 단면은 정거장과 따로 마지막에 '터널갱구' 묶음 하나 (범위 = TunnelGroup).
    정거장 범위도 터널 갱구 빔도 없으면 []"""
    from core.station.station_edit import station_ranges
    from core.station.station_names import load_station_names, names_path_for, station_file_names
    from core.station.tunnel_portal import TUNNEL_BUNDLE, TunnelGroup, tunnel_beam_positions
    from core.tracks import parse_rail_track, track_keys
    ranges = sorted(station_ranges(runner), key=lambda r: r.bounds[0])
    tunnel = tunnel_beam_positions(runner)
    all_portals = getattr(runner, 'station_portals', None) or []
    tunnel_portals = [p for p in all_portals if p.pos in tunnel]
    extra = [(TUNNEL_BUNDLE, TunnelGroup(sorted(p.pos for p in tunnel_portals)), tunnel_portals, {})] \
        if tunnel_portals else []
    if not ranges:
        return extra
    bounds = [r.bounds for r in ranges]
    names = station_file_names(ranges, load_station_names(names_path_for(getattr(runner, 'rail_info_file_path', None))))
    portals = [[] for _ in ranges]
    for portal in all_portals:
        if portal.pos not in tunnel:
            portals[_nearest_range(portal.pos, bounds)].append(portal)
    tracks = [{} for _ in ranges]
    for track in track_keys(runner):
        if parse_rail_track(track) is None:
            continue
        poles = runner.poledata.get(track) or []
        owner = {p.pos: _nearest_range(p.pos, bounds) for p in poles}
        for i in range(len(ranges)):
            mine = [p for p in poles if owner[p.pos] == i]
            if mine:
                wires = [w for w in runner.wire_data.get(track) or [] if owner.get(w.pos, _nearest_range(w.pos, bounds)) == i]
                tracks[i][track] = (mine, wires)
    return [(names[i], ranges[i], portals[i], tracks[i]) for i in range(len(ranges))] + extra


def bundle_label(name, rng=None):
    """묶음 표시 이름 (물량표 트랙 칸·도면 제목): '정거장 <이름>' / 터널 갱구 빔은 '터널 갱구 빔'"""
    if getattr(rng, 'kind', '') == 'tunnel':
        return '터널 갱구 빔'
    return f'정거장 {name}' if name else '정거장'


def write_station_bundles(runner, out_dir, object_list_name='정거장오브젝트.txt', mesh_dir=None):
    """정거장마다 '정거장명.txt' 하나 — 단면(기둥·빔) + 그 정거장 다선 선로의 전주·전선 구문.
    새 인덱스 오브젝트 목록(object_list_name)과 메시는 정거장 전체에 하나. 정거장 범위가 없으면 None.
    반환: {'files': [파일 이름], 'tracks': {다선 선로 트랙}, 'problems', 'mesh_dir', 'meshes', 'mesh_problems', ...}
    (openBVE 는 구문을 측점 순으로 정렬해 읽으므로 블록마다 측점이 처음부터 다시 시작해도 된다)"""
    import contextlib
    import io
    from bve.bvecsv import BVECSV
    from core.tracks import rail_index, track_label
    bundles = station_bundles(runner)
    if not bundles:
        return None
    csv = StationCSV([p for _, _, portals, _ in bundles for p in portals],
                     runner.dataprocessor.get_station_settings(), runner.idxlib)
    files, handled, problems = [], set(), []
    for name, rng, portals, tracks in bundles:
        start, end = rng.bounds
        lines = [f',;{bundle_label(name, rng)} ({start:g}~{end:g}m) — DeCATSBVE\n']
        if portals:
            lines.append(',;===== 정거장 단면 (기둥·빔) =====\n')
            for portal in portals:
                lines += csv.portal_lines(portal)
        for track in sorted(tracks, key=lambda t: rail_index(runner, t)):
            poles, wires = tracks[track]
            saver = BVECSV(poles, wires, track_index=rail_index(runner, track))
            with contextlib.redirect_stdout(io.StringIO()):
                pole_lines, wire_lines = saver.create_pole_csv(), saver.create_wire_csv()
            label = track_label(track)
            lines.append(f',;===== {label} 전주 =====\n')
            lines += pole_lines
            lines.append(f',;===== {label} 전차선 =====\n')
            lines += wire_lines
            problems += [f'[{name} {label}] {e}' for e in saver.errors]
            handled.add(track)
        file_name = f'{name}.txt'
        with open(os.path.join(out_dir, file_name), 'w', encoding='utf-8') as f:
            f.writelines(lines)
        files.append(file_name)
    with open(os.path.join(out_dir, object_list_name), 'w', encoding='utf-8') as f:
        f.writelines(csv.create_object_list())
    problems = [f'[정거장] {e}' for e in csv.errors] + problems
    settings = csv.settings
    if mesh_dir is None:
        mesh_dir = os.path.join(out_dir, *settings['custom_object_dir'].replace('\\', '/').split('/'))
    meshes, mesh_problems = csv.write_meshes(mesh_dir) if csv.custom else ([], [])
    return {'files': files, 'tracks': handled, 'portals': len(csv.portals), 'new_objects': len(csv.custom),
            'problems': problems, 'mesh_dir': mesh_dir, 'meshes': len(meshes),
            'mesh_problems': [f'[정거장] {e}' for e in mesh_problems]}
