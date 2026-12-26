"""DeCATSBVE 실행:  python main.py [노선.dat]

Qt 화면(gui_qt)이 기본이다. 필요한 모듈(pyqtgraph, PyQt5)이 없으면 이전 Tk 화면으로 연다 (직접 열기: python main_tk.py).
"""
import sys


def main(argv=None):
    try:
        from pyqtgraph.Qt import QtWidgets  # noqa: F401
    except ImportError as e:
        print(f'Qt 화면을 열 수 없어 이전 화면으로 엽니다: {e}\n설치: python -m pip install -r requirements.txt')
        from main_tk import main as tk_main
        return tk_main()
    from gui_qt.main_window import run
    return run(argv)


if __name__ == '__main__':
    sys.exit(main())
