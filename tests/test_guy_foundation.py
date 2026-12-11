"""지선 끝 기초 자동 생성 — 교량은 교량기초, 토공은 봉강지선에서 떼어낸 지선기초 (core/parts/guy_foundation.py)"""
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
    guy = EquipmentDATA(name='지선', index=1125, offset=(pole.gauge, 0), rotation=rotation,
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
    d = expected['distance']['교량']
    assert found.index == expected['foundation']['교량'] == 626 and found.role == ComponentRole.FOUNDATION
    assert found.dpos == -d and found.offset == (pole.gauge, 0.0) and found.rotation == 0.0
    _guy(pole, 180)                                      # 반대 방향 지선 → 앞쪽에 하나 더
    attach_guy_foundations(runner)
    assert sorted(f.dpos for f in _foundations(pole)) == [-d, d]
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
    at = round(pole.pos - runner.dataprocessor.get_guy_foundation()['distance']['교량'], 6)
    assert any(line.startswith(f'{at},.freeobj 0;626;{pole.gauge};0.0;0.0;') for line in lines)
    _clear(pole)
    attach_guy_foundations(runner)


def test_foundation_by_structure_at_guy_end(runner):
    """토공은 떼어낸 지선기초(1126, 봉강 끝 7.274m), 터널 전주는 지선이 없음. 구조물은 지선 끝 측점으로"""
    settings = runner.dataprocessor.get_guy_foundation()
    earth_d, bridge_d = settings['distance']['토공'], settings['distance']['교량']
    earth = next(p for p in runner.poledata['main'] if p.structure == '토공'
                 and isbridge_tunnel(p.pos - earth_d, runner.structure_list) == '토공')
    _guy(earth, 0.0)
    attach_guy_foundations(runner)
    (found,) = _foundations(earth)
    assert (found.index, found.dpos, found.offset) == (1126, -earth_d, (earth.gauge, 0.0))
    _clear(earth)
    bridge = runner.structure_list['bridge'][0]
    first = min((p for p in runner.poledata['main'] if p.structure == '교량'), key=lambda p: p.pos)
    assert first.pos - bridge_d < bridge[1]
    _guy(first, 0.0)                                     # 교량 첫 전주의 뒤쪽 지선은 토공에 닿음 → 토공 기초
    attach_guy_foundations(runner)
    (found,) = _foundations(first)
    assert (found.index, found.dpos) == (1126, -earth_d)
    _clear(first)


def test_split_objects_match_original():
    """봉강지선_본체 + 지선기초_토공(z + 7.274) = 원래 봉강지선 (저장소 라이브러리 사본)"""
    folder = os.path.join(ROOT, 'assets', 'preview', '전철전력', '공통', '지선설비')

    def rows(name):
        with open(os.path.join(folder, name), encoding='utf-8') as f:
            return [line for line in f.read().splitlines() if line.strip() and not line.startswith(';')]

    def values(line, dz=0.0):
        if not line.lower().startswith('addvertex'):
            return line
        v = [float(x) for x in line.split(',')[1:7]]
        v[2] += dz
        return tuple(round(x, 6) for x in v)
    body, base, original = rows('봉강지선_본체.csv'), rows('지선기초_토공.csv'), rows('봉강지선.csv')
    assert body == original[:len(body)]
    assert [values(line, -7.274) for line in base] == [values(line) for line in original[len(body):]]
    assert not any('Polished Concrete' in line for line in body)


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
    # 구버전 데이터셋 (지선 674 — 토공 앵커 블록이 한 몸): 교량만
    assert getter.get_guy_foundation() == {'structures': ['교량'], 'foundation': {'교량': 626},
                                           'distance': {'교량': 6.9}}
    getter.dataset = {'mast': {'foundation': {'교량': None}}}            # 350급 구버전: 기초 없음 → 만들지 않음
    assert getter.get_guy_foundation()['foundation'] == {'교량': None}
    getter.dataset = {'guy': {'structures': ['교량', '토공'], 'foundation': {'교량': 626, '토공': 1126},
                              'foundation_distance': {'토공': 7.274}}}
    assert getter.get_guy_foundation()['distance'] == {'교량': 6.9, '토공': 7.274}
    getter.dataset = {'mast': {}, 'guy': {'foundation': {'교량': 'x'}}}
    with pytest.raises(ValueError):
        getter.get_guy_foundation()
    getter.dataset = {'guy': {'foundation_distance': 0}}
    with pytest.raises(ValueError):
        getter.get_guy_foundation()


def test_standard_datasets_use_split_guy():
    import json
    for speed in (150, 250, 350):
        with open(os.path.join(ROOT, 'config', f'railway_{speed}.JSON'), encoding='utf-8') as f:
            data = json.load(f)
        assert data['equipment']['지선'] == data['equipment']['봉강지선'] == 1125
        assert data['guy']['foundation'] == {'교량': 626, '토공': 1126}
        # 새 인덱스가 데이터셋의 다른 오브젝트와 겹치지 않음 (1113·1114 는 보호선용 밴드)
        others = []

        def walk(node, path=''):
            if isinstance(node, dict):
                for k, v in node.items():
                    walk(v, f'{path}.{k}')
            elif isinstance(node, list):
                for v in node:
                    walk(v, path)
            elif node in (1125, 1126) and not isinstance(node, bool):
                others.append(path)
        walk(data)
        assert sorted(others) == ['.equipment.봉강지선', '.equipment.지선', '.guy.foundation.토공']
