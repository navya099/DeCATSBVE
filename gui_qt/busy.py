"""오래 걸리는 일(자동 배치·라이브러리 받기·저장)을 뒤에서 하고 진행 창을 띄운다 — 화면이 '응답 없음' 이 되지 않게"""
from pyqtgraph.Qt import QtCore, QtWidgets

Qt = QtCore.Qt


class _Worker(QtCore.QThread):
    def __init__(self, action):
        super().__init__()
        self.action, self.value, self.error = action, None, None

    def run(self):
        try:
            self.value = self.action()
        except Exception as e:  # noqa: BLE001 - 부른 쪽(화면 스레드)에서 다시 낸다
            self.error = e


class _Progress(QtWidgets.QDialog):
    def __init__(self, title, parent):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        self.setMinimumWidth(460)
        body = QtWidgets.QVBoxLayout(self)
        self.text = QtWidgets.QLabel(title)
        self.text.setWordWrap(True)
        bar = QtWidgets.QProgressBar()
        bar.setRange(0, 0)
        body.addWidget(self.text)
        body.addWidget(bar)

    def reject(self):
        """Esc·닫기로 닫히지 않는다 (도중에 멈출 수 없는 일)"""

    def show_line(self, line):
        self.text.setText(line[:200])


def run_busy(parent, title, action, logged=None):
    """action() 을 뒤에서 실행하고 끝날 때까지 기다린다 (화면은 계속 그려짐). action 은 화면을 건드리면 안 된다.
    logged: 진행 창에 마지막 줄을 보일 신호(str). 반환: action 의 값. action 이 낸 예외는 그대로 다시 낸다"""
    worker, progress, loop = _Worker(action), _Progress(title, parent), QtCore.QEventLoop()
    worker.finished.connect(loop.quit)
    if logged is not None:
        logged.connect(progress.show_line)
    progress.show()
    worker.start()
    if hasattr(loop, 'exec'):
        loop.exec()
    else:
        loop.exec_()
    worker.wait()
    if logged is not None:
        logged.disconnect(progress.show_line)
    progress.done(0)
    progress.deleteLater()
    if worker.error is not None:
        raise worker.error
    return worker.value
