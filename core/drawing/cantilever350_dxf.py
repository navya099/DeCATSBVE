"""350급 가동브래킷 단면도 (전주별 계산 기하 — core/parts/cantilever350_poles.py, ezdxf)

전주 하나에 칸 하나: 궤도중심 기준 단면 (x = 궤도중심에서, 전주 쪽 −, y = 레일면 위 높이, 단위 m, 실척).
    전주(밑동 ~ 상단, 길이표가 없으면 고리 둘레만), 파이프(경사·상부·수평·보조·사각·곡선당김금구용 수직),
    고리(○), 전차선·조가선 지지점(×), 전주번호·측점·구조물·전주 길이 표시·상부 고리 높이, 경고(빨강)
평행 개소의 두 브래킷은 같은 단면에 겹쳐 그리고 두 번째 브래킷은 '브래킷2' 레이어.
"""
from core.drawing.plan_profile import TEXT_STYLE, new_document

CELL_W, CELL_H, COLUMNS = 7.0, 13.0, 8
TEXT = 0.12
LAYERS = {'mast': ('전주', 4), 'pipe': ('브래킷', 6), 'pipe2': ('브래킷2', 5), 'hinge': ('고리', 2),
          'wire': ('전차선', 3), 'rail': ('선형', 1), 'label': ('전주번호', 7), 'warning': ('경고', 1)}
PIPES = ('slope', 'top', 'arm', 'rigid', 'strut', 'drop')


def _layer(key):
    return {'layer': LAYERS[key][0]}


def _text(msp, text, insert, layer='label', height=TEXT):
    msp.add_mtext(text, dxfattribs={'insert': insert, 'char_height': height, 'style': TEXT_STYLE,
                                    'attachment_point': 7, **_layer(layer)})


def _cross(msp, x, y, r=0.05):
    msp.add_line((x - r, y - r), (x + r, y + r), dxfattribs=_layer('wire'))
    msp.add_line((x - r, y + r), (x + r, y - r), dxfattribs=_layer('wire'))


def draw_cell(msp, result, origin):
    """칸 하나 (origin = 칸 안의 궤도중심·레일면 위치)"""
    ox, oy = origin
    pole = result.pole
    first = result.items[0].cantilever
    gauge = abs(float(pole.gauge))
    half = max(gauge - result.face_gauge, 0.05)               # 기둥 중심 ~ 전주면
    mast_x0, mast_x1 = -gauge - half, -gauge + half
    if result.mast is not None:
        _, length, top = result.mast
        foot = top - length
    else:
        foot, top = first.hinge_lower[1] - 0.6, first.hinge_upper[1] + 0.6
    msp.add_lwpolyline([(ox + mast_x0, oy + foot), (ox + mast_x1, oy + foot), (ox + mast_x1, oy + top),
                        (ox + mast_x0, oy + top)], close=True, dxfattribs=_layer('mast'))
    msp.add_line((ox - 0.75, oy), (ox + 0.75, oy), dxfattribs=_layer('rail'))
    msp.add_line((ox, oy - 0.2), (ox, oy + 0.2), dxfattribs=_layer('rail'))
    for i, item in enumerate(result.items):
        c = item.cantilever
        layer = 'pipe' if i == 0 else 'pipe2'
        for name in PIPES:
            seg = getattr(c, name)
            if seg is not None:
                (x0, y0), (x1, y1) = seg
                msp.add_line((ox + x0, oy + y0), (ox + x1, oy + y1), dxfattribs=_layer(layer))
        for hx, hy in (c.hinge_lower, c.hinge_upper):
            msp.add_circle((ox + hx, oy + hy), 0.04, dxfattribs=_layer('hinge'))
        _cross(msp, ox + c.cw[0], oy + c.cw[1])
        _cross(msp, ox + c.mw[0], oy + c.mw[1])
    mast = f'{result.mast[0]} {result.mast[1]:.2f}m' if result.mast else '길이표 없음'
    names = ' / '.join(f'{item.name or "일반"} {item.bracket_type}' for item in result.items)
    lines = [f'{pole.post_number}  {pole.pos}m  {pole.structure}' + ('  (복주 두 번째)' if result.on_twin else ''),
             names, f'전주 {mast}  상부 고리 {first.hinge_upper[1]:.3f}  하부 {first.hinge_lower[1]:.3f}']
    _text(msp, '\\P'.join(lines), (ox - 2.9, oy - 0.4))
    for k, w in enumerate(result.warnings):
        _text(msp, w, (ox - 2.9, oy - 1.0 - 0.3 * k), layer='warning', height=0.1)


def draw_cantilevers(results, title=''):
    """[PoleCantilever] 를 칸으로 늘어놓은 도면 (ezdxf 문서)"""
    doc = new_document()
    for name, color in LAYERS.values():
        if name not in doc.layers:
            doc.layers.add(name, color=color)
    msp = doc.modelspace()
    if title:
        _text(msp, title, (0, 1.5), height=0.3)
    for n, result in enumerate(results):
        row, col = divmod(n, COLUMNS)
        draw_cell(msp, result, (col * CELL_W + CELL_W * 0.75, -(row + 1) * CELL_H))
    return doc
