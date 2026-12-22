"""화면에서 부르는 편집 — 입력 글자를 해석해 코어 편집 함수로 넘긴다 (검증·재계산은 코어와 Document.edit)

전주는 (트랙, 키)로 받아 실행할 때 다시 찾는다.
"""
import os

from core import section_edit
from core.model_rebuilder import alignment_for
from core.pole import bulk_edit as bulk
from core.pole import pole_edit, pole_units
from core.station import station_edit, tunnel_portal
from core.tracks import track_label
from core.wire import wire_overrides

POLE_FIELDS = ('전주번호', '측점', '건식게이지', '기본 타입')       # 고칠 수 있는 전주 값


def number(text, name):
    try:
        return float(str(text).strip())
    except ValueError:
        raise ValueError(f'{name}은(는) 숫자로 입력하세요: {text}') from None


def integer(text, name):
    try:
        return int(str(text).strip())
    except ValueError:
        raise ValueError(f'{name}은(는) 정수로 입력하세요: {text}') from None


def find(document, track, key):
    unit = pole_units.find_unit(document.runner.poledata.get(track, []), key)
    if unit is None:
        raise ValueError('전주가 없습니다 (삭제됨).')
    return unit


def pole_field_text(unit, field):
    """고칠 때 처음 보일 글자 (복주는 번호 뒤의 -F/-B 를 뺀 번호)"""
    value = {'전주번호': unit.pole.post_number, '측점': unit.station, '건식게이지': unit.pole.gauge,
             '기본 타입': unit.pole.base_type}[field]
    return f'{value:.10g}' if isinstance(value, float) else str(value)


def set_pole_field(document, track, key, field, text):
    unit = find(document, track, key)
    text = str(text).strip()
    if text == pole_field_text(unit, field):
        return False
    pole = unit.pole

    def action(runner):
        alignment = alignment_for(runner, track)
        if field == '전주번호':
            return pole_edit.rename(runner, pole, text)
        if field == '측점':                       # 복주는 고른 쪽 전주의 측점 → 지지점 측점
            return pole_edit.move_pole(runner, pole, number(text, field) - (unit.station - pole.pos), alignment)
        if field == '건식게이지':
            return pole_edit.set_gauge(runner, pole, number(text, field), alignment)[1]
        return pole_edit.set_base_type(runner, pole, text, alignment)
    return document.edit(f'{pole.post_number} {field} {pole_field_text(unit, field)} → {text}', action)


def move_pole(document, track, key, new_pos):
    """지지점 측점을 new_pos 로 (끌어 옮기기, ±1m)"""
    pole = find(document, track, key).pole
    return document.edit(f'{pole.post_number} 측점 {pole.pos} → {new_pos:.10g}',
                         lambda runner: pole_edit.move_pole(runner, pole, new_pos, alignment_for(runner, track)))


def add_pole(document, track, values):
    """values: pos·post_number·gauge·base_type (글자). 추가하면 새 전주를 고른다"""
    added = []

    def action(runner):
        pole, notices = pole_edit.add_pole(runner, track, number(values['pos'], '측점'), values['post_number'],
                                           number(values['gauge'], '건식게이지'), values['base_type'],
                                           alignment_for(runner, track))
        added.append(pole.uid)
        return notices
    done = document.edit(f"전주 추가 {values['post_number']} ({values['pos']}m)", action)
    if done:
        document.select(track, f'{added[0]}|')
    return done


def delete_pole(document, track, key):
    pole = find(document, track, key).pole
    return document.edit(f'전주 삭제 {pole.post_number}', lambda runner: pole_edit.delete_pole(runner, pole))


def _row(pole, part):
    row = next((r for r in pole_edit.components(pole) if r.key == part), None)
    if row is None:
        raise ValueError('구성품이 없습니다.')
    return row


def set_component_field(document, track, key, part, field, text):
    """구성품 값 하나: 이름·인덱스(나머지 하나는 인덱스 라이브러리에서)·x·y·회전, 브래킷은 형식·구조물 오브젝트"""
    pole = find(document, track, key).pole
    row = _row(pole, part)
    text = str(text).strip()

    def action(runner):
        if field in ('형식', '오브젝트 구조물'):
            return pole_edit.set_bracket_type(runner, pole, part, text if field == '형식' else None,
                                              text if field == '오브젝트 구조물' else None,
                                              alignment_for(runner, track))
        if field in ('이름', '인덱스'):
            name = text if field == '이름' else None
            index = integer(text, field) if field == '인덱스' else None
            if row.kind == 'base':
                return pole_edit.set_base(runner, pole, name, index, twin=part.startswith(pole_edit.TWIN))
            return pole_edit.set_component(runner, pole, part, name, index)
        value = number(text, field)
        if field == '회전':
            return pole_edit.set_component(runner, pole, part, rotation=value)
        x, y = row.offset
        return pole_edit.set_component(runner, pole, part, offset=(value, y) if field == 'x' else (x, value))
    return document.edit(f'{pole.post_number} {row.role_text or pole_edit.KIND_TEXT[row.kind]} {field} → {text}', action)


def add_component(document, track, key, kind, values, parent=None):
    """values: name·index·x·y·rotation·equipment_type (글자, 이름·인덱스는 하나만 있어도 됨)"""
    pole = find(document, track, key).pole

    def action(runner):
        index = integer(values['index'], '인덱스') if values['index'].strip() else None
        pole_edit.add_component(runner, pole, kind, values['name'].strip() or None, index,
                                (number(values['x'], 'x'), number(values['y'], 'y')),
                                number(values['rotation'], '회전'), parent=parent,
                                equipment_type=values['equipment_type'].strip() or '기타장비')
    return document.edit(f"{pole.post_number} {pole_edit.KIND_TEXT[kind]} 추가: {values['name'] or values['index']}",
                         action)


def remove_component(document, track, key, part):
    pole = find(document, track, key).pole
    row = _row(pole, part)
    return document.edit(f'{pole.post_number} {row.role_text or pole_edit.KIND_TEXT[row.kind]} 삭제',
                         lambda runner: pole_edit.remove_component(pole, part))


def regenerate(document, track, key):
    pole = find(document, track, key).pole
    return document.edit(f'{pole.post_number} 자동 구성으로 되돌림',
                         lambda runner: pole_edit.regenerate(runner, pole, alignment_for(runner, track)))


# ── 여러 전주 ────────────────────────────────────────
def bulk_edit(document, poles, op, value=None):
    """고른 전주들에 같은 편집 (core.pole.bulk_edit). 할 수 없는 전주는 건너뛰고 이유를 알린다"""
    text = bulk.OPS[op] + (f' → {value}' if op in bulk.NEEDS_VALUE else '')

    def action(runner):
        result = bulk.apply(runner, poles, op, value, alignment_for)
        skipped = bulk.skipped_text(result)
        if not result.applied:
            raise ValueError('\n'.join(['적용할 수 있는 전주가 없습니다.', *skipped]))
        return [result.summary(), *result.notices, *skipped]
    return document.edit(f'일괄 편집: {text}', action)


def respan(document, plan):
    return document.edit(
        f'경간 재배치 {plan.start.post_number}~{plan.end.post_number}: 사이 전주 {len(plan.old)} → {len(plan.positions)}개',
        lambda runner: pole_edit.respan(runner, plan, alignment_for(runner, plan.track)))


def renumber(document, tracks):
    def action(runner):
        if not pole_edit.renumber(runner, tracks):
            raise ValueError('바꿀 전주번호가 없습니다.')
    return document.edit(f'전주번호 정리 ({", ".join(track_label(t) for t in tracks)})', action)


def load_pole_table(document, path):
    """전주 배치표(엑셀: 시트 main/sub, 열 전주번호·측점·기본타입·구간)로 그 트랙 전주를 통째로 바꾼다"""
    def action(runner):
        import pandas as pd
        try:
            sheets = pd.read_excel(path, sheet_name=None)
        except Exception as e:  # noqa: BLE001 - 엑셀이 아님·열려 있음 등
            raise ValueError(f'엑셀 파일을 읽을 수 없습니다: {e}') from None
        return pole_edit.load_pole_table(runner, sheets)
    return document.edit(f'전주 배치표 불러오기: {os.path.basename(path)}', action, partial=True)


# ── 구간 ─────────────────────────────────────────────
def add_section(document, plans):
    """plans: section_edit.plan_add_tracks 결과 (트랙마다 하나)"""
    def action(runner):
        problems = [m for p in plans for m in p.problems]
        if problems or not plans:
            raise ValueError('\n'.join(problems) or '시작 전주를 고르세요.')
        for plan in plans:
            section_edit.apply_add(runner, plan, alignment_for)
    where = f'{", ".join(track_label(p.track) for p in plans)} {plans[0].poles[0].pos}m 부터' if (
        plans and plans[0].poles) else ''
    return document.edit(f'{plans[0].kind.label if plans else "구간"} 추가: {where}', action)


def _section_text(inst):
    return f'{track_label(inst.track)} {inst.start_pos}~{inst.end_pos}m'


def remove_section(document, inst):
    return document.edit(f'{inst.label} 삭제: {_section_text(inst)}',
                         lambda runner: section_edit.remove(runner, inst, alignment_for))


def move_section(document, inst, positions, far=False):
    """구간 전주를 새 측점으로. far: 앞뒤 일반 전주를 최대 경간으로 다시 나눔"""
    def action(runner):
        if far:
            plan = section_edit.plan_far_move(runner, inst, positions, alignment_for)
            return section_edit.far_move_section(runner, plan, alignment_for)
        return section_edit.move_section(runner, inst, positions, alignment_for)
    return document.edit(f'{inst.label} 이동{" (멀리)" if far else ""}: {_section_text(inst)} → '
                         f'{positions[0]:g}~{positions[-1]:g}m', action)


# ── 전선 (전주에서 시작하는 경간) ─────────────────────
WIRE_FIELDS = ('시작 x', '시작 높이', '끝 x', '끝 높이')


def _wire(runner, track, pos, wire):
    info = wire_overrides.span_info(runner, track, pos)
    row = next((r for r in info.wires if r.key == wire), None) if info else None
    if row is None:
        raise ValueError('전선이 없습니다.')
    return row


def _edit_wire(document, track, key, text, action):
    pole = find(document, track, key).pole
    return document.edit(f'{pole.post_number} {text}', lambda runner: action(runner, pole.pos))


def set_wire_field(document, track, key, wire, field, text, link=True):
    """전선 지지점 값 하나 (link: 앞뒤 경간의 같은 전선도 이어지게)"""
    def action(runner, pos):
        row = _wire(runner, track, pos, wire)
        if not row.offset:
            raise ValueError('삭제한 전선입니다. 자동값으로 되돌린 뒤 고치세요.')
        values = [*row.offset, *row.end_point]
        values[WIRE_FIELDS.index(field)] = number(text, field)
        changed = wire_overrides.set_wire(runner, track, pos, wire, values[:2], values[2:], link_neighbors=link)
        return [f'이어진 경간까지 {len(changed)}개 경간의 전선을 고쳤습니다.'] if len(changed) > 1 else None
    return _edit_wire(document, track, key, f'전선 {wire.split("#")[0]} {field} → {text}', action)


def add_wire(document, track, key, values):
    """values: label·name·index·sx·sy·ex·ey (글자, 이름·인덱스는 하나만 있어도 됨)"""
    def action(runner, pos):
        label = values['label'].strip()
        if not label:
            raise ValueError('추가할 전선 이름을 입력하세요.')
        index = integer(values['index'], '인덱스') if values['index'].strip() else None
        name = values['name'].strip() or None
        df = getattr(runner.idxlib, 'df', None)
        if index is None or (df is not None and not df.empty):      # 라이브러리가 없으면 인덱스를 그대로 씀
            _, index = pole_edit.resolve(runner.idxlib, name, index)
        sx, sy, ex, ey = (number(values[k], text) for k, text in zip(('sx', 'sy', 'ex', 'ey'), WIRE_FIELDS))
        wire_overrides.add_wire(runner, track, pos, label, index, (sx, sy), (ex, ey))
    return _edit_wire(document, track, key, f'전선 추가: {values["label"]}', action)


def remove_wire(document, track, key, wire, label):
    return _edit_wire(document, track, key, f'전선 삭제: {label}',
                      lambda runner, pos: wire_overrides.remove_wire(runner, track, pos, wire))


def reset_wire(document, track, key, wire, label):
    return _edit_wire(document, track, key, f'전선 자동값: {label}',
                      lambda runner, pos: wire_overrides.reset_wire(runner, track, pos, wire))


def reset_span(document, track, key):
    return _edit_wire(document, track, key, '경간 전선 모두 자동값',
                      lambda runner, pos: wire_overrides.reset_span(runner, track, pos))


# ── 정거장·터널 갱구 빔 ────────────────────────────────
def add_stations(document, plans):
    """정거장 후보·계획 여러 개. 안 되는 것은 건너뛰고 알린다 (모두 안 되면 거부)"""
    def action(runner):
        done, errors, notes = 0, [], []
        for plan in plans:
            try:
                rng = station_edit.apply_station(runner, plan, alignment_for)
            except ValueError as e:
                errors.append(f'{plan.start:g}~{plan.end:g}m 추가하지 못함: {e}')
                continue
            done += 1
            notes += [f'{rng.label}: {m}' for m in rng.moved]
        if not done:
            raise ValueError('\n'.join(errors) or '추가할 정거장이 없습니다.')
        return errors + notes
    where = f'{plans[0].start:g}~{plans[0].end:g}m' if len(plans) == 1 else f'{len(plans)}곳'
    return document.edit(f'정거장 추가 {where}', action, partial=True)


def remove_station(document, rng):
    def action(runner):
        station_edit.remove_station(runner, rng.uid, alignment_for)
    return document.edit(f'{rng.label} 삭제', action, partial=True)


def set_station_rules(document, rng, pairing, single, feeder, middle_spacing):
    return document.edit(f'{rng.label} 브래킷 규칙', lambda runner: station_edit.set_station_rules(
        runner, rng.uid, pairing, single, alignment_for, feeder, middle_spacing)[1], partial=True)


def add_tunnel_beams(document):
    def action(runner):
        added, notes = tunnel_portal.apply_tunnel_beams(runner, alignment_for)
        if not added:
            raise ValueError('\n'.join(['새로 세울 갱구 빔이 없습니다.', *notes[:15]]))
        return [f'갱구 빔 {len(added)}개 설치', *notes]
    return document.edit('터널 갱구 빔 설치', action, partial=True)


def remove_tunnel_beams(document):
    def action(runner):
        tunnel_portal.remove_tunnel_beams(runner, alignment_for)
    return document.edit('터널 갱구 빔 모두 해제', action, partial=True)
