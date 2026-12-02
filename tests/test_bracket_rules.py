"""정거장 브래킷 설치 규칙 (core/station/bracket_rules.py) — python -m pytest tests"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.station.bracket_rules import assign_mounts, describe_mounts, pair_tracks  # noqa: E402
from core.station.station_data import StationBeam, StationColumn, StationPortal  # noqa: E402


def _portal(rails, columns, beams):
    """rails {레일: x}, columns [x], beams [(시작 기둥, 끝 기둥, [레일])]"""
    return StationPortal(pos=100, rails=dict(sorted(rails.items(), key=lambda kv: kv[1])),
                         columns=[StationColumn(x=x) for x in columns],
                         beams=[StationBeam(start=a, end=b, type='트러스빔', length=columns[b] - columns[a],
                                            x=columns[a], rails=r) for a, b, r in beams])


def test_pair_tracks():
    xs = [0, 5.0, 9.3, 13.6]
    assert pair_tracks(xs, 'left') == [(0, 1), (2, 3)]
    assert pair_tracks([0, 5.0, 9.3], 'nearest') == [(1, 2)]
    assert pair_tracks([0, 4.3, 9.3, 13.6], 'nearest') == [(0, 1), (2, 3)]
    assert pair_tracks([0, 4.3, 8.6], 'left') == [(0, 1)]
    assert pair_tracks([0], 'nearest') == []


def test_nearest_pairs_closest_first():
    # 간격 4.6, 4.2, 4.6 → 가운데 짝 먼저, 양 끝은 남음
    assert pair_tracks([0, 4.6, 8.8, 13.4], 'nearest') == [(1, 2)]


def test_assign_hanger_and_column():
    portal = _portal({0: 0.0, 1: 4.3, 2: 9.3}, [-3.5, 12.8], [(0, 1, [0, 1, 2])])
    mounts, notes = assign_mounts(portal, 'nearest', 'hanger', 2.1)
    assert (mounts[0].kind, mounts[1].kind) == ('hanger', 'shared')
    assert mounts[0].x == pytest.approx(2.15) and mounts[0].gauge(0.0) == pytest.approx(2.15)
    assert mounts[1].gauge(4.3) == pytest.approx(-2.15)
    assert mounts[2].kind == 'hanger' and mounts[2].x == pytest.approx(11.4)      # 가까운 오른쪽 기둥 쪽
    assert notes == []
    mounts, _ = assign_mounts(portal, 'nearest', 'column', 2.1)
    assert mounts[2].kind == 'column' and mounts[2].gauge(9.3) == pytest.approx(3.5)
    assert describe_mounts(portal, mounts) == '0+1 하수강(+2.15) | 2 기둥(+12.80)'


def test_column_only_next_to_column():
    portal = _portal({0: 0.0, 1: 4.5, 2: 8.7, 3: 13.0}, [-3.5, 16.5], [(0, 1, [0, 1, 2, 3])])
    # 간격 4.5, 4.2, 4.3 → (1,2) 짝, 0 과 3 은 기둥 옆 → 기둥
    mounts, notes = assign_mounts(portal, 'nearest', 'column', 2.1)
    assert mounts[0].kind == 'column' and mounts[3].kind == 'column'
    # 왼쪽부터 둘씩 3선 + 가운데 기둥 없음: 남는 레일 2 는 오른쪽 끝 → 기둥
    portal = _portal({0: 0.0, 1: 4.3, 2: 9.0}, [-3.5, 12.5], [(0, 1, [0, 1, 2])])
    mounts, _ = assign_mounts(portal, 'left', 'column', 2.1)
    assert mounts[2].kind == 'column'


def test_middle_leftover_falls_back_to_hanger():
    # 5선, 간격 4.2, 5.0, 5.0, 4.2 → (0,1), (3,4) 짝, 가운데 레일 2 가 남음 → 기둥 옆이 아니라 하수강
    xs = {0: 0.0, 1: 4.2, 2: 9.2, 3: 14.2, 4: 18.4}
    portal = _portal(xs, [-3.5, 21.9], [(0, 1, list(xs))])
    mounts, notes = assign_mounts(portal, 'nearest', 'column', 2.1)
    assert mounts[2].kind == 'hanger' and '기둥 옆 선로가 아니라' in notes[0]


def test_pairs_only_within_beam_and_merged():
    # 중간 기둥으로 나뉜 두 빔: 이웃이어도 다른 빔이면 짝 안 함. 합친 레일 5 는 대표 0 지지점에 두 번째 브래킷
    portal = _portal({0: 0.0, 1: 6.4}, [-3.5, 3.2, 9.9], [(0, 1, [0]), (1, 2, [1])])
    portal.merged = {0: [5]}
    mounts, _ = assign_mounts(portal, 'nearest', 'hanger', 2.1)
    assert mounts[0].kind == mounts[1].kind == 'hanger' and mounts[0].partner is None
    # 합친 레일 5: 대표 0 의 하수강 자리에 두 번째 브래킷 (하수강은 대표 것)
    assert (mounts[5].kind, mounts[5].x, mounts[5].partner) == ('shared', mounts[0].x, 0)


def test_gauge_warning():
    portal = _portal({0: 0.0, 1: 5.4}, [-3.5, 8.9], [(0, 1, [0, 1])])
    _, notes = assign_mounts(portal, 'left', 'hanger', 2.1)
    assert notes and '2.70m' in notes[0]
