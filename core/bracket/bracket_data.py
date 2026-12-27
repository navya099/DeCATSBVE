from dataclasses import dataclass, field

from core.bracket.fitting_data import FittingDATA


@dataclass
class BracketDATA:
    bracket_type: str
    index: int
    offset: tuple[float, float] = (0, 0)
    rotation: float = 0.0
    bracket_name: str = ""
    stagger: float = 0.0
    fittings: list[FittingDATA] = field(default_factory=list)
    on_twin: bool = False   # 복주: 두 번째 전주(PoleDATA.twin)에 달린 브래킷
    role: str = ''          # 역할 (enums.component_role.ComponentRole)
    spec: str = ''          # 형식·위치 등 세부 (I/O, L/R, P10 …)
    # 측점 보정 (m): 한 지지점에 같은 방향 브래킷 둘을 평행틀로 나눠 달 때 (core/station/bracket_frames.py).
    # 0 이면 전주 측점 (구버전 .dat 는 속성이 없을 수 있어 getattr 로 읽는다)
    dpos: float = 0.0
    # 사용자가 위치(offset)를 정한 브래킷 — 포트 조립(core/parts/brackets.py)이 옮기지 않는다. 구버전 .dat 은 False
    fixed: bool = False    # 350급 파라메트릭 브래킷의 파이프 ((이름, x0, y0, x1, y1), …) — 하부 고리 기준 (core/parts/cantilever350_mesh.py),
    # 지지금구 두 줄 (core/parts/mount350.py) 포함.
    # 비어 있으면 라이브러리 오브젝트. 구버전 .dat 은 속성이 없을 수 있어 getattr 로 읽는다
    mesh: tuple = ()
