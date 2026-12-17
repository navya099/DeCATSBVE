"""전주 상세 편집 — 전주 구성품(기둥·기초·밴드·브래킷·피팅·장비) 조회·수정·추가·삭제 (GUI 없이 동작)

구성품 키:
    'mast'                 기둥            'base'          기초
    'acc:{i}'              기둥 부속(밴드)   'eq:{i}'        장비 (급전선설비, 평행틀 등)
    'br:{i}'               브래킷           'br:{i}/fit:{j}' 브래킷의 피팅
    'twin/mast' 'twin/base' 'twin/acc:{i}' 'twin/eq:{i}'  복주 두 번째 전주의 기둥·기초·부속·장비
    (복주 브래킷은 'br:{i}' 그대로, BracketDATA.on_twin 으로 앞/뒤 전주 구분)
흐름방지장치·봉강지선은 흐름방지 처리기가 재계산마다 다시 만들므로 읽기 전용이다.

오브젝트 이름 ↔ 인덱스는 인덱스 라이브러리(runner.idxlib)로 맞춘다. 이름만 주면 인덱스를 찾고,
인덱스만 주면 이름을 찾는다. 라이브러리에 없으면 ValueError (인덱스 None 으로 저장되지 않도록).

편집 함수는 전주 데이터만 바꾼다. 호출 측에서 rebuild(runner) 후 MODEL_CHANGED 로 화면을 갱신한다.
건식게이지 변경은 게이지 위치(x = ±게이지)에 있던 구성품만 새 게이지로 옮기고 나머지 편집은 유지한다.
'자동 구성으로 되돌리기'는 그 전주의 구성품을 자동 배치 규칙으로 다시 만든다.
"""
import re
from dataclasses import dataclass

from core.airjoint.airjoint_processor import AirJointProcessor
from core.airsection.airsection_processor import AirSectionProcessor
from core.bracket.bracket_data import BracketDATA
from core.bracket.fitting_data import FittingDATA
from core.equipment.equipment_data import EquipmentDATA
from core.mast.base.mast_base import MastBase
from core.mast.mast_accessory.mast_accessory import MastAccessory
from core.pole.normal_section_processor import NormalSectionProcessor
from core.pole.pole_geometry import place_on_alignment, track_lists
from core.pole.tunnel_section_processor import TunnelSectionProcessor
from enums.component_role import ComponentRole, infer_role, known_indices
from enums.section_type import AIRSECTION_SINGLE, SectionType

READ_ONLY_EQUIPMENT_TYPES = ('흐름방지장치', '봉강지선')
KIND_TEXT = {'mast': '기둥', 'base': '기초', 'acc': '밴드/부속', 'br': '브래킷', 'fit': '피팅', 'eq': '장비'}
ADDABLE_KINDS = ('br', 'fit', 'eq', 'acc')


@dataclass
class ComponentRow:
    key: str
    kind: str            # 'mast' | 'base' | 'acc' | 'br' | 'fit' | 'eq'
    name: str
    index: int | None
    offset: tuple
    rotation: float
    detail: str          # 장비 종류 등
    editable: bool
    parent: str | None = None   # 피팅의 브래킷 키
    role: str = ''              # 구성품 역할 (enums.component_role)
    spec: str = ''              # 형식·위치 (I/O, L/R …)

    @property
    def role_text(self):
        return f'{self.role} {self.spec}'.strip() if self.role else ''


# ── 조회 ────────────────────────────────────────────
def _name_of(obj):
    return getattr(obj, 'bracket_name', None) or getattr(obj, 'name', None) or getattr(obj, 'label', '') or ''


TWIN = 'twin/'   # 복주 두 번째 전주 구성품 키 접두어
TWIN_TEXT = ('앞 전주', '뒤 전주')


def _role(obj):
    return {'role': str(getattr(obj, 'role', '') or ''), 'spec': str(getattr(obj, 'spec', '') or '')}


def _mast_rows(mast, prefix='', detail=''):
    rows = []
    if mast is None:
        return rows
    rows.append(ComponentRow(f'{prefix}mast', 'mast', mast.name, mast.index, tuple(_xy(mast.offset)), mast.rotation,
                             detail, True, **_role(mast)))
    if mast.base is not None:
        b = mast.base
        rows.append(ComponentRow(f'{prefix}base', 'base', b.name, b.index, tuple(_xy(b.offset)), b.rotation, detail,
                                 True, **_role(b)))
    for i, acc in enumerate(mast.accessories or []):
        rows.append(ComponentRow(f'{prefix}acc:{i}', 'acc', acc.name, acc.index, tuple(_xy(acc.offset)), acc.rotation,
                                 detail, True, **_role(acc)))
    return rows


def components(pole):
    """전주 구성품 목록 (표시 순서: 기둥, 기초, 부속, 브래킷(+피팅), 장비, 복주 두 번째 전주의 기둥·장비)"""
    twin = getattr(pole, 'twin', None)
    rows = _mast_rows(pole.mast, detail=TWIN_TEXT[0] if twin else '')
    for i, br in enumerate(pole.brackets):
        key = f'br:{i}'
        detail = str(br.bracket_type or '')
        if twin is not None:
            detail = f'{detail} ({TWIN_TEXT[1] if getattr(br, "on_twin", False) else TWIN_TEXT[0]})'.strip()
        rows.append(ComponentRow(key, 'br', br.bracket_name, br.index, tuple(_xy(br.offset)), br.rotation,
                                 detail, True, **_role(br)))
        for j, fit in enumerate(br.fittings):
            rows.append(ComponentRow(f'{key}/fit:{j}', 'fit', fit.label, fit.index, tuple(_xy(fit.offset)),
                                     fit.rotation, '', True, parent=key, **_role(fit)))
    for i, eq in enumerate(pole.equipments):
        rows.append(ComponentRow(f'eq:{i}', 'eq', eq.name, eq.index, tuple(_xy(eq.offset)), eq.rotation, eq.type,
                                 eq.type not in READ_ONLY_EQUIPMENT_TYPES, **_role(eq)))
    if twin is not None:
        rows += _mast_rows(twin.mast, TWIN, TWIN_TEXT[1])
        for i, eq in enumerate(twin.equipments):
            rows.append(ComponentRow(f'{TWIN}eq:{i}', 'eq', eq.name, eq.index, tuple(_xy(eq.offset)), eq.rotation,
                                     f'{eq.type} ({TWIN_TEXT[1]})', eq.type not in READ_ONLY_EQUIPMENT_TYPES,
                                     **_role(eq)))
    return rows


def _xy(offset):
    """구버전 데이터에서 offset 이 숫자 하나로 저장된 경우 보정 (기둥 offset=gauge 버그)"""
    if isinstance(offset, (int, float)):
        return (float(offset), 0.0)
    return tuple(offset)


def _holder(pole, key):
    """키 → (기둥·장비를 가진 객체(전주 또는 복주 두 번째 전주), 접두어를 뗀 키)"""
    if key.startswith(TWIN):
        if getattr(pole, 'twin', None) is None:
            raise KeyError(key)
        return pole.twin, key[len(TWIN):]
    return pole, key


def _get(pole, key):
    """키 → 구성품 객체"""
    holder, key = _holder(pole, key)
    if holder is not pole:
        if key == 'mast':
            return holder.mast
        if key == 'base':
            return holder.mast.base if holder.mast else None
        kind, _, rest = key.partition(':')
        if kind == 'acc':
            return (holder.mast.accessories or [])[int(rest)]
        if kind == 'eq':
            return holder.equipments[int(rest)]
        raise KeyError(key)
    if key == 'mast':
        return pole.mast
    if key == 'base':
        return pole.mast.base if pole.mast else None
    kind, _, rest = key.partition(':')
    if kind == 'acc':
        return (pole.mast.accessories or [])[int(rest)]
    if kind == 'eq':
        return pole.equipments[int(rest)]
    if kind == 'br':
        if '/fit:' in rest:
            b, f = rest.split('/fit:')
            return pole.brackets[int(b)].fittings[int(f)]
        return pole.brackets[int(rest)]
    raise KeyError(key)


# ── 이름 ↔ 인덱스 ──────────────────────────────────────
def resolve(idxlib, name=None, index=None):
    """(이름, 인덱스). 하나만 주면 라이브러리에서 나머지를 찾는다. 찾지 못하면 ValueError"""
    name = (str(name).strip() if name is not None else '').removesuffix('.csv').removesuffix('.CSV')
    if index is not None and str(index).strip() != '':
        index = int(index)
        if not name:
            found = idxlib.get_name(index)
            if found is None:
                raise ValueError(f'인덱스 {index} 가 인덱스 라이브러리에 없습니다.')
            name = found
        return name, index
    if not name:
        raise ValueError('오브젝트 이름이나 인덱스를 입력하세요.')
    found = idxlib.get_index(name)
    if found is None:
        raise ValueError(f"'{name}' 이(가) 인덱스 라이브러리에 없습니다. 인덱스를 직접 입력하세요.")
    return name, int(found)


def search(idxlib, keyword, limit=200):
    """인덱스 라이브러리에서 이름 검색 → [(이름, 인덱스)]"""
    keyword = (keyword or '').strip()
    if not keyword or idxlib is None:
        return []
    df = idxlib.search(keyword)
    return [(str(r['파일명']), int(r['인덱스'])) for _, r in df.head(limit).iterrows()]


# ── 수정 ────────────────────────────────────────────
def set_component(runner, pole, key, name=None, index=None, offset=None, rotation=None):
    """구성품 이름/인덱스·위치·회전 수정. 값 검증 후에만 바꾼다"""
    obj = _get(pole, key)
    if obj is None:
        raise ValueError(f'{key} 구성품이 없습니다.')
    if isinstance(obj, EquipmentDATA) and obj.type in READ_ONLY_EQUIPMENT_TYPES:
        raise ValueError(f'{obj.type} 는 흐름방지 처리에서 자동으로 만들어져 직접 수정할 수 없습니다.')
    new_name, new_index = None, None
    if name is not None or index is not None:
        new_name, new_index = resolve(runner.idxlib, name, index)
    new_offset = None if offset is None else (float(offset[0]), float(offset[1]))
    new_rotation = None if rotation is None else float(rotation)
    saved = {k: getattr(obj, k) for k in ('index', 'name', 'bracket_name', 'label', 'offset', 'rotation', 'attach',
                                          'fixed') if hasattr(obj, k)}
    from core.parts.bands import assemble_pole, following_bands
    band_saved = [(b, b.offset) for b in following_bands(pole)]
    bracket_saved = [(b, b.offset) for b in pole.brackets]
    frame_saved = [(e, e.offset) for e in pole.equipments if getattr(e, 'type', '') == '평행틀']

    if new_name is not None:
        obj.index = new_index
        if isinstance(obj, BracketDATA):
            obj.bracket_name = new_name
        elif isinstance(obj, FittingDATA):
            obj.label = new_name
        else:
            obj.name = new_name
    if new_offset is not None:
        obj.offset = new_offset
        if getattr(obj, 'attach', ''):
            obj.attach = ''                     # 사용자가 위치를 정한 밴드는 브래킷을 따르지 않음 (core/parts/bands.py)
        if isinstance(obj, BracketDATA):
            obj.fixed = True                    # 사용자가 위치를 정한 브래킷은 포트 조립이 옮기지 않음 (core/parts/brackets.py)
    if new_rotation is not None:
        obj.rotation = new_rotation
    try:
        if isinstance(obj, (BracketDATA, FittingDATA)) or getattr(obj, 'type', '') == '평행틀':
            # 브래킷·금구·평행틀을 바꾸면 브래킷·평행틀·밴드가 따라감 → 그 결과로 기둥 범위 점검
            assemble_pole(pole, getattr(runner, 'idxlib', None))
            _guard_mast_range(runner, pole, 'mast')
        else:
            _guard_mast_range(runner, pole, key)
    except ValueError:
        for k, v in saved.items():              # 시공 불가 → 바꾸기 전으로
            setattr(obj, k, v)
        for band, offset in band_saved + frame_saved:
            band.offset = offset
        for bracket, offset in bracket_saved:
            bracket.offset = offset
        raise


def _guard_mast_range(runner, pole, key):
    """기둥·부속(밴드)을 바꾼 결과가 기둥 범위(카탈로그 base~top)를 벗어나면 ValueError (시공 불가 차단,
    core/parts/checks.py). 카탈로그에 그 기둥이 없으면 점검하지 않음"""
    holder, inner = _holder(pole, key)
    if not (inner == 'mast' or inner.startswith('acc:')):
        return
    from core.parts.checks import describe, mast_range_violations
    violations = mast_range_violations(holder.mast, getattr(runner, 'idxlib', None))
    if violations:
        raise ValueError('; '.join(describe(v) for v in violations))


def add_component(runner, pole, kind, name=None, index=None, offset=(0.0, 0.0), rotation=0.0,
                  parent=None, equipment_type='기타장비'):
    """구성품 추가. 반환: 새 구성품 키"""
    if kind not in ADDABLE_KINDS:
        raise ValueError(f'추가할 수 없는 종류입니다: {kind}')
    name, index = resolve(runner.idxlib, name, index)
    offset = (float(offset[0]), float(offset[1]))
    rotation = float(rotation)
    on_twin = parent is not None and parent.startswith(TWIN.rstrip('/')) and getattr(pole, 'twin', None) is not None
    if kind == 'br':
        bracket = BracketDATA(bracket_type=pole.base_type, index=index, offset=offset, rotation=rotation,
                              bracket_name=name, on_twin=on_twin)
        bracket.role, bracket.spec = infer_role('br', bracket)
        pole.brackets.append(bracket)
        return f'br:{len(pole.brackets) - 1}'
    if kind == 'fit':
        if not parent or not parent.startswith('br:') or '/fit:' in parent:
            raise ValueError('피팅을 추가할 브래킷을 선택하세요.')
        br = _get(pole, parent)
        fitting = FittingDATA(index=index, offset=offset, rotation=rotation, label=name)
        fitting.role, fitting.spec = infer_role('fit', fitting, known_indices(runner.dataprocessor)
                                                if getattr(runner, 'dataprocessor', None) is not None else None)
        br.fittings.append(fitting)
        return f'{parent}/fit:{len(br.fittings) - 1}'
    holder, prefix = pole, ''
    if parent is not None and parent.startswith(TWIN.rstrip('/')):   # 'twin' 또는 'twin/...' : 복주 두 번째 전주
        if getattr(pole, 'twin', None) is None:
            raise ValueError('복주 전주가 아닙니다.')
        holder, prefix = pole.twin, TWIN
    if kind == 'eq':
        if equipment_type in READ_ONLY_EQUIPMENT_TYPES:
            raise ValueError(f'{equipment_type} 는 흐름방지장치 추가 기능으로 설치하세요.')
        equipment = EquipmentDATA(name=name, index=index, offset=offset, rotation=rotation,
                                  type=equipment_type or '기타장비')
        equipment.role, equipment.spec = infer_role('eq', equipment)
        holder.equipments.append(equipment)
        return f'{prefix}eq:{len(holder.equipments) - 1}'
    # acc
    if holder.mast is None:
        raise ValueError('기둥이 없는 전주에는 부속을 추가할 수 없습니다.')
    if holder.mast.accessories is None:
        holder.mast.accessories = []
    accessory = MastAccessory(name=name, index=index, offset=offset, rotation=rotation)
    accessory.role, accessory.spec = infer_role('acc', accessory)
    holder.mast.accessories.append(accessory)
    key = f'{prefix}acc:{len(holder.mast.accessories) - 1}'
    try:
        _guard_mast_range(runner, pole, key)
    except ValueError:
        holder.mast.accessories.pop()           # 시공 불가 → 추가하지 않음
        raise
    return f'{prefix}acc:{len(holder.mast.accessories) - 1}'


def remove_component(pole, key):
    """구성품 삭제 (기둥은 삭제 불가, 기초는 없음으로)"""
    obj = _get(pole, key)
    holder, key = _holder(pole, key)
    if key == 'mast':
        raise ValueError('기둥은 삭제할 수 없습니다. 다른 기둥으로 바꾸세요.')
    if key == 'base':
        if holder.mast is not None:
            holder.mast.base = None
        return
    if isinstance(obj, EquipmentDATA) and obj.type in READ_ONLY_EQUIPMENT_TYPES:
        raise ValueError(f'{obj.type} 는 흐름방지장치 삭제 기능으로 제거하세요.')
    kind, _, rest = key.partition(':')
    if kind == 'acc':
        holder.mast.accessories.pop(int(rest))
    elif kind == 'eq':
        holder.equipments.pop(int(rest))
    elif '/fit:' in rest:
        b, f = rest.split('/fit:')
        pole.brackets[int(b)].fittings.pop(int(f))
    else:
        pole.brackets.pop(int(rest))


def set_base(runner, pole, name=None, index=None, twin=False):
    """기초 지정 (없던 기초도 추가). twin=True: 복주 두 번째 전주의 기초"""
    holder = pole
    if twin:
        if getattr(pole, 'twin', None) is None:
            raise ValueError('복주 전주가 아닙니다.')
        holder = pole.twin
    if holder.mast is None:
        raise ValueError('기둥이 없는 전주입니다.')
    name, index = resolve(runner.idxlib, name, index)
    if holder.mast.base is None:
        holder.mast.base = MastBase(name=name, index=index, offset=(_xy(holder.mast.offset)[0], 0.0),
                                    rotation=holder.mast.rotation, role=ComponentRole.FOUNDATION)
    else:
        holder.mast.base.name, holder.mast.base.index = name, index


def component_pole(pole, key):
    """구성품이 달린 전주: 0 = 주(앞) 전주, 1 = 복주 두 번째(뒤) 전주"""
    if key.startswith(TWIN):
        return 1
    if key.startswith('br:') and getattr(pole, 'twin', None) is not None:
        b = int(key.split(':')[1].split('/')[0])
        return 1 if getattr(pole.brackets[b], 'on_twin', False) else 0
    return 0


# ── 자동 구성 재생성 (건식게이지 변경, 되돌리기) ─────────────────
def regenerate(runner, pole, alignment):
    """전주 구성품을 현재 구간·구조물·건식게이지로 자동 배치 규칙에 따라 다시 만든다 (수동 편집 내용은 사라짐)"""
    section = SectionType.parse(pole.section)
    # 구간 종류 등록표에서 이 전주가 속한 구간의 처리 방식 사용 (새 에어조인트 타입 등)
    from core.section_edit import kind_of_pole
    kind = kind_of_pole(runner, pole) if section is not None else None
    pole.brackets, pole.mast, pole.equipments = [], None, []
    pole.twin = None
    pole.mast_shift, pole.removed_mast, pole.removed_hangers = 0.0, None, None   # 새로 만들었으니 가운데 하수강 기록도 버림
    pole.__dict__.pop('xo_saved_brackets', None)     # 건넘선 인류가 바꾼 브래킷 기록 (새로 만들었으니 버림)
    if getattr(pole, 'support', 'mast') == 'wire':     # 전선 지지점만 (건넘선 끝점 등 — 오브젝트 없음)
        return
    if getattr(pole, 'support', 'mast') == 'bracket':  # 다른 선로 전주(기둥)에 단 두 번째 브래킷 — 브래킷·금구만
        processor = TunnelSectionProcessor if pole.structure == '터널' else NormalSectionProcessor
        processor.process(pole, runner.dataprocessor, runner.idxlib)
        pole.mast, pole.equipments = None, []
        return
    if getattr(pole, 'support', 'mast') == 'beam':     # 정거장 빔 지지 (하수강 + 정거장 브래킷)
        from core.station.station_processor import StationSectionProcessor
        StationSectionProcessor.process(pole, runner.dataprocessor, runner.idxlib)
    elif section is None:
        processor = TunnelSectionProcessor if pole.structure == '터널' else NormalSectionProcessor
        processor.process(pole, runner.dataprocessor, runner.idxlib)
    elif kind is not None and kind.processor is not None:
        kind.processor(runner, pole, alignment)
    elif section.is_airjoint:
        AirJointProcessor.process(pole, alignment, runner.dataprocessor, runner.idxlib)
    else:
        mode = 'single' if section in AIRSECTION_SINGLE else 'double'
        AirSectionProcessor.process(pole, alignment, runner.dataprocessor, runner.idxlib, mode=mode)


GAUGE_ANGLE_EQUIPMENT_TYPES = ('장력장치',)  # 회전각이 게이지로 계산되는 장비


def set_gauge(runner, pole, gauge, alignment):
    """건식게이지 변경: 전주 좌표 갱신 + 게이지를 따르는 구성품의 x 이동 (편집 내용 유지).

    자동 배치에서 기둥·기초·밴드·급전선설비·장력장치·지선·평행틀 등은 x = 게이지(반대편 설비는 −게이지)에 놓인다.
    x 가 ±이전 게이지인 구성품만 ±새 게이지로 옮기고 이름·인덱스·높이·회전·추가한 구성품은 그대로 둔다.
    반환: (옮긴 구성품 수, 안내 문구 목록)
    """
    gauge = float(gauge)
    if gauge == 0:
        raise ValueError('건식게이지는 0 이 될 수 없습니다.')
    if (gauge < 0) != (pole.gauge < 0):
        raise ValueError('건식게이지 부호(전주 좌/우)는 바꿀 수 없습니다. 값의 크기만 바꾸세요.')
    old = float(pole.gauge)
    moved = 0
    for r in components(pole):
        x, y = r.offset
        if abs(x - old) < 1e-9:
            new_x = gauge
        elif abs(x + old) < 1e-9:
            new_x = -gauge
        else:
            continue
        obj = _get(pole, r.key)
        obj.offset = (new_x, y)
        moved += 1
    pole.gauge = gauge
    place_on_alignment(pole, alignment, *track_lists(runner, pole.track))

    notices = []
    if any(e.type in GAUGE_ANGLE_EQUIPMENT_TYPES for e in pole.equipments):
        notices.append('장력장치 회전각은 게이지로 계산된 값이라 이전 값 그대로입니다. '
                       '정확히 맞추려면 "자동 구성으로 되돌리기"를 쓰세요.')
    return moved, notices


# ── 전주 기본 속성 (표 셀 편집·배치도 이동) ───────────────────
BASE_TYPES = ('I', 'O', 'F')


def _track_poles(runner, pole):
    poles = runner.poledata.get(pole.track, [])
    idx = next((i for i, p in enumerate(poles) if p is pole), None)
    if idx is None:
        raise ValueError(f'{pole.post_number}: 전주 목록에 없는 전주입니다.')
    return poles, idx


def rename(runner, pole, post_number):
    """전주번호 변경 (같은 트랙에서 중복 불가)"""
    post_number = str(post_number).strip()
    if not post_number:
        raise ValueError('전주번호를 입력하세요.')
    poles, _ = _track_poles(runner, pole)
    if any(p is not pole and p.post_number == post_number for p in poles):
        raise ValueError(f'같은 트랙에 전주번호 {post_number} 가 이미 있습니다.')
    pole.post_number = post_number


def _check_span(runner, span, structure, label):
    try:
        runner.dataprocessor.get_contact_wire_span(span, structure)
    except ValueError:
        raise ValueError(f'{label} 경간 {span:g}m 가 {structure} 경간표에 없습니다.') from None


def move_pole(runner, pole, new_pos, alignment):
    """전주 측점 이동. 앞뒤 전주 사이, 앞뒤 경간이 경간표에 있어야 함.
    좌표·고도·곡선·구배·구조물을 새 위치로 갱신하고 구성품 편집은 유지한다.
    구조물(토공/교량/터널)이 바뀌면 그 구조물의 건식게이지로 구성품을 자동 재생성한다.
    에어조인트·에어섹션 전주도 옮길 수 있다 — 구간 소속은 전주 순서라 그대로이고, 구간 전선은 rebuild 가 다시 만든다.
    장력장치·인류장치 회전각(그 전주 → 다음 전주 무효선 방향)은 이 전주와 앞 전주 것을 새 자리로 맞춘다 (직접 고친 각은 유지).
    반환: 안내 문구 목록"""
    return move_poles(runner, [(pole, new_pos)], alignment)


def _clean_pos(value):
    value = float(value)
    return int(value) if value.is_integer() else round(value, 6)


def check_moves(runner, moves, alignment):
    """여러 전주를 한꺼번에 옮길 때의 검증 (옮긴 뒤 배치 기준 — 중간 단계는 보지 않음). 문제가 있으면 ValueError.
    moves: [(전주, 새 측점)] (같은 트랙). 반환: (트랙 전주 목록, {id(전주): 새 측점}, {id(전주): 새 구조물})"""
    from core.alignment.alignment import as_alignment
    from core.structure.define_structure import isbridge_tunnel

    if not moves:
        raise ValueError('옮길 전주가 없습니다.')
    track = moves[0][0].track
    if any(p.track != track for p, _ in moves):
        raise ValueError('한 번에 한 트랙의 전주만 옮길 수 있습니다.')
    if len({id(p) for p, _ in moves}) != len(moves):
        raise ValueError('같은 전주가 두 번 들어 있습니다.')
    al = as_alignment(alignment)
    new_pos, new_structure, indices = {}, {}, []
    for pole, pos in moves:
        if pole.section is not None and getattr(pole, 'support', 'mast') != 'mast':
            raise ValueError(f'{pole.post_number}: 정거장 빔 지지 구간 전주는 정거장 편집에서 옮기세요.')
        poles, idx = _track_poles(runner, pole)
        pos = _clean_pos(pos)
        if not (al.start <= pos <= al.end):
            raise ValueError(f'{pole.post_number}: 선형 범위({al.start:g}~{al.end:g}m) 밖입니다.')
        new_pos[id(pole)] = pos
        new_structure[id(pole)] = isbridge_tunnel(pos, runner.structure_list)
        indices.append(idx)
    poles = runner.poledata[track]
    single = moves[0][0] if len(moves) == 1 else None

    def npos(p):
        return new_pos.get(id(p), p.pos)

    pairs = sorted({j for idx in indices for j in (idx - 1, idx) if 0 <= j and j + 1 < len(poles)})
    for i in pairs:                     # 순서·겹침을 먼저 (경간 오류보다 알기 쉬움)
        a, b = poles[i], poles[i + 1]
        overlap = _half_twin(a)[1] or _half_twin(b)[1]
        if npos(a) + _half_twin(a)[1] >= npos(b) + _half_twin(b)[0]:
            twin = ' (복주 전주끼리 겹침)' if overlap else ''
            if single is b:
                raise ValueError(f'앞 전주({a.post_number}, {a.pos}m)보다 뒤여야 합니다{twin}.')
            if single is a:
                raise ValueError(f'뒤 전주({b.post_number}, {b.pos}m)보다 앞이어야 합니다{twin}.')
            raise ValueError(f'{a.post_number}({npos(a)}m)가 {b.post_number}({npos(b)}m)보다 앞이어야 합니다{twin} '
                             '(전주 순서는 바꿀 수 없음).')
    for i in pairs:
        a, b = poles[i], poles[i + 1]
        if a.next_pole is b:
            label = '앞' if single is b else '뒤' if single is a else f'{a.post_number}~{b.post_number}'
            _check_span(runner, npos(b) - npos(a), new_structure.get(id(a), a.structure), label)
    return poles, new_pos, new_structure


def move_poles(runner, moves, alignment):
    """여러 전주를 한꺼번에 옮긴다 (구간 전체 이동 등) — 옮긴 뒤 배치로 검증(check_moves)한 다음 반영.
    전주마다 move_pole 과 같이: 구조물이 바뀌면 재생성, 곡선이 바뀌면 자동 브래킷·편위를 따름, 장력장치 회전각.
    반환: 안내 문구 목록"""
    from core.alignment.alignment import as_alignment
    from core.pole.pole_updator import PoleUpdator

    poles, new_pos, new_structure = check_moves(runner, moves, alignment)
    al = as_alignment(alignment)
    moved = [p for p, _ in moves]
    tag = (lambda p: '') if len(moved) == 1 else (lambda p: f'{p.post_number}: ')
    # 옮기기 전 자리의 자동 브래킷 (직접 편집했는지 판정용)
    before = {id(p): (p.structure, (p.radius, p.cant), _auto_brackets(runner, p, al)) for p in moved}
    # 무효선 방향 장력장치: 옮긴 전주(자기 측점)와 앞 전주(다음 전주 = 옮긴 전주) 것이 바뀜
    anchor_poles = []
    for p in moved:
        i = poles.index(p)
        for q in ((poles[i - 1],) if i > 0 else ()) + (p,):
            if _anchors(q) and all(q is not r for r in anchor_poles):
                anchor_poles.append(q)
    old_anchors = {id(p): _auto_anchors(runner, p, al) for p in anchor_poles}

    notices, regenerated = _relocate(runner, moved, new_pos, new_structure, al, before, tag)
    # 앞뒤 전주와의 연결(next_pos·span 등)을 바로 맞춤 (전체 재계산 전에도 데이터가 일관되도록)
    PoleUpdator.update_all(poles, al)   # 트랙 전체를 다시 이음 (일부만 넘기면 끝 전주 연결이 끊김)
    for p in anchor_poles:
        if any(p is r for r in regenerated):
            continue                    # 위에서 새 자리로 다시 만듦
        notices += _follow_anchors(runner, p, al, old_anchors[id(p)])
    single = moved[0] if len(moved) == 1 else None
    for i in sorted({j for p in moved for j in (poles.index(p) - 1, poles.index(p))
                     if 0 <= j and j + 1 < len(poles)}):
        a, b = poles[i], poles[i + 1]
        if a.next_pole is b:
            label = '앞' if single is b else '뒤' if single is a else f'{a.post_number}~{b.post_number}'
            notices += filter(None, [span_limit_notice(runner, a.pos, b.pos, label)])
    return notices


def _relocate(runner, moved, new_pos, new_structure, al, before, tag):
    """검증이 끝난 전주들을 새 측점으로 (측점을 모두 바꾼 뒤 구성품 — 재생성이 새 이웃 측점을 보도록).
    before: {id(전주): (옮기기 전 구조물, (반경, 캔트), 자동 브래킷)}. 연결(update_all)·장력장치는 호출한 쪽에서.
    반환: (안내 문구 목록, 다시 만든 전주 목록)"""
    for p in moved:
        p.pos, p.structure = new_pos[id(p)], new_structure[id(p)]
    notices, regenerated = [], []
    if not moved:
        return notices, regenerated
    curves, pitches = track_lists(runner, moved[0].track)
    for p in moved:
        old_structure, old_curve, old_auto = before[id(p)]
        if p.structure != old_structure:
            sign = -1 if p.gauge < 0 else 1
            p.gauge = runner.dataprocessor.get_pole_gauge(p.structure) * sign
            regenerate(runner, p, al)
            regenerated.append(p)
            notices.append(f'{tag(p)}구조물이 {old_structure} → {p.structure} 로 바뀌어 건식게이지({p.gauge})와 '
                           '구성품을 자동으로 다시 만들었습니다.')
        place_on_alignment(p, al, curves, pitches)   # 좌표·계획고·곡선·구배 (게이지가 바뀐 뒤)
        if p.structure == old_structure and (p.radius, p.cant) != old_curve:
            notices += [tag(p) + n for n in _follow_curve(runner, p, al, old_auto)]
    return notices, regenerated


def _half_twin(pole):
    """복주면 (앞 전주, 뒤 전주) 측점 보정 (−간격/2, +간격/2), 아니면 (0, 0)"""
    front, rear = pole.station_offsets
    return (front, rear) if rear is not None else (0.0, 0.0)


ANCHOR_TYPES = ('장력장치', '인류장치')


def _anchors(pole):
    """전주·다음 전주 측점으로 회전각을 계산한 장력장치·인류장치 (spec 이 있는 것은 rebuild 가 다시 붙이므로 뺌)"""
    return [e for e in pole.equipments if e.type in ANCHOR_TYPES and not getattr(e, 'spec', '')]


def _auto_anchors(runner, pole, alignment):
    """지금 자리·이웃으로 자동 배치하면 나올 장력장치·인류장치. 만들 수 없으면 None"""
    import copy
    probe = copy.deepcopy(pole)          # 복사본은 다음 전주 연결이 빠짐 → 실제 다음 전주에 이어 회전각 계산
    probe.link_next(pole.next_pole)
    try:
        regenerate(runner, probe, alignment)
    except Exception:  # noqa: BLE001 - 판정용이라 실패하면 "모름"
        return None
    return _anchors(probe)


def _same_equipment(a, b):
    return (a.index == b.index and tuple(round(float(v), 6) for v in _xy(a.offset))
            == tuple(round(float(v), 6) for v in _xy(b.offset)) and abs(float(a.rotation) - float(b.rotation)) < 1e-6)


def _follow_anchors(runner, pole, alignment, old_auto):
    """옮기기 전 자동 값 그대로인 장력장치·인류장치만 새 자리 회전각으로. 반환: 안내 문구 목록"""
    new_auto = _auto_anchors(runner, pole, alignment)
    current = _anchors(pole)
    if old_auto is None or new_auto is None or len(old_auto) != len(current) or len(new_auto) != len(current):
        return [f'{pole.post_number}: 장력장치 회전각을 새 자리에 맞추지 못했습니다. '
                '"자동 구성으로 되돌리기"로 다시 만들거나 회전을 직접 고치세요.']
    kept = 0
    for e, old, new in zip(current, old_auto, new_auto):
        if _same_equipment(e, old):
            e.rotation = new.rotation
        elif not _same_equipment(e, new):
            kept += 1
    if kept:
        return [f'{pole.post_number}: 직접 고친 장력장치 {kept}개는 회전각을 그대로 두었습니다 '
                '(무효선 방향이 바뀌었으면 직접 고치세요).']
    return []


def _bracket_signature(brackets):
    """자동 브래킷 비교용: (인덱스, 편위, 금구(인덱스, 위치)) — 브래킷 위치는 포트 조립이 정하므로 빼고 본다"""
    return [(b.index, round(float(getattr(b, 'stagger', 0.0) or 0.0), 6),
             [(f.index, tuple(round(float(v), 6) for v in _xy(f.offset))) for f in b.fittings]) for b in brackets]


def _auto_brackets(runner, pole, alignment):
    """지금 자리·속성으로 자동 배치하면 나올 브래킷 (전주는 바꾸지 않음). 만들 수 없으면 None"""
    import copy
    probe = copy.deepcopy(pole)
    try:
        regenerate(runner, probe, alignment)
    except Exception:  # noqa: BLE001 - 판정용이라 실패하면 "모름"
        return None
    return probe.brackets


def _follow_curve(runner, pole, alignment, old_auto):
    """곡선 반경·캔트가 바뀐 자리로 옮긴 전주: 브래킷이 옮기기 전 자동 구성 그대로면 새 자리 자동 브래킷·편위로 바꾼다.
    직접 편집한 브래킷은 그대로 두고 알림. 기둥·설비 편집은 유지. 반환: 안내 문구 목록"""
    if old_auto is None or _bracket_signature(pole.brackets) != _bracket_signature(old_auto):
        return ['곡선 반경·캔트가 다른 자리로 옮겼지만 브래킷을 직접 편집한 전주라 브래킷·편위는 그대로입니다. '
                '새 자리에 맞추려면 "자동 구성으로 되돌리기"를 쓰세요.']
    new_auto = _auto_brackets(runner, pole, alignment)
    if new_auto is None or _bracket_signature(new_auto) == _bracket_signature(pole.brackets):
        return []
    pole.brackets = new_auto
    return [f'곡선 반경·캔트가 바뀌어 브래킷·편위를 새 자리에 맞게 다시 만들었습니다 '
            f'(편위 {pole.brackets[0].stagger:+.3f}m).' if pole.brackets else
            '곡선 반경·캔트가 바뀌어 브래킷을 다시 만들었습니다.']


def span_limit_notice(runner, start_pos, end_pos, label=''):
    """경간이 설계 최대 경간(설계속도·곡선 반경·터널, 경간이 걸치는 시작·안쪽 블록·끝 중 엄격한 값)을 넘으면
    안내 문구, 아니면 None. 경간표에 있는 경간이면 전선은 만들어지므로 거부하지 않고 알리기만 한다."""
    from utils.comom_util import get_max_span_between
    speed = getattr(runner, 'designspeed', None)
    try:
        limit = get_max_span_between(start_pos, end_pos, speed, runner.curvelist, runner.structure_list)
    except ValueError:
        return None  # 최대 경간 기준이 없는 설계속도
    span = end_pos - start_pos
    if span <= limit:
        return None
    return (f'{label + " " if label else ""}경간 {span:g}m 가 설계 최대 경간 {limit}m 를 넘습니다 '
            f'(설계속도 {speed}km/h, 곡선 반경·터널 기준).')


def _section_containing(runner, track, pos, inclusive=True):
    """pos 가 걸치는 에어조인트·에어섹션 구간 (inclusive=False 면 구간 시작·끝 전주 사이 안쪽만). 없으면 None"""
    from core.section_edit import find_sections
    for inst in find_sections(runner, track):
        if inst.kind is not None and inst.kind.category == 'flowstop':
            continue
        lo, hi = inst.start_pos, inst.end_pos
        if (lo <= pos <= hi) if inclusive else (lo < pos < hi):
            return inst
    return None


def add_pole(runner, track, pos, post_number, gauge, base_type, alignment):
    """일반개소 전주 추가 (구간은 구간 편집기에서). 검증 후에만 추가.
    거부: 빈/중복 전주번호, 같은 측점 전주, 선형 범위 밖, 건식게이지 0, 기본 타입 오류,
          에어조인트·에어섹션 구간 안쪽, 앞뒤로 생기는 경간이 경간표에 없음.
    반환: (새 전주, 안내 문구 목록)"""
    from core.alignment.alignment import as_alignment
    from core.pole.pole_updator import PoleUpdator
    from core.structure.define_structure import isbridge_tunnel

    poles = runner.poledata.setdefault(track, [])
    post_number = str(post_number).strip()
    pos = float(pos)
    pos = int(pos) if pos.is_integer() else pos
    gauge = float(gauge)
    base_type = str(base_type).strip().upper()
    if not post_number:
        raise ValueError('전주번호를 입력하세요.')
    if any(p.post_number == post_number for p in poles):
        raise ValueError(f'전주번호 {post_number} 가 이미 있습니다.')
    if any(float(p.pos) == float(pos) for p in poles):
        raise ValueError(f'{pos}m 에 이미 전주가 있습니다.')
    if gauge == 0:
        raise ValueError('건식게이지는 0 이 될 수 없습니다 (좌측 음수, 우측 양수).')
    if base_type not in BASE_TYPES:
        raise ValueError(f'기본 타입은 {", ".join(BASE_TYPES)} 중 하나입니다.')
    al = as_alignment(alignment)
    if not (al.start <= pos <= al.end):
        raise ValueError(f'선형 범위({al.start:g}~{al.end:g}m) 밖입니다.')
    inside = _section_containing(runner, track, pos, inclusive=False)
    if inside is not None:
        raise ValueError(f'{inside.label} 구간({inside.start_pos}~{inside.end_pos}m) 안에는 전주를 추가할 수 없습니다.')
    idx = next((i for i, p in enumerate(poles) if p.pos > pos), len(poles))
    prev_pole = poles[idx - 1] if idx > 0 else None
    next_pole = poles[idx] if idx < len(poles) else None
    new_structure = isbridge_tunnel(pos, runner.structure_list)
    # 새로 생기는 경간(앞 전주→새 전주, 새 전주→뒤 전주). 레일이 끊긴 사이에 넣으면 연결하지 않으므로 검사 생략
    linked = prev_pole is None or next_pole is None or prev_pole.next_pos == next_pole.pos
    if prev_pole is not None and linked:
        _check_span(runner, pos - prev_pole.pos, prev_pole.structure, '앞')
    if next_pole is not None and linked:
        _check_span(runner, next_pole.pos - pos, new_structure, '뒤')

    pole = _create_pole(runner, track, pos, post_number, gauge, base_type, al)
    poles.insert(idx, pole)
    PoleUpdator.update_all(poles, al)   # 트랙 전체를 다시 이음 (일부만 넘기면 끝 전주 연결이 끊김)
    notices = list(filter(None, [_alternation_notice(poles, pole)]))
    if prev_pole is not None:
        notices += filter(None, [span_limit_notice(runner, prev_pole.pos, pos, '앞')])
    if next_pole is not None:
        notices += filter(None, [span_limit_notice(runner, pos, next_pole.pos, '뒤')])
    return pole, notices


def _create_pole(runner, track, pos, post_number, gauge, base_type, al):
    """일반개소 전주 하나를 만든다 (목록에 넣지는 않음) — 좌표·곡선·구배·자동 구성까지"""
    from core.pole.manual_pole_processor import ManualPoleProcessor
    side = -1 if gauge < 0 else 1
    pole = ManualPoleProcessor.create_pole(al, runner.dataprocessor, runner.idxlib, runner.curvelist,
                                           runner.pitchlist, runner.structure_list, pos, post_number, gauge,
                                           None, base_type, track, side)
    place_on_alignment(pole, al, *track_lists(runner, track))   # 트랙 곡선·구배표로 (재계산과 같은 값)
    regenerate(runner, pole, al)   # 구조물(터널 등)에 맞는 자동 구성
    return pole


def _structure_side(runner, track, structure):
    """그 구조물에서 트랙 전주 방향 (터널은 터널 전주 방향) — 자동 배치·배치표 불러오기와 같은 규칙"""
    directions = (getattr(runner, 'tunnel_direction', None) if structure == '터널'
                  else getattr(runner, 'track_direction', None)) or {}
    return -1 if directions.get(track) == -1 else 1


def suggest_new_pole(runner, track, after=None, pos=None):
    """전주 추가 창 기본값 {'pos', 'gauge', 'base_type', 'post_number'}.
    after: 이 전주 뒤에 넣을 때 (측점 = 다음 전주와의 가운데, 0.1m 반올림), pos: 측점을 정해 줄 때.
    건식게이지 = 그 자리 구조물 게이지 × 트랙 전주 방향, 기본 타입 = 앞 전주와 반대(I/O 번갈아), 전주번호 = 앞 전주번호-1, -2…"""
    from core.structure.define_structure import isbridge_tunnel
    poles = runner.poledata.get(track, []) or []
    if pos is None and after is not None:
        nxt = next((p for p in poles if p.pos > after.pos), None)
        pos = round((after.pos + nxt.pos) / 2, 1) if nxt is not None else after.pos + 25
    if pos is None:
        pos = poles[-1].pos + 25 if poles else 0
    pos = int(pos) if float(pos).is_integer() else float(pos)
    prev = next((p for p in reversed(poles) if p.pos < pos), None)
    structure = isbridge_tunnel(pos, runner.structure_list)
    gauge = runner.dataprocessor.get_pole_gauge(structure) * _structure_side(runner, track, structure)
    base_type = {'I': 'O', 'O': 'I'}.get(getattr(prev, 'base_type', None), 'I')
    taken = {p.post_number for p in poles}
    stem = prev.post_number if prev is not None else 'NEW'
    k = 1
    while f'{stem}-{k}' in taken:
        k += 1
    return {'pos': pos, 'gauge': gauge, 'base_type': base_type, 'post_number': f'{stem}-{k}'}


def _alternation_notice(poles, pole):
    """직선 일반개소에서 앞·뒤 전주와 기본 타입(I/O)이 같으면 안내 (편위 지그재그가 깨짐)"""
    if pole.radius or pole.base_type not in ('I', 'O'):
        return None
    i = poles.index(pole)
    same = [p.post_number for p in (poles[i - 1] if i > 0 else None, poles[i + 1] if i + 1 < len(poles) else None)
            if p is not None and p.section is None and not p.radius and p.base_type == pole.base_type]
    if not same:
        return None
    return (f'기본 타입 {pole.base_type} 가 이웃 전주({", ".join(same)})와 같아 직선 편위 지그재그가 깨집니다 '
            '(실제 노선과 같으면 그대로 두세요).')


def delete_pole(runner, pole):
    """전주 삭제 (일반개소만). 앞뒤 전주가 이어지는 새 경간이 경간표에 있어야 함. 반환: 안내 문구 목록"""
    poles, idx = _track_poles(runner, pole)
    if pole.section is not None:
        raise ValueError(f'{pole.post_number}: {pole.section} 전주는 삭제할 수 없습니다. '
                         "'구간 편집'에서 구간을 삭제한 뒤 삭제하세요 (구간이 반쪽만 남음).")
    notices = []
    if 0 < idx < len(poles) - 1:
        prev_pole, next_pole = poles[idx - 1], poles[idx + 1]
        new_span = next_pole.pos - prev_pole.pos
        try:
            runner.dataprocessor.get_contact_wire_span(new_span, prev_pole.structure)
        except ValueError:
            raise ValueError(f'{pole.post_number}: 삭제하면 {prev_pole.post_number}~{next_pole.post_number} '
                             f'경간이 {new_span:g}m 가 되어 경간표에 없습니다.') from None
        notices += filter(None, [span_limit_notice(runner, prev_pole.pos, next_pole.pos,
                                                   f'{prev_pole.post_number}~{next_pole.post_number}')])
    del poles[idx]
    return notices


def set_base_type(runner, pole, base_type, alignment):
    """기본 타입(I/O/F) 변경 — 일반개소 브래킷(형식·곡선당김금구·편위)만 새 타입으로 바꾸고 기둥·설비 편집은 유지"""
    base_type = str(base_type).strip().upper()
    if base_type not in BASE_TYPES:
        raise ValueError(f'기본 타입은 {", ".join(BASE_TYPES)} 중 하나입니다.')
    if pole.section is not None:
        raise ValueError(f'{pole.post_number}: {pole.section} 전주의 기본 타입은 바꿀 수 없습니다. '
                         '브래킷별 형식은 전주 상세 편집의 "브래킷 형식 바꾸기"를 쓰세요.')
    if base_type == pole.base_type:
        return []
    keys = [f'br:{i}' for i, b in enumerate(pole.brackets) if _is_normal_bracket(pole, b)]
    pole.base_type = base_type
    notices = []
    for key in keys:
        notices += _swap_normal_bracket(runner, pole, _get(pole, key), base_type, None, alignment)
    if not keys:
        notices.append('일반개소 브래킷이 없는 전주라 기본 타입만 바꿨습니다.')
    poles = runner.poledata.get(pole.track, [])
    if pole in poles:
        notices += filter(None, [_alternation_notice(poles, pole)])
    return notices


# ── 경간 재배치 (고정 전주 두 개 사이 일반 전주를 다시 나눔) ─────────────────────
RESPAN_MAX = 'max'       # 최대 경간으로 채움 (자동 배치와 같은 규칙: 마지막이 짧으면 두 경간을 고르게)
RESPAN_COUNT = 'count'   # 사이 전주 수를 정해 고르게 나눔


@dataclass
class RespanPlan:
    """경간 재배치 미리보기. problems 가 있으면 적용할 수 없다"""
    track: str
    start: object                 # 시작 고정 전주 (그대로)
    end: object                   # 끝 고정 전주 (그대로)
    old: list                     # 지금 사이 전주들
    positions: list               # 새 사이 전주 측점
    problems: list
    notices: list

    @property
    def ok(self):
        return not self.problems

    @property
    def spans(self):
        points = [self.start.pos, *self.positions, self.end.pos]
        return [round(b - a, 6) for a, b in zip(points, points[1:])]

    @property
    def kept(self):
        """새 측점으로 옮겨 다시 쓰는 기존 전주 (앞에서부터 — 편집 유지)"""
        return self.old[:len(self.positions)]

    @property
    def removed(self):
        return self.old[len(self.positions):]

    @property
    def added(self):
        return max(0, len(self.positions) - len(self.old))


def _respan_fixed(pole):
    """경간 재배치에서 옮기지 않는 전주 (구간·흐름방지·복주·정거장 빔 지지)"""
    return (pole.section is not None or getattr(pole, 'flowstop', None) is not None or pole.twin is not None
            or getattr(pole, 'support', 'mast') != 'mast')


def respan_range(runner, pole):
    """그 전주를 둘러싼 재배치 범위 기본값 (시작 전주, 끝 전주) — 앞뒤로 가장 가까운 고정 전주(구간 전주 등)나
    선로가 끊긴 곳·트랙 끝까지. 고정 전주를 고르면 그 전주부터 다음 고정 전주까지"""
    poles, i = _track_poles(runner, pole)
    lo = i
    if not _respan_fixed(pole):
        while lo > 0 and not _respan_fixed(poles[lo]) and poles[lo - 1].next_pole is poles[lo]:
            lo -= 1
    hi = i
    while hi + 1 < len(poles) and poles[hi].next_pole is poles[hi + 1]:
        hi += 1
        if _respan_fixed(poles[hi]):
            break
    return poles[lo], poles[hi]


def _respan_positions(runner, track, a, b, mode, count):
    from utils.comom_util import _fill_between
    if mode == RESPAN_MAX:
        curves, _ = track_lists(runner, track)
        return _fill_between(a, b, runner.designspeed, curves, runner.structure_list)[:-1]
    if mode == RESPAN_COUNT:
        count = int(count)
        if count < 0:
            raise ValueError('사이 전주 수는 0 이상이어야 합니다.')
        return [_clean_pos(round(a + (b - a) * (i + 1) / (count + 1), 1)) for i in range(count)]
    raise ValueError(f'재배치 방식은 {RESPAN_MAX}/{RESPAN_COUNT} 중 하나입니다.')


def plan_respan(runner, start, end, mode=RESPAN_MAX, count=None):
    """start~end(같은 트랙 전주, 어떤 전주든 고정) 사이의 일반 전주를 다시 나눈 미리보기.
    사이 전주는 모두 일반개소(구간·흐름방지·복주·정거장 빔 아님)이고 start~end 가 끊김 없이 이어져 있어야 한다.
    mode: RESPAN_MAX(최대 경간으로 채움) / RESPAN_COUNT(count 개로 고르게). 반환: RespanPlan"""
    if start.track != end.track:
        raise ValueError('같은 트랙의 전주를 고르세요.')
    poles, i = _track_poles(runner, start)
    _, j = _track_poles(runner, end)
    if i > j:
        start, end, i, j = end, start, j, i
    if j - i < 1:
        raise ValueError('서로 다른 두 전주를 고르세요.')
    problems, notices = [], []
    old = poles[i + 1:j]
    for p in old:
        if p.section is not None:
            problems.append(f'{p.post_number}: {p.section} 전주가 사이에 있습니다 (구간 전주는 고정점 — 구간 양쪽으로 나눠 재배치).')
        elif getattr(p, 'flowstop', None) is not None:
            problems.append(f'{p.post_number}: 흐름방지 구간 전주가 사이에 있습니다 (구간 편집에서 먼저 삭제).')
        elif p.twin is not None:
            problems.append(f'{p.post_number}: 복주 전주가 사이에 있습니다.')
        elif getattr(p, 'support', 'mast') != 'mast':
            problems.append(f'{p.post_number}: 정거장 빔 지지 전주가 사이에 있습니다.')
    for a, b in zip(poles[i:j], poles[i + 1:j + 1]):
        if a.next_pole is not b:
            problems.append(f'{a.post_number}~{b.post_number} 사이에서 선로가 끊겨 있습니다 (이어진 범위만 재배치).')
    try:
        positions = _respan_positions(runner, start.track, start.pos, end.pos, mode, count)
    except ValueError as e:
        problems.append(str(e))
        positions = []
    plan = RespanPlan(start.track, start, end, old, positions, problems, notices)
    if problems:
        return plan
    problems += _chain_span_problems(runner, [start.pos, *positions, end.pos], start.structure, notices)
    return plan


def _chain_span_problems(runner, points, first_structure, notices):
    """이어지는 측점들의 경간마다 경간표 검사 (첫 경간은 first_structure, 나머지는 시작 측점 구조물).
    없는 경간은 (경간, 구조물) 별로 묶은 문제 문구 목록으로, 설계 최대 경간 초과는 notices 에 추가"""
    from core.structure.define_structure import isbridge_tunnel
    missing = {}                  # (경간, 구조물) → 몇 번째 경간들 (같은 문구를 경간마다 되풀이하지 않도록)
    for k, (a, b) in enumerate(zip(points, points[1:])):
        structure = first_structure if k == 0 else isbridge_tunnel(a, runner.structure_list)
        span = _clean_pos(round(b - a, 6))
        try:
            _check_span(runner, span, structure, '')
        except ValueError:
            missing.setdefault((span, structure), []).append(k + 1)
            continue
        notices += filter(None, [span_limit_notice(runner, a, b, f'{k + 1}번째')])
    return [f'경간 {span:g}m 가 {structure} 경간표에 없습니다 ({", ".join(map(str, nums))}번째 경간).'
            for (span, structure), nums in missing.items()]


def respan(runner, plan, alignment):
    """plan_respan 미리보기를 반영. 기존 사이 전주는 앞에서부터 새 측점으로 옮겨 다시 쓰고(편집 유지),
    남으면 뒤쪽을 삭제, 모자라면 새 전주를 추가한다 (전주번호 = 앞 전주번호-1, -2…).
    사이 전주 기본 타입은 시작 전주부터 I/O 번갈아 맞춘다 (F 는 그대로). 시작 전주 장력장치 회전각은 새 다음 전주로.
    반환: 안내 문구 목록"""
    if not plan.ok:
        raise ValueError('\n'.join(plan.problems))
    layout = [(p, pos) for p, pos in zip(plan.kept, plan.positions)]
    layout += [(None, pos) for pos in plan.positions[len(plan.kept):]]
    return apply_layout(runner, plan.start, plan.end, plan.old, layout, alignment) + plan.notices


def apply_layout(runner, lo, hi, old, layout, alignment):
    """lo~hi(그대로 두는 전주) 사이를 새 배치로 바꾼다 — 경간 재배치·구간 멀리 옮기기 공통.
    old: 지금 사이 전주들 (미리보기 뒤에 바뀌었으면 거부), layout: 새 사이 배치 [(기존 전주 또는 None(새 전주), 측점)] (측점 순).
    old 중 layout 에 없는 전주는 삭제. 기존 전주는 move_poles 와 같은 규칙으로 옮기고(편집 유지), 새 전주는 앞 전주번호-k.
    일반 전주 기본 타입은 앞 전주와 I/O 번갈아 (F 그대로), 장력장치 회전각은 새 자리·다음 전주로. 반환: 안내 문구 목록"""
    from core.alignment.alignment import as_alignment
    from core.pole.pole_updator import PoleUpdator
    from core.structure.define_structure import isbridge_tunnel

    poles, i = _track_poles(runner, lo)
    _, j = _track_poles(runner, hi)
    if [id(p) for p in poles[i + 1:j]] != [id(p) for p in old]:
        raise ValueError('미리보기 뒤에 전주가 바뀌었습니다. 다시 미리보기 하세요.')
    al = as_alignment(alignment)
    track = lo.track
    kept = [p for p, _ in layout if p is not None]
    removed = [p for p in old if all(p is not q for q in kept)]
    tag = (lambda p: f'{p.post_number}: ')
    before = {id(p): (p.structure, (p.radius, p.cant), _auto_brackets(runner, p, al)) for p in kept}
    anchor_poles = [p for p in (lo, *kept) if _anchors(p)]
    old_anchors = {id(p): _auto_anchors(runner, p, al) for p in anchor_poles}

    new_pos = {id(p): _clean_pos(pos) for p, pos in layout if p is not None}
    new_structure = {id(p): isbridge_tunnel(new_pos[id(p)], runner.structure_list) for p in kept}
    notices, regenerated = _relocate(runner, kept, new_pos, new_structure, al, before, tag)

    taken = {p.post_number for p in poles if all(p is not q for q in removed)}
    chain, added, stem, k = [], [], lo.post_number, 1
    for p, pos in layout:
        if p is None:
            while f'{stem}-{k}' in taken:
                k += 1
            taken.add(f'{stem}-{k}')
            structure = isbridge_tunnel(pos, runner.structure_list)
            gauge = runner.dataprocessor.get_pole_gauge(structure) * _structure_side(runner, track, structure)
            p = _create_pole(runner, track, _clean_pos(pos), f'{stem}-{k}', gauge, 'I', al)
            added.append(p)
        else:
            stem, k = p.post_number, 1
        chain.append(p)
    poles[i + 1:j] = chain
    PoleUpdator.update_all(poles, al)

    prev = lo
    for p in chain:
        if (p.section is None and p.base_type in ('I', 'O') and prev.base_type in ('I', 'O')
                and p.base_type == prev.base_type):
            want = 'O' if prev.base_type == 'I' else 'I'
            notices += [tag(p) + n for n in set_base_type(runner, p, want, al) if '지그재그' not in n]
        prev = p
    for p in anchor_poles:
        if any(p is r for r in regenerated):
            continue
        notices += _follow_anchors(runner, p, al, old_anchors[id(p)])
    if removed:
        notices.append(f'삭제한 전주: {", ".join(p.post_number for p in removed)}')
    if added:
        notices.append(f'추가한 전주: {", ".join(p.post_number for p in added)}')
    if hi.section is None:
        notices += filter(None, [_alternation_notice(poles, hi)])
    return notices


# ── 전주번호 정리 ─────────────────────
_AUTO_NUMBER = re.compile(r'^\d+-\d+([DU])$')


def numbering_rule(poles):
    """자동 배치와 같은 전주번호: {km}-{그 km 안 순번}{D/U} — 측점 순.
    D/U 는 지금 번호가 자동 배치 형식(예: 3-12D)이면 그 글자 그대로 (정거장 빔 전주처럼 나중에 건식게이지 방향이
    바뀐 전주도 처음 번호 유지), 아니면(추가한 '-1' 전주 등) 건식게이지 방향 (음수 D 좌측 / 양수 U 우측)"""
    numbers, prev_km, count = [], None, 0
    for p in poles:
        km = int(float(p.pos) // 1000)
        count = count + 1 if km == prev_km else 1
        prev_km = km
        m = _AUTO_NUMBER.match(str(getattr(p, 'post_number', '') or ''))
        side = m.group(1) if m else ('D' if p.gauge < 0 else 'U')
        numbers.append(f'{km}-{count}{side}')
    return numbers


def _track_numbers(runner, track):
    """트랙 전주의 새 번호 목록. 본선·상선은 numbering_rule, 다선 선로(railN)는 정거장 편집과 같이
    같은 측점 본선 전주의 (새) 번호-N, 본선 전주가 없으면 '측점-N'"""
    from core.tracks import parse_rail_track
    poles = runner.poledata.get(track, []) or []
    key = parse_rail_track(track)
    if key is None:
        return numbering_rule(poles)
    main = runner.poledata.get('main', []) or []
    by_pos = {float(p.pos): n for p, n in zip(main, numbering_rule(main))}
    return [f'{by_pos[float(p.pos)]}-{key}' if float(p.pos) in by_pos else f'{p.pos:g}-{key}' for p in poles]


def plan_renumber(runner, tracks):
    """전주번호를 측점 순서대로 다시 매길 때 바뀌는 것 {트랙: [(전주, 지금 번호, 새 번호)]} (바뀌지 않는 전주는 빠짐).
    경간 재배치·구간 멀리 옮기기·전주 추가 뒤 섞이거나 '-1' 이 붙은 번호를 자동 배치 규칙으로 정리한다.
    다선 선로 번호는 본선 번호를 따르므로 본선을 정리하면 다선 선로도 같이 정리하는 것이 좋다"""
    plan = {}
    for track in tracks:
        poles = runner.poledata.get(track, []) or []
        plan[track] = [(p, p.post_number, n) for p, n in zip(poles, _track_numbers(runner, track))
                       if p.post_number != n]
    return plan


def renumber(runner, tracks):
    """plan_renumber 대로 전주번호를 바꾼다 (번호는 표시·출력 주석용 — 구간·전선·흐름방지는 전주 자체로 이어져 있어 그대로).
    호출 측에서 rebuild. 반환: 바꾼 전주 수"""
    plan = plan_renumber(runner, tracks)
    for changes in plan.values():
        for pole, _, new in changes:
            pole.post_number = new
    return sum(len(c) for c in plan.values())


# ── 브래킷 형식 (I/O/F · 구조물별 오브젝트) ─────────────────────
BRACKET_SPECS = ('I', 'O')
STATION_FORM = '정거장'          # 정거장 하수강 브래킷 (데이터셋 station.bracket — 구조물 구분 없음)


def _is_normal_bracket(pole, bracket):
    """일반개소 가동브래킷 (자동 배치: 전주 기본 타입 = 브래킷 타입, 편위 = 지그재그/곡선)"""
    return (pole.section is None and getattr(pole, 'support', 'mast') != 'beam'
            and str(getattr(bracket, 'role', '')) == ComponentRole.BRACKET
            and bracket.bracket_type in BASE_TYPES)


def _bracket_tables(runner):
    """{(분류, 구조물): {I: 인덱스, O: 인덱스}} — 데이터셋 bracket.index + 정거장 브래킷 (구조물 STATION_FORM)"""
    dataset = runner.dataprocessor.dataset
    tables = {}
    for category, by_structure in ((dataset.get('bracket') or {}).get('index') or {}).items():
        for structure, row in (by_structure or {}).items():
            if isinstance(row, dict):
                tables[(category, structure)] = row
    station = (dataset.get('station') or {}).get('bracket')
    if isinstance(station, dict):
        tables[('정거장', STATION_FORM)] = station
    return tables


CATEGORY_BY_ROLE = {ComponentRole.BRACKET: ('일반개소',), ComponentRole.BRACKET_AJ: ('에어조인트', '에어섹션', '정거장'),
                    ComponentRole.BRACKET_F: ('F브래킷',)}


def _bracket_spec(bracket):
    spec = str(getattr(bracket, 'spec', '') or '')
    return spec if spec in BRACKET_SPECS else (bracket.bracket_type if bracket.bracket_type in BRACKET_SPECS else '')


def _find_category(runner, pole, bracket):
    """브래킷 인덱스가 나온 데이터셋 자리 (분류, 구조물). 전주 구조물·역할 분류를 먼저 본다. 없으면 None"""
    spec = _bracket_spec(bracket)
    if not spec:
        return None
    tables = _bracket_tables(runner)
    preferred = CATEGORY_BY_ROLE.get(str(getattr(bracket, 'role', '')), ())
    def rank(item):
        (category, structure), _ = item
        return (category not in preferred, preferred.index(category) if category in preferred else 0,
                structure not in (pole.structure, STATION_FORM))
    for (category, structure), row in sorted(tables.items(), key=rank):
        if row.get(spec) == bracket.index:
            return category, structure
    return None


def bracket_choices(runner, pole, key):
    """브래킷 형식 바꾸기 선택지: {'types': (…), 'type': 지금, 'forms': (구조물…), 'form': 지금 또는 None}.
    form 은 같은 분류에서 어느 구조물용 오브젝트를 쓰는지 (토공·교량·터널 — 건식게이지·브래킷 길이가 다름)"""
    bracket = _get(pole, key)
    if not isinstance(bracket, BracketDATA):
        raise ValueError('브래킷을 고르세요.')
    tables = _bracket_tables(runner)
    if _is_normal_bracket(pole, bracket):
        forms = tuple(s for c, s in tables if c == '일반개소')
        spec = bracket.bracket_type if bracket.bracket_type != 'F' else 'O'
        form = next((s for s in forms if tables[('일반개소', s)].get(spec) == bracket.index), None)
        return {'types': BASE_TYPES, 'type': bracket.bracket_type, 'forms': forms, 'form': form}
    found = _find_category(runner, pole, bracket)
    forms = tuple(s for c, s in tables if found and c == found[0])
    return {'types': BRACKET_SPECS, 'type': _bracket_spec(bracket), 'forms': forms,
            'form': found[1] if found else None}


def set_bracket_type(runner, pole, key, bracket_type=None, form=None, alignment=None):
    """브래킷 하나의 형식(I/O, 일반개소는 F 도)과 오브젝트(구조물별 form)를 바꾼다 — 곡선당김금구·사양을 같이 바꾸고
    브래킷 위치·회전과 다른 금구·구성품 편집은 유지.

    - 일반개소 브래킷: 새 타입으로 자동 배치하면 나올 브래킷의 인덱스·편위(직선 지그재그)·곡선당김금구를 옮겨 온다.
      전주의 기본 타입도 같이 바꾼다 (브래킷이 하나뿐일 때)
    - 구간·정거장 브래킷(AJ·AS·F형): 데이터셋에서 같은 분류의 다른 형식 인덱스로, 곡선당김금구는 같은 L/R 의 새 형식.
      편위·금구 위치는 구간 배치 그대로
    반환: 안내 문구 목록"""
    bracket = _get(pole, key)
    if not isinstance(bracket, BracketDATA):
        raise ValueError('브래킷을 고르세요.')
    if bracket_type is not None:
        bracket_type = str(bracket_type).strip().upper()
    if _is_normal_bracket(pole, bracket):
        bracket_type = bracket_type or bracket.bracket_type
        if bracket_type not in BASE_TYPES:
            raise ValueError(f'브래킷 형식은 {", ".join(BASE_TYPES)} 중 하나입니다.')
        normal = [b for b in pole.brackets if _is_normal_bracket(pole, b)]
        notices = _swap_normal_bracket(runner, pole, bracket, bracket_type, form, alignment)
        if len(normal) == 1 and pole.base_type != bracket_type:
            pole.base_type = bracket_type
            poles = runner.poledata.get(pole.track, [])
            if pole in poles:
                notices += filter(None, [_alternation_notice(poles, pole)])
        return notices
    return _swap_section_bracket(runner, pole, bracket, bracket_type, form)


def _swap_normal_bracket(runner, pole, bracket, bracket_type, form, alignment):
    import copy
    if alignment is None:
        raise ValueError('선형 정보가 필요합니다.')
    probe = copy.deepcopy(pole)
    probe.base_type = bracket_type
    regenerate(runner, probe, alignment)
    auto = next((b for b in probe.brackets if _is_normal_bracket(probe, b)), None)
    if auto is None:
        raise ValueError(f'{pole.post_number}: {bracket_type} 형식 브래킷을 만들 수 없습니다.')
    if form is not None and form != pole.structure:
        spec = bracket_type if bracket_type != 'F' else 'O'      # 자동 배치와 같이 F 는 O 오브젝트
        auto.index = runner.dataprocessor.get_bracket_codes('일반개소', form, spec)
        auto.bracket_name = runner.idxlib.get_name(auto.index)
    bracket.index, bracket.bracket_name = auto.index, auto.bracket_name
    bracket.bracket_type, bracket.spec, bracket.stagger = auto.bracket_type, auto.spec, auto.stagger
    _replace_steady_arms(bracket, [f for f in auto.fittings if str(f.role) == ComponentRole.FIT_STEADY])
    return []


def _replace_steady_arms(bracket, new_arms):
    """곡선당김금구를 새 것으로 (있던 자리에 — 키 순서 유지). 없던 브래킷에는 붙인다"""
    old = [i for i, f in enumerate(bracket.fittings) if str(getattr(f, 'role', '')) == ComponentRole.FIT_STEADY]
    for i, arm in zip(old, new_arms):
        bracket.fittings[i] = arm
    if len(old) > len(new_arms):
        for i in reversed(old[len(new_arms):]):
            del bracket.fittings[i]
    bracket.fittings.extend(new_arms[len(old):])


def _swap_section_bracket(runner, pole, bracket, bracket_type, form):
    found = _find_category(runner, pole, bracket)
    if found is None:
        raise ValueError('자동 배치 인덱스가 아닌 브래킷이라 형식을 알 수 없습니다. '
                         '오브젝트 이름·인덱스를 직접 바꾸세요.')
    category, structure = found
    old_spec = _bracket_spec(bracket)
    spec = bracket_type or old_spec
    if spec not in BRACKET_SPECS:
        raise ValueError(f'구간 브래킷 형식은 {", ".join(BRACKET_SPECS)} 중 하나입니다.')
    form = form or structure
    tables = _bracket_tables(runner)
    if (category, form) not in tables:
        raise ValueError(f'데이터셋에 {category} {form} 브래킷이 없습니다.')
    index = tables[(category, form)].get(spec)
    if index is None:
        raise ValueError(f'데이터셋에 {category} {form} {spec} 브래킷 인덱스가 없습니다.')
    bracket.index, bracket.bracket_name = index, runner.idxlib.get_name(index)
    if str(getattr(bracket, 'spec', '') or '') in BRACKET_SPECS or not bracket.spec:
        bracket.spec = spec
    if bracket.bracket_type in BRACKET_SPECS:
        bracket.bracket_type = spec
    notices = []
    if str(getattr(bracket, 'role', '')) != ComponentRole.BRACKET_F and spec != old_spec:
        table = runner.dataprocessor.get_steady_arm_fittings().get(spec) or {}
        for f in bracket.fittings:
            if str(getattr(f, 'role', '')) != ComponentRole.FIT_STEADY or f.spec not in ('L', 'R'):
                continue
            arm = table.get(f.spec)
            if arm is None:
                notices.append(f'데이터셋에 곡선당김금구 {spec}-{f.spec} 가 없어 그대로 두었습니다.')
                continue
            f.index, f.label = arm, runner.idxlib.get_name(arm)
    if spec != old_spec:
        notices.append('구간 브래킷의 편위·금구 위치는 구간 배치 그대로입니다 (형식·곡선당김금구만 바뀜).')
    return notices


def load_pole_table(runner, sheets):
    """전주 배치표(엑셀 시트별 DataFrame: 전주번호·측점·기본타입·구간)로 트랙 전주를 통째로 바꾼다.

    - 시트 이름 = 트랙('main'/'sub'), 측점 순으로 정렬. 측점·전주번호 중복, 기본 타입 오류, 없는 트랙은 거부
    - 건식게이지: 구조물 게이지, 방향은 트랙 방향(터널은 터널 전주 방향)
    - 구간 전주는 그 구간 종류의 자동 구성(에어조인트·에어섹션 브래킷 등)으로 만든다 (이전: 모두 일반개소 구성품)
    - 구간 값 순서가 등록된 종류와 맞지 않으면 불완전 구간으로 안내 (불러오기는 진행)
    실패하면 runner.poledata 는 그대로. 반환: 안내 문구 목록"""
    from core.alignment.alignment import as_alignment
    from core.model_rebuilder import alignment_for
    from core.pole.manual_pole_processor import ManualPoleProcessor
    from core.pole.pole_updator import PoleUpdator
    from core.section_edit import find_sections
    from core.structure.define_structure import isbridge_tunnel
    from enums.section_type import FlowStop

    required = ('전주번호', '측점', '기본타입', '구간')
    rows_by_track = {}
    for track, df in sheets.items():
        if track not in ('main', 'sub'):
            raise ValueError(f"시트 이름은 트랙 이름(main / sub)이어야 합니다: '{track}'")
        if track == 'sub' and getattr(runner, 'track_mode', None) != 'double':
            raise ValueError("단선 모드에서는 'sub' 시트를 불러올 수 없습니다.")
        missing = [c for c in required if c not in df.columns]
        if missing:
            raise ValueError(f"[{track}] 열이 없습니다: {', '.join(missing)}")
        rows = []
        for i, row in df.iterrows():
            where = f'[{track}] {i + 2}행'
            try:
                pos = float(row['측점'])
            except (TypeError, ValueError):
                raise ValueError(f"{where}: 측점이 숫자가 아닙니다: {row['측점']}") from None
            pos = int(pos) if pos.is_integer() else pos
            base_type = str(row['기본타입']).strip().upper()
            if base_type not in BASE_TYPES:
                raise ValueError(f"{where}: 기본 타입은 {', '.join(BASE_TYPES)} 중 하나입니다: {row['기본타입']}")
            raw_section = row['구간']
            section = SectionType.parse(raw_section)
            if section is None and FlowStop.parse(raw_section) is None and str(raw_section).strip() not in (
                    '', 'None', 'nan', '일반개소'):
                raise ValueError(f'{where}: 알 수 없는 구간 값입니다: {raw_section}')
            rows.append((pos, str(row['전주번호']).strip(), base_type, section))
        rows.sort(key=lambda r: float(r[0]))
        for kind, col in (('측점', 0), ('전주번호', 1)):
            seen = set()
            for r in rows:
                if r[col] in seen:
                    raise ValueError(f'[{track}] {kind} {r[col]} 이(가) 중복됩니다.')
                seen.add(r[col])
        rows_by_track[track] = rows

    backup = dict(runner.poledata or {})
    try:
        if runner.poledata is None:
            runner.poledata = {}
        for track, rows in rows_by_track.items():
            al = as_alignment(alignment_for(runner, track))
            poles = []
            for pos, post_number, base_type, section in rows:
                structure = isbridge_tunnel(pos, runner.structure_list)
                direction = (runner.tunnel_direction if structure == '터널' else runner.track_direction).get(track)
                side = -1 if direction == -1 else 1
                gauge = runner.dataprocessor.get_pole_gauge(structure) * side
                poles.append(ManualPoleProcessor.create_pole(al, runner.dataprocessor, runner.idxlib,
                                                             runner.curvelist, runner.pitchlist,
                                                             runner.structure_list, pos, post_number, gauge,
                                                             section, base_type, track, side))
            runner.poledata[track] = poles
            PoleUpdator.update_all(poles, al)
            for pole in poles:                      # 구간 종류에 맞는 구성 (앞뒤 전주 연결 뒤)
                regenerate(runner, pole, al)
    except Exception:
        runner.poledata = backup
        raise
    notices = []
    for track in rows_by_track:
        for inst in find_sections(runner, track):
            if inst.kind is None:
                notices.append(f'[{track}] 불완전 구간 {inst.start_pos}~{inst.end_pos}m: 구간 값 순서가 등록된 '
                               '종류와 맞지 않습니다 (구간 편집기에서 삭제 후 다시 추가하세요).')
    return notices
