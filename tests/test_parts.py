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
    assert unconfirmed <= {'강관주-P10-8m', '강관주-P12-8M', '강관주-P14-9m', '강관주-P12-7m'}   # 기초 속까지 그린 메시
