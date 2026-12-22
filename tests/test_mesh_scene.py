"""새 화면 단면·3D 메시 (xref_module/preview/mesh_scene.py): 미리보기 창과 같은 배치, 노선 좌표 변환"""
import contextlib
import io

import numpy as np
import pytest

from core.alignment.alignment import as_alignment
from core.drawing.scene import section_wires, space_scene
from core.model_rebuilder import alignment_for
from core.station.portal import track_offset
from tests.test_cantilever350_poles import run_350
from tools import headless
from xref_module.objmodel.transform import Transform
from xref_module.preview import mesh_scene as ms
from xref_module.preview.category import PreviewCategory
from xref_module.preview.previe_assembler import PreviewAssembler
from xref_module.preview.preview_item import PreviewItem
from xref_module.vector3.vector3 import Vector3

CASE = 'tests/regression_cases/synthetic_double_rail_150/case.json'


@pytest.fixture(scope='module')
def double():
    with contextlib.redirect_stdout(io.StringIO()):
        r = headless.build_runner(headless.load_config(CASE))
        r.run()
    return r


@pytest.fixture(scope='module')
def parametric():
    return run_350()


def vertices_of(layer):
    return np.array([(v.x, v.y, v.z) for m in layer.mesh.meshes for v in m.vertices])


def test_place_matches_preview_window():
    lines = ['CreateMeshBuilder', 'AddVertex,1,2,3', 'AddVertex,4,5,6', 'AddVertex,-1,0,2', 'AddFace,0,1,2']
    transform = Transform(x=1.5, y=-0.5, z=6, rotation=30, roll=7, pivot=Vector3(4.3, 0, 0))
    item = PreviewItem(path='<x>', lines=lines, transform=transform, category=PreviewCategory.POLE)
    expected = vertices_of(PreviewAssembler.load_items([item])[0])
    assert np.allclose(ms.place(ms._template(lines)[0], transform), expected)


def test_section_has_same_shapes_as_preview(parametric):
    pole = next(p for p in parametric.poledata['main'] if p.structure == '토공' and p.section is None)
    service = ms.CachedPreviewService(parametric)
    preview = service.build(pole, 0, mode='single', offset_x=0.0)
    merged = ms.section_meshes(parametric, service, pole).merged()
    assert {'POLE', 'BRACKET', 'TRACK', 'STRUCTURE'} <= set(merged)
    for category, (vertices, triangles, edges) in merged.items():
        expected = np.vstack([vertices_of(o) for o in preview.objects if o.category == category])
        assert np.allclose(vertices, expected)
        assert triangles.max() < len(vertices) and edges.max() < len(vertices)


def test_section_shows_all_tracks_at_station(double):
    pole = double.poledata['main'][5]
    scene, _ = ms.section_scene(double, ms.CachedPreviewService(double), pole)
    assert {t for t, _ in scene.units} == {'main', 'sub'}
    x = dict(zip((t for t, _ in scene.units), scene.coords[:, 0]))
    sub = next(p for p in double.poledata['sub'] if p.pos == pole.pos)
    assert x['main'] == pytest.approx(pole.gauge)
    assert x['sub'] == pytest.approx(track_offset(double, 'sub', pole.pos) + sub.gauge)
    assert len(scene.points['contact']) == 2
    assert len(section_wires(double, 'main', pole.pos)['contact']) == 1


def test_section_wires_only_that_station(double):
    assert section_wires(double, 'main', -999) == {}


def test_space_meshes_stand_at_poles(parametric):
    scene = space_scene(parametric)
    service = ms.CachedPreviewService(parametric)
    for k in (3, len(scene.units) - 5):
        unit = scene.units[k][1]
        pos = unit.pole.pos
        masts = ms.space_meshes(parametric, service, pos, pos).merged()['POLE'][0]
        middle = (masts.min(axis=0) + masts.max(axis=0)) / 2
        assert np.hypot(*(middle - scene.coords[k])[:2]) < 0.6
        al = as_alignment(alignment_for(parametric, 'main'))
        assert masts[:, 2].max() > al.elevation(pos) + 5


def test_space_wires_follow_track_height(double):
    scene = space_scene(double)
    al = as_alignment(alignment_for(double, 'main'))
    pole = double.poledata['main'][5]
    x, y = al.offset_point(pole.pos, 0)
    contact = scene.segments['contact']
    near = contact[np.hypot(contact[:, 0] - x, contact[:, 1] - y) < 1.0]
    assert len(near) and np.allclose(near[:, 2] - al.elevation(pole.pos), 5.0, atol=0.6)


def test_missing_and_broken_objects_are_listed(double, tmp_path):
    service = ms.CachedPreviewService(double)
    broken = PreviewItem(path=str(tmp_path / 'none.csv'), transform=Transform(), category=PreviewCategory.POLE)
    result = ms.MeshSet()
    result.add(service, [broken, broken], ['없는 이름', '없는 이름'])
    assert result.missing[0] == '없는 이름' and len(result.missing) == 2 and not result.parts


def test_find_remembers_missing_names(double, monkeypatch):
    calls = []
    monkeypatch.setattr(ms.PreviewService, 'find', lambda self, name, index=None: calls.append(name))
    service = ms.CachedPreviewService(double)
    assert service.find('없음') is None and service.find('없음') is None
    assert calls == ['없음']
