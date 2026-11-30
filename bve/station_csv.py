"""정거장 단면(기둥·빔) BVE CSV — 본선(레일 0) 기준 x 로 놓는다

기둥·빔은 길이마다 오브젝트가 다르다 (빔 길이 = 실제 기둥 간 거리). 이름은 BeamAssembler 규칙:
    기둥 '강관주-P12-9m', 빔 '트러스빔-15.8m'
인덱스 라이브러리에 같은 이름이 있으면 그 인덱스, 없으면 데이터셋 station.custom_index_start 부터 차례로 붙이고
오브젝트 목록('.freeobj(N) <custom_object_dir>\\이름.csv')을 함께 만든다. 메시 파일 생성은 별도 단계.
"""
import os


def _fmt(value):
    value = round(float(value), 3)
    return f'{value:g}'


def column_name(column):
    return f'{column.kind}-{column.spec}-{_fmt(column.length)}m'


def beam_name(beam):
    return f'{beam.type}-{_fmt(beam.length)}m'


class StationCSV:
    def __init__(self, portals, settings, idxlib=None):
        self.portals = portals
        self.settings = settings
        self.idxlib = idxlib
        self.custom = {}          # 이름 → 인덱스 (라이브러리에 없어 새로 붙인 것)
        self.errors = []

    def index_of(self, name):
        if self.idxlib is not None:
            try:
                index = self.idxlib.get_index(name)
            except Exception:  # noqa: BLE001 - 라이브러리 형식과 무관하게 없는 것으로
                index = None
            if index is not None:
                return int(index)
        if name not in self.custom:
            self.custom[name] = self.settings['custom_index_start'] + len(self.custom)
        return self.custom[name]

    def create_csv(self):
        lines = [',;정거장 단면 (기둥·빔) — DeCATSBVE\n']
        for portal in self.portals:
            lines.append(f',;{portal.post_number} {portal.pos}m 레일 {",".join(str(k) for k in portal.rails)}\n')
            for column in portal.columns:
                name = column_name(column)
                column.name, column.index = name, self.index_of(name)
                lines.append(f'{portal.pos},.freeobj 0;{column.index};{_fmt(column.x)};0;0;,;{name}\n')
            for beam in portal.beams:
                name = beam_name(beam)
                beam.name, beam.index = name, self.index_of(name)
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


def write_station_files(runner, out_dir, names=('station.txt', 'station_objects.txt')):
    """정거장 단면 CSV 와 새 인덱스 오브젝트 목록. 정거장이 없으면 None"""
    portals = getattr(runner, 'station_portals', None)
    if not portals:
        return None
    csv = StationCSV(portals, runner.dataprocessor.get_station_settings(), runner.idxlib)
    with open(os.path.join(out_dir, names[0]), 'w', encoding='utf-8') as f:
        f.writelines(csv.create_csv())
    with open(os.path.join(out_dir, names[1]), 'w', encoding='utf-8') as f:
        f.writelines(csv.create_object_list())
    return {'portals': len(portals), 'columns': sum(len(p.columns) for p in portals),
            'beams': sum(len(p.beams) for p in portals), 'new_objects': len(csv.custom), 'problems': csv.errors}
