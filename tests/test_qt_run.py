"""Qt 화면: 실행 설정, 데이터셋 편집, 내보내기, 시작 화면 (offscreen)"""
import json
import os

import pytest

if os.name != 'nt':
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pg = pytest.importorskip('pyqtgraph', exc_type=ImportError)

from core import run_settings  # noqa: E402
from core.dataset_edit import DatasetDocument  # noqa: E402
from file_io import user_settings  # noqa: E402
from gui_qt.busy import run_busy  # noqa: E402
from gui_qt.dataset_editor import DatasetEditor  # noqa: E402
from gui_qt.main_window import MainWindow  # noqa: E402
from gui_qt.run_dialog import RunDialog  # noqa: E402
from gui_qt.section_layout import SectionLayoutDialog  # noqa: E402
from pyqtgraph.Qt import QtWidgets  # noqa: E402
from xref_module import index_source  # noqa: E402

ROUTE = os.path.abspath('tests/regression_cases/synthetic_route')
Buttons = QtWidgets.QMessageBox.StandardButton
CSV = ('인덱스,파일명,경로\n' + ''.join(f'{i},obj{i},obj{i}.csv\n' for i in range(1, 2000))).encode()


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv('DECATSBVE_SETTINGS', str(tmp_path / 'user' / 'settings.json'))
    monkeypatch.setattr(index_source, '_download', lambda: CSV)


@pytest.fixture
def messages(monkeypatch):
    shown = []
    for kind in ('warning', 'critical'):
        monkeypatch.setattr(QtWidgets.QMessageBox, kind, lambda _p, title, text, *a: shown.append((title, text)))
    return shown


@pytest.fixture
def window(messages):
    app = pg.mkQApp()
    w = MainWindow()
    w.show()
    yield w
    w.document._saved = w.document.history.current
    w.close()
    w.deleteLater()
    app.processEvents()


def process():
    pg.mkQApp().processEvents()


def screen(**changes):
    return {**run_settings.SCREEN_DEFAULTS, 'info_dir': ROUTE, 'structure': os.path.join(ROUTE, 'structure.xlsx'),
            'end': '1500', **changes}


def test_run_from_the_settings_window(window, messages):
    window.act_run.trigger()
    dialog = window.run_window
    assert not dialog.btn_run.isEnabled() and dialog.btn_options.isHidden()
    dialog.set_values(screen())
    assert dialog.btn_run.isEnabled() and 'bve_alignment.txt' in dialog.found.text()
    dialog.btn_run.click()
    process()
    doc = window.document
    assert window.run_window is None and len(doc.runner.poledata['main']) > 20
    assert doc.dirty and doc.path is None and '저장 안 한' in window.windowTitle()
    assert window.act_csv.isEnabled() and '모든 작업 완료' in window.log.toPlainText()
    assert user_settings.get('run_settings')['info_dir'] == ROUTE
    window.open_run()                                  # 다시 열면 이 노선의 설정
    assert window.run_window.values()['end'] == '1500' and not window.run_window.btn_options.isHidden()
    window.run_window.close()


def test_failed_run_keeps_the_route_and_the_window(window, messages, monkeypatch):
    assert window.run_route(screen())
    route = window.document.runner
    window.document._saved = window.document.history.current
    window.open_run()
    assert not window.run_route(screen(sections=[{'kind': 'airjoint_2span', 'pos': 5}]))    # 배치 범위 밖
    assert window.document.runner is route and window.run_window is not None
    assert messages[-1][0] == '실행 오류'
    window.run_window.close()


def test_unsaved_route_is_not_thrown_away(window, monkeypatch):
    assert window.run_route(screen())
    route = window.document.runner
    monkeypatch.setattr(QtWidgets.QMessageBox, 'question', lambda *a: Buttons.Cancel)
    assert not window.run_route(screen(speed=250))
    assert window.document.runner is route


def test_manual_route_shows_and_accepts_a_pole(window):
    from gui_qt import commands
    assert window.run_route(screen(generate='manual', mode='double'))
    window.document.step(1)
    for pos in ('100', '150'):
        assert commands.add_pole(window.document, 'main', {'pos': pos, 'post_number': f'N{pos}', 'gauge': '-3',
                                                           'base_type': 'I'})
    assert len(window.document.runner.wire_data['main']) >= 1


def test_apply_without_placing_again(window, messages):
    assert window.run_route(screen())
    doc = window.document
    before = [p.pos for p in doc.runner.poledata['main']]
    window.open_run()
    window.run_window.fields['double_pole_spacing'].setText('1.6')
    window.run_window.btn_options.click()
    process()
    assert window.run_window is None and doc.runner.double_pole_spacing == 1.6
    assert [p.pos for p in doc.runner.poledata['main']] == before
    doc.undo()
    assert doc.runner.double_pole_spacing == 1.0
    window.apply_options(screen(speed=350))
    assert '새로 배치' in messages[-1][1]


def test_library_refresh_is_undoable_and_reports_no_change(window, monkeypatch, messages):
    window.refresh_library()                           # 노선이 없어도 받아 둔다
    assert window.run_route(screen())
    doc = window.document
    window.refresh_library()
    assert not doc.history.can_undo and '최신' in window.statusBar().currentMessage()
    monkeypatch.setattr(index_source, '_download', lambda: CSV + '5000,새물건,x.csv\n'.encode())
    window.refresh_library()
    assert doc.runner.idxlib.get_index('새물건') == 5000
    previews = doc.previews
    doc.undo()
    assert doc.runner.idxlib.get_index('새물건') is None and doc.previews is not previews
    monkeypatch.setattr(index_source, '_download', lambda: b'')
    window.refresh_library()
    assert messages[-1][0] == '인덱스 라이브러리 갱신 오류'


def test_exports(window, tmp_path, messages):
    assert window.run_route(screen())
    out = tmp_path / 'out'
    out.mkdir()
    assert window.save_csv(str(out)) and window.save_bom(str(out / '물량표.csv'))
    assert {'전주.txt', '전차선.txt', '물량표.csv'} <= set(os.listdir(out))
    assert not window.save_csv(str(out / '물량표.csv' / 'x')) and messages[-1][0] == 'CSV 저장 오류'
    pytest.importorskip('ezdxf')
    assert window.save_drawings(str(out), (1000, 100)) and '평면도.dxf' in os.listdir(out)


def test_section_places(window):
    dialog = SectionLayoutDialog([], 'single', window)
    dialog.pos.setText('700')
    dialog.span.setText('45')
    dialog.add_entry()
    dialog.pos.setText('abc')
    dialog.add_entry()
    assert len(dialog.entries) == 1 and '숫자' in dialog.message.text()
    dialog.table.selectRow(0)
    dialog.positions.setText('600, 650, 700, 750, 800')
    dialog.update_entry()
    assert dialog.entries[0]['positions'] == [600, 650, 700, 750, 800]
    dialog.accept()
    assert dialog.entries[0]['kind'] == 'airjoint_2span'
    dialog.remove_entry()


def test_settings_window_carries_sections(window):
    dialog = RunDialog(screen(sections=[{'kind': 'airsection_single', 'pos': 700}]), False, window)
    assert dialog.values()['sections'][0]['pos'] == 700 and '1곳' in dialog.sections_text.text()
    dialog.fields['custom'].setCurrentIndex(1)
    assert '커스텀 데이터셋' in dialog.message.text() and not dialog.btn_run.isEnabled()
    dialog.close()


def edit_item(editor, path, text):
    editor.items[path].setText(1, text)
    process()


def test_dataset_editor(window, tmp_path, monkeypatch):
    doc = DatasetDocument.from_standard(150)
    editor = DatasetEditor(doc, window)
    editor.show()
    assert not editor.btn_save.isEnabled()              # 표준은 덮어쓰지 않는다
    path = 'mast.gauge.토공'
    old = doc.get(('mast', 'gauge', '토공'))
    edit_item(editor, path, 'abc')
    assert doc.get(('mast', 'gauge', '토공')) == old and '숫자' in editor.message.text()
    assert editor.items[path].text(1) == f'{old:g}'
    edit_item(editor, path, '3.25')
    assert doc.get(('mast', 'gauge', '토공')) == 3.25 and editor.items[path].text(3) == '변경됨'
    editor.search.setText('토공')
    assert not editor.items[path].isHidden() and editor.items['design'].isHidden()
    editor.search.clear()

    cell = editor.spans.item(0, 0)
    column = list(doc.spans[editor.sheet.currentText()].columns).index('인덱스')
    rows = editor.spans.rowCount()
    editor.spans.item(0, column).setText('77')
    process()
    assert doc.spans[editor.sheet.currentText()].at[0, '인덱스'] == 77 and cell is not None
    editor.add_span()
    editor.remove_span()
    assert editor.spans.rowCount() == rows

    names = iter([(str(tmp_path / 'my.json'), ''), (str(tmp_path / 'my_spandata.xlsx'), '')])
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getSaveFileName', lambda *a, **k: next(names))
    used = []
    editor.use_requested.connect(lambda *paths: used.append(paths))
    editor.save_and_use()
    assert used and json.load(open(used[0][0], encoding='utf-8'))['mast']['gauge']['토공'] == 3.25


def test_dataset_editor_asks_before_dropping_changes(window, monkeypatch):
    editor = DatasetEditor(DatasetDocument.from_standard(250), window)
    editor.show()
    edit_item(editor, 'mast.gauge.토공', '3.3')
    monkeypatch.setattr(QtWidgets.QMessageBox, 'question', lambda *a: Buttons.Cancel)
    editor.reject()
    assert editor.isVisible()
    monkeypatch.setattr(QtWidgets.QMessageBox, 'question', lambda *a: Buttons.Discard)
    editor.reject()
    process()


def test_run_dialog_uses_the_edited_dataset(window, tmp_path):
    doc = DatasetDocument.from_standard(150)
    paths = str(tmp_path / 'c.json'), str(tmp_path / 'c.xlsx')
    doc.set(('mast', 'gauge', '토공'), '3.4')
    doc.save(*paths)
    dialog = RunDialog(screen(), False, window)
    dialog._use_dataset(*paths)
    assert dialog.btn_run.isEnabled()
    assert window.run_route(dialog.values())
    assert any(abs(p.gauge) == 3.4 for p in window.document.runner.poledata['main'])
    dialog.close()


def test_busy_passes_values_and_errors(window):
    assert run_busy(window, '일', lambda: 5) == 5
    with pytest.raises(KeyError):
        run_busy(window, '일', lambda: {}['x'])


def test_main_opens_qt_and_falls_back_to_tk(monkeypatch):
    import builtins
    import sys
    import types

    import main
    from gui_qt import main_window
    monkeypatch.setattr(main_window, 'run', lambda argv=None: ('qt', argv))
    assert main.main(['main.py', 'a.dat']) == ('qt', ['main.py', 'a.dat'])
    monkeypatch.setitem(sys.modules, 'main_tk', types.SimpleNamespace(main=lambda: 'tk'))
    real = builtins.__import__

    def without_qt(name, *args, **kwargs):
        if name.startswith('pyqtgraph'):
            raise ImportError('pyqtgraph 없음')
        return real(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', without_qt)
    assert main.main([]) == 'tk'
