"""실행 설정 창 — 노선 파일·설계·트랙·구간 위치·데이터셋. 값만 모으고 검사·적용은 core/run_settings.py 가 한다"""
import os

from pyqtgraph.Qt import QtCore, QtWidgets

from core import run_settings
from core.dataset_edit import DatasetDocument
from dataset.dataset_manager import SUPPORTED_SPEEDS
from gui_qt.dataset_editor import DatasetEditor
from gui_qt.dialogs import run_dialog
from gui_qt.section_layout import SectionLayoutDialog
from gui_qt.widgets import Message, button_row

Qt = QtCore.Qt
CHOICES = {
    'generate': (('자동 배치', 'auto'), ('빈 노선 (전주를 직접 추가)', 'manual')),
    'speed': tuple((f'{s} km/h', s) for s in SUPPORTED_SPEEDS),
    'mode': (('단선', 'single'), ('복선', 'double')),
    'main_direction': (('좌측', 'L'), ('우측', 'R')),
    'tunnel_direction': (('좌측', 'L'), ('우측', 'R')),
    'airjoint_type': (('단주', 'single'), ('복주', 'double_pole')),
    'double_pole_feeder': (('두 전주 모두', 'both'), ('앞 전주만', 'front'), ('데이터셋 값', 'dataset')),
    'custom': (('표준 (설계속도별)', False), ('커스텀 파일', True)),
}
JSON_FILTER, XLSX_FILTER = '데이터셋 (*.json *.JSON);;모든 파일 (*)', '엑셀 (*.xlsx);;모든 파일 (*)'


class RunDialog(QtWidgets.QDialog):
    run_requested = QtCore.pyqtSignal(dict) if hasattr(QtCore, 'pyqtSignal') else QtCore.Signal(dict)
    options_requested = QtCore.pyqtSignal(dict) if hasattr(QtCore, 'pyqtSignal') else QtCore.Signal(dict)

    def __init__(self, settings, has_route, parent=None):
        """settings: 화면 설정 (core.run_settings.SCREEN_DEFAULTS). has_route: 열린 노선이 있으면 '다시 배치하지 않고' 도 가능"""
        super().__init__(parent)
        self.setWindowTitle('실행 설정')
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.fields, self.rows = {}, {}
        self.sections = []
        body = QtWidgets.QVBoxLayout(self)
        columns = QtWidgets.QHBoxLayout()
        left, right = QtWidgets.QVBoxLayout(), QtWidgets.QVBoxLayout()
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)

        form = self._group(body, '노선 파일')
        self._path(form, 'info_dir', '노선 파일 폴더', 'BVEParser 출력 폴더 (bve_alignment.txt 등)', None)
        self._path(form, 'structure', '구조물 파일', '교량·터널 시트가 있는 xlsx', XLSX_FILTER)
        self.found = QtWidgets.QLabel()
        self.found.setEnabled(False)
        form.addRow('', self.found)
        body.addLayout(columns)

        form = self._group(left, '설계')
        self._choice(form, 'generate', '생성')
        self._choice(form, 'speed', '설계속도')
        self._line(form, 'start', '시작 측점 (m)')
        self._line(form, 'end', '끝 측점 (m)', '비우면 선형 끝까지')
        self._line(form, 'brokenchain', '파정 (m)')
        form = self._group(left, '데이터셋')
        self._choice(form, 'custom', '데이터셋')
        self._path(form, 'custom_json', 'JSON', '커스텀 데이터셋', JSON_FILTER)
        self._path(form, 'custom_spandata', '경간표', '커스텀 spandata xlsx', XLSX_FILTER)
        row, _ = button_row(('데이터셋 편집…', self.edit_dataset))
        form.addRow('', row)

        form = self._group(right, '트랙')
        self._choice(form, 'mode', '선로')
        self._choice(form, 'main_direction', '본선 전주')
        self._choice(form, 'tunnel_direction', '터널 안 전주')
        self._line(form, 'track_distance', '선로중심간격 (m)')
        self._line(form, 'sub_rail', '상선 레일번호', '비우면 일정 간격, 넣으면 rail_info.txt 좌표')
        form = self._group(right, '에어조인트·에어섹션')
        self._choice(form, 'airjoint_type', '에어조인트')
        self._line(form, 'double_pole_spacing', '복주 간격 (m)', '비우면 데이터셋 값')
        self._choice(form, 'double_pole_feeder', '복주 급전선설비')
        row, (self.btn_sections,) = button_row(('위치 지정…', self.edit_sections))
        self.sections_text = QtWidgets.QLabel()
        row.layout().insertWidget(1, self.sections_text)
        form.addRow('구간 위치', row)
        left.addStretch(1)
        right.addStretch(1)

        self.message = Message()
        body.addWidget(self.message)
        row = QtWidgets.QHBoxLayout()
        self.btn_options = QtWidgets.QPushButton('다시 배치하지 않고 적용')
        self.btn_options.setToolTip('지금 노선은 그대로 두고 데이터셋과 복주 설정만 바꿉니다 (되돌리기 가능). 전선은 바로 다시 계산되고, '
                                    '전주 구성은 이후 편집하는 전주부터 새 데이터셋을 따릅니다.')
        self.btn_options.setVisible(has_route)
        self.btn_run = QtWidgets.QPushButton('실행')
        self.btn_run.setDefault(True)
        close = QtWidgets.QPushButton('닫기')
        for button in (self.btn_options, close):
            button.setAutoDefault(False)
        self.btn_run.clicked.connect(lambda _checked=False: self.run_requested.emit(self.values()))
        self.btn_options.clicked.connect(lambda _checked=False: self.options_requested.emit(self.values()))
        close.clicked.connect(lambda _checked=False: self.close())
        row.addWidget(self.btn_options)
        row.addStretch(1)
        row.addWidget(self.btn_run)
        row.addWidget(close)
        body.addLayout(row)
        self.set_values(settings)

    # ── 입력 칸 ──────────────────────────────────────
    def _group(self, layout, title):
        box = QtWidgets.QGroupBox(title)
        layout.addWidget(box)
        return QtWidgets.QFormLayout(box)

    def _add(self, form, key, label, widget, row=None):
        self.fields[key] = widget
        form.addRow(label, row or widget)
        self.rows[key] = (form.labelForField(row or widget), row or widget)

    def _line(self, form, key, label, hint=''):
        line = QtWidgets.QLineEdit()
        line.setPlaceholderText(hint)
        line.textChanged.connect(lambda _text: self.refresh())
        self._add(form, key, label, line)
        return line

    def _choice(self, form, key, label):
        combo = QtWidgets.QComboBox()
        for text, value in CHOICES[key]:
            combo.addItem(text, value)
        combo.currentIndexChanged.connect(lambda _i: self.refresh())
        self._add(form, key, label, combo)

    def _path(self, form, key, label, hint, file_filter):
        line = QtWidgets.QLineEdit()
        line.setPlaceholderText(hint)
        line.setMinimumWidth(180)
        line.textChanged.connect(lambda _text: self.refresh())
        button = QtWidgets.QPushButton('찾기…')
        button.setAutoDefault(False)
        button.clicked.connect(lambda _checked=False: self._browse(key, label, file_filter))
        box = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(line, 1)
        row.addWidget(button)
        self._add(form, key, label, line, box)

    def _browse(self, key, label, file_filter):
        now = self.fields[key].text().strip()
        start = now or self.fields['info_dir'].text().strip()
        if file_filter is None:
            path = QtWidgets.QFileDialog.getExistingDirectory(self, label, start)
        else:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, label, start, file_filter)
        if path:
            self.fields[key].setText(path)

    def set_values(self, settings):
        settings = {**run_settings.SCREEN_DEFAULTS, **settings}
        self.sections = [dict(e) for e in settings['sections'] or []]
        for key, widget in self.fields.items():
            widget.blockSignals(True)
            if isinstance(widget, QtWidgets.QComboBox):
                widget.setCurrentIndex(max(0, widget.findData(settings[key])))
            else:
                widget.setText(str(settings[key] if settings[key] is not None else ''))
            widget.blockSignals(False)
        self.refresh()

    def values(self):
        out = {k: w.currentData() if isinstance(w, QtWidgets.QComboBox) else w.text().strip()
               for k, w in self.fields.items()}
        return {**out, 'sections': [dict(e) for e in self.sections]}

    def refresh(self):
        """쓰지 않는 칸은 잠그고, 찾은 파일과 문제를 보인다"""
        v = self.values()
        double, custom, auto = v['mode'] == 'double', v['custom'], v['generate'] == 'auto'
        for key, on in (('tunnel_direction', not double), ('track_distance', double), ('sub_rail', double),
                        ('custom_json', custom), ('custom_spandata', custom)):
            for widget in self.rows[key]:
                widget.setEnabled(on)
        self.btn_sections.setEnabled(auto)
        n = len(self.sections)
        self.sections_text.setText(f'{n}곳 지정' if n else '1600m 마다 자동')
        files = run_settings.info_files(v['info_dir'])
        self.found.setText('찾은 파일: ' + (', '.join(os.path.basename(p) for p in files.values()) or '없음'))
        try:
            run_settings.prepare(v)
        except ValueError as e:
            self.message.show_text(str(e), bad=True)
            self.btn_run.setEnabled(False)
        else:
            self.message.show_text('')
            self.btn_run.setEnabled(True)

    # ── 딸린 창 ──────────────────────────────────────
    def edit_sections(self):
        dialog = SectionLayoutDialog(self.sections, self.values()['airjoint_type'], self)
        if run_dialog(dialog):
            self.sections = dialog.entries
            self.refresh()

    def edit_dataset(self):
        """커스텀이면 지정한 파일, 아니면 설계속도의 표준 데이터셋 (표준은 덮어쓰지 않고 커스텀으로 저장)"""
        v = self.values()
        try:
            document = (DatasetDocument.load(v['custom_json'], v['custom_spandata']) if v['custom']
                        else DatasetDocument.from_standard(v['speed']))
        except Exception as e:  # noqa: BLE001 - 없는 파일·깨진 JSON·엑셀
            QtWidgets.QMessageBox.warning(self, '데이터셋 편집', f'데이터셋을 열 수 없습니다.\n\n{e}')
            return
        self.editor = DatasetEditor(document, self)
        self.editor.use_requested.connect(self._use_dataset)
        self.editor.show()

    def _use_dataset(self, json_path, xlsx_path):
        self.set_values({**self.values(), 'custom': True, 'custom_json': json_path, 'custom_spandata': xlsx_path})
