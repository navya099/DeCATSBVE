from dataclasses import dataclass

from core.mast.base.mast_base import MastBase
from core.mast.mast_accessory.mast_accessory import MastAccessory


@dataclass
class Mast:
    name: str
    index: int
    offset: tuple[float, float]
    rotation: float = 0.0
    base: MastBase | None = None
    accessories: list[MastAccessory] = None
    role: str = ''          # 역할 (enums.component_role.ComponentRole)
    spec: str = ''          # 형식·위치 등 세부 (I/O, L/R, P10 …)
    # 350급 파라메트릭 H형강주 (core/parts/mast350_mesh.py): 메시 제원과 원래 라이브러리 인덱스(카탈로그 기둥 이름)
    mesh: tuple = ()
    library_index: int | None = None
