"""실행 설정 → runner, 인덱스 라이브러리 사본, BVE CSV 내보내기 (GUI 없음)"""
import contextlib
import io
import os
import shutil

import pytest

from bve.export import export_csv
from core import run_settings
from tools import headless
from xref_module import index_source

ROUTE = os.path.abspath('tests/regression_cases/synthetic_route')
CASES = 'tests/regression_cases'
CSV = '인덱스,파일명,경로\n1,기둥,a\\기둥.csv\n2,브래킷,a\\브래킷.csv\n'.encode()


@pytest.fixture(autouse=True)
def settings_file(tmp_path, monkeypatch):
    monkeypatch.setenv('DECATSBVE_SETTINGS', str(tmp_path / 'user' / 'settings.json'))


def screen(**changes):
    return {**run_settings.SCREEN_DEFAULTS, 'info_dir': ROUTE, 'structure': os.path.join(ROUTE, 'structure.xlsx'),
            'speed': 250, **changes}


def quiet(action, *args):
    with contextlib.redirect_stdout(io.StringIO()):
        return action(*args)


def build(settings):
    return quiet(lambda: run_settings.execute(
        run_settings.build_runner(run_settings.prepare(settings), index_source.load_index_library(None))))


def test_prepare_collects_every_problem():
    with pytest.raises(ValueError) as e:
        run_settings.prepare(screen(structure='없음.xlsx', start='abc', double_pole_spacing='-1', custom=True))
    text = str(e.value)
    for part in ('구조물 파일', '시작 측점', '0보다', '커스텀 데이터셋', '커스텀 경간표'):
        assert part in text


@pytest.mark.parametrize('changes, part', [
    ({'info_dir': ''}, '지정하세요'), ({'info_dir': '/없는/폴더'}, '폴더가 없습니다'), ({'info_dir': CASES}, 'bve_alignment'),
    ({'start': '100', 'end': '50'}, '커야'), ({'end': 'nan'}, '끝 측점'), ({'mode': 'double', 'sub_rail': 'x'}, '레일번호'),
    ({'sections': [{'kind': '없는종류', 'pos': 1}]}, '구간')])
def test_prepare_refuses(changes, part):
    with pytest.raises(ValueError, match=part):
        run_settings.prepare(screen(**changes))


def test_unused_fields_are_not_checked():
    cfg = run_settings.prepare(screen(track_distance='', sub_rail='x', custom_json='없음', double_pole_spacing=''))
    assert cfg['sub_rail'] is None and cfg['custom_json'] is None and cfg['double_pole_spacing'] is None


@pytest.mark.parametrize('case, changes', [
    ('synthetic_single_250', {'speed': 250}),
    ('synthetic_double_rail_alignment_150', {'speed': 150, 'mode': 'double', 'track_distance': '4.4', 'sub_rail': '1'})])
def test_screen_settings_give_the_same_csv_as_the_headless_case(tmp_path, case, changes):
    """실행 설정 창과 헤드리스가 같은 노선을 만든다 → BVE CSV 바이트 동일"""
    cfg = headless.load_config(f'{CASES}/{case}/case.json')
    expected = quiet(headless.build_runner, cfg)
    quiet(expected.run)
    ours = build(screen(start=str(cfg.get('start', 0)), end=str(cfg['end']), main_direction=cfg.get('main_direction', 'L'),
                        tunnel_direction=cfg.get('tunnel_direction', 'L'), double_pole_spacing='',
                        double_pole_feeder='dataset', **changes))
    for name, runner in (('a', expected), ('b', ours)):
        (tmp_path / name).mkdir()
        quiet(export_csv, runner, str(tmp_path / name))
    files = sorted(os.listdir(tmp_path / 'a'))
    assert files == sorted(os.listdir(tmp_path / 'b')) and '전주.txt' in files
    for name in files:
        assert (tmp_path / 'a' / name).read_bytes() == (tmp_path / 'b' / name).read_bytes(), name


def test_settings_come_back_from_the_route():
    given = screen(mode='double', main_direction='R', track_distance='4.4', sub_rail='1', start='25', end='2000',
                   airjoint_type='double_pole', double_pole_spacing='1.5', double_pole_feeder='front', speed=150,
                   sections=[{'kind': 'airjoint_2span_double_pole', 'pos': 1000}])
    back = run_settings.from_runner(build(given))
    for key in given:
        if key != 'sections':
            assert str(back[key]) == str(given[key]), key
    assert back['sections'][0]['pos'] == 1000
    assert run_settings.prepare(back)


def test_end_is_the_alignment_end_when_blank():
    r = run_settings.build_runner(run_settings.prepare(screen()), index_source.load_index_library(None))
    assert r.end_station == run_settings.last_station(os.path.join(ROUTE, 'bve_alignment.txt'))


def test_manual_route_starts_empty_and_accepts_poles(tmp_path):
    from core.model_rebuilder import alignment_for, rebuild
    from core.pole import pole_edit
    r = build(screen(generate='manual', mode='double'))
    assert r.poledata == {'main': [], 'sub': []}
    for pos in (100, 150):
        pole_edit.add_pole(r, 'main', pos, f'N{pos}', -3.0, 'I', alignment_for(r, 'main'))
    quiet(rebuild, r)
    assert len(r.wire_data['main']) >= 1
    assert quiet(export_csv, r, str(tmp_path)) == []


def test_apply_options_changes_nothing_when_refused(tmp_path):
    r = build(screen())
    getter = r.dataprocessor
    with pytest.raises(ValueError, match='설계속도'):
        run_settings.apply_options(r, screen(speed=150))
    broken = tmp_path / 'broken.json'
    broken.write_text('{', encoding='utf-8')
    with pytest.raises(ValueError):
        run_settings.apply_options(r, screen(custom=True, custom_json=str(broken), custom_spandata=str(broken)))
    assert r.dataprocessor is getter and not r.iscustommode
    run_settings.apply_options(r, screen(double_pole_spacing='1.6'))
    assert r.double_pole_spacing == 1.6 and r.dataprocessor.double_pole_spacing_override == 1.6


def test_reload_dataset_keeps_the_saved_one_when_the_file_is_gone():
    r = build(screen())
    getter = r.dataprocessor
    r.iscustommode, r.custom_dataset_json, r.custom_spandata = 1, 'Z:/없음.json', 'Z:/없음.xlsx'
    assert '⚠' in run_settings.reload_dataset(r) and r.dataprocessor is getter
    r.iscustommode = 0
    assert '표준' in run_settings.reload_dataset(r) and r.dataprocessor is not getter


def test_export_reports_files_it_cannot_write(tmp_path):
    r = build(screen())
    (tmp_path / '전주.txt').mkdir()                 # 같은 이름의 폴더 → 쓸 수 없음
    with pytest.raises(OSError):
        quiet(export_csv, r, str(tmp_path))


def test_library_falls_back_to_the_last_copy(monkeypatch):
    def offline():
        raise OSError('인터넷 없음')
    monkeypatch.setattr(index_source, '_download', offline)
    with pytest.raises(ValueError, match='사본도 없습니다'):
        index_source.latest_library()
    monkeypatch.setattr(index_source, '_download', lambda: CSV)
    library, warning = index_source.latest_library()
    assert warning is None and library.get_name(2) == '브래킷'
    monkeypatch.setattr(index_source, '_download', lambda: b'<html>login</html>')      # 사본을 덮지 않는다
    library, warning = index_source.latest_library()
    assert '사본' in warning and library.get_index('기둥') == 1
    monkeypatch.setattr(index_source, '_download', offline)
    assert index_source.latest_library()[0].df.equals(library.df)


def test_old_three_file_folder(tmp_path):
    for name in ('bve_coordinates.txt', 'curve_info.txt', 'pitch_info.txt'):
        shutil.copy(os.path.join(ROUTE, name), tmp_path)
    files = run_settings.info_files(str(tmp_path))
    assert set(files) == {'coord', 'curve', 'pitch'}
    assert run_settings.prepare(screen(info_dir=str(tmp_path)))['alignment'] is None
