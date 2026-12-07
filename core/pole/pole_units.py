"""실제로 선 전주 단위 — 복주 에어조인트는 지지점(PoleDATA) 1개에 전주 2개

화면(테이블·배치도)과 CSV 주석에서 복주 전주를 앞/뒤로 따로 다루기 위한 보조 함수 (GUI 없이 동작).
    단주:  1-39D            측점 = pos
    복주:  1-39D-F (앞 전주) 측점 = pos − 간격/2
           1-39D-B (뒤 전주) 측점 = pos + 간격/2
편집 데이터(PoleDATA)는 그대로 지지점 하나이고, which 로 앞(0)/뒤(1) 전주를 구분한다.
"""
from dataclasses import dataclass

FRONT, REAR = 0, 1
SUFFIX = {FRONT: 'F', REAR: 'B'}
SIDE_TEXT = {FRONT: '앞 전주', REAR: '뒤 전주'}


@dataclass(frozen=True)
class PoleUnit:
    pole: object             # PoleDATA
    which: int | None        # None = 단주, FRONT/REAR = 복주 앞/뒤 전주

    @property
    def label(self):
        return unit_label(self.pole, self.which)

    @property
    def station(self):
        front, rear = self.pole.station_offsets
        offset = rear if self.which == REAR else front
        return _clean(self.pole.pos + offset)

    def coord(self, alignment):
        """평면 좌표 (지지점이면 PoleDATA.coord, 복주 전주면 자기 측점의 게이지 위치)"""
        if self.which is None:
            return tuple(self.pole.coord)
        from core.alignment.alignment import as_alignment
        return tuple(as_alignment(alignment).offset_point(self.station, self.pole.gauge))

    @property
    def key(self):
        """테이블 행 식별자"""
        return f'{self.pole.uid}|{"" if self.which is None else self.which}'


def _clean(value):
    value = round(float(value), 6)
    return int(value) if value.is_integer() else value


def units(pole):
    """지지점 → 실제 전주 목록 (단주 1개, 복주 앞·뒤 2개)"""
    if getattr(pole, 'twin', None) is None:
        return [PoleUnit(pole, None)]
    return [PoleUnit(pole, FRONT), PoleUnit(pole, REAR)]


def track_units(poles):
    return [u for pole in poles for u in units(pole)]


def unit_label(pole, which):
    """전주번호 표시: 복주면 '-F'(앞) / '-B'(뒤)"""
    if which is None or getattr(pole, 'twin', None) is None:
        return pole.post_number
    return f'{pole.post_number}-{SUFFIX[which]}'


def find_unit(poles, key):
    """행 식별자 → PoleUnit (없으면 None)"""
    uid, _, which = key.partition('|')
    pole = next((p for p in poles if p.uid == uid), None)
    if pole is None:
        return None
    which = int(which) if which != '' else None
    if which is not None and getattr(pole, 'twin', None) is None:
        which = None   # 복주가 일반 전주로 바뀐 뒤
    return PoleUnit(pole, which)


def bracket_stations(pole):
    """브래킷별 측점 보정값 [(브래킷, dpos)] — BVE CSV 와 도면이 같은 규칙을 쓴다.
    복주: 달린 전주 위치(∓간격/2). 단주 평행 개소: 브래킷 2개를 평행틀 귀 ±z (core/parts/frames.py — 1M 틀 0.528,
    1.6M 틀 0.828. 카탈로그에 없는 틀·평행틀 없는 전주(터널)는 예전 상수 0.528 / 중간주 0.8).
    구간 시작·끝 전주(에어조인트 1·5호주, 에어섹션 AS1_1·AS1_5·AS2_4)는 첫 브래킷만. 일반 전주는 모두 측점에."""
    from enums.section_type import SectionType, section_role
    brackets = list(pole.brackets or [])
    if getattr(pole, 'twin', None) is not None:
        front, rear = pole.station_offsets
        return [(b, rear if getattr(b, 'on_twin', False) else front) for b in brackets]
    role = section_role(pole.section)
    if role in (SectionType.AJ_START, SectionType.AJ_END, SectionType.AS1_1, SectionType.AS1_5, SectionType.AS2_4):
        return [(brackets[0], 0)] if brackets else []
    from core.parts.frames import LEGACY_MIDDLE_D, PAIR_D, half_spacing
    if role == SectionType.AJ_MIDDLE:
        d = half_spacing(pole, LEGACY_MIDDLE_D)
        return list(zip(brackets, (-d, d)))
    if role in (SectionType.AJ_2, SectionType.AJ_4, SectionType.AS1_2, SectionType.AS1_3, SectionType.AS1_4_S,
                SectionType.AS1_4_D, SectionType.AS2_1, SectionType.AS2_2, SectionType.AS2_3):
        d = half_spacing(pole, PAIR_D)
        return list(zip(brackets, (-d, d)))
    if any(getattr(b, 'dpos', 0.0) for b in brackets):     # 평행틀로 나눈 브래킷 (bracket_frames)
        return [(b, getattr(b, 'dpos', 0.0)) for b in brackets]
    anchor = _crossover_anchor_stations(pole, brackets)
    if anchor is not None:
        return anchor
    return [(b, 0) for b in brackets]


def _crossover_anchor_stations(pole, brackets):
    """건넘선 인류 구간 C·B 기둥 전주 (core/station/crossover_anchor.py): 에어조인트처럼 평행틀 귀 — C(3호주) 1.6M 틀,
    B(2·4호주) 1M 틀 (카탈로그에 없으면 ±0.8 / ±0.528).
    건넘선 브래킷이 인류(A) 쪽. 빔 지지(하수강·기둥)는 평행틀이 없어 모두 측점에. 해당 없으면 None"""
    from core.station.crossover_anchor import XO_SPEC, is_xo_key
    if getattr(pole, 'support', 'mast') != 'mast' or len(brackets) != 2:
        return None
    if [getattr(b, 'spec', '') == XO_SPEC for b in brackets].count(True) != 1:
        return None
    chains = [v for k, v in (getattr(pole, 'wire_offsets', None) or {}).items() if is_xo_key(k) and v[2] in ('C', 'B')]
    if len(chains) != 1:
        return None
    _, _, role, direction = chains[0]
    from core.parts.frames import LEGACY_MIDDLE_D, PAIR_D, half_spacing
    d = half_spacing(pole, LEGACY_MIDDLE_D if role == 'C' else PAIR_D)
    toward_anchor = -d if direction < 0 else d
    return [(b, toward_anchor if getattr(b, 'spec', '') == XO_SPEC else -toward_anchor) for b in brackets]
