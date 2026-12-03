from dataclasses import dataclass


@dataclass
class MastAccessory:
    """전주용 부속 악세서리(밴드, 표지류 등)"""
    name: str
    index: int
    offset: tuple[float, float] = (0, 0)
    rotation: float = 0.0
    role: str = ''          # 역할 (enums.component_role.ComponentRole)
    spec: str = ''          # 형식·위치 등 세부 (I/O, L/R, P10 …)
    attach: str = ''        # 따라가는 브래킷 포트 ('hinge_upper'·'hinge_lower', core/parts/bands.py). '' = 위치 고정 (수동 편집·구버전)