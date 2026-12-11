"""소수 경간 파라메트릭 전선 — 인덱스 배정·해석·상한 (코어, GUI 없이 동작)

사용자 결정 2026-12: 실제 노선 측점은 소수(예: 12345.5m)일 수 있는데 전선 오브젝트는 1m 단위 고정 길이 메시
(데이터셋 span_data: 종류별 {길이: 인덱스}). 소수 경간은 같은 종류의 가까운 정수 길이 메시를 선로방향(z)으로 늘린
오브젝트를 만들어 쓴다 (bve/wire_parametric_files.py — 메시 끝에 ScaleAll 1,1,비율). 각도는 지금처럼 실제 경간으로.

- 정수 길이에서 wire.parametric.snap(기본 0.05m) 이내면 라이브러리 전선 그대로 (겹침·틈이 보이지 않음)
- 길이는 step(기본 0.1m) 단위로 묶는다. 묶은 길이가 정수면 라이브러리 전선
- 인덱스 = index_start + 종류 번호 × 칸 수 + 길이 칸 (종류 번호 = span_data 종류 이름 순서, 칸 = 길이/step,
  100m 까지). rebuild 마다 같은 인덱스 — 따로 기록할 것이 없다
- 생성 오브젝트 종류가 max_objects 를 넘으면 넘는 것은 반올림 길이 라이브러리 전선으로 바꾸고 runner.wire_errors 에 알림
- 경간표 범위(최소~최대 길이) 밖이면 None → 지금처럼 경간 오류
"""
import math

SLOT_LENGTH = 100          # 종류마다 길이 칸을 이 길이(m)까지 잡는다 (경간표 최대 63~65m)
_EPS = 1e-9


def _settings(dataset):
    return dataset.get_wire_parametric()


def _families(dataset):
    return sorted(str(k) for k in (dataset.dataset.get('span_data') or {}))


def _slots(settings):
    return int(round(SLOT_LENGTH / settings['step'])) + 1


def block(dataset):
    """생성 인덱스 범위 (시작, 끝 다음)"""
    settings = _settings(dataset)
    return settings['index_start'], settings['index_start'] + len(_families(dataset)) * _slots(settings)


def base_length(values, length):
    """경간표에서 length 에 가장 가까운 길이 (늘릴 원본 메시). 표가 비면 None"""
    lengths = [float(k) for k in values]
    if not lengths:
        return None
    return min(lengths, key=lambda k: (abs(k - length), k))


def parametric_index(dataset, key, span):
    """경간표(span_data[key])에 없는 경간의 인덱스: 정수 근처·묶은 길이가 정수면 라이브러리 인덱스, 아니면 생성 인덱스.
    경간표 범위 밖이거나 숫자가 아니면 None"""
    try:
        span = float(span)
    except (TypeError, ValueError):
        return None
    values = (dataset.dataset.get('span_data') or {}).get(key) or {}
    if not values:
        return None
    settings = _settings(dataset)
    lengths = sorted(float(k) for k in values)
    if span < lengths[0] - settings['snap'] - _EPS or span > lengths[-1] + settings['snap'] + _EPS:
        return None
    by_length = {float(k): v for k, v in values.items()}
    nearest = round(span)
    if abs(span - nearest) <= settings['snap'] + _EPS and float(nearest) in by_length:
        return by_length[float(nearest)]
    slot = int(math.floor(span / settings['step'] + 0.5 + _EPS))      # 반올림 (0.45 → 0.5)
    grouped = round(slot * settings['step'], 6)
    if float(grouped).is_integer() and grouped in by_length:
        return by_length[grouped]
    if not lengths[0] <= grouped <= lengths[-1]:
        return None
    family = _families(dataset).index(str(key))
    return settings['index_start'] + family * _slots(settings) + slot


def decode(dataset, index):
    """생성 인덱스 → (종류, 길이 m, 원본 길이 m, 원본 인덱스). 생성 인덱스가 아니면 None"""
    if index is None or isinstance(index, bool):
        return None
    try:
        index = int(index)
    except (TypeError, ValueError):
        return None
    settings = _settings(dataset)
    start, end = block(dataset)
    if not start <= index < end:
        return None
    family, slot = divmod(index - start, _slots(settings))
    key = _families(dataset)[family]
    values = dataset.dataset['span_data'][key]
    length = round(slot * settings['step'], 6)
    base = base_length(values, length)
    if base is None:
        return None
    by_length = {float(k): v for k, v in values.items()}
    return key, length, base, by_length[base]


def _wires(runner):
    for wire_list in (getattr(runner, 'wire_data', None) or {}).values():
        for wd in wire_list or []:
            for wire in wd.wires:
                yield wire


def used(runner):
    """노선에서 쓰는 생성 인덱스 {인덱스: (종류, 길이, 원본 길이, 원본 인덱스)} (인덱스 순)"""
    dataset = runner.dataprocessor
    found = {}
    for wire in _wires(runner):
        if wire.index in found:
            continue
        info = decode(dataset, wire.index)
        if info is not None:
            found[wire.index] = info
    return dict(sorted(found.items()))


def replace(runner, indices, describe=''):
    """생성 인덱스 전선을 원본(반올림 길이) 라이브러리 전선으로 바꾼다. 반환: 바꾼 전선 수"""
    dataset = runner.dataprocessor
    count = 0
    for wire in _wires(runner):
        if wire.index in indices:
            wire.index = decode(dataset, wire.index)[3]
            count += 1
    return count


def limit_parametric_wires(runner):
    """생성 오브젝트 종류 수를 max_objects 이하로 (넘는 것은 반올림 길이 전선 + runner.wire_errors). 반환: 생성 종류 수"""
    if getattr(runner, 'dataprocessor', None) is None or not getattr(runner, 'wire_data', None):
        return 0
    found = used(runner)
    limit = _settings(runner.dataprocessor)['max_objects']
    if len(found) <= limit:
        return len(found)
    over = set(list(found)[limit:])
    n = replace(runner, over)
    errors = getattr(runner, 'wire_errors', None)
    if errors is None:
        runner.wire_errors = errors = []
    errors.append(f'소수 경간 전선 오브젝트 {len(found)}종이 상한 {limit}종(wire.parametric.max_objects)을 넘어 '
                  f'{len(over)}종({n}개 전선)은 반올림 길이 전선으로 바꿨습니다.')
    return limit
