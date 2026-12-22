"""이전 화면(Tk) 실행:  python main_tk.py — 새 화면(main.py)에 문제가 있을 때"""
import sys


def main():
    from gui.maingui import AutoPoleApp
    AutoPoleApp().mainloop()
    return 0


if __name__ == '__main__':
    sys.exit(main())
