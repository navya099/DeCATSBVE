"""화면에서 부르는 편집 — 입력 글자를 해석해 코어 편집 함수로 넘긴다 (검증·재계산은 코어와 Document.edit)

전주는 (트랙, 키)로 받아 실행할 때 다시 찾는다.
"""
from core.model_rebuilder import alignment_for
from core.pole import pole_edit, pole_units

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
