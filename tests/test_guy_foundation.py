"""교량 지선 끝 기초 자동 생성 (core/parts/guy_foundation.py)"""
import contextlib
import io
import os

import pytest

from bve.bvecsv import BVECSV
from core.equipment.equipment_data import EquipmentDATA
from core.model_rebuilder import rebuild
from core.parts.guy_foundation import SPEC, attach_guy_foundations
from core.structure.define_structure import isbridge_tunnel
from dataset.dataset_getter import DatasetGetter
from enums.component_role import ComponentRole
from tools import headless

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SINGLE = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_single_250', 'case.json')


@pytest.fixture(scope='module')
def runner():
    r = headless.build_runner(headless.load_config(SINGLE))
    with contextlib.redirect_stdout(io.StringIO()):
        r.run()
    return r


def _guy(pole, rotation=0.0, role=ComponentRole.GUY):
    guy = EquipmentDATA(name='지선', index=674, offset=(pole.gauge, 0), rotation=rotation,
                        type='지선설비' if role == ComponentRole.GUY else '봉강지선', role=role)
    pole.equipments.append(guy)
    return guy


def _foundations(pole):
    return [e for e in pole.equipments if e.spec == SPEC]


def _clear(pole):
    pole.equipments[:] = [e for e in pole.equipments
                          if e.role not in (ComponentRole.GUY, ComponentRole.ANTICREEP_GUY) and e.spec != SPEC]


def _middle_bridge_pole(runner):
    bridge = runner.structure_list['bridge'][0]
    return next(p for p in runner.poledata['main'] if bridge[1] + 10 < p.pos < bridge[2] - 10)


def test_foundation_at_guy_end(runner):
    pole = _middle_bridge_pole(runner)
    before = list(pole.equipments)
    _guy(pole, 0.0)
    _guy(pole, 0.0, ComponentRole.ANTICREEP_GUY)        # 같은 자리 지선 둘 → 기초 하나
    attach_guy_foundations(runner)
    (found,) = _foundations(pole)
    expected = runner.dataprocessor.get_guy_foundation()
    assert found.index == expected['foundation']['교량'] and found.role == ComponentRole.FOUNDATION
    assert found.dpos == -expected['distance'] and found.offset == (pole.gauge, 0.0) and found.rotation == 0.0
    _guy(pole, 180)                                      # 반대 방향 지선 → 앞쪽에 하나 더
    attach_guy_foundations(runner)
    assert sorted(f.dpos for f in _foundations(pole)) == [-expected['distance'], expected['distance']]
    # 다시 계산해도 늘지 않고, 지선이 없어지면 기초도 없어진다
    attach_guy_foundations(runner)
    assert len(_foundations(pole)) == 2
    _clear(pole)
    attach_guy_foundations(runner)
    assert pole.equipments == before


def test_csv_line_at_guy_end(runner):
    pole = _middle_bridge_pole(runner)
    _guy(pole, 0.0)
    attach_guy_foundations(runner)
    saver = BVECSV(runner.poledata['main'], runner.wire_data['main'], track_index=0)
    with contextlib.redirect_stdout(io.StringIO()):
        lines = saver.create_pole_csv()
    at = round(pole.pos - runner.dataprocessor.get_guy_foundation()['distance'], 6)
    assert any(line.startswith(f'{at},.freeobj 0;626;{pole.gauge};0.0;0.0;') for line in lines)
    _clear(pole)
    attach_guy_foundations(runner)


def test_only_where_guy_lands_on_bridge(runner):
    distance = runner.dataprocessor.get_guy_foundation()['distance']
    earth = next(p for p in runner.poledata['main'] if p.structure == '토공'
                 and isbridge_tunnel(p.pos - distance, runner.structure_list) == '토공')
    _guy(earth, 0.0)
    attach_guy_foundations(runner)
    assert not _foundations(earth)                       # 토공: 지선 오브젝트의 토공 앵커 그대로
    _clear(earth)
    bridge = runner.structure_list['bridge'][0]
    first = min((p for p in runner.poledata['main'] if p.structure == '교량'), key=lambda p: p.pos)
    assert first.pos - distance < bridge[1]
    _guy(first, 0.0)                                     # 교량 첫 전주의 뒤쪽 지선은 토공에 닿음
    attach_guy_foundations(runner)
    assert not _foundations(first)
    _clear(first)


def test_rebuild_keeps_foundations(runner):
    pole = _middle_bridge_pole(runner)
    _guy(pole, 180)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert len(_foundations(pole)) == 1
    _clear(pole)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)


def test_dataset_defaults():
    getter = DatasetGetter.__new__(DatasetGetter)
    getter.dataset = {'mast': {'foundation': {'토공': 623, '교량': 626, '터널': 0}}}
    assert getter.get_guy_foundation() == {'structures': ['교량'], 'foundation': {'교량': 626}, 'distance': 6.9}
    getter.dataset = {'mast': {'foundation': {'교량': None}}}            # 350급 구버전: 기초 없음 → 만들지 않음
    assert getter.get_guy_foundation()['foundation'] == {'교량': None}
    getter.dataset = {'mast': {}, 'guy': {'foundation': {'교량': 'x'}}}
    with pytest.raises(ValueError):
        getter.get_guy_foundation()
    getter.dataset = {'guy': {'foundation_distance': 0}}
    with pytest.raises(ValueError):
        getter.get_guy_foundation()
