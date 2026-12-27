"""저장한 CSV 가 쓰는 오브젝트가 노선에 있는지 (bve/missing_objects.py)"""
import contextlib
import io

import pandas as pd
import pytest

from bve.missing_objects import find_missing, object_folder
from xref_module.index_libmgr import IndexLibrary


@pytest.fixture
def railway(tmp_path):
    route, objects = tmp_path / 'Railway' / 'Route' / '노선', tmp_path / 'Railway' / 'Object'
    (route / '구간').mkdir(parents=True)
    (objects / '금구').mkdir(parents=True)
    (objects / '금구' / 'Good.csv').write_text('', encoding='utf-8')
    (route / '오브젝트.txt').write_text(
        '.freeobj(10) 금구\\good.csv,\n.freeobj(11) 금구\\gone.csv\n.freeobj(12) \\.csv\n;.freeobj(13) 금구\\good.csv\n'
        '.freeobj(15).Load 금구/good\n.freeobj(16) 옛\\x.csv\n.freeobj(16) 금구\\good.csv\n', encoding='cp949')
    poles = route / '구간' / '전주.txt'
    poles.write_text(''.join(f'1,.freeobj 1;{n};0;0;0,;이름{n}\n' for n in (10, 11, 12, 12, 13, 14, 15, 16)), encoding='utf-8')
    return route, objects, poles


def test_reports_each_kind_once(railway):
    route, objects, poles = railway
    lib = IndexLibrary(pd.DataFrame([{'인덱스': 13, '파일명': '클램프', '경로': '철도\\금구'},
                                     {'인덱스': 14, '파일명': 'y', '경로': '철도\\y.csv'}]))
    messages = find_missing([], [str(poles)], str(route), str(objects), lib)
    assert len(messages) == 4
    assert messages[0].startswith('오브젝트 등록 안 됨: 12번 이름12 (전주.txt 2곳)') and '비어 있습니다' in messages[0]   # 많은 것부터
    assert messages[1].startswith('오브젝트 파일 없음: 11번') and '금구\\gone.csv' in messages[1]
    assert '등록되지 않은 번호' in messages[2] and messages[2].endswith('.freeobj(13) 철도\\금구\\클램프.csv')
    assert messages[3].endswith('.freeobj(14) 철도\\y.csv')
    without = find_missing([], [str(poles)], str(route))        # Object 폴더를 모르면 등록만
    assert len(without) == 3 and not any('파일 없음' in m for m in without)


def test_generated_lists(railway):
    route, objects, poles = railway
    poles.write_text('1,.freeobj 1;12000;0;0;0,;가동브래킷350-I-aa\n', encoding='utf-8')
    listing = route / '구간' / '가동브래킷오브젝트.txt'
    listing.write_text('.freeobj(12000) DeCATSBVE\\브래킷\\a.csv\n', encoding='utf-8')

    def check():
        return find_missing([str(listing)], [str(poles)], str(route), str(objects))
    messages = check()
    assert len(messages) == 2 and '$Include(가동브래킷오브젝트.txt)' in messages[0] and '메시 파일 없음' in messages[1]
    (objects / 'DeCATSBVE' / '브래킷').mkdir(parents=True)
    (objects / 'DeCATSBVE' / '브래킷' / 'a.csv').write_text('', encoding='utf-8')
    (route / 'route.csv').write_text('With Structure,\n;$Include(구간\\가동브래킷오브젝트.txt)\n', encoding='utf-8')
    assert len(check()) == 1                                    # 설명 처리한 줄은 넣은 것이 아님
    (route / 'route.csv').write_text('With Structure,\n$Include(구간\\가동브래킷오브젝트.txt),\n', encoding='utf-8')
    assert check() == []
    (route / 'route.csv').write_text('.freeobj(12000) DeCATSBVE\\브래킷\\a.csv\n', encoding='utf-8')
    assert check() == []                                        # 목록 내용을 그대로 붙여 넣음
    (route / 'route.csv').write_text('.freeobj(12000) DeCATSBVE\\브래킷\\old.csv\n', encoding='utf-8')
    assert len(check()) == 1                                    # 예전 목록을 붙여 넣은 것


def test_blank_name_is_not_shown(railway):
    route, _, poles = railway
    poles.write_text('1,.freeobj 1;12;0;0;0,;nan\n', encoding='utf-8')
    assert find_missing([], [str(poles)], str(route))[0].startswith('오브젝트 등록 안 됨: 12번 (전주.txt 1곳)')


def test_object_folder(railway, tmp_path):
    route, objects, _ = railway
    assert object_folder(str(route), str(tmp_path)) == str(objects)
    assert object_folder(None, str(tmp_path)) == str(tmp_path)
    assert object_folder(None, str(tmp_path / '없음')) is None


def test_export_reports_missing(railway):
    """노선 폴더에 저장하면 CSV 저장 결과에 나온다. 노선 폴더가 아니거나 정의가 없으면 확인하지 않고 로그만"""
    from bve.export import export_csv
    from test_cantilever350_poles import run_350
    route, _, _ = railway
    runner, logs = run_350(), []
    runner.log = lambda message, *_: logs.append(str(message))
    with contextlib.redirect_stdout(io.StringIO()):
        errors = export_csv(runner, str(route))
        assert any('오브젝트 등록 안 됨: 1784번' in e for e in errors)
        assert not any('등록 안 됨: 12000번' in e for e in errors)
        assert any('$Include(가동브래킷오브젝트.txt)' in e for e in errors)
        for name in ('오브젝트.txt',):
            (route / name).unlink()
        errors = export_csv(runner, str(route))
    assert not any('오브젝트' in e and '안 됨' in e for e in errors) and any('확인하지 않음' in m for m in logs)
