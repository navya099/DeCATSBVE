"""인덱스 라이브러리 가져오기 — 구글 시트(freeobj)에서 받아 PC 에 사본을 두고, 인터넷이 안 되면 그 사본을 쓴다. 파일로도 읽는다"""
import datetime
import io
import os
import re
import urllib.request

import pandas as pd

from file_io import user_settings
from xref_module.index_libmgr import IndexLibrary

SHEET_ID = '1z0aUcuZCxOQp2St3icbQMbOkrSPfJK_8iZ2JKFDbW8c'
SHEET_URL = f'https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet=freeobj'
COLUMNS = ['인덱스', '파일명', '경로']
TIMEOUT = 20                                    # 초 — 응답이 없으면 사본으로


def cache_path():
    """마지막으로 받은 시트 사본 (사용자 설정과 같은 폴더)"""
    return os.path.join(os.path.dirname(user_settings.settings_path()), 'index_library.csv')


def _download():
    with urllib.request.urlopen(SHEET_URL, timeout=TIMEOUT) as response:
        return response.read()


def _parse(data):
    library = IndexLibrary(pd.read_csv(io.BytesIO(data)))
    missing = [c for c in COLUMNS if c not in library.df.columns]
    if missing or library.df.empty:             # 로그인 화면·빈 시트 등
        raise ValueError(f'인덱스 라이브러리 형식이 아닙니다 (없는 열: {", ".join(missing) or "행이 없음"})')
    return library


def fetch_library():
    """구글 시트에서 받아 사본을 남긴다. 받지 못하거나 형식이 다르면 예외 (사본은 그대로)"""
    data = _download()
    library = _parse(data)
    path = cache_path()
    try:
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        temporary = f'{path}.saving'
        with open(temporary, 'wb') as f:
            f.write(data)
        os.replace(temporary, path)
    except OSError:
        pass                                    # 사본을 못 남겨도 받은 것은 쓴다
    return library


def cached_library():
    """(사본 라이브러리, 받은 날짜 글) — 없거나 깨졌으면 None"""
    path = cache_path()
    try:
        with open(path, 'rb') as f:
            library = _parse(f.read())
        day = datetime.datetime.fromtimestamp(os.path.getmtime(path))
    except (OSError, ValueError):
        return None
    return library, f'{day:%Y-%m-%d %H:%M}'


def latest_library():
    """시트에서 받고, 안 되면 마지막 사본. 반환: (IndexLibrary, 경고 글 또는 None). 둘 다 없으면 ValueError"""
    try:
        return fetch_library(), None
    except Exception as e:  # noqa: BLE001 - 네트워크·인증서·형식 등 받지 못한 이유는 무엇이든 사본으로
        cached = cached_library()
        if cached is None:
            raise ValueError(f'인덱스 라이브러리를 받을 수 없고 이 PC 에 받아 둔 사본도 없습니다. '
                             f'인터넷 연결을 확인하세요.\n{e}') from e
        library, day = cached
        return library, f'인덱스 라이브러리를 받지 못해 {day} 에 받은 사본을 씁니다 ({e})'


def load_index_library(path):
    """파일에서: CSV(인덱스,파일명,경로), 구글 드라이브에서 내려받은 통합 인덱스 xlsx('freeobj' 시트),
    또는 BVE '.freeobj(N) 경로' 목록"""
    if not path:
        return IndexLibrary(pd.DataFrame(columns=COLUMNS))
    if path.lower().endswith('.csv'):
        return IndexLibrary(pd.read_csv(path))
    if path.lower().endswith(('.xlsx', '.xls')):
        return IndexLibrary(index_sheet_frame(pd.read_excel(path, sheet_name='freeobj')))
    rows = []
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            m = re.match(r'\s*\.freeobj\((\d+)\)\s*(.+?)\s*$', line, re.I)
            if m:
                obj_path = m.group(2)
                name = os.path.splitext(os.path.basename(obj_path.replace('\\', '/')))[0]
                rows.append({'인덱스': int(m.group(1)), '파일명': name, '경로': obj_path})
    return IndexLibrary(pd.DataFrame(rows, columns=COLUMNS))


def index_sheet_frame(df):
    """통합 인덱스 시트(freeobj: 인덱스, 경로, 파일명, …) → IndexLibrary 형식 (인덱스, 파일명, 경로).
    경로는 '.freeobj(N) …' 취합 열이 있으면 그 값(파일 확장자 포함), 없으면 경로\\파일명.csv"""
    rows = []
    for _, r in df.iterrows():
        try:
            index = int(r['인덱스'])
        except (TypeError, ValueError):
            continue
        m = re.match(r'\s*\.freeobj\(\d+\)\s*(.+?)\s*$', str(r.get('취합', '')), re.I)
        obj_path = m.group(1) if m else f"{r['경로']}\\{r['파일명']}.csv"
        name = os.path.splitext(os.path.basename(obj_path.replace('\\', '/')))[0]
        rows.append({'인덱스': index, '파일명': name, '경로': obj_path})
    return pd.DataFrame(rows, columns=COLUMNS)
