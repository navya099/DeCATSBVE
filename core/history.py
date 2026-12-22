"""편집 되돌리기·다시 실행 (GUI 없이 동작)

편집이 끝날 때마다(rebuild → MODEL_CHANGED) runner 전체 상태를 저장(.dat 저장과 같은 pickle, zlib 압축)하고,
되돌리기는 이전 상태를 같은 runner 객체에 다시 채운다 — 화면·편집기가 가진 runner 참조는 그대로 쓸 수 있다.
전주 객체는 새로 만들어지므로 화면은 전주 uid 로 선택을 다시 찾는다.

상태가 바뀌지 않은 MODEL_CHANGED(선택 갱신 등)는 기록하지 않는다 (바이트 비교).
"""
import pickle
import zlib

TRANSIENT = ('log_widget', 'recent_logs')   # 저장·비교에서 빼고 되돌릴 때도 지금 값을 유지 (화면 위젯, 최근 로그)
DEFAULT_LIMIT = 30


def snapshot(runner):
    """runner 상태 → 압축 바이트 (TRANSIENT 속성 제외)"""
    kept = {name: runner.__dict__[name] for name in TRANSIENT if name in runner.__dict__}
    for name in kept:
        runner.__dict__[name] = None
    try:
        return zlib.compress(pickle.dumps(runner, protocol=pickle.HIGHEST_PROTOCOL), 1)
    finally:
        runner.__dict__.update(kept)


def take_label(runner, default='편집'):
    """마지막 기록 뒤 runner.log 로 남긴 문구 중 첫 번째(경고 제외)를 편집 설명으로 — 목록은 비운다"""
    logs = runner.__dict__.get('recent_logs') or []
    label = next((m for m in logs if m and not m.startswith('⚠')), default)
    runner.__dict__['recent_logs'] = []
    return label


def restore(runner, blob):
    """snapshot 바이트로 runner 상태를 되살린다 (같은 객체, TRANSIENT 속성은 지금 값 유지).
    전주 사이 연결(_next)은 .dat 저장처럼 빠져 있으므로 불러오기와 같이 rebuild 로 다시 잇고 파생 값을 계산한다"""
    from core.model_rebuilder import rebuild
    state = pickle.loads(zlib.decompress(blob))
    kept = {name: runner.__dict__.get(name) for name in TRANSIENT}
    runner.__dict__.clear()
    runner.__dict__.update(state.__dict__)
    runner.__dict__.update(kept)
    rebuild(runner)


class EditHistory:
    """편집 상태 목록과 지금 위치. record 는 편집 뒤, undo/redo 는 그 사이를 오간다"""

    def __init__(self, limit=DEFAULT_LIMIT):
        self.limit = max(1, int(limit))
        self._states = []           # [(압축 상태, 설명)]
        self._index = -1

    def reset(self, runner, label='시작'):
        """새 runner(실행·불러오기): 기록을 비우고 지금 상태를 시작점으로"""
        if runner is not None:
            take_label(runner)          # 실행·불러오기 로그는 편집 설명이 아님
        self._states = [] if runner is None else [(snapshot(runner), label)]
        self._index = len(self._states) - 1

    def record(self, runner, label='편집'):
        """편집 뒤 상태 기록. 지금 상태와 같으면 기록하지 않음. 되돌린 뒤 새로 편집하면 다시 실행 목록은 버림.
        반환: 기록했으면 True"""
        if runner is None:
            return False
        if self._index < 0:
            self.reset(runner, label)
            return False
        blob = snapshot(runner)
        if blob == self._states[self._index][0]:
            return False
        del self._states[self._index + 1:]
        self._states.append((blob, label or '편집'))
        if len(self._states) > self.limit + 1:        # 시작점 + limit 단계
            del self._states[:len(self._states) - self.limit - 1]
        self._index = len(self._states) - 1
        return True

    @property
    def current(self):
        """지금 상태의 표시 (같은 상태로 돌아오면 같은 객체 — 저장한 뒤 바뀌었는지 비교용). 기록이 없으면 None"""
        return self._states[self._index][0] if self._index >= 0 else None

    def rollback(self, runner):
        """편집 도중 예상하지 못한 오류가 났을 때 마지막 기록 상태로 (기록은 그대로)"""
        if self._index >= 0:
            restore(runner, self._states[self._index][0])

    @property
    def can_undo(self):
        return self._index > 0

    @property
    def can_redo(self):
        return 0 <= self._index < len(self._states) - 1

    @property
    def undo_label(self):
        """되돌리면 취소되는 편집 설명 (없으면 None)"""
        return self._states[self._index][1] if self.can_undo else None

    @property
    def redo_label(self):
        return self._states[self._index + 1][1] if self.can_redo else None

    @property
    def undo_count(self):
        return max(0, self._index)

    @property
    def redo_count(self):
        return len(self._states) - 1 - self._index if self._index >= 0 else 0

    def undo(self, runner):
        """바로 앞 편집을 취소. 반환: 취소한 편집 설명. 되돌릴 것이 없으면 ValueError"""
        if not self.can_undo:
            raise ValueError('되돌릴 편집이 없습니다.')
        label = self._states[self._index][1]
        self._index -= 1
        restore(runner, self._states[self._index][0])
        return label

    def redo(self, runner):
        """되돌린 편집을 다시 적용. 반환: 다시 적용한 편집 설명. 없으면 ValueError"""
        if not self.can_redo:
            raise ValueError('다시 실행할 편집이 없습니다.')
        self._index += 1
        restore(runner, self._states[self._index][0])
        return self._states[self._index][1]
