"""정거장 단면도 (DXF) — 정거장마다 한 파일, 단면(빔 측점)마다 칸 하나

칸: x = 본선(레일 0) 기준 오프셋 (BVE x, 오른쪽 +), y = 레일면 위 높이 (m, 실척 — 정거장 CSV 와 같은 좌표).
    레일(선로 중심·이름), 기둥(밑동 ~ 머리, 단면 폭), 빔(아랫면 ~ 윗면), 빔에 매단 하수강·기둥 지지 브래킷:
    350급은 계산한 가동브래킷 파이프·고리(core/parts/cantilever350_poles), 그 밖은 하수강 선과 전차선 위치(×),
    기둥 간격·선로 간격 치수, 기둥·빔 오브젝트 이름 (정거장 CSV 와 같은 이름), 문제(빨강)
데이터는 정거장 CSV 묶음(bve/station_csv.station_bundles)과 같은 단면·같은 이름이다.
"""
import re

from core.drawing.plan_profile import TEXT_STYLE, new_document

TEXT = 0.15
MARGIN = 3.0          # 칸 좌우 여백 (m)
CELL_H = 17.0         # 칸 높이 (기둥 밑동 −3.2 ~ 머리 +9, 글자)
COLUMNS = 3
LAYERS = {'column': ('정거장기둥', 4), 'beam': ('정거장빔', 4), 'hanger': ('하수강', 30), 'pipe': ('브래킷', 6),
          'hinge': ('고리', 2), 'wire': ('전차선', 3), 'rail': ('선형', 1), 'dim': ('치수', 8),
          'label': ('전주번호', 7), 'warning': ('경고', 1)}
PIPES = ('slope', 'top', 'arm', 'rigid', 'strut', 'drop')
DEFAULT_WIDTH = 0.3


def _layer(key):
    return {'layer': LAYERS[key][0]}


def _text(msp, text, insert, layer='label', height=TEXT, attachment=7):
    msp.add_mtext(text, dxfattribs={'insert': insert, 'char_height': height, 'style': TEXT_STYLE,
                                    'attachment_point': attachment, **_layer(layer)})


def _cross(msp, x, y, r=0.06):
    msp.add_line((x - r, y - r), (x + r, y + r), dxfattribs=_layer('wire'))
    msp.add_line((x - r, y + r), (x + r, y - r), dxfattribs=_layer('wire'))


def column_extent(column, settings):
    """기둥 (폭, 밑동 높이) — 레일면 기준. 350급 H형주는 데이터셋 단면·밑동, 강관주는 지름·기초 깊이, 그 밖은 규격 숫자"""
    from core.station.mesh import PIPE_BOTTOM
    from core.station.portal_beam import COLUMN_KIND
    if column.kind == COLUMN_KIND:
        col = settings['portal_beam']['column']
        dims = col['sections'].get(f'{column.kind}-{column.spec}')
        return (float(dims[0]) if dims else DEFAULT_WIDTH), float(col['foot'])
    if column.kind == '강관주':
        return float(settings['pipe_diameter'].get(column.spec, DEFAULT_WIDTH)), -PIPE_BOTTOM
    numbers = [float(n) for n in re.findall(r'\d+(?:\.\d+)?', str(column.spec))]
    width = max(numbers[-2:]) / 1000 if numbers else DEFAULT_WIDTH     # H250x250 → 0.25, L75x300x400 → 0.4
    return (width if 0.05 < width < 1.5 else DEFAULT_WIDTH), 0.0


def _poles_at(runner, pos):
    """측점의 전주 (트랙, 전주) — 단면에 매단 브래킷을 그릴 대상"""
    from core.tracks import track_keys
    for track in track_keys(runner):
        for pole in runner.poledata.get(track) or []:
            if abs(pole.pos - pos) < 0.01:
                yield track, pole


def draw_portal(msp, runner, portal, settings, origin, cantilevers):
    """단면 하나를 origin(본선 레일 0, 레일면)에 그린다. 반환: 문제 문장 목록"""
    from core.station.mesh import beam_bottom, beam_top
    from core.tracks import rail_index, track_label
    ox, oy = origin
    problems = list(getattr(portal, 'problems', []) or [])
    # 레일
    for key, x in sorted(portal.rails.items(), key=lambda kv: kv[1]):
        msp.add_line((ox + x - 0.75, oy), (ox + x + 0.75, oy), dxfattribs=_layer('rail'))
        msp.add_line((ox + x, oy - 0.2), (ox + x, oy + 0.3), dxfattribs=_layer('rail'))
        name = '본선' if key == 0 else f'레일 {key}'
        _text(msp, name, (ox + x, oy - 0.35), layer='rail', height=0.12, attachment=2)
    # 기둥
    tops = []
    for column in portal.columns:
        width, foot = column_extent(column, settings)
        top = foot + float(column.length)
        tops.append(top)
        x0, x1 = ox + column.x - width / 2, ox + column.x + width / 2
        msp.add_lwpolyline([(x0, oy + foot), (x1, oy + foot), (x1, oy + top), (x0, oy + top)], close=True,
                           dxfattribs=_layer('column'))
        name = column.name or f'{column.kind}-{column.spec}-{column.length:g}m'
        note = ' (홈겸용주)' if getattr(column, 'on_platform', False) else ''
        _text(msp, name + note, (ox + column.x, oy + top + 0.15), layer='column', height=0.11, attachment=8)
    # 빔
    for beam in portal.beams:
        lo = beam_bottom(beam.type, beam.length, settings)
        hi = beam_top(beam.type, beam.length, settings)
        x0, x1 = ox + beam.x, ox + beam.x + beam.length
        msp.add_lwpolyline([(x0, oy + lo), (x1, oy + lo), (x1, oy + hi), (x0, oy + hi)], close=True,
                           dxfattribs=_layer('beam'))
        _text(msp, beam.name or f'{beam.type}-{beam.length:g}m', ((x0 + x1) / 2, oy + hi + 0.1), layer='beam',
              height=0.12, attachment=8)
    # 빔·기둥에 단 브래킷 (선로마다)
    rail_x = dict(portal.rails)
    lowest_beam = min((beam_bottom(b.type, b.length, settings) for b in portal.beams), default=None)
    for track, pole in _poles_at(runner, portal.pos):
        try:
            x_rail = rail_x[rail_index(runner, track)]
        except (KeyError, ValueError):
            continue
        sign = -1.0 if float(pole.gauge) > 0 else 1.0         # 계산 기하: 전주 쪽 − → 노선 x
        mount = getattr(pole, 'beam_mount', '')
        results = cantilevers.get(id(pole), [])
        pole_x = ox + x_rail + float(pole.gauge)
        if mount in ('hanger', 'shared') and lowest_beam is not None:
            low = min((it.cantilever.hinge_lower[1] for r in results for it in r.items), default=4.9) - 0.15
            msp.add_line((pole_x, oy + lowest_beam), (pole_x, oy + low), dxfattribs=_layer('hanger'))
        for result in results:
            for item in result.items:
                c = item.cantilever
                for name in PIPES:
                    seg = getattr(c, name)
                    if seg is not None:
                        (x0, y0), (x1, y1) = seg
                        msp.add_line((ox + x_rail + sign * x0, oy + y0), (ox + x_rail + sign * x1, oy + y1),
                                     dxfattribs=_layer('pipe'))
                for hx, hy in (c.hinge_lower, c.hinge_upper):
                    msp.add_circle((ox + x_rail + sign * hx, oy + hy), 0.04, dxfattribs=_layer('hinge'))
                _cross(msp, ox + x_rail + sign * c.cw[0], oy + c.cw[1])
                _cross(msp, ox + x_rail + sign * c.mw[0], oy + c.mw[1])
            problems += [f'{track_label(track)} {w}' for w in result.warnings]
        if not results and pole.brackets:                  # 350급이 아닌 데이터셋: 전차선 위치만
            try:
                cw = float(runner.dataprocessor.get_contact_wire_height(pole.structure))
            except Exception:  # noqa: BLE001 - 높이를 모르면 표시하지 않음
                continue
            for b in pole.brackets:
                _cross(msp, ox + x_rail + float(getattr(b, 'stagger', 0.0) or 0.0), oy + cw)
    # 치수: 기둥 간격 (아래 1줄), 선로 간격 (아래 2줄)
    _dimension_row(msp, [c.x for c in portal.columns], ox, oy - 1.0)
    _dimension_row(msp, sorted(portal.rails.values()), ox, oy - 1.7)
    return problems


def _dimension_row(msp, xs, ox, y):
    xs = sorted(xs)
    if len(xs) < 2:
        return
    msp.add_line((ox + xs[0], y), (ox + xs[-1], y), dxfattribs=_layer('dim'))
    for x in xs:
        msp.add_line((ox + x, y - 0.1), (ox + x, y + 0.1), dxfattribs=_layer('dim'))
    for a, b in zip(xs, xs[1:]):
        _text(msp, f'{b - a:.3f}', (ox + (a + b) / 2, y + 0.05), layer='dim', height=0.12, attachment=8)


def draw_station(runner, name, portals, settings=None, title=None):
    """정거장 하나의 단면도 (ezdxf 문서). portals: 그 정거장의 StationPortal 목록.
    title: 제목 앞부분 (기본 '정거장 단면도 — <이름>', 터널 갱구 빔은 '터널 갱구 빔 단면도')"""
    from bve.station_csv import StationCSV
    from core.parts.cantilever350_poles import pole_cantilevers
    settings = settings or runner.dataprocessor.get_station_settings()
    StationCSV(portals, settings, getattr(runner, 'idxlib', None)).create_csv()   # CSV 와 같은 오브젝트 이름
    cantilevers = {}
    for result in pole_cantilevers(runner):
        cantilevers.setdefault(id(result.pole), []).append(result)
    doc = new_document()
    for layer, color in LAYERS.values():
        if layer not in doc.layers:
            doc.layers.add(layer, color=color)
    msp = doc.modelspace()
    title = title or f'정거장 단면도 — {name}'
    _text(msp, f'{title} (단면 {len(portals)}개, 본선 레일 0 기준, 단위 m)', (0, 2.0), height=0.4)
    lefts = [min([c.x for c in p.columns] + list(p.rails.values()) + [0.0]) for p in portals]
    rights = [max([c.x for c in p.columns] + list(p.rails.values()) + [0.0]) for p in portals]
    width = (max((r - l for l, r in zip(lefts, rights)), default=0.0)) + 2 * MARGIN
    for n, portal in enumerate(portals):
        row, col = divmod(n, COLUMNS)
        origin = (col * width + MARGIN - lefts[n], -(row + 1) * CELL_H + 4.0)
        problems = draw_portal(msp, runner, portal, settings, origin, cantilevers)
        head = f'{portal.post_number}  {portal.pos:g}m'
        _text(msp, head, (origin[0] + lefts[n], origin[1] + 11.0), height=0.25)
        for k, problem in enumerate(problems):
            _text(msp, problem, (origin[0] + lefts[n], origin[1] - 2.4 - 0.25 * k), layer='warning', height=0.12)
    return doc
