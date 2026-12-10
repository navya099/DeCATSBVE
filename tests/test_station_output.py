"""정거장구간 출력 — 정거장마다 '정거장명.txt' 하나 (단면 + 그 정거장 다선 선로 전주·전선)"""
import contextlib
import io
from collections import Counter
from types import SimpleNamespace

import pytest

from bve.station_csv import station_bundles, write_station_bundles, write_station_files
from core.model_rebuilder import alignment_for, rebuild
from core.station.station_edit import apply_station, plan_station
from core.station.station_names import (load_station_names, names_path_for, safe_file_name, station_file_names,
                                        station_name)
from tests.test_station_edit import _run, _station_route


def _rng(start, end, name=''):
    return SimpleNamespace(bounds=(start, end), name=name)


def test_station_names_file(tmp_path):
    path = tmp_path / 'bve_stationcoordinates.txt'
    path.write_text('0.0,0,0,오송\n43800.0,1,2,공주\nbad line\n89700,3,4,익산\n', encoding='utf-8')
    assert names_path_for(str(tmp_path / 'rail_info.txt')) == str(path)
    names = load_station_names(str(path))
    assert names == [(0.0, '오송'), (43800.0, '공주'), (89700.0, '익산')]
    assert load_station_names(str(tmp_path / 'none.txt')) == []
    assert station_name(_rng(42800, 44700), names) == '공주'                 # 범위 안
    assert station_name(_rng(89800, 91000), names) == '익산'                 # 범위 밖 500m 안
    assert station_name(_rng(60000, 61000), names) == '정거장_60000'         # 없음
    assert station_name(_rng(42800, 44700, '공주역'), names) == '공주역'       # 사용자 지정
    assert station_file_names([_rng(42800, 43500), _rng(43600, 44700)], names) == ['공주', '공주_2']
    assert safe_file_name('광주 송정/회차') == '광주_송정_회차'


def _station_runner(tmp_path, names=True):
    cfg = _station_route(tmp_path)
    if names:
        (tmp_path / 'bve_stationcoordinates.txt').write_text('700,0,0,가상역\n', encoding='utf-8')
    runner = _run(cfg)
    apply_station(runner, plan_station(runner, 450, 950), alignment_for)
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)
    return runner


def test_station_bundle_same_lines_as_track_files(tmp_path):
    """정거장명.txt = 예전 station.txt + 선로별 전주·전선 파일의 구문 (머리 주석만 다름), 오브젝트 목록도 같음"""
    from bve.bvecsv import BVECSV
    from core.tracks import parse_rail_track, rail_index, track_keys
    runner = _station_runner(tmp_path)
    old_dir, new_dir = tmp_path / 'old', tmp_path / 'new'
    old_dir.mkdir()
    new_dir.mkdir()
    write_station_files(runner, str(old_dir))
    info = write_station_bundles(runner, str(new_dir), 'station_objects.txt', str(tmp_path / 'mesh'))
    assert info['files'] == ['가상역.txt']
    rails = {t for t in track_keys(runner) if parse_rail_track(t) is not None}
    assert info['tracks'] == rails and rails >= {'rail3', 'rail4'}
    old = Counter(line for line in (old_dir / 'station.txt').read_text(encoding='utf-8').splitlines(True)[1:])
    for track in rails:
        csv = BVECSV(runner.poledata[track], runner.wire_data[track], track_index=rail_index(runner, track))
        with contextlib.redirect_stdout(io.StringIO()):
            old.update(csv.create_pole_csv() + csv.create_wire_csv())
    text = (new_dir / '가상역.txt').read_text(encoding='utf-8')
    assert text.startswith(',;정거장 가상역 (')
    new = Counter(line for line in text.splitlines(True)[1:] if not line.startswith(',;====='))
    assert new == old
    assert '선로 3 전주' in text and '선로 4 전차선' in text
    assert ((new_dir / 'station_objects.txt').read_text(encoding='utf-8')
            == (old_dir / 'station_objects.txt').read_text(encoding='utf-8'))


def test_station_bundle_splits_rail_tracks_by_range(tmp_path):
    """같은 레일 번호를 두 정거장이 쓰면 전주·전선을 측점으로 나눈다 (빠짐·중복 없음), 이름이 없으면 시작 측점"""
    runner = _station_runner(tmp_path, names=False)
    rng = runner.station_ranges[0]
    poles = runner.poledata['rail3']
    cut = poles[len(poles) // 2].pos
    runner.station_ranges = [SimpleNamespace(bounds=(rng.bounds[0], cut - 1), name=''),
                             SimpleNamespace(bounds=(cut, rng.bounds[1]), name='')]
    bundles = station_bundles(runner)
    assert [b[0] for b in bundles] == [f'정거장_{rng.bounds[0]:g}', f'정거장_{cut:g}']
    first, second = (b[3]['rail3'] for b in bundles)
    assert [p.pos for p in first[0]] + [p.pos for p in second[0]] == [p.pos for p in poles]
    assert all(p.pos < cut for p in first[0]) and all(p.pos >= cut for p in second[0])
    assert len(first[1]) + len(second[1]) == len(runner.wire_data['rail3'])
    assert sum(len(b[2]) for b in bundles) == len(runner.station_portals)


def test_no_station_no_bundle(tmp_path):
    runner = _run(_station_route(tmp_path))
    assert write_station_bundles(runner, str(tmp_path)) is None


def test_bill_of_quantities_station_columns_and_beams(tmp_path):
    """물량표에 정거장 기둥·빔: 정거장마다 형식·이름·인덱스별 개수·총 길이, 이름·인덱스는 정거장 CSV 와 같다"""
    import re

    from core.quantities import bill_of_quantities, write_bom_csv
    runner = _station_runner(tmp_path)
    rows = [r for r in bill_of_quantities(runner) if r.category == '정거장']
    portals = runner.station_portals
    assert {r.track for r in rows} == {'정거장 가상역'}
    columns = [c for p in portals for c in p.columns]
    beams = [b for p in portals for b in p.beams]
    assert sum(r.count for r in rows if r.role == '기둥') == len(columns)
    assert sum(r.count for r in rows if r.role == '빔') == len(beams)
    assert sum(r.length for r in rows if r.role == '빔') == pytest.approx(sum(b.length for b in beams))
    out = tmp_path / 'out'
    out.mkdir()
    write_station_bundles(runner, str(out), 'objects.txt', str(tmp_path / 'mesh'))
    text = (out / '가상역.txt').read_text(encoding='utf-8')
    csv_counts = {}
    for index, name in re.findall(r'^[\d.]+,\.freeobj 0;(\d+);[-\d.]+;0;0;,;([^ \n]+)', text, re.M):
        csv_counts[(int(index), name)] = csv_counts.get((int(index), name), 0) + 1
    bom_counts = {}
    for r in rows:
        bom_counts[(r.index, r.name)] = bom_counts.get((r.index, r.name), 0) + r.count
    assert bom_counts == csv_counts
    path = write_bom_csv(bill_of_quantities(runner), str(tmp_path / 'bom.csv'))
    assert '정거장 가상역,정거장,빔' in open(path, encoding='utf-8-sig').read()


def test_bill_of_quantities_groups_station_rails(tmp_path):
    """정거장 다선 선로 물량은 '정거장 <이름> / 선로 N' — 같은 레일을 두 정거장이 쓰면 측점으로 나누고 합계는 그대로,
    표 순서는 본선·상선 → 정거장마다 기둥·빔, 그 정거장 선로"""
    from collections import Counter

    from core.quantities import bill_of_quantities

    def totals(rows):
        out = Counter()
        for r in rows:
            out[(r.category, r.role, r.spec, r.name, r.index)] += r.count
        return out

    runner = _station_runner(tmp_path, names=False)
    whole = bill_of_quantities(runner)
    start, end = runner.station_ranges[0].bounds
    tracks = list(dict.fromkeys(r.track for r in whole))
    assert tracks[:3] == ['본선', '상선', f'정거장 정거장_{start:g}']
    assert f'정거장 정거장_{start:g} / 선로 3' in tracks and '선로 3' not in tracks
    poles = runner.poledata['rail3']
    cut = poles[len(poles) // 2].pos
    runner.station_ranges = [SimpleNamespace(bounds=(start, cut - 1), name='가'),
                             SimpleNamespace(bounds=(cut, end), name='나')]
    split = bill_of_quantities(runner)
    tracks = list(dict.fromkeys(r.track for r in split))
    assert tracks.index('정거장 가 / 선로 3') < tracks.index('정거장 나') < tracks.index('정거장 나 / 선로 3')
    assert totals(split) == totals(whole)


def test_station_section_drawing(tmp_path):
    """정거장단면도_<이름>.dxf: 단면마다 기둥·빔(정거장 CSV 와 같은 이름), 선로, 치수 — 도면 저장에 포함"""
    ezdxf = pytest.importorskip('ezdxf')
    from core.drawing import export_drawings
    runner = _station_runner(tmp_path)
    files = export_drawings(runner, str(tmp_path / 'dwg'))
    path = tmp_path / 'dwg' / '정거장단면도_가상역.dxf'
    assert str(path) in files
    msp = ezdxf.readfile(str(path)).modelspace()
    portals = runner.station_portals
    columns = [c for p in portals for c in p.columns]
    beams = [b for p in portals for b in p.beams]
    assert len(msp.query('LWPOLYLINE[layer=="정거장기둥"]')) == len(columns)
    assert len(msp.query('LWPOLYLINE[layer=="정거장빔"]')) == len(beams)
    texts = ' '.join(m.text for m in msp.query('MTEXT'))
    assert all(c.name in texts for c in columns) and all(b.name in texts for b in beams)
    assert all(f'{p.pos:g}m' in texts for p in portals)
    assert len(msp.query('MTEXT[layer=="치수"]')) >= sum(len(p.columns) - 1 for p in portals)
