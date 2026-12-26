import pandas as pd


class IndexLibrary:
    """인덱스 라이브러리 (인덱스 ↔ 파일명 ↔ 경로). 같은 값이 여러 번 나오면 첫 행을 쓴다"""

    def __init__(self, df):
        self.df = df

    def __getstate__(self):
        """.dat·되돌리기 기록에는 표를 일반 목록으로 (pandas 3 표는 pandas 2 에서 열리지 않음). 조회표는 저장하지 않음"""
        return {'columns': [str(c) for c in self.df.columns],
                'values': [self.df.iloc[:, i].tolist() for i in range(self.df.shape[1])]}

    def __setstate__(self, state):
        if 'df' in state:                   # 구버전 .dat
            self.df = state['df']
        else:
            self.df = pd.DataFrame(dict(zip(state['columns'], state['values'])), columns=state['columns'])

    def _value(self, column, value, wanted):
        """column 이 value 인 첫 행의 wanted 값 (없으면 None). 재계산 한 번에 수만 번 찾으므로 표를 한 번만 훑어 기억한다"""
        maps = self.__dict__.get('_maps')
        if maps is None or maps[0] is not self.df:
            maps = self.__dict__['_maps'] = (self.df, {})
        if (column, wanted) not in maps[1]:
            rows = {}
            for key, found in zip(self.df[column].tolist(), self.df[wanted].tolist()):
                if key == key:              # 빈 칸(NaN) 제외
                    rows.setdefault(key, found)
            maps[1][column, wanted] = rows
        return maps[1][column, wanted].get(value)

    def get_index(self, filename):
        index = self._value("파일명", filename, "인덱스")
        return None if index is None else int(index)

    def get_path(self, filename):
        return self._value("파일명", filename, "경로")

    def search(self, keyword):
        return self.df[self.df["파일명"].str.contains(keyword, na=False, regex=False)]

    def get_name(self, index):
        return self._value("인덱스", index, "파일명")

    def get_path_by_index(self, index):
        """인덱스 → 오브젝트 경로 (BVE Object 폴더 기준). 없으면 None"""
        path = self._value("인덱스", index, "경로")
        return path if isinstance(path, str) and path else None
