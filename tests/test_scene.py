"""뷰포트 장면(core/drawing/scene.py)이 도면(DXF)과 같은 좌표를 그리는지"""
import contextlib
import io

import numpy as np
import pytest

from core.drawing.scene import Scene, plan_scene, profile_scene
from core.drawing.settings import LAYERS, DrawingSettings
from core.pole import pole_units
from tools import headless


CASE = 'tests/regression_cases/synthetic_double_rail_150/case.json'


@pytest.fixture(scope='module')
def runner():
    with contextlib.redirect_stdout(io.StringIO()):
        r = headless.build_runner(headless.load_config(CASE))
        r.run()
    return r


def dxf_segments(doc, key, scale=1.0):
    return sorted((round(e.dxf.start.x, 4), round(e.dxf.start.y / scale, 4), round(e.dxf.end.x, 4),
                   round(e.dxf.end.y / scale, 4)) for e in doc.modelspace().query(f'LINE[layer=="{LAYERS[key][0]}"]'))


def scene_segments(scene, key):
    points = scene.segments.get(key, np.zeros((0, 2))).reshape(-1, 4)
    return sorted(tuple(round(float(v), 4) for v in row) for row in points)


WIRES = ('contact', 'messenger', 'inactive', 'feeder', 'protect', 'flowstop', 'other_wire')


def assert_same(a, b):
    assert len(a) == len(b)
    assert np.allclose(np.array(a or [[0]]), np.array(b or [[0]]), atol=2e-4)


def test_plan_matches_drawing(runner):
    pytest.importorskip('ezdxf')
    from core.drawing.plan_profile import draw_plan
    doc, scene = draw_plan(runner, DrawingSettings()), plan_scene(runner)
    assert scene_segments(scene, 'contact')
    for key in WIRES + ('bracket',):
        assert_same(scene_segments(scene, key), dxf_segments(doc, key))
    assert len(doc.modelspace().query('CIRCLE')) == len(scene.coords) == len(scene.units)


def test_profile_matches_drawing(runner):
    pytest.importorskip('ezdxf')
    from core.drawing.plan_profile import draw_profile
    settings = DrawingSettings()
    for track in runner.poledata:
        doc, scene = draw_profile(runner, track, settings), profile_scene(runner, track)
        assert scene_segments(scene, 'contact')
        for key in WIRES:
            assert_same(scene_segments(scene, key), dxf_segments(doc, key, settings.exaggeration))


def test_nearest_and_index(runner):
    scene = plan_scene(runner)
    track, unit = scene.units[5]
    x, y = scene.coords[5]
    assert scene.nearest(x + 0.1, y)[0] == 5
    assert scene.index_of(track, unit.key) == 5
    assert scene.index_of(track, 'none|') is None
    assert Scene().nearest(0, 0) == (None, float('inf'))
    assert len(scene.units) == sum(len(pole_units.track_units(p)) for p in runner.poledata.values())


def test_profile_of_unknown_track_is_empty(runner):
    assert len(profile_scene(runner, 'rail99').coords) == 0
