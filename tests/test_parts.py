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
                           'CaKo250-OpG3.5-I', 'CaKo250-OpG3.5-O',    # 레거시 메시 — AJ형 복사로 교체 예정 (사용자)
                           '지선기초_토공'}            # 앵커 고리가 블록 상단(top) 위로 나옴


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
             (1298, 'CAKO250-OPG3.5-AJ-I'), (1299, 'CAKO250-OPG3.5-AJ-O'), (1280, '곡선당김금구'),
             (1283, '곡선당김금구R'), (1325, 'CAKO250-Tn-AJ-I'), (1326, 'CAKO250-Tn-AJ-O')]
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


def _hung(stagger, rotation=0, gauge=-3.0, h=5.2, arm='A'):
    from types import SimpleNamespace
    from core.bracket.bracket_data import BracketDATA
    from core.bracket.fitting_data import FittingDATA
    from core.mast.mast_accessory.mast_accessory import MastAccessory
    from enums.component_role import ComponentRole
    bracket = BracketDATA(bracket_type='I', index=1, offset=(0, 0), rotation=rotation, bracket_name='B')
    bracket.fittings.append(FittingDATA(index=2, label=arm, offset=(stagger, h), rotation=rotation,
                                        role=ComponentRole.FIT_STEADY))
    band = MastAccessory(name='E', index=10, offset=(gauge, 0), rotation=rotation, attach='hinge_upper')
    return SimpleNamespace(brackets=[bracket], mast=SimpleNamespace(accessories=[band]), equipments=[]), bracket, band


_HUNG_ENTRIES = {
    'B': {'kind': 'bracket', 'ports': {'hinge_upper': [-2.766, 6.3, 0], 'hinge_lower': [-2.766, 5.1, 0]},
          'segments': {'steady_arm': [[-1.586, 5.5855, 0], [-0.038, 5.5855, 0]]}},
    'A': {'kind': 'steady_arm', 'ports': {'registration': [0, 0, 0], 'clamp': [-0.633, 0.3855, 0]}},
    'E': {'kind': 'band', 'ports': {'axis': [0, 0, 0], 'ear': [0.234, 0, 0]}},
}
_HUNG = PartCatalog(_HUNG_ENTRIES)
_HUNG_LIB = _Lib({1: 'B', 2: 'A', 10: 'E'})


def test_bracket_hangs_between_steady_arm_and_band():
    """시공 순서: 곡선당김금구(전차선) → 브래킷 y, 밴드(기둥) → 브래킷 x, 브래킷 고리 → 밴드 y.
    편위는 훅을 지지관(구간 포트)을 따라 밀어 맞춘다 — 지지관 밖이면 편위 조정 범위 초과"""
    from core.parts.bands import assemble_pole
    from core.parts.brackets import arm_misfits
    for gauge, rotation, stagger in ((-3.0, 0, -0.2), (3.0, 180, 0.2)):
        pole, bracket, band = _hung(stagger, rotation, gauge)
        assemble_pole(pole, _HUNG_LIB, _HUNG)
        assert bracket.offset == (0, 0) and band.offset == (gauge, 6.3)            # 설계 높이·게이지면 그대로
        assert arm_misfits(pole, _HUNG_LIB, _HUNG, 0.02) == []
    pole, bracket, band = _hung(-0.2, h=5.5)                                           # 전차선이 0.3 높으면
    assemble_pole(pole, _HUNG_LIB, _HUNG)
    assert bracket.offset == (0, 0.3) and band.offset == (-3.0, 6.6)                  # 브래킷·밴드가 따라 오름
    pole, bracket, band = _hung(-0.2, gauge=-3.4)                                      # 기둥이 0.4 멀면
    assemble_pole(pole, _HUNG_LIB, _HUNG)
    assert bracket.offset == (-0.4, 0)                                                # 브래킷 고리가 밴드에 붙음
    assert arm_misfits(pole, _HUNG_LIB, _HUNG, 0.02) == []                            # 훅은 지지관 안 (-1.986 ~ -0.438 에 -0.833)
    pole, bracket, band = _hung(0.65)                                                  # 편위가 지지관을 벗어나면
    assemble_pole(pole, _HUNG_LIB, _HUNG)
    (found,) = arm_misfits(pole, _HUNG_LIB, _HUNG, 0.02)
    assert found[:2] == ('B', 'A') and abs(found[2] - 0.055) < 1e-9
    pole, bracket, band = _hung(-0.2, gauge=-3.4)
    bracket.fixed = True                                                              # 사용자가 정한 브래킷은 그대로
    assemble_pole(pole, _HUNG_LIB, _HUNG)
    assert bracket.offset == (0, 0)


def test_real_route_brackets_unchanged_and_follow_steady_arm():
    """합성 노선 + CaKo250 카탈로그: 브래킷은 지금 위치 그대로 (출력 동일), 곡선당김금구를 옮기면 브래킷·밴드가 따라감"""
    from core.pole import pole_edit as pe
    runner = _synthetic_with_brackets()
    assert runner.assembly_errors == []
    pole = next(p for p in runner.poledata['main'] if p.mast is not None and _bands(p) and p.brackets
                and p.brackets[0].fittings)
    bracket = pole.brackets[0]
    assert bracket.offset in ((0, 0), (0.0, 0.0))
    arm = next(i for i, f in enumerate(bracket.fittings) if '곡선당김' in str(f.label))
    x, y = bracket.fittings[arm].offset
    up = _bands(pole)['hinge_upper'].offset[1]
    pe.set_component(runner, pole, f'br:0/fit:{arm}', offset=(x, y + 0.1))
    assert bracket.offset[1] == 0.1 and _bands(pole)['hinge_upper'].offset[1] == round(up + 0.1, 6)


def test_legacy_brackets_keep_user_positions():
    """구버전 .dat (fixed 없음): x 가 0 이 아니거나 훅 높이가 지지관과 다른 브래킷은 사용자가 고친 것 → 고정"""
    from types import SimpleNamespace
    from unittest import mock
    from core.model_rebuilder import _mark_legacy_brackets
    poles = []
    for offset in ((0, 0), (0.1, 0), (0, 0.2)):
        pole, bracket, _ = _hung(-0.2)
        bracket.offset = offset
        del bracket.__dict__['fixed']
        poles.append(pole)
    with mock.patch('core.parts.catalog.load_catalog', return_value=_HUNG):
        for pole in poles:
            _mark_legacy_brackets(SimpleNamespace(idxlib=_HUNG_LIB), pole)
    assert [p.brackets[0].fixed for p in poles] == [False, True, True]


_FRAMED = PartCatalog({
    **_HUNG_ENTRIES,
    'F': {'kind': 'spreader', 'ports': {'axis': [0, 0, 0], 'ear_upper_front': [0.253, 6.3, -0.528],
                                        'ear_upper_rear': [0.253, 6.3, 0.528], 'ear_lower_front': [0.253, 5.1, -0.528],
                                        'ear_lower_rear': [0.253, 5.1, 0.528]}},
})


def test_paired_brackets_hang_on_spreader_ears():
    """평행 개소: 브래킷 x = 평행틀 귀 (밴드 대신), 평행틀 y = 브래킷 고리, 측점 = ±귀 z (카탈로그 없으면 예전 상수)"""
    from core.equipment.equipment_data import EquipmentDATA
    from core.parts.bands import assemble_pole
    from core.parts.frames import frame_misfits, half_spacing
    for gauge, rotation in ((-3.0, 0), (3.0, 180)):
        pole, bracket, band = _hung(-0.2 if rotation == 0 else 0.2, rotation, gauge, h=5.5)
        pole.mast.accessories = []
        frame = EquipmentDATA(name='F', index=20, offset=(gauge, 0), rotation=rotation, type='평행틀',
                              attach='hinge_upper')
        pole.equipments = [frame]
        assemble_pole(pole, _HUNG_LIB, _FRAMED)
        m = -1 if rotation else 1
        assert bracket.offset == (round(m * 0.019, 6), 0.3)                   # 귀 0.253 (브래킷은 0.234 기준), 전차선 +0.3
        assert frame.offset == (gauge, 0.3)                                    # 평행틀이 브래킷 고리를 따라 오름
        assert frame_misfits(pole, _HUNG_LIB, _FRAMED, 0.02) == []
        assert half_spacing(pole, 0.8, _HUNG_LIB, _FRAMED) == 0.528
    frame.offset, frame.attach = (gauge, 0.1), ''                              # 사용자가 옮긴 평행틀은 그대로 → 어긋남 보고
    assemble_pole(pole, _HUNG_LIB, _FRAMED)
    assert frame.offset == (gauge, 0.1)
    (found,) = [f for f in frame_misfits(pole, _HUNG_LIB, _FRAMED, 0.02) if f[2] == 'hinge_upper']
    assert abs(found[4] - 0.2) < 1e-9
    frame.name, frame.index = '터널평행틀', 99                                 # 카탈로그에 없는 평행틀 → 예전 상수
    assert half_spacing(pole, 0.8, _HUNG_LIB, _FRAMED) == 0.8


def test_aj_middle_stations_follow_spreader_ears():
    """에어조인트 3호주: 1.6M 평행틀 귀 ±0.828 (사용자 결정 — 메시 값, 예전 0.8). 틀이 없으면(터널) 예전 0.8"""
    from types import SimpleNamespace
    from core.equipment.equipment_data import EquipmentDATA
    from core.pole.pole_units import bracket_stations
    from enums.section_type import SectionType
    pole = SimpleNamespace(brackets=['a', 'b'], section=SectionType.AJ_MIDDLE, twin=None,
                           equipments=[EquipmentDATA(name='일반철도용_평행틀-G3.5-1.6M', index=535, type='평행틀')])
    assert bracket_stations(pole) == [('a', -0.828), ('b', 0.828)]
    pole.equipments[0].name = '일반철도용_평행틀-G3.0-1M'
    assert bracket_stations(pole) == [('a', -0.528), ('b', 0.528)]
    pole.equipments = []
    assert bracket_stations(pole) == [('a', -0.8), ('b', 0.8)]


def test_legacy_frames_follow_unless_moved():
    from types import SimpleNamespace
    from core.equipment.equipment_data import EquipmentDATA
    from core.model_rebuilder import _mark_legacy_frames
    frames = [EquipmentDATA(name='F', index=1, offset=o, type='평행틀') for o in ((-3.0, 0), (-3.0, 0.2))]
    for f in frames:
        del f.__dict__['attach']
    _mark_legacy_frames(SimpleNamespace(gauge=-3.0, equipments=frames))
    assert [f.attach for f in frames] == ['hinge_upper', '']


def test_hanger_meets_beam():
    """정거장 하수강 높이 = 빔에 걸리는 점 (트러스빔·트러스라멘빔: 'beam' 포트 = 빔 윗면, 강관빔: 위끝 = 빔 아랫면).
    트러스·라멘은 예전 데이터셋 표(station.hanger_y 0 / 4.815)와 같다. 카탈로그에 없으면 표"""
    from core.station.mesh import PIPE_BEAM
    from core.station.station_processor import hanger_y
    lib = _Lib({1318: 'H하수강', 748: 'H하수강-트러스라멘빔용', 9: '없는하수강'})
    settings = {'hanger_y': {'트러스라멘빔': 4.815, '강관빔': 0.5}, 'pipe_beam': []}
    assert hanger_y(settings, '트러스빔', 1318, lib) == 0
    assert hanger_y(settings, '트러스라멘빔', 748, lib) == 4.815
    assert hanger_y(settings, '강관빔', 1318, lib, 12.0) == round(PIPE_BEAM['bottom'] - 7.993, 6)
    assert hanger_y(settings, '강관빔', 9, lib) == 0.5


def test_brackets_must_hang_within_hanger():
    from core.mast.mastdata import Mast
    from core.parts.checks import hanger_violations
    from enums.component_role import ComponentRole
    catalog = PartCatalog({**_HUNG_ENTRIES, 'H': {'kind': 'hanger', 'ports': {'base': [0, 4.893, 0], 'top': [0, 7.993, 0]}}})
    lib = _Lib({1: 'B', 2: 'A', 30: 'H'})
    pole, bracket, _ = _hung(-0.2)
    pole.mast = Mast(name='H', index=30, offset=(-2.1, 0), rotation=0, base=None, accessories=[],
                     role=ComponentRole.HANGER)
    assert hanger_violations(pole, lib, catalog) == []
    pole.mast.offset = (-2.1, 0.4)                                # 하수강이 올라가 하부 고리 5.1 이 아래끝 5.293 밖
    (found,) = hanger_violations(pole, lib, catalog)
    assert found[1] == 'hinge_lower' and abs(found[3] - 5.293) < 1e-9


def test_messenger_fitting_rests_on_upper_pipe():
    """조가선 지지금구 'pipe'(조가선 아래 0.1)가 브래킷 상부 파이프(구간 포트, 6.3)에 걸려야 한다 — 점검만.
    가고가 다르면 높이 어긋남, 편위가 파이프 끝을 넘으면 범위 초과"""
    from core.bracket.fitting_data import FittingDATA
    from core.parts.brackets import messenger_misfits
    from enums.component_role import ComponentRole
    entries = {**_HUNG_ENTRIES,
               'M': {'kind': 'messenger_fitting', 'ports': {'wire': [0, 0, 0], 'pipe': [0, -0.1, 0]}}}
    entries['B'] = {**entries['B'], 'segments': {**entries['B']['segments'],
                                                 'messenger': [[-2.766, 6.3, 0], [0.254, 6.3, 0]]}}
    catalog, lib = PartCatalog(entries), _Lib({1: 'B', 2: 'A', 3: 'M'})
    pole, bracket, _ = _hung(-0.2)
    mw = FittingDATA(index=3, label='M', offset=(-0.2, 6.4), rotation=0, role=ComponentRole.FIT_MW)
    bracket.fittings.append(mw)
    assert messenger_misfits(pole, lib, catalog, 0.02) == []
    mw.offset = (-0.2, 6.5)                                             # 가고 1.3 → 파이프 위 0.1 에 뜸
    ((_, _, dx, dy),) = messenger_misfits(pole, lib, catalog, 0.02)
    assert dx == 0 and abs(dy - 0.1) < 1e-9
    mw.offset = (0.3, 6.4)                                              # 파이프 끝 0.254 를 넘는 편위
    ((_, _, dx, dy),) = messenger_misfits(pole, lib, catalog, 0.02)
    assert abs(dx - 0.046) < 1e-9


def test_tunnel_bracket_meets_tunnel_hanger():
    """터널: 하수강을 먼저 앵커하고 Tn 브래킷 지지금구 면(hanger_upper)을 하수강 플랜지 면(face)에 맞댄다 (사용자 결정).
    하수강은 일반 터널은 기둥 자리(Mast), 에어조인트 터널은 브래킷 금구(역할 HANGER)"""
    from core.bracket.bracket_data import BracketDATA
    from core.bracket.fitting_data import FittingDATA
    from core.mast.mastdata import Mast
    from core.parts.brackets import place_tunnel, tunnel_misfits
    from types import SimpleNamespace
    from enums.component_role import ComponentRole
    catalog = PartCatalog({
        'T': {'kind': 'bracket', 'ports': {'hanger_upper': [-2.014, 5.7485, 0], 'hanger_lower': [-2.014, 4.9455, 0]}},
        'H': {'kind': 'hanger', 'ports': {'face': [0.075, 0, 0], 'top': [0, 7.728, 0], 'bottom': [0, 4.728, 0]}}})
    lib = _Lib({1: 'T', 9: 'H'})
    for gauge, rotation in ((-2.15, 0), (2.15, 180)):
        bracket = BracketDATA(bracket_type='I', index=1, offset=(0, 0), rotation=rotation, bracket_name='T')
        hanger = Mast(name='H', index=9, offset=(gauge, 0), rotation=rotation, base=None, accessories=[],
                      role=ComponentRole.HANGER)
        pole = SimpleNamespace(brackets=[bracket], mast=hanger, equipments=[])
        assert len(tunnel_misfits(pole, lib, catalog, 0.02)) == 2                 # 메시대로면 6.1cm 떠 있음
        assert place_tunnel(pole, lib, catalog) == 1
        m = -1 if rotation else 1
        assert bracket.offset == (round(m * -0.061, 6), 0)                       # 하수강 쪽으로
        assert tunnel_misfits(pole, lib, catalog, 0.02) == []
    pole.mast = None                                                             # 에어조인트 터널: 브래킷 금구로 단 하수강
    bracket.offset = (0, 0)
    bracket.fittings.append(FittingDATA(index=9, label='H', offset=(2.15, 0), rotation=180, role=ComponentRole.HANGER))
    place_tunnel(pole, lib, catalog)
    assert bracket.offset == (0.061, 0)
    bracket.offset = (0.061, 3.0)                                                # 하수강 위끝 밖
    (found, *_) = tunnel_misfits(pole, lib, catalog, 0.02)
    assert found[2] == 'hanger_upper' and found[6] == 7.728


def _feeder_pole(name, gauge, rotation, structure, side, wire_offsets=None):
    from types import SimpleNamespace

    from core.equipment.equipment_data import EquipmentDATA
    from enums.component_role import ComponentRole
    feeder = EquipmentDATA(name=name, index=1, offset=(gauge, 0), rotation=rotation, type='급전선설비',
                           role=ComponentRole.FEEDER)
    return SimpleNamespace(equipments=[feeder], structure=structure, side=side, wire_offsets=wire_offsets,
                           next_pole=None, next_structure=structure, next_side=side)


def test_feeder_af_port_reproduces_dataset_offset():
    """3c: 급전선 시점 = 급전선설비 af 포트 — 표준 건식게이지에서 데이터셋 wire.offset.AF 와 같은 점"""
    from core.parts.feeders import feeder_af
    from core.wire.feeder_offset import _dataset_offset, wire_offsets
    data = _dataset(250)
    cases = [('급전선현수조립체-폴리머애자', -3.0, 0, '토공', -1), ('급전선현수조립체-폴리머애자', 3.0, 180, '토공', 1),
             ('급전선현수조립체-폴리머애자', -3.5, 0, '교량', -1), ('급전선지지조립체-터널용', -2.15, 0, '터널', 1),
             ('급전선지지조립체-터널용', 2.15, 180, '터널', -1)]
    for name, gauge, rotation, structure, side in cases:
        pole = _feeder_pole(name, gauge, rotation, structure, side)
        assert feeder_af(pole) == _dataset_offset(data.get_af_offset, structure, side)
    pole = _feeder_pole('급전선현수조립체-폴리머애자', -3.2, 0, '토공', -1)         # 비표준 게이지 → 설비를 따라감
    pole.next_pole = _feeder_pole('급전선현수조립체-폴리머애자', 3.3, 180, '토공', 1)
    assert wire_offsets(pole, 'AF', data.get_af_offset) == ((-1.837, 7.228381), (1.937, 7.228381))
    pole.equipments[0].name = '모르는설비'                                     # 카탈로그에 없으면 데이터셋
    assert wire_offsets(pole, 'AF', data.get_af_offset)[0] == (-1.637, 7.228381)
    assert wire_offsets(pole, 'FPW', data.get_fpw_offset)[0] == _dataset_offset(data.get_fpw_offset, '토공', -1)
    # 4단계: 데이터셋 wire.offset.AF 는 대체값 — 없어도 포트가 있으면 그대로, 둘 다 없으면 이유를 알리는 오류
    del data.dataset['wire']['offset']['AF']
    assert data.get_af_offset('토공') is None
    pole.equipments[0].name = '급전선현수조립체-폴리머애자'
    assert wire_offsets(pole, 'AF', data.get_af_offset)[0] == (-1.837, 7.228381)
    pole.equipments[0].name = '모르는설비'
    with pytest.raises(ValueError, match='wire.offset.AF.토공'):
        wire_offsets(pole, 'AF', data.get_af_offset)


def test_feeder_af_port_350():
    """350급 급전선설비(597 토공·898 교량)도 af 포트 — 표준 건식게이지에서 데이터셋 wire.offset.AF 와 같은 점.
    터널(598)은 카탈로그에 없어 데이터셋"""
    from core.parts.feeders import feeder_af
    from core.wire.feeder_offset import _dataset_offset, wire_offsets
    data = _dataset(350)
    cases = [('급전선현수애자지지물조립체-토공', -3.267, 0, '토공', -1), ('급전선현수애자지지물조립체-토공', 3.267, 180, '토공', 1),
             ('급전선현수애자지지물조립체-교량', -3.5156, 0, '교량', -1), ('급전선현수애자지지물조립체-교량', 3.5156, 180, '교량', 1)]
    for name, gauge, rotation, structure, side in cases:
        assert feeder_af(_feeder_pole(name, gauge, rotation, structure, side)) == \
            _dataset_offset(data.get_af_offset, structure, side)
    pole = _feeder_pole('급전선현수애자지지물조립체-토공', -3.4, 0, '토공', -1)       # 비표준 게이지 → 설비를 따라감
    assert wire_offsets(pole, 'AF', data.get_af_offset)[0] == (-4.489, 6.154)
    tunnel = _feeder_pole('급전선현수애자지지물조립체-터널', 2.295, 180, '터널', -1)
    assert feeder_af(tunnel) is None
    assert wire_offsets(tunnel, 'AF', data.get_af_offset)[0] == (1.598, 8.067)


def test_feeder_frame_ports_and_misfit():
    """정거장 전주대용물: 바닥 beam 7.96, 현수점 1선 (0, 8.76) / 2선 (±0.6, 8.83). 지정 AF 가 현수점에서 떨어지면 보고"""
    from core.parts.feeders import describe_feeder, feeder_misfits, frame_ports
    catalog = load_catalog()
    assert frame_ports(catalog.get('전주대용물-1선용')) == {'beam': 7.96, 'af': [(0.0, 8.76)]}
    assert frame_ports(catalog.get('전주대용물-2선용')) == {'beam': 7.96, 'af': [(-0.6, 8.83), (0.6, 8.83)]}
    assert frame_ports(catalog.get('급전선현수조립체-폴리머애자')) is None
    pole = _feeder_pole('전주대용물-2선용', 1.0, 0, '토공', 1, wire_offsets={'AF': (0.4, 9.13)})
    pole.equipments[0].offset = (1.0, 0.3)
    assert feeder_misfits(pole, None, catalog, 0.02) == []                     # 왼쪽 현수점 (1 − 0.6, 8.83 + 0.3)
    pole.wire_offsets = {'AF': (0.4, 9.0)}
    (found,) = feeder_misfits(pole, None, catalog, 0.02)
    assert abs(found[3] - 0.13) < 1e-9 and '0.130m' in describe_feeder(found)
    pole.wire_offsets = None                                                   # 지정값 없음 → 포트에서 나오므로 점검 안 함
    assert feeder_misfits(pole, None, catalog, 0.02) == []


def test_tension_ports_reproduce_constants():
    """3d: 무효선 끝 = 장력장치·인류장치 cw·mw 포트 (지금 상수와 같은 값), 흐름방지선 끝 = 흐름방지장치 wire 포트 5.7.
    건넘선처럼 한 전주에 장력장치가 여럿이면 x 가 가까운 것, 카탈로그에 없으면 {} / 기본값"""
    import inspect
    from types import SimpleNamespace

    from core.equipment.equipment_data import EquipmentDATA
    from core.parts.anchors import anticreep_height, tension_geometry
    from core.wire.as_wire_processor import SHORT_TENSION
    from enums.component_role import ComponentRole
    from utils.comom_util import initialrize_tenstion_device

    def device(name, role, x=-3.0, y=0.0):
        return EquipmentDATA(name=name, index=1, offset=(x, y), rotation=183.2, role=role)

    defaults = {k: p.default for k, p in inspect.signature(initialrize_tenstion_device).parameters.items()
                if k in ('tension_device_length', 'cw_height', 'mw_height')}
    pole = SimpleNamespace(equipments=[device('스프링식자동장력조절장치', ComponentRole.TENSION)])
    assert tension_geometry(pole) == defaults
    pole = SimpleNamespace(equipments=[device('인류장치_강관주용', ComponentRole.DEAD_END)])
    assert tension_geometry(pole) == {**SHORT_TENSION, 'tension_device_length': 4.0}
    pole = SimpleNamespace(equipments=[device('스프링식자동장력조절장치', ComponentRole.TENSION, x=-2.0),
                                       device('스프링식자동장력조절장치', ComponentRole.TENSION, x=1.5, y=0.2)])
    assert tension_geometry(pole, x=1.4)['cw_height'] == 5.763936                # 가까운 장치 (올린 0.2 포함)
    assert tension_geometry(SimpleNamespace(equipments=[device('모르는장치', ComponentRole.TENSION)])) == {}
    assert tension_geometry(None) == {}
    pole = SimpleNamespace(equipments=[device('흐름방지장치_강관주용', ComponentRole.ANTICREEP)])
    assert anticreep_height(pole, 9.9) == 5.7 and anticreep_height(SimpleNamespace(equipments=[]), 9.9) == 9.9


def test_fpw_type_a_follows_lower_band():
    """보호선 타입 A: 가동브래킷용 하부 밴드 fpw 포트 (기둥 뒤 0.239, 밴드 높이) — 밴드가 브래킷을 따라 오르면 보호선도.
    이은 경간만 (첫 실행은 양 끝 데이터셋), 하부 밴드 없음·타입 B 는 데이터셋"""
    from types import SimpleNamespace

    from core.mast.mast_accessory.mast_accessory import MastAccessory
    from core.parts.feeders import fpw_port
    from core.wire.feeder_offset import wire_offsets
    from enums.component_role import ComponentRole
    data = _dataset(250)

    def pole(gauge, rotation, structure, side, band_y):
        bands = [] if band_y is None else [MastAccessory(name='가동브래킷용밴드4호_P10', index=691, rotation=rotation,
                                                         offset=(gauge, band_y), role=ComponentRole.BAND_BRACKET,
                                                         spec='하부')]
        return SimpleNamespace(mast=SimpleNamespace(accessories=bands), equipments=[], structure=structure, side=side,
                               wire_offsets=None, next_pole=None, next_structure=structure, next_side=side)

    assert fpw_port(pole(-3.0, 0, '토공', -1, 5.1)) == (-3.239, 5.1)             # 데이터셋 토공 (3.239, 5.1) 과 같은 점
    assert fpw_port(pole(3.5, 180, '교량', 1, 4.9)) == (3.739, 4.9)
    assert (data.get_fpw_offset('교량')['x'], data.get_fpw_offset('교량')['y']) == (3.739, 4.9)   # 데이터셋 오타 수정
    a, b = pole(-3.0, 0, '토공', -1, 5.3), pole(-3.5, 0, '교량', -1, 4.9)          # a 밴드가 브래킷을 따라 0.2 오름
    assert wire_offsets(a, 'FPW', data.get_fpw_offset) == ((-3.239, 5.1), (-3.239, 5.1))    # 잇기 전: 데이터셋
    a.next_pole = b
    assert wire_offsets(a, 'FPW', data.get_fpw_offset) == ((-3.239, 5.3), (-3.739, 4.9))
    assert wire_offsets(a, 'FPW', data.get_fpw_offset, fpw_mount='B')[0] == (-3.239, 5.1)
    a.mast.accessories = []                                                    # 평행틀 개소 (하부 밴드 없음) → 데이터셋
    assert wire_offsets(a, 'FPW', data.get_fpw_offset)[0] == (-3.239, 5.1)
    assert data.get_fpw_mount() == 'A'
    data.dataset['wire']['fpw_mount'] = 'c'
    with pytest.raises(ValueError):
        data.get_fpw_mount()


def test_fpw_type_b_band():
    """보호선 타입 B 독립 밴드 (KR DR E-03270-02 비절연보호선용 1호): 기둥 축·데이터셋 보호선 높이, 보호선 x = 밴드 fpw 포트.
    타입 A 하부 밴드보다 먼저. 인덱스 기본값 P10 1113·P12 1114, 350급 H형주는 없음"""
    from types import SimpleNamespace

    from core.mast.mast_accessory.accessory_builder import AccessoryBuilder
    from core.parts.feeders import fpw_port
    from enums.component_role import ComponentRole, infer_role
    data = _dataset(250)
    assert (data.get_fpw_band_index('P10'), data.get_fpw_band_index('P12'), data.get_fpw_band_index('H300')) == \
        (1113, 1114, None)
    del data.dataset['mast']['band']['index']['보호선용']                       # 구버전 커스텀 데이터셋 → 기본값
    assert data.get_fpw_band_index('P12') == 1114
    (band,) = AccessoryBuilder.fpw_band(data, _Lib({}), 'P12', '교량', 180, 3.5)
    assert (band.name, band.index, band.offset, band.role, band.spec) == \
        ('비절연보호선용밴드1호_P12', 1114, (3.5, 4.9), ComponentRole.BAND_FPW, 'P12')
    lower = AccessoryBuilder.build(data, _Lib({691: '가동브래킷용밴드4호_P10'}), '가동브래킷용', 'P10', '교량', 180, 3.5)
    lower = [b for b in lower if b.spec == '하부']
    lower[0].offset = (3.5, 5.2)                                               # 하부 밴드가 브래킷을 따라 오름
    pole = SimpleNamespace(mast=SimpleNamespace(accessories=lower))
    assert fpw_port(pole) == (3.739, 5.2) and fpw_port(pole, 'B') is None      # 타입 A 는 하부 밴드, B 는 독립 밴드만
    pole.mast.accessories = lower + [band]
    assert fpw_port(pole) == fpw_port(pole, 'B') == (3.739, 4.9)               # 독립 밴드가 있으면 그것
    assert AccessoryBuilder.fpw_band(_dataset(350), None, 'H300', '토공', 0, -3.0) == []
    assert infer_role('acc', SimpleNamespace(index=None, name='비절연보호선용밴드1호_P10')) == (ComponentRole.BAND_FPW, '')


def test_section_mast_gets_fpw_band():
    """구간 전주(가동브래킷용 밴드 없음)와 fpw_mount B 일반 전주에 타입 B 밴드, 터널·타입 A 일반 전주에는 없음"""
    from types import SimpleNamespace

    from core.mast.mast_builder import MASTBuilder
    from enums.component_role import ComponentRole
    data = _dataset(250)

    def roles(structure, section, mount='A'):
        data.dataset['wire']['fpw_mount'] = mount
        pole = SimpleNamespace(structure=structure, section=section, gauge=-3.0)
        mast = MASTBuilder.build(pole, data, _Lib({}), 0)
        return [a.role for a in mast.accessories]

    assert ComponentRole.BAND_FPW in roles('토공', 'AJ1_2')
    assert ComponentRole.BAND_FPW not in roles('토공', None)
    assert ComponentRole.BAND_FPW in roles('토공', None, mount='B')
    assert ComponentRole.BAND_FPW not in roles('터널', 'AJ1_2')


def test_stage4_dataset_keys_removed():
    """포트 조립 4단계: 저장소 데이터셋에서 station.hanger_y 를 뺐다 — 하수강 높이는 카탈로그 포트, 없을 때만 코드 기본값.
    구버전 커스텀 데이터셋(표가 있음)은 그대로 읽힌다"""
    for speed in (150, 250, 350):
        data = _dataset(speed)
        assert 'hanger_y' not in data.dataset['station']
        assert data.get_station_settings()['hanger_y'] == {'트러스라멘빔': 4.815}
    data = _dataset(250)
    data.dataset['station']['hanger_y'] = {'트러스라멘빔': 5.0}
    assert data.get_station_settings()['hanger_y'] == {'트러스라멘빔': 5.0}


def test_legacy_opg_brackets_in_catalog():
    """150급 레거시 OpG 브래킷: 고리 = 데이터셋 밴드 표(토공 6.1/5.1, 교량 6.1/4.9), x = −(G − 0.234) (P10 밴드 귀 → 지금 위치).
    평행틀 귀 간격(1.2·1.4m)과 고리 간격(1.0·1.2m)이 달라 평행틀은 옮기지 않는다 (도면 확인 전 보류)"""
    from types import SimpleNamespace

    from core.bracket.bracket_data import BracketDATA
    from core.equipment.equipment_data import EquipmentDATA
    from core.parts.frames import follow_frames, frame_misfits
    catalog = load_catalog()
    table = _dataset(150).dataset['mast']['band']['yoffset']['가동브래킷용']
    for name, structure, gc in (('G3.0_I_곡선용', '토공', 2.766), ('G3.0_O_곡선용', '토공', 2.766),
                                ('I-G3.5-곡선용', '교량', 3.266), ('O-G3.5-곡선용', '교량', 3.266)):
        spec = catalog.get(name)
        assert spec.port('hinge_upper') == (-gc, table[structure]['상부'], 0.0)
        assert spec.port('hinge_lower') == (-gc, table[structure]['하부'], 0.0)
    lib = _Lib({630: 'G3.0_O_곡선용', 531: '일반철도용_평행틀-G3.0-1M'})
    frame = EquipmentDATA(name='일반철도용_평행틀-G3.0-1M', index=531, offset=(-3.0, 0), type='평행틀', attach='hinge_upper')
    pole = SimpleNamespace(brackets=[BracketDATA(bracket_type='O', index=630, offset=(0, 0), rotation=0)], equipments=[frame], mast=None)
    assert follow_frames(pole, lib, catalog) == 0 and frame.offset == (-3.0, 0)
    (misfit,) = frame_misfits(pole, lib, catalog, 0.02)
    assert misfit[2] == 'hinge_upper' and misfit[4] == pytest.approx(-0.2)


def test_150_frames_match_legacy_brackets():
    """150급 평행틀(1780~1783): 귀 간격 = 레거시 OpG 고리 간격 (KR 표준치수표 가고 960 밴드간격 H) → 평행틀이 브래킷을 따름"""
    from core.parts.frames import EAR, EAR_LOWER
    catalog = load_catalog()
    spreader = _dataset(150).dataset['spreader']
    assert spreader['토공'] == {'1m': 1780, '1.6m': 1781} and spreader['교량'] == {'1m': 1782, '1.6m': 1783}
    for name, bracket in (('일반철도용_평행틀_150-G3.0-1M', 'G3.0_O_곡선용'), ('일반철도용_평행틀_150-G3.0-1.6M', 'G3.0_I_곡선용'),
                          ('일반철도용_평행틀_150-G3.5-1M', 'O-G3.5-곡선용'), ('일반철도용_평행틀_150-G3.5-1.6M', 'I-G3.5-곡선용')):
        frame, br = catalog.get(name), catalog.get(bracket)
        assert frame.port(EAR)[1] == br.port('hinge_upper')[1]
        assert frame.port(EAR_LOWER)[1] == br.port('hinge_lower')[1]


def test_f_bracket_hangs_on_f_ears():
    """KR DR E-03100-16 평행틀 취부도: F형(인상) 브래킷은 I·O형보다 300 위(A–B). 평행틀은 I·O(AJ)형을 따르고 F형은 F 귀에 —
    F형이 첫 브래킷이어도 평행틀이 인상 높이로 올라가지 않는다"""
    from types import SimpleNamespace

    from core.bracket.bracket_data import BracketDATA
    from core.equipment.equipment_data import EquipmentDATA
    from core.parts.frames import follow_frames, frame_misfits
    from enums.component_role import ComponentRole
    catalog = load_catalog()
    lib = _Lib({630: 'G3.0_O_곡선용', 1780: '일반철도용_평행틀_150-G3.0-1M'})
    frame = EquipmentDATA(name='일반철도용_평행틀_150-G3.0-1M', index=1780, offset=(-3.0, 0.3), type='평행틀', attach='hinge_upper')
    f = BracketDATA(bracket_type='F', index=630, offset=(0, 0.3), role=ComponentRole.BRACKET_F)
    aj = BracketDATA(bracket_type='AJ', index=630, offset=(0, 0), role=ComponentRole.BRACKET_AJ)
    pole = SimpleNamespace(brackets=[f, aj], equipments=[frame], mast=None)
    assert follow_frames(pole, lib, catalog) == 1 and frame.offset == (-3.0, 0.0)
    assert frame_misfits(pole, lib, catalog, 0.02) == []
    f.offset = (0, 0.35)                                     # 150급 에어섹션 인상 0.35 = F 귀 + 한 구멍(50mm)
    assert frame_misfits(pole, lib, catalog, 0.02) == []
    f.offset = (0, 0.37)                                     # 구멍 사이 → 가장 가까운 구멍(0.35)에서 2cm 초과 아님(= 허용)
    assert frame_misfits(pole, lib, catalog, 0.02) == []
    f.offset = (0, 0.6)                                      # 구멍 범위(위 0.1) 밖 → 맨 위 구멍(0.4)에서 0.2 — 상·하부 고리 보고
    found = frame_misfits(pole, lib, catalog, 0.02)
    assert [m[2] for m in found] == ['hinge_upper', 'hinge_lower'] and all(m[4] == pytest.approx(0.2) for m in found)


def test_350_brackets_have_hinges():
    """350급 구조물별 대표 브래킷(I/O 곡선용) — 기둥 쪽 위·아래 고리 (애자 끝), 상하 간격 약 1.74~1.78m"""
    from core.parts.catalog import load_catalog
    catalog = load_catalog()
    for structure, gauge in (('토공', 3.267), ('교량', 3.5156), ('터널', 2.295)):
        for io in ('I', 'O'):
            spec = catalog.get(f'{structure}-{io}_곡선용')
            assert spec is not None and spec.has('hinge_upper') and spec.has('hinge_lower')
            up, lo = spec.port('hinge_upper'), spec.port('hinge_lower')
            assert 1.7 < up[1] - lo[1] < 1.8
            assert 0 < gauge + up[0] < 0.4           # 고리는 기둥(지지물) 앞쪽 0.4m 안
