"""인덱스 라이브러리 조회: 표를 훑어 기억해도 결과는 표에서 바로 찾은 것과 같다"""
import pickle

import pandas as pd

from xref_module.index_libmgr import IndexLibrary

DF = pd.DataFrame([{'인덱스': 3, '파일명': 'a', '경로': 'x/a.csv'}, {'인덱스': 5, '파일명': 'b(1)', '경로': None},
                   {'인덱스': 3, '파일명': 'c', '경로': 'x/c.csv'}, {'인덱스': 7, '파일명': 'a', '경로': ''}])


def test_first_row_wins_and_missing_is_none():
    lib = IndexLibrary(DF)
    assert lib.get_name(3) == 'a' and lib.get_name(3.0) == 'a' and lib.get_name(99) is None and lib.get_name(None) is None
    assert lib.get_index('a') == 3 and lib.get_index('없음') is None
    assert lib.get_path('c') == 'x/c.csv'
    assert lib.get_path_by_index(3) == 'x/a.csv'
    assert lib.get_path_by_index(5) is None and lib.get_path_by_index(7) is None and lib.get_path_by_index(None) is None


def test_float_index_column_with_blank():
    lib = IndexLibrary(pd.DataFrame({'인덱스': [None, 4.0], '파일명': ['a', 'b'], '경로': ['p', 'q']}))
    assert lib.get_name(4) == 'b' and lib.get_name(float('nan')) is None and lib.get_index('b') == 4


def test_new_table_is_read_again():
    lib = IndexLibrary(DF)
    assert lib.get_name(3) == 'a'
    lib.df = pd.DataFrame([{'인덱스': 3, '파일명': 'z', '경로': ''}])
    assert lib.get_name(3) == 'z'


def test_lookup_table_is_not_saved():
    lib = IndexLibrary(DF)
    before = pickle.dumps(lib)
    lib.get_name(3)
    assert pickle.dumps(lib) == before
    assert pickle.loads(before).get_name(5) == 'b(1)'


def test_search_takes_text_literally():
    """괄호가 있는 이름을 치는 도중에도 오류가 나지 않는다"""
    lib = IndexLibrary(DF)
    assert list(lib.search('b(')['인덱스']) == [5]


def test_saved_without_pandas_objects():
    """.dat 를 pandas 버전이 다른 PC 에서 열 수 있게 일반 목록으로 저장. 다시 만든 표는 같고, 구버전 .dat(df)도 열린다"""
    import io
    csv = '인덱스,파일명,경로,비고,빈열\n1,기둥,a\\기둥.csv,,\n2,,,메모,\n3,브래킷,b.csv,,\n'
    library = IndexLibrary(pd.read_csv(io.StringIO(csv)))
    data = pickle.dumps(library)
    assert b'pandas' not in data and b'numpy' not in data
    again = pickle.loads(data)
    assert again.df.equals(library.df) and pickle.dumps(again) == data
    assert again.get_name(1) == '기둥' and again.get_index('브래킷') == 3 and len(again.search('기')) == 1
    old = IndexLibrary.__new__(IndexLibrary)
    old.__setstate__({'df': library.df})
    assert old.get_name(3) == '브래킷'
    empty = IndexLibrary(pd.DataFrame(columns=['인덱스', '파일명', '경로']))
    assert list(pickle.loads(pickle.dumps(empty)).df.columns) == ['인덱스', '파일명', '경로']
