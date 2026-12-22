"""열린 노선(runner)과 선택 상태 — 모든 화면은 이 객체의 신호만 보고 서로를 직접 부르지 않는다"""
from pyqtgraph.Qt import QtCore

from core.pole import pole_units

Signal = QtCore.pyqtSignal if hasattr(QtCore, 'pyqtSignal') else QtCore.Signal


class LogSink:
    """runner.log 가 쓰는 Tk Text 모양(insert/see)을 Qt 신호로"""

    def __init__(self, emit):
        self._emit = emit

    def insert(self, _where, text):
        self._emit(text.rstrip('\n'))

    def see(self, _where):
        pass


class Document(QtCore.QObject):
    model_changed = Signal()                  # 노선을 열었거나 데이터가 바뀜 (선택은 그 뒤 다시 알림)
    selection_changed = Signal(object)        # 선택을 바꾼 화면 (그 화면은 자기 위치를 옮기지 않음). 없으면 None
    logged = Signal(str)

    def __init__(self):
        super().__init__()
        self.runner = None
        self.path = None
        self.track = None
        self.key = None

    def open(self, path):
        """.dat 열기 (기존 화면의 데이터 로드와 같은 보정). 실패하면 예외 — 지금 노선은 그대로"""
        from core.model_rebuilder import normalize
        from file_io.filemanager import load_runner
        runner = load_runner(path)
        if not getattr(runner, 'poledata', None):
            raise ValueError('전주 데이터가 없는 파일입니다.')
        runner.log_widget = None
        normalize(runner)
        self.set_runner(runner, path)

    def set_runner(self, runner, path=None):
        runner.log_widget = LogSink(self.logged.emit)
        self.runner, self.path = runner, path
        self.track = self.key = None
        self.model_changed.emit()
        self.selection_changed.emit(None)

    def select(self, track, key, source=None):
        if (track, key) == (self.track, self.key):
            return
        self.track, self.key = track, key
        self.selection_changed.emit(source)

    @property
    def unit(self):
        """선택한 전주 단위 (PoleUnit) — 없으면 None"""
        if self.runner is None or self.key is None:
            return None
        return pole_units.find_unit(self.runner.poledata.get(self.track, []), self.key)
