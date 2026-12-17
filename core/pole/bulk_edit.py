"""여러 전주 일괄 편집 (GUI 없이 동작)

테이블에서 고른 여러 전주에 같은 편집을 한 번에 한다. 전주마다 기존 단일 편집 함수(pole_edit)를 그대로 쓰고,
할 수 없는 전주(구간 전주에 기본 타입 등)는 건너뛰고 이유를 모은다 — 한 전주가 안 된다고 전체를 막지 않는다
(잘못 적용하면 되돌리기). 이름으로 지정하는 오브젝트는 전주를 바꾸기 전에 인덱스 라이브러리에서 먼저 확인한다.

편집 종류 (OPS):
    gauge       건식게이지 크기 (전주 좌/우 방향은 그대로)
    flip        전주 방향 뒤집기 (좌 ↔ 우): 건식게이지 부호·기본 타입(I↔O, 지그재그 유지)·전주번호 D/U 를 바꾸고
                자동 구성으로 다시 만듦
    base_type   기본 타입 I/O/F 지정
    alternate   기본 타입 I/O 번갈아 (각 전주 = 바로 앞 전주와 반대)
    mast        기둥 오브젝트 (이름 또는 인덱스)
    foundation  기초 오브젝트 (이름 또는 인덱스)
    regenerate  자동 구성으로 되돌리기
호출 측에서 rebuild → MODEL_CHANGED.
"""
from dataclasses import dataclass, field

from core.pole import pole_edit as pe

OPS = {
    'gauge': '건식게이지 크기',
    'flip': '전주 방향 뒤집기 (좌 ↔ 우)',
    'base_type': '기본 타입 지정',
    'alternate': '기본 타입 I/O 번갈아',
    'mast': '기둥 오브젝트',
    'foundation': '기초 오브젝트',
    'regenerate': '자동 구성으로 되돌리기',
}
NEEDS_VALUE = ('gauge', 'base_type', 'mast', 'foundation')


@dataclass
class BulkResult:
    applied: list = field(default_factory=list)      # 바꾼 전주
    skipped: list = field(default_factory=list)      # [(전주, 이유)]
    notices: list = field(default_factory=list)

    def summary(self):
        text = f'적용 {len(self.applied)}개'
        if self.skipped:
            text += f', 건너뜀 {len(self.skipped)}개'
        return text


def _unique(poles):
    """같은 전주(복주 앞/뒤 두 행 등)는 한 번만, 트랙·측점 순"""
    seen, out = set(), []
    for p in poles:
        if id(p) not in seen:
            seen.add(id(p))
            out.append(p)
    return sorted(out, key=lambda p: (str(p.track), float(p.pos)))


def _support(pole):
    return getattr(pole, 'support', 'mast')


def _reason(op, pole):
    """이 전주에 할 수 없는 이유 (할 수 있으면 None)"""
    if op in ('gauge', 'flip', 'base_type', 'alternate'):
        if pole.section is not None:
            return f'{pole.section} 전주 (구간 편집에서)'
        if _support(pole) != 'mast':
            return '정거장·건넘선 지지점 (정거장 편집에서)'
    if op == 'flip' and pole.twin is not None:
        return '복주'
    if op in ('mast', 'foundation') and pole.mast is None:
        return '기둥이 없는 전주'
    if op == 'regenerate' and _support(pole) == 'wire':
        return '오브젝트 없는 전선 지지점'
    return None


def _clean_value(runner, op, value):
    """값 검증 — 전주를 바꾸기 전에. 반환: 정리한 값"""
    if op not in OPS:
        raise ValueError(f'알 수 없는 편집: {op}')
    if op == 'gauge':
        try:
            value = abs(float(value))
        except (TypeError, ValueError):
            raise ValueError('건식게이지는 숫자로 입력하세요 (크기만 — 좌/우 방향은 전주마다 그대로).') from None
        if value == 0:
            raise ValueError('건식게이지는 0 이 될 수 없습니다.')
        return value
    if op == 'base_type':
        value = str(value or '').strip().upper()
        if value not in pe.BASE_TYPES:
            raise ValueError(f'기본 타입은 {", ".join(pe.BASE_TYPES)} 중 하나입니다.')
        return value
    if op in ('mast', 'foundation'):
        text = str(value or '').strip()
        name, index = (None, text) if text.isdigit() else (text, None)
        return pe.resolve(runner.idxlib, name, index)
    return None


def _partition(poles, op):
    targets, skipped = [], []
    for p in _unique(poles):
        reason = _reason(op, p)
        if reason:
            skipped.append((p, reason))
        else:
            targets.append(p)
    return targets, skipped


def check(runner, poles, op, value=None):
    """적용 전 미리보기: (적용할 전주, [(건너뛸 전주, 이유)]). 값이 잘못되면 ValueError"""
    _clean_value(runner, op, value)
    return _partition(poles, op)


def _flip(runner, pole, alignment):
    """좌 ↔ 우: 건식게이지 부호와 기본 타입(I↔O — 같은 편위 방향 유지)을 바꾸고 자동 구성으로 다시 만든다"""
    pole.gauge = -float(pole.gauge)
    pole.side = -1 if pole.gauge < 0 else 1
    pole.base_type = {'I': 'O', 'O': 'I'}.get(pole.base_type, pole.base_type)
    m = pe._AUTO_NUMBER.match(str(pole.post_number))            # 자동 형식 번호의 D(좌)/U(우)도 따라 바꿈
    if m:
        pole.post_number = pole.post_number[:-1] + ('D' if pole.gauge < 0 else 'U')
    pe.place_on_alignment(pole, alignment, *pe.track_lists(runner, pole.track))
    pe.regenerate(runner, pole, alignment)


def apply(runner, poles, op, value, alignment_for):
    """고른 전주들에 op 편집. 전주마다 실패하면 그 전주만 건너뜀. 반환: BulkResult"""
    value = _clean_value(runner, op, value)
    targets, skipped = _partition(poles, op)
    result = BulkResult(skipped=list(skipped))
    flipped = []
    for pole in targets:
        al = alignment_for(runner, pole.track)
        try:
            if op == 'gauge':
                gauge = value if pole.gauge > 0 else -value
                if gauge != pole.gauge:
                    _, notes = pe.set_gauge(runner, pole, gauge, al)
                    result.notices += notes
            elif op == 'flip':
                _flip(runner, pole, al)
                flipped.append(pole)
            elif op == 'base_type':
                pe.set_base_type(runner, pole, value, al)
            elif op == 'alternate':
                poles = runner.poledata.get(pole.track, [])
                i = next(k for k, p in enumerate(poles) if p is pole)
                prev = poles[i - 1] if i > 0 else None
                want = {'I': 'O', 'O': 'I'}.get(getattr(prev, 'base_type', None), 'I')
                if pole.base_type in ('I', 'O'):
                    pe.set_base_type(runner, pole, want, al)
            elif op == 'mast':
                pe.set_component(runner, pole, 'mast', name=value[0], index=value[1])
            elif op == 'foundation':
                pe.set_base(runner, pole, name=value[0], index=value[1])
                if pole.twin is not None:
                    pe.set_base(runner, pole, name=value[0], index=value[1], twin=True)
            elif op == 'regenerate':
                pe.regenerate(runner, pole, al)
        except ValueError as e:
            result.skipped.append((pole, str(e)))
            continue
        result.applied.append(pole)
    if flipped:
        result.notices.append(f'방향을 뒤집은 전주 {len(flipped)}개는 자동 구성으로 다시 만들었습니다 '
                              '(직접 편집한 구성품은 사라짐 — 필요하면 되돌리기).')
    if op == 'alternate':
        result.notices = [n for n in result.notices if '지그재그' not in n]
    return result


def skipped_text(result, limit=15):
    lines = [f'{p.post_number}({p.pos:g}m): {why}' for p, why in result.skipped[:limit]]
    if len(result.skipped) > limit:
        lines.append(f'… 외 {len(result.skipped) - limit}개')
    return lines
