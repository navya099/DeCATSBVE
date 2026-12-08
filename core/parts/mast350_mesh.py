"""350급 파라메트릭 H형강주 메시 (코어, GUI 없이 동작)

사용자 결정 (2026-12): 350급 전주는 길이별 인덱스를 만들지 않고, 가동브래킷 계산이 고른 전주 길이
(core/parts/cantilever350.select_mast — KRS PW 1802 부도 1 토공 T~O, 부도 5 좌판식 ET~EN)로 H형강 메시를 만든다.
베이스판 포함(좌판식 = 교량, 부도 9 620×670×30), 앵커·리브는 빼고, 터널(하수강)은 제외.

단면 (데이터셋 mast.parametric.sections — 카탈로그 기둥 이름별 [H, B, t1, t2], KRS PW 1802 부도 1·9):
깊이 H 가 선로 쪽 ~ 바깥 (플랜지가 선로를 향함 — 카탈로그 face = H/2), 폭 B 가 선로 방향.
좌표 (메시): 원점 = 전주 밑동 (RL 기준 mast.length.<구조물>.foot), x = 선로 쪽 + (기존 메시·카탈로그와 같은 방향),
y = 위, z = 선로 방향. 베이스판은 밑동 ~ 두께, H형강은 그 위 ~ 전주 상단 (상단 = 밑동 + 길이, select_mast 와 같음).
베이스판은 선로 쪽 면에서 inner(0.135), 바깥 면에서 depth − H − inner(0.285) 나간다 (부도 9 평면도).
BVE 배치: (기존 x, 밑동) — 오른쪽 전주는 기둥을 180° 돌려 놓으므로 메시는 그대로.

묻힘식 콘크리트 기초 (토공, 조립도 A10A04 토공개소 — 사용자 지정 근거, 그림에 치수가 없어 비례로 잡음, 데이터셋
mast.parametric.foundation): 정사각 width(0.75 — 그림 기초/기둥 폭 비 3.4 × H 0.208 ≈ 0.71, 예전 메시 0.75),
상단 = 기초 상단(mast.foundation_level, 그림의 지면), 바닥 = 밑동 − below(0.2 — 그림에서 기둥 밑동보다 조금 아래).
H형강은 기초 안까지 그대로 (묻힘). 교량은 받침 콘크리트 없이 베이스판만 (사용자 결정).

보호선 지지크램프 (KR DR E-03270-02 비절연보호선 일반개소(철주) — 밴드 없이 지지크램프를 바깥 플랜지에 직접 볼트,
플랜지 끝에서 edge 0.035, 데이터셋 mast.parametric.fpw_clamp): 레일면 + height 에 작은 블록, 보호선은 바깥 플랜지 면에서
clearance 뒤. 그 점이 전주의 fpw 포트 (fpw_point — core/parts/feeders.fpw_port 가 보호선 시점·종점으로 씀).
"""
from enums.component_role import ComponentRole


def _num(v):
    return f'{round(v, 6):g}'


def _box(label, x0, x1, y0, y1, z0, z1, color):
    lines = [f'CreateMeshBuilder, ;{label}']
    for y in (y0, y1):
        for x, z in ((x0, z0), (x1, z0), (x1, z1), (x0, z1)):
            lines.append(f'AddVertex, {_num(x)}, {_num(y)}, {_num(z)},')
    for face in ((0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        lines.append('AddFace2, ' + ', '.join(map(str, face)) + ',')
    lines.append(f'SetColor, {color[0]}, {color[1]}, {color[2]}, 255,')
    return lines


def geometry(section, length, plate, foundation=None, clamp=None):
    """메시 제원 (H, B, t1, t2, 길이, 베이스판 (depth, width, thickness, inner) | None,
    기초 (width, 바닥 y, 상단 y — 밑동 기준) | None, 보호선 크램프 (y — 밑동 기준, clearance, edge) | None) — Mast.mesh"""
    h, b, t1, t2 = (round(float(v), 6) for v in section)
    p = None if not plate else tuple(round(float(plate[k]), 6) for k in ('depth', 'width', 'thickness', 'inner'))
    f = None if not foundation else tuple(round(float(v), 6) for v in foundation)
    c = None if not clamp else tuple(round(float(v), 6) for v in clamp)
    return h, b, t1, t2, round(float(length), 6), p, f, c


def foundation_box(found, foot, level):
    """데이터셋 기초 {width, below} → (width, 바닥, 상단) 밑동 기준. 기초 상단이 밑동보다 낮으면 None"""
    if not found or level is None or level <= foot:
        return None
    return found['width'], -found['below'], level - foot


def clamp_spec(clamp, foot, length):
    """데이터셋 fpw_clamp {height, clearance, edge} → (y, clearance, edge) 밑동 기준. 전주 밖(밑동 아래·상단 위)이면 None"""
    if not clamp:
        return None
    y = clamp['height'] - foot
    return (y, clamp['clearance'], clamp['edge']) if 0 < y < length else None


def _parts(geom):
    return (tuple(geom) + (None, None))[:8]    # 구버전 제원 (기초·보호선 크램프 없음)


CLAMP = {'depth': 0.03, 'height': 0.06, 'width': 0.05}     # 크램프 블록 (대표 형상, 볼트 체결부)


def fpw_point(mast):
    """전주(파라메트릭 H형강주)의 보호선 fpw 포트 레일 좌표 (x, y) — 바깥 플랜지 면 뒤 clearance, 크램프 높이.
    크램프가 없거나 파라메트릭 전주가 아니면 None"""
    geom = getattr(mast, 'mesh', None)
    offset = getattr(mast, 'offset', None)
    if not geom or not isinstance(offset, (tuple, list)):
        return None
    from core.station.portal_beam import is_hanger_geom
    if is_hanger_geom(geom):
        return None
    h, _, _, _, _, _, _, clamp = _parts(geom)
    if not clamp:
        return None
    y, clearance, _ = clamp
    mirror = -1 if abs(float(getattr(mast, 'rotation', 0) or 0) % 360 - 180) < 1e-6 else 1
    return round(float(offset[0]) - mirror * (h / 2 + clearance), 6), round(float(offset[1]) + y, 6)


def mesh_name(geom, mark):
    from core.station.portal_beam import frame_name, hanger_name, is_frame_geom, is_hanger_geom
    if is_hanger_geom(geom):
        return hanger_name(geom)
    if is_frame_geom(geom):
        return frame_name(geom)
    h, b, _, _, length, plate, found, clamp = _parts(geom)
    return (f'H형강주350-{h * 1000:g}X{b * 1000:g}-{mark}-{length:.2f}m' + ('-좌판' if plate else '')
            + ('-기초' if found else '') + (f'-FPW{clamp[0]:.2f}' if clamp else ''))


def mesh_lines(geom, settings, title=None):
    """BVE CSV 오브젝트 줄 — geom = geometry(...), settings = DatasetGetter.get_mast_parametric()
    (정거장 하수강 제원이면 core/station/portal_beam.hanger_lines)"""
    from core.station.portal_beam import frame_lines, hanger_lines, is_frame_geom, is_hanger_geom
    if is_hanger_geom(geom):
        return hanger_lines(geom, settings['color'], title)
    if is_frame_geom(geom):
        return frame_lines(geom, settings['color'], title)
    h, b, t1, t2, length, plate, found, clamp = _parts(geom)
    color = settings['color']
    lines = [f';{title or "350급 H형강주"} — DeCATSBVE 파라메트릭 (원점 = 전주 밑동, x = 선로 쪽 +)']
    if found:
        width, bottom, top = found
        lines += _box('콘크리트 기초', -width / 2, width / 2, bottom, top, -width / 2, width / 2, settings['concrete'])
    y0 = 0.0
    if plate:
        depth, width, thickness, inner = plate
        lines += _box('베이스판', -(depth - h / 2 - inner), h / 2 + inner, 0.0, thickness, -width / 2, width / 2, color)
        y0 = thickness
    lines += _box('플랜지(선로 쪽)', h / 2 - t2, h / 2, y0, length, -b / 2, b / 2, color)
    lines += _box('플랜지(바깥)', -h / 2, -h / 2 + t2, y0, length, -b / 2, b / 2, color)
    lines += _box('웨브', -h / 2 + t2, h / 2 - t2, y0, length, -t1 / 2, t1 / 2, color)
    if clamp:
        y, clearance, edge = clamp
        z = b / 2 - edge
        lines += _box('보호선 지지크램프', -h / 2 - clearance - CLAMP['depth'] / 2, -h / 2, y - CLAMP['height'] / 2,
                      y + CLAMP['height'] / 2, z - CLAMP['width'] / 2, z + CLAMP['width'] / 2, color)
    return lines


def _library_name(idxlib, index):
    from core.parts.assemble import _name
    return _name(idxlib, index)


def spec_label(geom, old=''):
    """기둥 규격 표기 = 실제 단면 (예 'H208X202') — MASTBuilder 의 밴드 규격(H250/H300)은 350급에 밴드가 없어(데이터셋
    밴드 인덱스 null, 금구는 천공 구멍에 볼트) 의미가 없다. 홈겸용주 표시(core/station/platform.py)는 남긴다"""
    h, b = geom[0], geom[1]
    return f'H{h * 1000:g}X{b * 1000:g}' + (' 홈겸용주' if '홈겸용주' in (old or '') else '')


def _foundation_level(dataset, structure):
    try:
        return dataset.get_foundation_level(structure)
    except (KeyError, AttributeError, TypeError, ValueError):
        return None


def apply(results, settings, dataset, idxlib):
    """계산 결과(PoleCantilever)의 기둥을 파라메트릭 메시로 바꾼다: Mast.index·name·mesh, offset y = 밑동.
    Mast.library_index 에 원래 라이브러리 인덱스(카탈로그 기둥 이름 → 전주면·단면)를 남긴다.
    반환 ({이름: 인덱스}, 경고 목록)"""
    registry, warnings = {}, []
    for r in results:
        if r.mast is None:
            continue
        mast = r.pole.twin.mast if r.on_twin else r.pole.mast
        if mast is None or str(getattr(mast, 'role', '')) == ComponentRole.HANGER:
            continue
        library = getattr(mast, 'library_index', None)
        library = mast.index if library is None else library
        chosen = r.items[0].cantilever.section if r.items else None      # 크기 규칙 (cantilever350.mast_section)
        section = settings['sections'].get(chosen or _library_name(idxlib, library) or '')
        table = dataset.get_mast_lengths(r.pole.structure)
        if section is None or not table:
            warnings.append(f'[{r.track}] {r.pole.pos}m {r.pole.post_number}: 350급 전주 — 기둥 {library} '
                            f'({_library_name(idxlib, library)}) 단면이 데이터셋 mast.parametric.sections 에 없어 '
                            f'라이브러리 오브젝트 그대로')
            continue
        mark, length, _ = r.mast
        foot = float(table['foot'])
        found = foundation_box(settings['foundation'].get(r.pole.structure), foot,
                               _foundation_level(dataset, r.pole.structure))
        clamp = clamp_spec(settings.get('fpw_clamp'), foot, length)
        geom = geometry(section, length, settings['base_plate'].get(r.pole.structure), found, clamp)
        name = mesh_name(geom, mark)
        if name not in registry:
            registry[name] = settings['index_start'] + len(registry)
        mast.library_index, mast.index, mast.name, mast.mesh = library, registry[name], name, geom
        mast.spec = spec_label(geom, getattr(mast, 'spec', ''))
        mast.offset = (mast.offset[0], round(foot, 6))
    return registry, warnings


def apply_hangers(runner, registry, settings):
    """정거장 파라메트릭 하수강(set_hanger_for_beam)·전주대용물(set_station_feeder)에 인덱스를 붙인다 — 전주
    registry 다음 번호. 반환 바꾼 수"""
    from core.station.portal_beam import is_frame_geom, is_hanger_geom
    count = 0
    for poles in (getattr(runner, 'poledata', None) or {}).values():
        for pole in poles:
            items = [pole.mast] + list(pole.equipments or [])
            for item in items:
                geom = getattr(item, 'mesh', None)
                if item is None or not (is_hanger_geom(geom) or is_frame_geom(geom)):
                    continue
                name = mesh_name(geom, None)
                if name not in registry:
                    registry[name] = settings['index_start'] + len(registry)
                item.index, item.name = registry[name], name
                count += 1
    return count


def collect(runner):
    """모든 트랙 기둥의 파라메트릭 전주 {인덱스: (이름, geom)} (인덱스 순)"""
    out = {}
    for poles in (getattr(runner, 'poledata', None) or {}).values():
        for pole in poles:
            for mast in (pole.mast, getattr(getattr(pole, 'twin', None), 'mast', None), *(pole.equipments or [])):
                geom = getattr(mast, 'mesh', None)
                if geom:
                    out.setdefault(mast.index, (mast.name, geom))
    return dict(sorted(out.items()))
