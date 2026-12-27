"""구버전 .dat 의 350급 에어조인트 전주를 지금 방식으로 (core/parts/legacy350.py)"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core.model_rebuilder import rebuild  # noqa: E402
from core.parts.frames import frames  # noqa: E402
from tests.test_cantilever350_poles import run_350  # noqa: E402


def _rebuild(runner):
    with contextlib.redirect_stdout(io.StringIO()):
        rebuild(runner)


def _snapshot(runner):
    return [(p.pos, p.mast and (p.mast.name, p.mast.offset),
             [(b.bracket_name, b.index, b.offset, b.spec, [(f.index, f.offset) for f in b.fittings]) for b in p.brackets],
             [(e.type, e.name, e.index, e.offset, e.rotation, e.spec, e.attach) for e in p.equipments])
            for p in runner.poledata['main']]


def _age(runner):
    """새 배치를 예전 버전이 저장한 꼴로: F형 형식 없음·라이브러리 오브젝트, 한 덩어리 평행틀, 옛 금구 자리"""
    ds, aged = runner.dataprocessor, []
    for pole in runner.poledata['main']:
        if not frames(pole):
            continue
        aged.append(pole)
        keep = [e for e in pole.equipments if not (e.type == '평행틀' and e.spec == '하부')]
        for e in keep:
            if e.type == '평행틀':
                e.spec, e.offset, e.index, e.name = '', (pole.gauge, 0), 587, '평행틀-G3.0-1M'
        pole.equipments = keep
        pair = any(b.role == 'F형브래킷' for b in pole.brackets)
        cw = ds.get_contact_wire_height(pole.structure)
        for b in pole.brackets:
            is_f = b.role == 'F형브래킷'
            if is_f:
                b.spec, b.mesh, b.index, b.offset = '', (), 578, (0, 0)
            for f in b.fittings if pair else []:
                x, y = f.offset
                f.offset = ((1 if x > 0 else -1) * (0.3 if is_f else 0.1), cw + 0.32 if is_f and f.role == '전차선지지금구' else y)
    return aged


def test_aged_route_becomes_new_layout():
    """예전 꼴로 바꾼 노선을 재계산하면 새 배치와 똑같다 (브래킷·평행틀·금구·기둥). 두 번 해도 같다"""
    runner = run_350()
    _rebuild(runner)
    expected = _snapshot(runner)
    assert len(_age(runner)) == 3 and _snapshot(runner) != expected
    _rebuild(runner)
    assert _snapshot(runner) == expected
    _rebuild(runner)
    assert _snapshot(runner) == expected


def test_user_edits_are_kept():
    """옛 기본값과 다른 금구·사용자가 옮긴 평행틀은 그대로"""
    runner = run_350()
    pole = next(p for p in _age(runner) if any(b.role == 'F형브래킷' for b in p.brackets))
    f = next(b for b in pole.brackets if b.role == 'F형브래킷')
    f.fittings[0].offset = (-0.42, 5.5)
    frame = frames(pole)[0]
    frame.attach, frame.offset = '', (pole.gauge, 0.1)
    _rebuild(runner)
    assert f.spec and f.mesh and f.fittings[0].offset == (-0.42, 5.5)
    assert frames(pole) == [frame] and frame.offset == (pole.gauge, 0.1)
