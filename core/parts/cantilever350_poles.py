"""350급 가동브래킷 계산(core/parts/cantilever350.py)을 배치된 전주에 연결 — BVE 메시·물량표·도면·경고 (코어, GUI 없이 동작)

전주마다 브래킷 기하를 계산해
    - BVE: 브래킷을 계산 제원으로 만든 파이프 메시로 바꿈 (cantilever350_mesh.apply — 표준 라이브러리 브래킷 대신,
      인덱스 bracket.parametric.index_start 부터, 위치 = 하부 고리)
    - 물량표: 전주 길이 표시(A10A04·KRS PW 1802)별 개수, 파이프(경사·상부·수평·보조·사각·수직) 개수·총 길이
    - 도면: 전주별 브래킷 단면 (core/drawing/cantilever350_dxf.py)
    - 경고: 길이표에 맞는 전주 없음, 교량 B 구멍 여유 부족 → runner.cantilever_warnings (GUI 처리 오류 알림)
    - 평행틀: 상·하부로 나눈 평행틀(데이터셋 spreader_parts)을 계산 상·하부 고리에 놓음 (place_frames — BVE CSV 변경)
에 쓴다. 계산 대상은 설계속도 350 데이터셋의 기둥 지지 전주(support 'mast')의 가동브래킷·F형·AJ/AS형 브래킷.
"""
from dataclasses import dataclass, field

from enums.component_role import ComponentRole
from enums.section_type import SectionType

# 구간 전주 → (kind, SECTION_POLES 전주 이름). 복주 에어조인트는 SectionType.role 로 단주 값
SECTION_KEYS = {
    SectionType.AJ_2: ('airjoint', '중간주_시점'),
    SectionType.AJ_MIDDLE: ('airjoint', '중앙주'),
    SectionType.AJ_4: ('airjoint', '중간주_끝'),
    SectionType.AS1_2: ('airsection', '중간주_시점'),
    SectionType.AS2_3: ('airsection', '중간주_시점'),
    SectionType.AS1_3: ('airsection', '중앙주'),
    SectionType.AS2_2: ('airsection', '중앙주'),
    SectionType.AS1_4_S: ('airsection', '중간주_끝'),
    SectionType.AS1_4_D: ('airsection', '중간주_끝'),
    SectionType.AS2_1: ('airsection', '중간주_끝'),
}

PIPE_NAMES = {'slope': '경사파이프', 'top': '상부파이프', 'arm': '수평파이프', 'rigid': '보조파이프',
              'strut': '사각파이프', 'drop': '곡선당김금구용수직파이프'}


@dataclass
class PoleCantilever:
    """기둥 하나(복주면 기둥마다)의 계산 결과"""
    track: str
    pole: object
    on_twin: bool
    mast_index: int
    items: list = field(default_factory=list)       # [PairedCantilever] (일반 개소는 이름 '', 역할 'run', z 0)
    face_gauge: float = 0.0                         # 전주면 ~ 궤도중심 (도면의 기둥 폭 = 2 × (게이지 − 이 값))

    @property
    def mast(self):
        """(표시, 길이, 상단 높이) — 같은 기둥의 브래킷은 전주를 같이 쓴다. 길이표가 없으면 None"""
        return self.items[0].cantilever.mast if self.items else None

    @property
    def warnings(self):
        seen = []
        for item in self.items:
            for w in item.cantilever.warnings:
                if w not in seen:
                    seen.append(w)
        return seen


def applies(dataset):
    """설계속도 350 데이터셋만 (150·250급은 규격 브래킷 — 포트 조립)"""
    try:
        return int(dataset.get_design_speed()) == 350
    except (KeyError, TypeError, ValueError):
        return False


def _section_name(bracket, kind, pole_key):
    """브래킷 → SECTION_POLES 오프셋 이름 (F형 여부 + I/O 로 짝을 찾음). 못 찾으면 None"""
    from core.parts.cantilever350 import SECTION_POLES
    is_f = str(getattr(bracket, 'role', '')) == ComponentRole.BRACKET_F
    spec = str(getattr(bracket, 'spec', '') or getattr(bracket, 'bracket_type', ''))
    for name, bracket_type, role in dict(SECTION_POLES[kind])[pole_key]:
        if (role == 'f') == is_f and bracket_type == spec:
            return name
    return None


def xo_specs(dataset, structure, pole, brackets):
    """건넘선 인류 C·B 전주(core/station/crossover_anchor — 모선 브래킷 + 건넘선 브래킷 spec XO_SPEC)의
    [(브래킷, (이름, 형식, 역할, 편위, 들림))] (pair_items). 건넘선 브래킷이 없으면 None.
    C = 에어조인트 3호주처럼 AJ형 둘(모선과 반대 형식, 둘 다 작용 높이), B = 2·4호주처럼 모선 AJ형 + F형(들림)"""
    from core.station.crossover_anchor import XO_SPEC
    xo = [b for b in brackets if getattr(b, 'spec', '') == XO_SPEC]
    if len(xo) != 1:
        return None
    xo = xo[0]
    own = [b for b in brackets if b is not xo and str(getattr(b, 'role', '')) in (ComponentRole.BRACKET,
                                                                                   ComponentRole.BRACKET_AJ)]
    cw = float(dataset.get_contact_wire_height(structure))
    out = []
    own_kind = None
    for b in own[:1]:
        if str(b.role) == ComponentRole.BRACKET_AJ:
            own_kind = str(b.spec)
            stagger = abs(float(b.stagger or 0)) * (-1 if own_kind == 'I' else 1)
        else:                     # 분기기 목: 모선은 일반 가동브래킷 그대로 (NOTE 1 편위 우선)
            own_kind, stagger = b.bracket_type, float(b.stagger or 0)
        if own_kind not in ('I', 'O'):
            return None
        out.append((b, ('건넘선인류_모선', own_kind, 'run', stagger, 0.0)))
    fits = {str(f.role): f.offset for f in xo.fittings or []}
    point = fits.get(ComponentRole.FIT_MW) or fits.get(ComponentRole.FIT_STEADY)
    if point is None:
        return None
    x = float(point[0])
    if str(xo.role) == ComponentRole.BRACKET_F:
        kind = 'I' if (-x if pole.side == 1 else x) < 0 else 'O'      # crossover_anchor 의 F형 종류와 같은 규칙
        cw_fit = fits.get(ComponentRole.FIT_CW)
        lift = max(float(cw_fit[1]) - cw, 0.0) if cw_fit is not None else 0.0
        spec = ('건넘선인류_B', kind, 'f', abs(x) * (-1 if kind == 'I' else 1), lift)
    else:
        if own_kind is not None:
            kind = 'O' if own_kind == 'I' else 'I'
        else:
            kind = 'O' if x * (1 if pole.side == 1 else -1) < 0 else 'I'
        spec = ('건넘선인류_C', kind, 'run', abs(x) * (-1 if kind == 'I' else 1), 0.0)
    out.append((xo, spec))
    return out


def xo_spread(dataset, structure, specs):
    """건넘선 인류 평행틀 간격: C 는 3호주처럼 축 간격(1.6M 틀), B 는 2·4호주 간격(1M 틀) — crossover_anchor 의 평행틀"""
    settings = dataset.get_cantilever_settings(structure)
    return settings['spreader_axis'] if any(sp[0] == '건넘선인류_C' for _, sp in specs) else settings['spreader']


def _support_index(mast, brackets):
    """브래킷을 받는 기둥 인덱스: 기둥(MastDATA), 없으면 브래킷 금구 하수강(역할 HANGER — 터널 에어조인트·에어섹션
    평행 개소는 기둥 대신 하수강을 브래킷 금구로 단다, section_bracket_builder._tunnel_hanger). 없으면 None"""
    if mast is not None:        # 파라메트릭 전주는 원래 라이브러리 인덱스 (카탈로그 기둥 이름 → 전주면)
        library = getattr(mast, 'library_index', None)
        return mast.index if library is None else library
    for b in brackets:
        for fit in getattr(b, 'fittings', None) or []:
            if str(getattr(fit, 'role', '')) == ComponentRole.HANGER and getattr(fit, 'index', None) is not None:
                return fit.index
    return None


def solve_pole(dataset, idxlib, catalog, track, pole):
    """전주 하나의 [PoleCantilever] (복주면 기둥 둘). 계산할 브래킷이 없거나 기둥 전주면을 모르면 []"""
    from core.parts.assemble import _name
    from core.parts.cantilever350 import (PairedCantilever, face_gauge, solve_for, solve_pair_pole,
                                          solve_section_pole)
    if getattr(pole, 'support', 'mast') == 'beam':
        return solve_station_pole(dataset, track, pole)
    if getattr(pole, 'support', 'mast') != 'mast':
        return []
    section = getattr(pole, 'section', None)
    key = SECTION_KEYS.get(section.role if section is not None else None)
    twin = getattr(pole, 'twin', None)
    groups = {False: [], True: []}
    for b in pole.brackets:
        groups[bool(getattr(b, 'on_twin', False)) and twin is not None].append(b)
    out = []
    for on_twin, brackets in groups.items():
        if not brackets:
            continue
        mast_index = _support_index(twin.mast if on_twin else pole.mast, brackets)
        if mast_index is None:
            continue
        g = face_gauge(abs(pole.gauge), catalog.get(_name(idxlib, mast_index)))
        if g is None:
            continue
        result = PoleCantilever(track, pole, on_twin, mast_index, face_gauge=g)
        xo = xo_specs(dataset, pole.structure, pole, brackets)
        if xo is not None:        # 건넘선 인류 C·B (에어조인트 구간 전주에 겹쳐도 인류 브래킷 짝이 우선)
            items = solve_pair_pole(dataset, idxlib, catalog, pole.structure, mast_index, [sp for _, sp in xo],
                                    gauge=abs(pole.gauge), spread=xo_spread(dataset, pole.structure, xo)) or []
            for item, (b, _) in zip(items, xo):
                item.bracket = b
            result.items = items
        elif key is not None:
            kind, pole_key = key
            named = [(n, b) for n, b in ((_section_name(b, kind, pole_key), b) for b in brackets) if n]
            names = [n for n, _ in named]
            items = solve_section_pole(dataset, idxlib, catalog, pole.structure, mast_index, kind, pole_key,
                                       names=names, gauge=abs(pole.gauge)) if names else []
            result.items = items or []
            for item in result.items:
                item.bracket = next((b for n, b in named if n == item.name), None)
        else:
            for b in brackets:
                if str(getattr(b, 'role', '')) != ComponentRole.BRACKET or b.bracket_type not in ('I', 'O'):
                    continue
                c = solve_for(dataset, idxlib, catalog, pole.structure, mast_index, float(b.stagger),
                              b.bracket_type, gauge=abs(pole.gauge))
                if c is not None:
                    result.items.append(PairedCantilever('', b.bracket_type, 'run', 0.0, c, bracket=b))
        if result.items:
            if result.items[0].cantilever.gauge is not None:      # 크기 규칙으로 단면이 바뀌면 전주면도
                result.face_gauge = result.items[0].cantilever.gauge
            out.append(result)
    return out


STATION_MOUNTS = ('hanger', 'shared', 'column')


def station_face(settings, pole):
    """정거장 지지점의 전주면 ~ 궤도중심: 하수강이면 하수강 면(사각파이프 size/2), 기둥이면 H형강 H/2 (포탈빔 기둥 단면)"""
    portal = settings['portal_beam']
    if getattr(pole, 'beam_mount', 'hanger') == 'column':
        sections = portal['column']['sections']
        half = max(dims[0] for dims in sections.values()) / 2 if sections else 0.0
    else:
        half = portal['hanger']['size'] / 2
    return abs(float(pole.gauge)) - half


def _upper_check(upper, messenger, cs, settings):
    """정거장 상부 고리 검사 — 역구간 장주도 규칙: 필요 높이 = min(조가선 + upper_clearance, portal_beam.min_upper)"""
    need = min(messenger + cs['upper_clearance'], settings['portal_beam']['min_upper'])
    if upper < need - 1e-9:
        return [f'정거장 상부 고리 {upper:g} 가 필요 높이 {need:.2f} (조가선 + 여유, 장주도 하한 중 낮은 값) 보다 낮습니다']
    return []


def solve_station_pole(dataset, track, pole):
    """350급 포탈빔 정거장 전주(빔 지지 — 하수강·짝 하수강·기둥)의 가동브래킷 [PoleCantilever].
    사용자 결정 (docs/station_plan.md 4단계): 기둥과 하수강이 같은 고리 높이 — 상부 고리 = station.portal_beam.hinge_upper
    (장주도 7.28), 하부 고리는 350급 계산 (전차선 + m). 전주 길이 선택 없음 (기둥은 단면 출력, 하수강은 빔 높이로)"""
    from core.parts.cantilever350 import PairedCantilever, solve
    try:
        settings = dataset.get_station_settings()
    except (AttributeError, ValueError):
        return []
    if settings.get('beam_family') != 'portal' or getattr(pole, 'beam_mount', 'hanger') not in STATION_MOUNTS:
        return []
    structure = pole.structure
    cs = dataset.get_cantilever_settings(structure)
    cw, e = float(dataset.get_contact_wire_height(structure)), float(dataset.get_system_height(structure))
    g = station_face(settings, pole)
    upper = settings['portal_beam']['hinge_upper']
    warnings = []
    warnings.extend(_upper_check(upper, cw + e, cs, settings))
    mast = pole.mast if getattr(pole, 'beam_mount', '') == 'hanger' else None
    result = PoleCantilever(track, pole, False, getattr(mast, 'index', None), face_gauge=g)
    section = getattr(pole, 'section', None)
    key = SECTION_KEYS.get(section.role if section is not None else None)
    xo = xo_specs(dataset, structure, pole, pole.brackets or [])
    if xo is not None:            # 건넘선 인류 C·B
        from core.parts.cantilever350 import pair_items, role_heights
        mw = cw + max(role_heights(dataset, structure)[sp[2]] for _, sp in xo)
        warnings = _upper_check(upper, mw, cs, settings)
        items = pair_items(dataset, structure, g, upper, [sp for _, sp in xo], warnings=warnings,
                           spread=xo_spread(dataset, structure, xo))
        for item, (b, _) in zip(items, xo):
            item.bracket = b
        result.items = items
        return [result] if result.items else []
    if key is not None:           # 빔 지지 에어조인트 2·3·4호주 (core/station/station_processor.set_airjoint_brackets)
        from core.parts.cantilever350 import section_brackets, section_items
        kind, pole_key = key
        named = [(n, b) for n, b in ((_section_name(b, kind, pole_key), b) for b in pole.brackets or []) if n]
        if named:
            mw = cw + max({'run': e, 'f': cs['f_messenger'], 'high': cs['axis_messenger_high'],
                           'low': cs['axis_messenger_low']}[r]
                          for _, _, r in section_brackets(dataset, structure, kind, pole_key, [n for n, _ in named]))
            warnings = _upper_check(upper, mw, cs, settings)
            items = section_items(dataset, structure, g, upper, kind, pole_key,
                                  section_brackets(dataset, structure, kind, pole_key, [n for n, _ in named]),
                                  warnings=warnings)
            for item in items:
                item.bracket = next((b for n, b in named if n == item.name), None)
            result.items = items
            return [result] if result.items else []
    for b in pole.brackets or []:
        if str(getattr(b, 'role', '')) != ComponentRole.BRACKET or b.bracket_type not in ('I', 'O'):
            continue
        c = solve(g, float(b.stagger), cw, e, b.bracket_type, cs, upper_y=upper)
        c.warnings, c.gauge = list(warnings), g
        result.items.append(PairedCantilever('', b.bracket_type, 'run', 0.0, c, bracket=b))
    return [result] if result.items else []


def pole_cantilevers(runner, catalog=None):
    """모든 트랙 전주의 [PoleCantilever] (350급이 아니면 [])"""
    from core.parts.catalog import load_catalog
    from core.tracks import sort_tracks
    dataset = getattr(runner, 'dataprocessor', None)
    if dataset is None or not applies(dataset):
        return []
    catalog = catalog or load_catalog()
    idxlib = getattr(runner, 'idxlib', None)
    out = []
    for track in sort_tracks(runner.poledata or {}):
        for pole in runner.poledata[track]:
            out += solve_pole(dataset, idxlib, catalog, track, pole)
    return out


def describe_warnings(results):
    """경고 메시지 목록 ('[트랙] 측점m 전주번호: …', 처리 오류 알림과 같은 꼴)"""
    out = []
    for r in results:
        where = f'[{r.track}] {r.pole.pos}m {r.pole.post_number}' + (' (복주 두 번째)' if r.on_twin else '')
        out += [f'{where}: 350급 가동브래킷 — {w}' for w in r.warnings]
    return out


# 보호선 지지 (KR DR E-03270-02 일반개소(철주) 재료표): 파라메트릭 H형강주의 크램프(전주 메시 안) 하나당
FPW_CLAMP_ROWS = (('금구', '보호선지지크램프', 'ACSR93㎟, Cu75㎟용', '지지크램프', None),
                  ('금구', '보호선아머테이프', '0.8mm×10mm', '아머테이프', 1.0))


def _has_fpw_clamp(r):
    from core.parts.mast350_mesh import _parts
    mast = r.pole.twin.mast if r.on_twin else r.pole.mast
    geom = getattr(mast, 'mesh', None)
    return bool(geom) and _parts(geom)[7] is not None


def quantity_rows(results):
    """물량 [(분류, 역할, 형식, 이름, 개수, 총 길이 m | None)] — 전주 길이 표시별 개수, 파이프 종류별 개수·길이,
    보호선 지지크램프·아머테이프 (전주 메시에 크램프가 있는 기둥마다 1개씩)"""
    masts, pipes = {}, {}
    clamps = 0
    for r in results:
        if r.mast is not None:
            mark, length, _ = r.mast
            masts[(mark, length)] = masts.get((mark, length), 0) + 1
            clamps += _has_fpw_clamp(r)
        for item in r.items:
            for name, length in item.cantilever.lengths().items():
                n, total = pipes.get(name, (0, 0.0))
                pipes[name] = (n + 1, total + length)
    rows = [('전주', '전주길이', f'{mark} {length:.2f}m', 'H형강주', n, round(n * length, 3))
            for (mark, length), n in sorted(masts.items(), key=lambda kv: kv[0][1])]
    rows += [('브래킷', '가동브래킷파이프', '350급', PIPE_NAMES[name], n, round(total, 3))
             for name, (n, total) in sorted(pipes.items(), key=lambda kv: list(PIPE_NAMES).index(kv[0]))]
    if clamps:
        rows += [(category, role, spec, name, clamps, None if each is None else round(clamps * each, 3))
                 for category, role, spec, name, each in FPW_CLAMP_ROWS]
    return rows + hanger_rows(results)


def hanger_rows(results):
    """정거장 파라메트릭 하수강 (KRS PW 1806 하수강 A12D01) 표시별 개수·총 길이, 급전선 전주대용물 (고정 하수강 A04D49)"""
    from core.station.portal_beam import is_frame_geom, is_hanger_geom
    hangers, frames, seen = {}, {}, set()
    for r in results:
        for e in getattr(r.pole, 'equipments', None) or []:
            geom = getattr(e, 'mesh', None)
            if is_frame_geom(geom) and id(e) not in seen:
                seen.add(id(e))
                key = (geom[7], geom[3], geom[1], geom[2])
                frames[key] = frames.get(key, 0) + 1
        mast = getattr(r.pole, 'mast', None)
        geom = getattr(mast, 'mesh', None)
        if not is_hanger_geom(geom) or id(mast) in seen:
            continue
        seen.add(id(mast))
        _, size, wall, length, mark, part = geom
        key = (part, mark, length, size, wall)
        hangers[key] = hangers.get(key, 0) + 1
    return [('하수강', '하수강', f'{part} MARK {mark} {length:.2f}m',
             f'사각파이프 {size * 1000:g}x{size * 1000:g}x{wall * 1000:g}', n, round(n * length, 3))
            for (part, mark, length, size, wall), n in sorted(hangers.items(), key=lambda kv: kv[0][2])] + \
        [('급전선', '전주대용물', f'고정 하수강 {part} {length:.2f}m', f'사각파이프 {size * 1000:g}x{size * 1000:g}x'
          f'{wall * 1000:g}', n, round(n * length, 3)) for (part, length, size, wall), n in sorted(frames.items())]


SPLIT_FRAME_EARS = {'hinge_upper': 'ear_upper_rear', 'hinge_lower': 'ear_lower_rear'}


def place_frames(results, idxlib=None, catalog=None):
    """상·하부로 나눈 350급 평행틀(EquipmentDATA type '평행틀', spec '상부'/'하부', attach 'hinge_upper'/'hinge_lower')을
    계산 상·하부 고리에 놓는다 — 평행틀 = 고리 − 카탈로그 귀 (x·y). 전주면 ~ 고리는 하나의 값(mast_to_fitting)이고 부속이
    모두 따른다 (사용자 결정). x 는 궤도중심 기준 계산 고리(전주 쪽 −)를 평행틀 회전에 맞춰 바꾼다 (180° 면 부호 반대).
    카탈로그에 귀가 없으면 y 는 귀 0 으로, x 는 그대로. 한 기둥의 브래킷은 고리를 같이 쓴다 (solve_section_pole).
    사용자가 옮긴 평행틀(attach '')·한 몸 평행틀은 그대로. 반환: 바꾼 수"""
    from core.parts.catalog import load_catalog
    from core.parts.frames import frames
    catalog = catalog or load_catalog()
    changed = 0
    for r in results:
        if r.on_twin or not r.items:
            continue
        c = r.items[0].cantilever
        for frame in frames(r.pole):
            ear = SPLIT_FRAME_EARS.get(getattr(frame, 'attach', ''))
            if ear is None or getattr(frame, 'spec', '') not in ('상부', '하부') \
                    or not isinstance(getattr(frame, 'offset', None), (tuple, list)):
                continue
            spec = catalog.get(getattr(frame, 'name', '') or '')
            known = spec is not None and spec.has(ear)
            ear_x, ear_y = (spec.port(ear)[0], spec.port(ear)[1]) if known else (0.0, 0.0)
            hinge = c.hinge_upper if frame.attach == 'hinge_upper' else c.hinge_lower
            x = frame.offset[0]
            if known:
                sign = -1 if abs((float(getattr(frame, 'rotation', 0) or 0) % 360) - 180) < 1e-6 else 1
                x = round(sign * (hinge[0] - ear_x), 6)
            y = round(hinge[1] - ear_y, 6)
            if (x, y) != tuple(frame.offset):
                frame.offset = (x, y)
                changed += 1
    return changed


def unsolved(runner, results):
    """계산하지 못해 라이브러리 오브젝트로 남은 350급 기둥 전주 가동브래킷 → 경고 목록"""
    done = {id(item.bracket) for r in results for item in r.items if item.bracket is not None}
    out = []
    from core.tracks import sort_tracks
    for track in sort_tracks(runner.poledata or {}):
        for pole in runner.poledata[track]:
            if getattr(pole, 'support', 'mast') != 'mast':
                continue
            for b in pole.brackets or []:
                if str(getattr(b, 'role', '')) in BRACKET_ROLES and id(b) not in done:
                    out.append(f'[{track}] {pole.pos}m {pole.post_number}: 350급 가동브래킷 — 제원을 계산하지 못해 '
                               f'라이브러리 오브젝트 {b.index} 그대로 (기둥 이름이 인덱스 라이브러리·카탈로그에 있는지, '
                               f'구간 브래킷 짝 확인)')
    return out


BRACKET_ROLES = {ComponentRole.BRACKET, ComponentRole.BRACKET_F, ComponentRole.BRACKET_AJ}


def flange_width(dataset, result):
    """브래킷 지지금구가 붙는 면의 폭 (선로 방향, m): H형강 플랜지 폭 B, 정거장 하수강은 사각파이프 한 변. 단면을 모르면 None"""
    pole = result.pole
    mast = pole.twin.mast if result.on_twin else pole.mast
    geom = getattr(mast, 'mesh', None)
    if geom:
        return float(geom[1])                 # H형강 (H, B, …) / 하수강 (표시, size, …)
    if getattr(pole, 'support', 'mast') != 'beam':
        return None
    portal = dataset.get_station_settings()['portal_beam']      # 짝 전주 하수강·포탈빔 기둥에 다는 브래킷
    if getattr(pole, 'beam_mount', 'hanger') == 'column':
        sections = portal['column']['sections']
        return max((float(dims[1]) for dims in sections.values()), default=None)
    return float(portal['hanger']['size'])


def assemble_cantilevers(runner):
    """실행·재계산 때: 전주마다 계산해 브래킷을 파라메트릭 메시로 바꾸고(cantilever350_mesh.apply), 기둥을 고른 길이의
    H형강 메시로 바꾸고(mast350_mesh.apply), 상·하부 평행틀을 고리에 놓고(place_frames), 경고를
    runner.cantilever_warnings 에. 반환 경고 목록"""
    from core.parts import mast350_mesh
    from core.parts.cantilever350_mesh import apply
    from core.parts.legacy350 import upgrade_legacy_sections
    dataset = getattr(runner, 'dataprocessor', None)
    if dataset is None or not applies(dataset):
        runner.cantilever_warnings = []
        return runner.cantilever_warnings
    filled = upgrade_legacy_sections(runner)
    if filled:
        runner.log(f'구버전 노선 파일: 에어조인트·에어섹션 전주 {filled}곳의 F형 브래킷을 지금 방식으로 바꿨습니다')
    results = pole_cantilevers(runner)
    mast_settings = dataset.get_mast_parametric()
    registry, mast_warnings = mast350_mesh.apply(results, mast_settings, dataset, getattr(runner, 'idxlib', None))
    mast350_mesh.apply_hangers(runner, registry, mast_settings)     # 정거장 하수강 (포탈빔)
    apply(results, dataset.get_bracket_parametric(), lambda r: flange_width(dataset, r))    # 기둥 단면이 정해진 뒤 (지지금구 폭)
    place_frames(results, getattr(runner, 'idxlib', None))
    runner.cantilever_warnings = describe_warnings(results) + unsolved(runner, results) + mast_warnings
    return runner.cantilever_warnings


check_cantilevers = assemble_cantilevers     # 이전 이름
