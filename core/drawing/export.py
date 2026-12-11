"""도면 파일 저장: 평면도.dxf, 종단면도_본선.dxf (복선이면 종단면도_상선.dxf),
350급이면 가동브래킷단면도_본선.dxf … (전주별 계산 기하 — core/drawing/cantilever350_dxf.py),
정거장마다 정거장단면도_<정거장명>.dxf (단면마다 기둥·빔·브래킷 — core/drawing/station_dxf.py),
터널 갱구 빔이 있으면 터널갱구빔단면도.dxf (core/station/tunnel_portal.py)"""
import os

from core.drawing.settings import DrawingSettings
from core.tracks import track_label


def export_drawings(runner, out_dir, settings: DrawingSettings | None = None):
    """runner 의 전주·전선으로 도면 저장. 반환: 저장한 파일 경로 목록"""
    from core.drawing.plan_profile import draw_plan, draw_profile
    settings = settings or DrawingSettings()
    if not runner.poledata:
        raise ValueError('도면을 그릴 전주 데이터가 없습니다. 먼저 실행하세요.')
    os.makedirs(out_dir, exist_ok=True)
    files = []
    path = os.path.join(out_dir, '평면도.dxf')
    draw_plan(runner, settings).saveas(path)
    files.append(path)
    for track, poles in runner.poledata.items():
        if not poles:
            continue
        path = os.path.join(out_dir, f'종단면도_{track_label(track)}.dxf')
        draw_profile(runner, track, settings).saveas(path)
        files.append(path)
    from core.drawing.cantilever350_dxf import draw_cantilevers
    from core.parts.cantilever350_poles import pole_cantilevers
    results = pole_cantilevers(runner)
    for track in runner.poledata:
        mine = [r for r in results if r.track == track]
        if mine:
            path = os.path.join(out_dir, f'가동브래킷단면도_{track_label(track)}.dxf')
            draw_cantilevers(mine, f'350급 가동브래킷 단면 — {track_label(track)}').saveas(path)
            files.append(path)
    from bve.station_csv import station_bundles
    from core.drawing.station_dxf import draw_station
    for name, rng, portals, _ in station_bundles(runner):
        if not portals:
            continue
        if getattr(rng, 'kind', '') == 'tunnel':          # 터널 갱구 빔 (core/station/tunnel_portal.py)
            path = os.path.join(out_dir, '터널갱구빔단면도.dxf')
            draw_station(runner, name, portals, title='터널 갱구 빔 단면도').saveas(path)
        else:
            path = os.path.join(out_dir, f'정거장단면도_{name}.dxf')
            draw_station(runner, name, portals).saveas(path)
        files.append(path)
    return files
