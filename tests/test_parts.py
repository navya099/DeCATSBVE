"""부품 카탈로그·포트 조립 (docs/port_assembly.md) — python -m pytest tests"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core.parts.assemble import mast_and_foundation_y  # noqa: E402
from core.parts.catalog import PartCatalog, load_catalog  # noqa: E402
from core.parts.mesh import bounds, read_vertices  # noqa: E402
from dataset.dataset_getter import DatasetGetter  # noqa: E402


class _Lib:
    def __init__(self, names):
        self.names = names

    def get_name(self, index):
        return self.names.get(index)


def _dataset(speed=250):
    with open(os.path.join(ROOT, 'config', f'railway_{speed}.JSON'), encoding='utf-8') as f:
        return DatasetGetter(json.load(f))


def test_catalog_exact_and_pattern(tmp_path, monkeypatch):
    user = tmp_path / 'parts.json'
    user.write_text(json.dumps({'강관주-P10-9m': {'kind': 'mast', 'ports': {'base': [0, -0.5, 0]}}}), encoding='utf-8')
    monkeypatch.setenv('DECATSBVE_PARTS', str(user))
    catalog = load_catalog(refresh=True)
    assert catalog.get('강관주-P10-9m').port('base') == (0.0, -0.5, 0.0)          # 사용자 항목이 정확한 이름으로
    assert catalog.get('강관주-P12-8.5m').port('base') == (0.0, -0.381, 0.0)      # 저장소 패턴 '강관주-P*-*'
    assert catalog.get('H형주_250x250_9m') is None and catalog.get(None) is None
    assert PartCatalog({'_comment': 'x'}).get('_comment') is None


def test_mesh_reader_applies_csv_transforms(tmp_path):
    """원본을 CSV 명령(Translate·Rotate …All)으로 옮긴 원점이 포트에 반영되도록 (12절)"""
    path = tmp_path / 'obj.csv'
    path.write_text('CreateMeshBuilder\nAddVertex,0,0,0\nAddVertex,1,2,0\nTranslate,0,1,0\n'
                    'CreateMeshBuilder\nAddVertex,0,0,0\nTranslateAll,0,0.5,0\nRotateAll,0,1,0,180\n', encoding='utf-8')
    (xmin, xmax), (ymin, ymax), _ = bounds(read_vertices(str(path)))
    assert (ymin, ymax) == (pytest.approx(0.5), pytest.approx(3.5))
    assert (xmin, xmax) == (pytest.approx(-1.0), pytest.approx(0.0, abs=1e-9))


def test_mast_stands_on_foundation():
    """기둥은 기초 접합부 하나로 선다: 기초 상단 = RL 기준 mast.foundation_level, 기둥 base = 기초 top.
    지금 출력과 같은 값 — 토공 기둥 0·기초 0, 교량 기둥 0.381·기초 0 (이전 get_yoffset 의 교량 0.381)"""
    dp = _dataset()
    lib = _Lib({1370: '강관주-P10-9m', 1371: '강관주-P10-8.5m', 623: '원형기초', 626: '교량기초'})
    assert mast_and_foundation_y(dp, lib, 1370, 623, '토공') == (0, 0)
    assert mast_and_foundation_y(dp, lib, 1371, 626, '교량') == (0.381, 0)
    assert mast_and_foundation_y(dp, lib, 9999, 623, '토공') is None          # 카탈로그에 없는 기둥 → 지금 방식
    # 기초 상단을 바꾸면 기초와 기둥이 함께 움직인다
    dp.dataset['mast']['foundation_level']['토공'] = -0.5
    assert mast_and_foundation_y(dp, lib, 1370, 623, '토공') == (pytest.approx(-0.119), pytest.approx(-0.119))
    assert DatasetGetter({'mast': {}}).get_foundation_level('교량') == 0.0       # 구버전 데이터셋 기본값


def test_catalog_matches_meshes():
    """카탈로그 기둥 base·기초 top 이 저장소 메시와 2cm 안 (tools.parts check)"""
    from tools.parts import check
    problems, checked = check(os.path.join(ROOT, 'assets', 'preview'))
    assert checked >= 5 and not [p for p in problems if p[4]], problems        # 확인된 항목은 메시와 맞음
    unconfirmed = {p[0] for p in problems if not p[4]}
    assert unconfirmed <= {'강관주-P10-8m', '강관주-P12-8M', '강관주-P14-9m', '강관주-P12-7m',   # 기초 속까지 그린 메시
                           'CaKo250-OpG3.5-I', 'CaKo250-OpG3.5-O'}     # 레거시 메시 — AJ형 복사로 교체 예정 (사용자)


def test_any_mast_shape_from_catalog_only():
    """메시는 표현 형상일 뿐 — 기둥 형태·원점과 관계없이 카탈로그 base 하나로 x·y (사용자 결정).
    레일원점처럼 축이 x −3.0 에 박힌 기둥, 접합부가 다른 조립철주기초도 카탈로그 값만으로"""
    from core.parts.assemble import mast_and_foundation_offsets
    catalog = PartCatalog({
        '레일원점기둥': {'kind': 'mast', 'ports': {'base': [-3.0, -2.862, 0]}},
        '삼각기둥': {'kind': 'mast', 'ports': {'base': [0.12, 0.0, 0]}},
        '조립철주기초': {'kind': 'foundation', 'ports': {'top': [0, -0.216, 0]}},
    })
    dp = _dataset()
    lib = _Lib({1: '레일원점기둥', 2: '삼각기둥', 3: '조립철주기초', 4: '원형기초'})
    (mx, my), (fx, fy) = mast_and_foundation_offsets(dp, lib, 1, 3, '토공', -3.0, 0, catalog=catalog)
    assert (mx, my) == (pytest.approx(0.0), pytest.approx(2.481))       # 축 −3.0 을 게이지 −3.0 에 → 오프셋 0
    assert (fx, fy) == (-3.0, pytest.approx(-0.165))                     # 기초 top −0.216 을 −0.381 에
    (mx, my), _ = mast_and_foundation_offsets(dp, lib, 2, 4, '토공', 3.0, 180, catalog=catalog)
    assert mx == pytest.approx(3.12)                                     # 반전(180°)이면 포트 x 부호 반대


def test_mast_top_follows_base():
    """base 로 세운 기둥의 top 이 자동으로 (카탈로그 top, 배치 오프셋·반전) — 토공 9m 기둥 위끝 RL+8.619,
    교량 8.5m 기둥은 0.381 올라 RL+8.5"""
    from core.mast.mast_builder import MASTBuilder
    from core.parts.assemble import component_port
    from types import SimpleNamespace
    dp = _dataset()
    lib = _Lib({1370: '강관주-P10-9m', 1371: '강관주-P10-8.5m', 623: '원형기초', 626: '교량기초', 685: 'b', 691: 'b',
                790: 'b', 686: 'b', 692: 'b', 890: 'b'})
    for structure, top in (('토공', 8.619), ('교량', 8.5)):
        pole = SimpleNamespace(section=None, structure=structure, gauge=-3.0)
        mast = MASTBuilder.build(pole, dp, lib, rotation=0)
        assert component_port(mast, lib, 'top') == (-3.0, pytest.approx(top))
        assert component_port(mast, lib, 'base')[1] == pytest.approx(dp.get_foundation_level(structure))
        assert component_port(mast.base, lib, 'top') == component_port(mast, lib, 'base')     # 기초 위에 선다
    assert component_port(mast, _Lib({}), 'top') is None                     # 카탈로그에 없는 부품


def test_mast_range_blocks_unbuildable():
    """기둥 top 을 알면 밴드가 기둥 범위를 넘는지 안다 — rebuild 점검(assembly_errors)과 전주 편집 차단 (사용자)"""
    import contextlib
    import io
    from core.model_rebuilder import rebuild
    from core.parts.checks import mast_range
    from core.pole import pole_edit as pe
    from tools import headless
    cfg = headless.load_config(os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_single_250', 'case.json'))
    import pandas as pd
    from xref_module.index_libmgr import IndexLibrary
    runner = headless.build_runner(cfg)
    names = [(1370, '강관주-P10-9m'), (1371, '강관주-P10-8.5m'), (1379, '강관주-P12-7m'), (623, '원형기초'),
             (626, '교량기초'), (685, '가동브래킷용밴드3호_P10'), (691, '가동브래킷용밴드4호_P10'),
             (790, '완철용밴드3호_P10')]
    runner.idxlib = IndexLibrary(pd.DataFrame([{'인덱스': i, '파일명': n, '경로': n + '.csv'} for i, n in names]))
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
        rebuild(runner)
    assert runner.assembly_errors == []
    pole = next(p for p in runner.poledata['main'] if p.mast is not None and mast_range(p.mast, runner.idxlib))
    lo, hi = mast_range(pole.mast, runner.idxlib)
    before = [tuple(a.offset) for a in pole.mast.accessories]
    with pytest.raises(ValueError, match='시공 불가'):
        pe.set_component(runner, pole, 'acc:0', offset=(pole.gauge, hi + 0.5))     # 밴드를 위끝 위로
    assert [tuple(a.offset) for a in pole.mast.accessories] == before               # 되돌림
    n = len(pole.mast.accessories)
    with pytest.raises(ValueError, match='시공 불가'):
        pe.add_component(runner, pole, 'acc', index=pole.mast.accessories[0].index, offset=(pole.gauge, lo - 1.0))
    assert len(pole.mast.accessories) == n
    old = (pole.mast.index, pole.mast.name)
    with pytest.raises(ValueError, match='위끝'):
        pe.set_component(runner, pole, 'mast', name='강관주-P12-7m')                # 7m 기둥(위끝 6.619)이면 완철용 밴드 8.3 이 넘음
    assert (pole.mast.index, pole.mast.name) == old
    pe.set_component(runner, pole, 'acc:0', offset=(pole.gauge, hi - 0.1))          # 범위 안은 그대로 됨
    # 직접 데이터를 고쳐도 rebuild 점검이 알림
    pole.mast.accessories[0].offset = (pole.gauge, hi + 1.0)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    assert len(runner.assembly_errors) == 1 and '시공 불가' in runner.assembly_errors[0]
    assert runner.assembly_errors[0] in runner.processing_errors()


def test_catalog_name_ignores_case():
    """프리오브젝트 목록은 CAKO250-OPG3.0-AJ-I, 카탈로그는 CaKo250-OpG3.0-AJ-I — BVE·Windows 파일 이름은 대소문자 무관"""
    catalog = load_catalog(refresh=True)
    assert catalog.get('CAKO250-OPG3.0-AJ-I') is catalog.get('CaKo250-OpG3.0-AJ-I') is not None
    assert catalog.get('강관주-p12-8.5M').port('base') == (0.0, -0.381, 0.0)       # 패턴도


def _synthetic_with_brackets():
    import contextlib
    import io
    import pandas as pd
    from core.model_rebuilder import rebuild
    from tools import headless
    from xref_module.index_libmgr import IndexLibrary
    cfg = headless.load_config(os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_single_250', 'case.json'))
    runner = headless.build_runner(cfg)
    names = [(1370, '강관주-P10-9m'), (1371, '강관주-P10-8.5m'), (623, '원형기초'), (626, '교량기초'),
             (685, '가동브래킷용밴드3호_P10'), (691, '가동브래킷용밴드4호_P10'), (790, '완철용밴드3호_P10'),
             (1296, 'CAKO250-OPG3.0-AJ-I'), (1297, 'CAKO250-OPG3.0-AJ-O'),
             (1298, 'CAKO250-OPG3.5-AJ-I'), (1299, 'CAKO250-OPG3.5-AJ-O')]
    runner.idxlib = IndexLibrary(pd.DataFrame([{'인덱스': i, '파일명': n, '경로': n + '.csv'} for i, n in names]))
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
        rebuild(runner)
    return runner


def _bands(pole):
    return {a.attach: a for a in pole.mast.accessories if a.attach}


def test_bands_follow_bracket_hinges():
    """시공 순서 (사용자): 브래킷 → 전차선 높이 → 밴드. 밴드 높이 = 브래킷 고리 높이 (데이터셋 표와 같은 값),
    브래킷을 올리면 밴드가 따라가고, 그 결과가 기둥을 넘으면 시공 불가로 되돌림. 사용자가 고친 밴드는 고정"""
    from core.pole import pole_edit as pe
    runner = _synthetic_with_brackets()
    assert runner.assembly_errors == []                       # 고리·밴드 ear 맞물림 2cm 안, 기둥 범위 안
    pole = next(p for p in runner.poledata['main'] if p.mast is not None and _bands(p) and p.brackets)
    table = runner.dataprocessor.get_mast_band_offset(band_type='가동브래킷용', current_structure=pole.structure)
    bands = _bands(pole)
    assert bands['hinge_upper'].offset[1] == table['상부'] and bands['hinge_lower'].offset[1] == table['하부']
    gauge = bands['hinge_upper'].offset[0]
    up, low = table['상부'], table['하부']

    pe.set_component(runner, pole, 'br:0', offset=(0, 0.3))                         # 브래킷을 0.3 올림
    assert bands['hinge_upper'].offset == (gauge, round(up + 0.3, 6))
    assert bands['hinge_lower'].offset == (gauge, round(low + 0.3, 6))

    with pytest.raises(ValueError, match='시공 불가'):
        pe.set_component(runner, pole, 'br:0', offset=(0, 3.0))                     # 상부 밴드가 기둥 위끝(8.619)을 넘음
    assert pole.brackets[0].offset == (0.0, 0.3)
    assert bands['hinge_upper'].offset == (gauge, round(up + 0.3, 6))                # 밴드도 되돌림

    key = f'acc:{pole.mast.accessories.index(bands["hinge_lower"])}'
    pe.set_component(runner, pole, key, offset=(gauge, 5.0))                        # 사용자가 하부 밴드 위치를 정함
    assert bands['hinge_lower'].attach == ''
    pe.set_component(runner, pole, 'br:0', offset=(0, 0))
    assert bands['hinge_upper'].offset == (gauge, up) and bands['hinge_lower'].offset == (gauge, 5.0)


def test_band_bracket_closure_reported():
    """밴드 ear 와 브래킷 고리가 2cm 넘게 떨어지면 맞물림 오차로 보고 (예: 기둥 굵기가 다른 밴드)"""
    from types import SimpleNamespace
    from core.bracket.bracket_data import BracketDATA
    from core.mast.mast_accessory.mast_accessory import MastAccessory
    from core.parts.bands import closures, follow_pole
    catalog = PartCatalog({
        'B': {'kind': 'bracket', 'ports': {'hinge_upper': [-2.766, 6.3, 0], 'hinge_lower': [-2.766, 5.1, 0]}},
        'E10': {'kind': 'band', 'ports': {'axis': [0, 0, 0], 'ear': [0.234, 0, 0]}},
        'E16': {'kind': 'band', 'ports': {'axis': [0, 0, 0], 'ear': [0.31, 0, 0]}},
    })
    lib = _Lib({1: 'B', 10: 'E10', 16: 'E16'})
    for gauge, rotation in ((-3.0, 0), (3.0, 180)):                                 # 왼쪽·오른쪽 (반전)
        bracket = BracketDATA(bracket_type='I', index=1, offset=(0, 0), rotation=rotation)
        up = MastAccessory(name='E10', index=10, offset=(gauge, 0), rotation=rotation, attach='hinge_upper')
        low = MastAccessory(name='E16', index=16, offset=(gauge, 0), rotation=rotation, attach='hinge_lower')
        pole = SimpleNamespace(brackets=[bracket], mast=SimpleNamespace(accessories=[up, low]), equipments=[])
        assert follow_pole(pole, lib, catalog) == 2
        assert up.offset == (gauge, 6.3) and low.offset == (gauge, 5.1)
        found = closures(pole, lib, catalog, 0.02)
        assert [(c[0], c[2]) for c in found] == [('E16', ('hinge_lower',))]
        assert abs(abs(found[0][3]) - 0.076) < 1e-9


def test_legacy_bands_follow_only_at_table_height():
    """구버전 .dat (attach 없음): 표 높이 그대로인 밴드만 브래킷을 따르고, 고친 밴드는 고정"""
    from types import SimpleNamespace
    from core.mast.mast_accessory.mast_accessory import MastAccessory
    from core.model_rebuilder import _mark_legacy_bands
    from enums.component_role import ComponentRole
    dp = _dataset(250)
    same = MastAccessory(name='u', index=685, offset=(3.0, 6.3), role=ComponentRole.BAND_BRACKET, spec='상부')
    moved = MastAccessory(name='l', index=691, offset=(3.0, 5.0), role=ComponentRole.BAND_BRACKET, spec='하부')
    new = MastAccessory(name='l', index=691, offset=(3.0, 5.1), role=ComponentRole.BAND_BRACKET, spec='하부')
    for band in (same, moved):
        del band.__dict__['attach']
    pole = SimpleNamespace(structure='토공', mast=SimpleNamespace(accessories=[same, moved, new]))
    _mark_legacy_bands(SimpleNamespace(dataprocessor=dp), pole)
    assert (same.attach, moved.attach, new.attach) == ('hinge_upper', '', '')
