"""입력창: 전주 추가, 구성품 추가와 공통 틀 FormDialog (값만 모으고 편집은 commands 가 한다)"""
from pyqtgraph.Qt import QtCore, QtWidgets

from core.pole import pole_edit

ADD_KINDS = (('장비', 'eq'), ('브래킷', 'br'), ('피팅 (고른 브래킷에)', 'fit'), ('밴드/부속', 'acc'))


def library_line(runner, text=''):
    """인덱스 라이브러리 이름을 입력하면서 찾는 칸"""
    line = QtWidgets.QLineEdit(text)
    model = QtCore.QStringListModel(line)
    completer = QtWidgets.QCompleter(model, line)
    completer.setCompletionMode(QtWidgets.QCompleter.CompletionMode.UnfilteredPopupCompletion)
    line.setCompleter(completer)
    line.textEdited.connect(lambda t: model.setStringList(
        [name for name, _ in pole_edit.search(runner.idxlib, t, limit=50)]))
    return line


class FormDialog(QtWidgets.QDialog):
    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.form = QtWidgets.QFormLayout(self)
        self.fields = {}

    def add(self, key, label, widget):
        self.fields[key] = widget
        self.form.addRow(label, widget)
        return widget

    def finish(self, note='', accept='추가'):
        if note:
            text = QtWidgets.QLabel(note)
            text.setWordWrap(True)
            text.setEnabled(False)
            self.form.addRow(text)
        kinds = QtWidgets.QDialogButtonBox.StandardButton
        buttons = QtWidgets.QDialogButtonBox()
        buttons.addButton(accept, QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(kinds.Cancel).setText('취소')
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.form.addRow(buttons)

    def values(self):
        return {k: w.currentText() if isinstance(w, QtWidgets.QComboBox) else w.text() for k, w in self.fields.items()}


class AddPoleDialog(FormDialog):
    def __init__(self, defaults, parent=None):
        super().__init__('전주 추가', parent)
        for key, label in (('post_number', '전주번호'), ('pos', '측점 (m)'), ('gauge', '건식게이지 (m, 좌 −/우 +)')):
            self.add(key, label, QtWidgets.QLineEdit(str(defaults.get(key, ''))))
        combo = self.add('base_type', '기본 타입', QtWidgets.QComboBox())
        combo.addItems(pole_edit.BASE_TYPES)
        combo.setCurrentText(defaults.get('base_type') or 'I')
        self.finish('기본값: 고른 전주와 다음 전주의 가운데, 그 자리 구조물의 건식게이지, 앞 전주와 반대 타입')


class AddComponentDialog(FormDialog):
    def __init__(self, runner, parent=None):
        super().__init__('구성품 추가', parent)
        self.kind = self.add('kind', '종류', QtWidgets.QComboBox())
        self.kind.addItems([text for text, _ in ADD_KINDS])
        self.add('name', '이름', library_line(runner)).setMinimumWidth(320)
        self.add('index', '인덱스', QtWidgets.QLineEdit())
        for key in ('x', 'y'):
            self.add(key, f'{key} (m)', QtWidgets.QLineEdit('0'))
        self.add('rotation', '회전 (도)', QtWidgets.QLineEdit('0'))
        self.add('equipment_type', '장비 종류', QtWidgets.QLineEdit('기타장비'))
        self.finish('이름이나 인덱스 중 하나만 넣어도 인덱스 라이브러리에서 나머지를 찾습니다.')

    @property
    def kind_key(self):
        return ADD_KINDS[self.kind.currentIndex()][1]


class DrawingDialog(FormDialog):
    """도면 축척"""

    def __init__(self, scales, parent=None):
        super().__init__('도면(DXF) 저장', parent)
        self.add('plan', '평면 축척 1:', QtWidgets.QLineEdit(str(scales[0])))
        self.add('vertical', '종단 수직 축척 1:', QtWidgets.QLineEdit(str(scales[1])))
        self.finish('평면도 하나와 트랙마다 종단면도를 고른 폴더에 저장합니다 (350급은 가동브래킷 단면도도).', '폴더 고르기…')


def run_dialog(dialog):
    """모달 창을 띄우고 확인했으면 True (Qt5/6 이름 차이)"""
    return bool(dialog.exec_() if hasattr(dialog, 'exec_') else dialog.exec())
