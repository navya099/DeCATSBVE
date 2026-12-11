"""전주가 서는 쪽(side, 건식게이지 부호) — 구조물·구간·단선/복선으로 정하는 단일 규칙

- 토공·교량: 트랙 방향 (track_direction)
- 터널 일반개소: 터널 전주 방향 (tunnel_direction — 복선은 트랙 방향 반대 = 두 선로 사이 가운데)
- 복선 터널 에어조인트: 트랙 방향 = 터널 측면 (실제 시공, 사용자 결정 2026-12). 단선은 터널 전주 방향 그대로
"""
from enums.section_type import SectionType


def is_side_wall_airjoint(structure, section, double):
    """복선 터널 에어조인트 전주 — 가운데가 아니라 터널 측면에 선다"""
    tag = SectionType.parse(section)
    return bool(double) and structure == '터널' and tag is not None and tag.is_airjoint


def pole_direction(track_dir, tunnel_dir, structure, section=None, double=False):
    """전주 방향 (-1 좌, 1 우). track_dir/tunnel_dir: 그 트랙의 track_direction / tunnel_direction"""
    if structure == '터널' and not is_side_wall_airjoint(structure, section, double):
        return tunnel_dir
    return track_dir


def runner_pole_direction(runner, track, structure, section=None):
    """runner 설정으로 본 전주 방향 (-1 / 1)"""
    double = getattr(runner, 'track_mode', None) == 'double'
    direction = pole_direction((runner.track_direction or {}).get(track), (runner.tunnel_direction or {}).get(track),
                               structure, section, double)
    return -1 if direction == -1 else 1


def tunnel_wire_side(pole):
    """터널 전주의 급전선설비·급전선·보호선 쪽: 평소 전주 반대(측면), 측면 에어조인트 전주는 전주와 같은 쪽(측면)"""
    side = -1 if pole.side == -1 else 1
    return side if getattr(pole, 'side_wall', False) else -side


def apply_pole_side(runner, pole, alignment):
    """터널 전주의 서는 쪽을 구간에 맞게 (복선 에어조인트 ↔ 일반개소). 바뀌면 건식게이지 부호·좌표를 고치고 True.
    정거장 빔·다른 선로 기둥 지지 전주와 터널 밖 전주는 그대로 (편집 측에서 정한 쪽 유지)"""
    if pole.structure != '터널' or getattr(pole, 'support', 'mast') != 'mast':
        pole.side_wall = False
        return False
    side = runner_pole_direction(runner, pole.track, pole.structure, pole.section)
    pole.side_wall = is_side_wall_airjoint(pole.structure, pole.section, getattr(runner, 'track_mode', None) == 'double')
    if pole.side == side:
        return False
    from core.pole.pole_geometry import place_on_alignment, track_lists
    pole.side = side
    pole.gauge = abs(pole.gauge) * side
    curves, pitches = track_lists(runner, pole.track)
    place_on_alignment(pole, alignment, curves, pitches)
    return True
