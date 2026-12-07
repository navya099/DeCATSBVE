"""부품 카탈로그 — 오브젝트 이름별 종류·출처·포트 (docs/port_assembly.md 4절, 코어, GUI 없이 동작)

config/parts.json (저장소) 위에 사용자 파일 ~/.decatsbve/parts.json 을 덧씌운다 (환경변수 DECATSBVE_PARTS 로 위치 변경).
키는 오브젝트 파일 이름(확장자 없이, idxlib.get_name 과 같음). '*'·'?' 가 든 키는 패턴 (정확한 이름이 먼저).
이름은 대소문자를 가리지 않는다 (BVE·Windows 파일 이름 — 프리오브젝트 목록의 CAKO250-OPG3.0-AJ-I = CaKo250-OpG3.0-AJ-I).

항목: {"kind": 종류, "source": 원도 코드 | "manual", "origin": "rail"|"local"|"mixed",
       "ports": {이름: [x, y, z]}, "segments": {이름: [[x1, y1, z1], [x2, y2, z2]]}, "dims": {...}, "family": 계열, "checked": bool}
구간 포트(segments): 상대 부품이 그 선분 위 어디든 붙을 수 있는 접점 (예: 브래킷 수평 지지관 — 곡선당김금구 클램프를
밀어 편위를 맞춘다, docs/port_assembly.md 3절).
포트 좌표는 오브젝트 파일 좌표 (x 선로 직각, y 높이, z 선로 방향, m). 카탈로그에 없는 부품은 None → 지금 방식.
"""
import fnmatch
import json
import os
from dataclasses import dataclass, field

REPO_CATALOG = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                            'config', 'parts.json')


def user_catalog_path():
    return os.environ.get('DECATSBVE_PARTS') or os.path.join(os.path.expanduser('~'), '.decatsbve', 'parts.json')


@dataclass
class PartSpec:
    name: str
    kind: str
    source: str = 'manual'
    origin: str = 'local'
    ports: dict = field(default_factory=dict)
    segments: dict = field(default_factory=dict)
    dims: dict = field(default_factory=dict)
    family: str = ''
    checked: bool = False
    note: str = ''

    @classmethod
    def from_entry(cls, name, value):
        fields = {k: v for k, v in value.items() if k in cls.__dataclass_fields__}
        if '_note' in value:
            fields['note'] = value['_note']
        return cls(name=name, **fields)

    def port(self, name):
        """포트 좌표 (x, y, z). 없으면 KeyError"""
        value = self.ports[name]
        x, y, *rest = value
        return float(x), float(y), float(rest[0]) if rest else 0.0

    def has(self, name):
        return name in self.ports

    def segment(self, name):
        """구간 포트 ((x1, y1, z1), (x2, y2, z2)). 없으면 None"""
        value = self.segments.get(name)
        if not value:
            return None
        return tuple(tuple(float(c) for c in (list(p) + [0.0])[:3]) for p in value[:2])


class PartCatalog:
    def __init__(self, entries=None):
        self.exact, self.patterns = {}, []
        for key, value in (entries or {}).items():
            if key.startswith('_'):
                continue           # "_comment" 등
            spec = PartSpec.from_entry(key, value)
            if any(c in key for c in '*?['):
                self.patterns.append((key.casefold(), spec))
            else:
                self.exact[key.casefold()] = spec

    def get(self, name):
        """오브젝트 이름 → PartSpec (없으면 None)"""
        if not name:
            return None
        name = str(name).casefold()
        if name in self.exact:
            return self.exact[name]
        for key, spec in self.patterns:
            if fnmatch.fnmatchcase(name, key):
                return spec
        return None

    def __len__(self):
        return len(self.exact) + len(self.patterns)


def _read(path):
    if not path or not os.path.isfile(path):
        return {}
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f'부품 카탈로그는 이름 → 항목 사전이어야 합니다: {path}')
    return data


_CACHE = {}


def load_catalog(repo_path=REPO_CATALOG, user_path=None, refresh=False):
    """저장소 카탈로그 + 사용자 덧씌움 (같은 이름은 사용자 항목). 파일 수정 시각으로 캐시"""
    user_path = user_path or user_catalog_path()
    stamp = tuple(os.path.getmtime(p) if os.path.isfile(p) else None for p in (repo_path, user_path))
    key = (repo_path, user_path)
    if not refresh and key in _CACHE and _CACHE[key][0] == stamp:
        return _CACHE[key][1]
    entries = {**_read(repo_path), **_read(user_path)}
    catalog = PartCatalog(entries)
    _CACHE[key] = (stamp, catalog)
    return catalog
