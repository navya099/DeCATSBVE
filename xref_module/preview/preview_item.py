from dataclasses import dataclass

from xref_module.objmodel.transform import Transform
from xref_module.preview.category import PreviewCategory


@dataclass
class PreviewItem:
    path: str
    transform: Transform
    category: PreviewCategory
    lines: list[str] | None = None   # 파일 대신 메모리의 BVE CSV 오브젝트 (임시 표시용)

