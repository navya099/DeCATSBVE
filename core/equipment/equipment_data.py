from dataclasses import dataclass


@dataclass
class EquipmentDATA:
    name: str
    index: int
    offset: tuple[float, float] = (0, 0)
    rotation: float = 0.0
    type:  str = ''
    role: str = ''          # 역할 (enums.component_role.ComponentRole)
    spec: str = ''          # 형식·위치 등 세부 (I/O, L/R, P10 …)
    attach: str = ''        # 따라가는 브래킷 포트 (정거장 기둥 밴드, core/parts/bands.py). '' = 위치 고정
    mesh: tuple = ()        # 파라메트릭 메시 제원 (350급 정거장 전주대용물 — core/station/portal_beam.frame_geometry)
    dpos: float = 0.0       # 전주 측점에서 선로 방향으로 떨어진 거리 (m) — 교량 지선 끝 기초 (core/parts/guy_foundation.py)