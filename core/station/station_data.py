"""정거장구간 단면 데이터 — 빔 하나 이상과 기둥들로 여러 선로를 한 번에 지지하는 측점 하나

좌표 규칙
    x: 본선(레일 0) 진행방향 우측 + 오프셋 (m). 기둥·빔은 본선 기준 x 로 출력한다
       (분기 레일 위에 놓으면 BVE 가 그 레일 방향·기울기만큼 돌려 빔이 비틀린다 — docs/station_plan.md)
    rails: {BVE 레일 인덱스: x} — 그 측점에서 레일이 그려지는 선로 (본선 0 포함 가능)

BeamAssembler(navya099/test) 의 PoleInstall·Pole·Beam 을 tk 없이 다시 만든 것. 구성품에는 role·spec 을 기록한다.
"""
from dataclasses import dataclass, field
import uuid

from enums.component_role import ComponentRole


def new_portal_uid():
    return uuid.uuid4().hex


@dataclass
class StationColumn:
    """정거장 기둥"""
    x: float                       # 본선 기준 오프셋 (m)
    kind: str = '강관주'           # 강관주 / H형강주 / 조립철주
    spec: str = 'P12'              # P12, H250x250, L75x300x400 …
    length: float = 9.0            # 기둥 길이 (m)
    position: str = 'outer'        # outer(최외곽) / middle(중간 기둥)
    on_platform: bool = False      # 승강장 위 기둥 = 홈겸용주 (기초 없음, VE 14 — core/station/platform.py)
    fpw: int = 0                   # 350급 포탈빔 기둥 보호선 지지크램프 쪽 (−1 왼쪽 바깥, +1 오른쪽 바깥, 0 없음)
    index: int | None = None       # BVE 오브젝트 인덱스 (출력 단계에서 정함)
    name: str | None = None
    role: ComponentRole = ComponentRole.MAST


@dataclass
class StationBeam:
    """두 기둥 사이 빔"""
    start: int                     # 시작 기둥 번호 (StationPortal.columns 순서, 왼쪽)
    end: int                       # 끝 기둥 번호 (오른쪽)
    type: str                      # 트러스빔 / 트러스라멘빔
    length: float                  # 기둥 중심 간 거리 (m) — 이 길이로 메시를 만든다
    x: float                       # 시작 기둥 x (빔 오브젝트 원점)
    rails: list[int] = field(default_factory=list)   # 이 빔이 지지하는 레일
    index: int | None = None
    name: str | None = None
    role: ComponentRole = ComponentRole.BEAM

    @property
    def spec(self):
        return self.type


@dataclass
class StationPortal:
    """정거장 단면 (빔 + 기둥) 하나"""
    pos: float
    rails: dict[int, float]                          # {레일 인덱스: x}
    columns: list[StationColumn] = field(default_factory=list)
    beams: list[StationBeam] = field(default_factory=list)
    post_number: str = ''
    problems: list[str] = field(default_factory=list)   # 구성하면서 생긴 경고 (빔 상한 초과 등)
    merged: dict[int, list[int]] = field(default_factory=dict)   # 같은 위치라 합친 레일 {대표: [합친 레일]}
    # 빔 없이 기둥에 바로 다는 선로 {레일: 기둥 번호} — 포탈빔 최소 SPAN 보다 짧은 한 선로 빔을 뺀 것
    # (portal.drop_short_beams, 호남고속 공주 44035m)
    lone: dict[int, int] = field(default_factory=dict)
    uid: str = field(default_factory=new_portal_uid)

    @property
    def width(self):
        """최외곽 기둥 사이 거리"""
        return self.columns[-1].x - self.columns[0].x if self.columns else 0.0
