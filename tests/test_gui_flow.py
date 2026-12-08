"""낮은 해상도 화면 배치: 줄바꿈 프레임(gui/flow.py) — tkinter·화면이 있을 때만 (Linux: xvfb-run)"""
import pytest

tk = pytest.importorskip('tkinter')


@pytest.fixture
def root():
    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip('화면 없음')
    yield r
    r.destroy()


def test_flow_frame_wraps_to_width(root):
    from gui.flow import FlowFrame
    flow = FlowFrame(root)
    flow.pack(fill='x')
    buttons = [flow.add(tk.Button(flow, text=f'버튼 {i} ' * 3)) for i in range(6)]
    root.geometry('2000x200')
    root.update()
    assert len({b.winfo_y() + b.master.winfo_y() for b in buttons}) == 1      # 넓으면 한 줄
    root.geometry('250x400')
    root.update()
    rows = {b.winfo_manager() and b.pack_info()['in'] for b in buttons}
    assert len(rows) > 1                                                     # 좁으면 여러 줄
    for b in buttons:                                                        # 줄 프레임이 위젯을 가리지 않음
        assert b.winfo_viewable()
