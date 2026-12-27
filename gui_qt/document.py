"""열린 노선(runner)·선택·편집 기록 — 모든 화면은 이 객체의 신호만 보고 서로를 직접 부르지 않는다"""
import os

from pyqtgraph.Qt import QtCore

from core import run_settings
from core.history import EditHistory, take_label
from core.model_rebuilder import normalize, rebuild
from core.pole import pole_units
from core.tracks import track_keys
from file_io.filemanager import load_runner, save_runner
from xref_module.preview.mesh_scene import CachedPreviewService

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
    selection_changed = Signal(object)        # 선택을 바꾼 화면 (그 화면은 자기 위치를 옮기지 않음).
    #                                           없으면 None, 데이터만 바뀌어 다시 알릴 때는 이 Document (아무 화면도 안 옮김)
    state_changed = Signal()                  # 되돌리기·저장 가능 상태가 바뀜 (메뉴·제목)
    logged = Signal(str)
    failed = Signal(str, str)                 # 편집 거부: (작업, 이유)
    noticed = Signal(str, list)               # 편집은 됐고 알릴 것이 있음: (작업, 안내 문구)

    def __init__(self):
        super().__init__()
        self.runner = None
        self.previews = None                  # 단면·3D 가 같이 쓰는 오브젝트 캐시 (CachedPreviewService)
        self.path = None
        self.track = None
        self.key = None
        self.opening = False                  # 새 노선을 여는 중 (화면은 이때만 전체 보기로 맞춤)
        self.history = EditHistory()
        self._saved = None                    # 파일과 같은 상태 (history.current)

    # ── 열기·저장 ────────────────────────────────────
    def open(self, path):
        """.dat 열기 (기존 화면의 데이터 로드와 같은 보정). 실패하면 예외 — 지금 노선은 그대로"""
        runner = load_runner(path)
        if not getattr(runner, 'poledata', None):
            raise ValueError('전주 데이터가 없는 파일입니다.')
        runner.log_widget = LogSink(self.logged.emit)      # 보정하면서 알리는 내용도 로그에
        normalize(runner)
        note = run_settings.reload_dataset(runner)
        self.set_runner(runner, path)
        self.logged.emit(note)

    def set_runner(self, runner, path=None):
        """새 노선. path 가 없으면(방금 실행한 노선) 아직 저장하지 않은 상태로 시작한다"""
        runner.log_widget = LogSink(self.logged.emit)
        self.runner, self.path = runner, path
        self._new_previews()
        self.track = self.key = None
        self.history.reset(runner)
        self._saved = self.history.current if path else None
        self.opening = True
        try:
            self.model_changed.emit()
        finally:
            self.opening = False
        self.selection_changed.emit(None)
        self.state_changed.emit()

    def _new_previews(self):
        self.previews = CachedPreviewService(self.runner)
        self._preview_source = (self.runner.idxlib, self.runner.dataprocessor)

    def _previews_stale(self):
        """인덱스 라이브러리나 데이터셋이 바뀌었는지 (되돌리면 내용이 같아도 새 객체라 내용으로 비교)"""
        (library, data), runner = self._preview_source, self.runner
        frames = getattr(library, 'df', None), getattr(runner.idxlib, 'df', None)
        same = frames[0] is frames[1] or (frames[0] is not None and frames[0].equals(frames[1]))
        return not same or getattr(data, 'dataset', None) != getattr(runner.dataprocessor, 'dataset', None)

    def reload_objects(self):
        """오브젝트 파일을 다시 읽는다 (BVE Object 폴더를 바꿨거나 파일이 바뀜). 노선 데이터는 그대로"""
        if self.runner is not None:
            self._new_previews()
            self.model_changed.emit()
            self.selection_changed.emit(self)

    def save(self, path):
        """.dat 저장. 다 쓴 뒤에 바꿔치기하므로 도중에 실패해도 원래 파일은 그대로"""
        temporary = f'{path}.saving'
        try:
            save_runner(self.runner, temporary)
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.remove(temporary)
        self.path = path
        self._saved = self.history.current
        self.state_changed.emit()

    @property
    def dirty(self):
        """저장한 뒤 바뀌었는지 (되돌려서 저장한 상태로 오면 False)"""
        return self.runner is not None and self.history.current is not self._saved

    # ── 편집 ─────────────────────────────────────────
    def edit(self, label, action, partial=False):
        """편집 하나: action(runner) → 재계산 → 기록 → 화면 갱신. action 은 코어 편집 함수를 부르고 안내 문구 목록을 돌려준다.
        코어가 거부하면(ValueError) 아무것도 바꾸지 않고 failed 로 알린다. 반환: 편집했으면 True
        partial: 코어가 도중에 거부할 수 있는 편집(정거장 등) — 거부돼도 마지막 기록 상태로 되돌린다"""
        runner = self.runner
        if runner is None:
            return False
        before = set(getattr(runner, 'wire_errors', None) or [])
        try:
            notices = list(action(runner) or [])
        except ValueError as e:
            if partial:
                self.history.rollback(runner)
                self._refresh()
            self.failed.emit(label, str(e))
            return False
        except Exception as e:  # noqa: BLE001 - 반쯤 바뀐 상태를 남기지 않는다
            self._roll_back(label, e)
            return False
        try:
            rebuild(runner)
        except Exception as e:  # noqa: BLE001
            self._roll_back(label, e)
            return False
        runner.log(label)
        notices += [f'⚠️ {e}' for e in runner.wire_errors or [] if e not in before]
        for text in notices:
            runner.log(text)
        take_label(runner)
        self.history.record(runner, label)
        self._refresh()
        if notices:
            self.noticed.emit(label, notices)
        return True

    def _roll_back(self, label, error):
        self.history.rollback(self.runner)
        self._refresh()
        self.failed.emit(label, f'예상하지 못한 오류가 나서 편집 전으로 되돌렸습니다.\n{type(error).__name__}: {error}')

    def undo(self):
        self._step_history(self.history.undo, '되돌림')

    def redo(self):
        self._step_history(self.history.redo, '다시 실행')

    def _step_history(self, action, verb):
        if self.runner is None:
            return
        try:
            label = action(self.runner)
        except ValueError:                    # 더 되돌릴(다시 실행할) 것이 없음
            return
        self.runner.log(f'{verb}: {label}')
        take_label(self.runner)
        self._refresh()

    def _refresh(self):
        """데이터가 바뀐 뒤 화면 갱신. 전주가 새 객체일 수 있으므로 선택은 키로 다시 찾는다 (삭제됐으면 선택 없음)"""
        if self._previews_stale():
            self._new_previews()
        unit = self.unit
        self.key = None if unit is None else unit.key
        self.model_changed.emit()
        self.selection_changed.emit(self)
        self.state_changed.emit()

    # ── 선택 ─────────────────────────────────────────
    def select(self, track, key, source=None):
        if (track, key) == (self.track, self.key):
            return
        self.track, self.key = track, key
        self.selection_changed.emit(source)

    def step(self, delta):
        """같은 트랙의 앞(-1)/다음(+1) 전주 고르기 (끝이면 그대로). 고른 게 없으면 첫 트랙 첫 전주"""
        if self.runner is None:
            return
        track = self.track if self.key is not None else track_keys(self.runner)[0]
        units = pole_units.track_units(self.runner.poledata[track])
        keys = [u.key for u in units]
        i = keys.index(self.key) + delta if self.key in keys else 0
        if 0 <= i < len(keys):
            self.select(track, keys[i])

    @property
    def unit(self):
        """선택한 전주 단위 (PoleUnit) — 없으면 None"""
        if self.runner is None or self.key is None:
            return None
        return pole_units.find_unit(self.runner.poledata.get(self.track, []), self.key)
