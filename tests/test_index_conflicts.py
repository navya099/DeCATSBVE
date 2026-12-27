"""생성 인덱스가 노선에서 이미 쓰는 번호인지 확인 (bve/index_conflicts.py)"""
import pytest

from bve.index_conflicts import find_conflicts, route_folder

KEY = 'bracket.parametric.index_start'


@pytest.fixture
def route(tmp_path):
    folder = tmp_path / 'Railway' / 'Route' / '노선'
    (folder / '구간').mkdir(parents=True)
    out = tmp_path / 'out'
    out.mkdir()
    listing, poles = out / '가동브래킷오브젝트.txt', out / '전주.txt'
    listing.write_text(',;목록\n.freeobj(4026) DeCATSBVE\\브래킷\\가동브래킷350-I-aa.csv\n'
                       '.freeobj(4027) DeCATSBVE\\브래킷\\가동브래킷350-O-bb.csv\n', encoding='utf-8')
    poles.write_text('33243,.freeobj 1;4027;2.9;5.19;180,;가동브래킷350-O-bb\n33243,.freeobj 1;577;0;5;0;,;금구\n',
                     encoding='utf-8')
    return folder, lambda start=4000, **kw: find_conflicts([(str(listing), KEY, start)], [str(poles)], str(folder), **kw)


def test_reports_other_objects_on_our_numbers(route):
    folder, check = route
    (folder / '구간' / 'km_post.txt').write_text(
        '33200,.freeobj 0;4026;\n33200,.freeobj 1;4026;0;0;180;\n33400,.freeobj 0;4027;,;km 표지\n'
        '33400,.FreeObj(1;4027;0;0;180)\n33600,.freeobj 0;4028;\n', encoding='cp949')
    (folder / 'route.csv').write_text('With Structure,\n.freeobj(4027).Load post.csv,\n', encoding='utf-8')
    messages = check()
    assert len(messages) == 2 and all('번호 겹침' in m and KEY in m for m in messages)
    post = next(m for m in messages if 'km_post.txt' in m)
    assert '4026~4027' in post and '1줄 4026번' in post and '외 1곳' in post and '4028' not in post
    assert '2줄 4027번' in next(m for m in messages if 'route.csv' in m)
    assert all('편집하면' in m and '12000번부터' in m for m in check(start=12000))   # 예전 번호로 저장한 .dat
    assert len(check(recursive=False)) == 1                   # 하위 폴더 제외


def test_our_own_lines_are_not_conflicts(route):
    folder, check = route
    (folder / '전주.txt').write_text('1,.freeobj 0;4027;0;0;0,;예전 출력\n', encoding='utf-8')
    (folder / '옛 전주 사본.txt').write_text('33243,.freeobj 1;4027;2.9;5.19;180,;가동브래킷350-I-cc\n', encoding='utf-8')
    (folder / 'objects.include').write_text('.freeobj(4027) decatsbve/브래킷/가동브래킷350-I-cc.csv\n', encoding='utf-8')
    (folder / 'note.txt').write_text(';.freeobj 0;4027;\n1,;.freeobj 0;4027;\n2,.freeobj 0;14027;0;0\n', encoding='utf-8')
    assert check() == []


def test_route_folder(route):
    folder, _ = route
    assert route_folder(None, str(folder / '구간' / 'x.txt')) == str(folder)
    assert route_folder(str(folder).replace('/', '\\') + '\\info', '') == str(folder)
    assert route_folder(str(folder.parent.parent / 'Object'), str(folder.parent / '없는 노선')) is None


def test_export_warns(route, monkeypatch):
    """CSV 저장 결과에 겹친 번호가 함께 나온다 (350급 브래킷)"""
    import contextlib
    import io
    import re

    from bve.export import export_csv
    from test_cantilever350_poles import run_350
    folder, _ = route
    runner = run_350()
    with contextlib.redirect_stdout(io.StringIO()):
        assert not [e for e in export_csv(runner, str(folder)) if '번호 겹침' in e]
        number = re.search(r'freeobj\((\d+)\)', (folder / '가동브래킷오브젝트.txt').read_text(encoding='utf-8')).group(1)
        assert int(number) == 12000
        (folder / 'km_post.txt').write_text(f'100,.freeobj 0;{number};\n', encoding='utf-8')
        errors = [e for e in export_csv(runner, str(folder)) if '번호 겹침' in e]
    assert len(errors) == 1 and 'km_post.txt' in errors[0] and KEY in errors[0]
