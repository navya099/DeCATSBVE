"""소수 경간 파라메트릭 전선 (core/wire/parametric_wire.py, bve/wire_parametric_files.py).
실제 노선 측점이 소수일 때 같은 종류의 가까운 정수 길이 메시를 선로방향으로 늘린 오브젝트를 쓴다"""
import contextlib
import io
import os

import pandas as pd
import pytest

from bve import wire_parametric_files as files
from core.dataset_edit import _check_parametric_blocks
from core.model_rebuilder import alignment_for, rebuild
from core.pole import pole_edit
from core.quantities import bill_of_quantities
from core.tracks import MAIN
from core.wire.parametric_wire import block, decode, limit_parametric_wires, parametric_index, used
from dataset.dataset_getter import DatasetGetter
from tools import headless
from xref_module.index_libmgr import IndexLibrary
from xref_module.path_resolver import PathResolver

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROUTE = os.path.join(ROOT, 'tests', 'regression_cases', 'synthetic_route')
SPANS = {'토공전차선': {n: 100 + n for n in range(1, 64)}, '급전선': {n: 200 + n for n in range(1, 64)}}


def run(speed=150):
    cfg = {'coord': os.path.join(ROUTE, 'bve_coordinates.txt'), 'curve': os.path.join(ROUTE, 'curve_info.txt'),
           'pitch': os.path.join(ROUTE, 'pitch_info.txt'), 'structure': os.path.join(ROUTE, 'structure.xlsx'),
           'speed': speed, 'mode': 'single', 'main_direction': 'L', 'start': 0, 'end': 1200}
    runner = headless.build_runner(cfg)
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    return runner


def _rebuild(runner):
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)


def moved_runner(delta=0.5):
    """토공 일반개소 전주 하나를 소수 측점으로 옮긴 노선"""
    runner = run()
    pole = next(p for p in runner.poledata[MAIN] if p.section is None and p.structure == '토공' and p.pos > 300)
    pole_edit.move_pole(runner, pole, pole.pos + delta, alignment_for(runner, MAIN))
    _rebuild(runner)
    return runner, pole


def test_settings_defaults_and_validation():
    s = DatasetGetter({}).get_wire_parametric()
    assert s == {'index_start': 5000, 'object_dir': 'DeCATSBVE\\전선', 'snap': 0.05, 'step': 0.1, 'max_objects': 1000}
    for bad in ({'index_start': -1}, {'step': 0}, {'step': 2}, {'snap': 0.6}, {'max_objects': 0}, {'object_dir': ''},
                {'snap': True}):
        with pytest.raises(ValueError):
            DatasetGetter({'wire': {'parametric': bad}}).get_wire_parametric()


def test_index_rules():
    g = DatasetGetter({'span_data': SPANS})
    assert g.get_contact_wire_span(50, '토공') == 150
    assert parametric_index(g, '토공전차선', 50.02) == 150
    assert g.get_contact_wire_span(50.04, '토공') == 150            # 정수에서 5cm 이내 → 라이브러리
    assert g.get_contact_wire_span(49.96, '토공') == 150
    assert g.get_contact_wire_span(50.97, '토공') == 151
    index = g.get_contact_wire_span(50.5, '토공')
    start, end = block(g)
    assert start == 5000 and start <= index < end
    assert decode(g, index) == ('토공전차선', 50.5, 50.0, 150)      # 원본 = 가까운 정수 길이
    assert g.get_contact_wire_span(50.46, '토공') == index          # 0.1m 단위로 묶음 (반올림)
    assert decode(g, g.get_feeder_span(50.5))[0] == '급전선'       # 종류마다 다른 인덱스
    assert g.get_feeder_span(50.5) != index
    for bad in (63.5, 0.5, 'x'):                                    # 경간표 범위 밖
        with pytest.raises(ValueError):
            g.get_contact_wire_span(bad, '토공')
    assert decode(g, 150) is None and decode(g, None) is None


def test_block_must_not_cover_other_starts():
    assert _check_parametric_blocks(DatasetGetter({'span_data': SPANS})) == (5000, 7002)
    with pytest.raises(ValueError, match='bracket.parametric'):
        _check_parametric_blocks(DatasetGetter({'span_data': SPANS, 'wire': {'parametric': {'index_start': 11000}}}))


def test_integer_route_has_no_parametric_wires():
    assert used(run()) == {}


def test_decimal_station_uses_stretched_wires():
    runner, pole = moved_runner(0.5)
    found = used(runner)
    assert found
    lengths = {round(info[1], 1) for info in found.values()}
    prev = runner.poledata[MAIN][runner.poledata[MAIN].index(pole) - 1]
    assert round(pole.pos - prev.pos, 1) in lengths and round(pole.span, 1) in lengths
    wires = next(w for w in runner.wire_data[MAIN] if w.pos == pole.pos)
    assert any(w.index in found for w in wires.wires)
    assert not runner.wire_errors
    rows = bill_of_quantities(runner)
    assert any('(파라메트릭)' in str(r.name) for r in rows)


def test_limit_replaces_overflow_with_rounded_wires():
    runner, _ = moved_runner(0.5)
    found = used(runner)
    runner.dataprocessor.dataset.setdefault('wire', {})['parametric'] = {'max_objects': 1}
    assert limit_parametric_wires(runner) == 1
    assert len(used(runner)) == 1
    assert any('상한' in e for e in runner.wire_errors)
    kept = next(iter(found))
    for index in list(found)[1:]:
        base = found[index][3]
        assert any(w.index == base for wl in runner.wire_data.values() for wd in wl for w in wd.wires)
    assert kept in used(runner)


def _library(found, tmp_path):
    """원본 메시 (z 0~길이, 텍스처 하나) + 그 경로를 가리키는 인덱스 라이브러리"""
    src = tmp_path / 'lib' / '전선'
    src.mkdir(parents=True)
    (src / 'cable.png').write_bytes(b'')
    rows = []
    for key, _, base, base_index in found.values():
        name = f'{key}_{base:g}m'
        (src / f'{name}.csv').write_text('CreateMeshBuilder,\nAddVertex, 0, 0, 0\nAddVertex, 0, 0.1, '
                                         f'{base:g}\nAddFace, 0, 1\nLoadTexture, cable.png,\n', encoding='utf-8')
        rows.append({'인덱스': base_index, '파일명': name, '경로': str(src / f'{name}.csv')})
    return IndexLibrary(pd.DataFrame(rows).drop_duplicates('인덱스'))


def test_write_meshes(tmp_path, monkeypatch):
    runner, _ = moved_runner(0.5)
    found = used(runner)
    runner.idxlib = _library(found, tmp_path)
    monkeypatch.setattr(PathResolver, 'library_object',
                        classmethod(lambda cls, p: p if p and os.path.isfile(p) else None))
    objects, errors = files.prepare_wire_objects(runner)
    assert not errors and set(objects) == set(found)
    out = tmp_path / 'out'
    written = files.write_wire_parametric_files(runner, str(out), objects)
    assert written['objects'] == len(found)
    listing = (out / '전선오브젝트.txt').read_text(encoding='utf-8')
    for index, (name, _, factor) in objects.items():
        assert f'.freeobj({index}) DeCATSBVE\\전선\\{name}.csv' in listing
        lines = (out / 'DeCATSBVE' / '전선' / f'{name}.csv').read_text(encoding='utf-8').splitlines()
        assert lines[-1] == f'ScaleAll, 1, 1, {factor:.6f}'
        assert factor == pytest.approx(found[index][1] / found[index][2])
        texture = next(line for line in lines if line.startswith('LoadTexture'))
        rel = texture.split(',')[1].strip().replace('\\', '/')
        assert os.path.isfile(os.path.normpath(os.path.join(out / 'DeCATSBVE' / '전선', rel)))  # 텍스처 상대 경로


def test_missing_source_falls_back_to_rounded_wire():
    runner, _ = moved_runner(0.5)
    found = used(runner)
    runner.idxlib = IndexLibrary(pd.DataFrame([{'인덱스': 0, '파일명': 'x', '경로': 'none.csv'}]))
    objects, errors = files.prepare_wire_objects(runner)
    assert objects == {} and len(errors) == len(found)
    assert used(runner) == {}                       # 모두 반올림 길이 라이브러리 전선으로


def test_move_and_add_accept_decimal_but_not_out_of_table():
    runner = run()
    al = alignment_for(runner, MAIN)
    poles = runner.poledata[MAIN]
    a = next(p for p in poles if p.section is None and p.structure == '토공' and p.pos > 600)
    b = poles[poles.index(a) + 1]
    new, _ = pole_edit.add_pole(runner, MAIN, a.pos + 20.3, 'NEW', a.gauge, 'I', al)
    assert new.pos == pytest.approx(a.pos + 20.3)
    _rebuild(runner)
    assert not runner.wire_errors and not runner.pole_errors
    with pytest.raises(ValueError, match='경간표'):         # 지우면 100m 넘는 경간 → 경간표 밖
        pole_edit.delete_pole(runner, b)


def test_tunnel_airjoint_inactive_wires_follow_decimal_span():
    """에어조인트 무효선(경간 − 절단 − 인류 이동 5m)도 소수 경간이면 파라메트릭 (반올림하지 않음)"""
    from tests.test_tunnel_airjoint_anchor import add_airjoint_in_tunnel, run as run_tunnel
    runner = run_tunnel(150, 'single')
    poles = runner.poledata[MAIN]
    start = next(p for p in poles if p.pos > 1900 and p.section is None)
    second = poles[poles.index(start) + 1]
    pole_edit.move_pole(runner, second, second.pos + 0.3, alignment_for(runner, MAIN))   # 1호주 경간 소수
    first = add_airjoint_in_tunnel(runner, MAIN)[0]
    assert first.pos == start.pos and first.anchor_dpos == -5
    wires = next(w for w in runner.wire_data[MAIN] if w.pos == first.pos).wires
    inactive = [w for w in wires if str(w.label).startswith('무효')]
    assert inactive
    for w in inactive:
        info = decode(runner.dataprocessor, w.index)
        assert info is not None                                  # 정수로 반올림하지 않고 늘린 전선
        assert round(info[1] % 1, 1) == round((first.span + first.anchor_dpos) % 1, 1)
    assert not runner.wire_errors
