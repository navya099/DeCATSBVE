"""tools.verify 종단(높이) 오차 검사 — python -m pytest tests"""
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tools import headless, verify  # noqa: E402

CASES = os.path.join(ROOT, 'tests', 'regression_cases')
CASE = os.path.join(CASES, 'synthetic_double_rail_150', 'case.json')


def _run(tmp_path):
    cfg = headless.load_config(CASE)
    out = str(tmp_path / 'out')
    headless.run(cfg, out)
    return cfg, out


def _verify(cfg, out):
    return verify.verify(out, cfg.get('alignment') or cfg['coord'], cfg['rail_info'], cfg['sub_rail'])


def test_frame_pitch_adds_relative_rail_slope():
    main = verify.Line([(0, 25 * i) for i in range(3)], 0.0, [10.0, 10.25, 10.5])      # +10‰
    rail = verify.Line([(4, 25 * i) for i in range(3)], 0.0, [10.0, 9.75, 9.5], base=main)  # 상대 -20‰
    assert math.isclose(verify._frame_pitch(main, 10), math.atan(0.01))
    assert math.isclose(verify._frame_pitch(rail, 10), math.atan(0.01) + math.atan(-0.02))
    assert math.isclose(verify._height(rail, 12.5), 9.875)


def test_vertical_errors_within_limit(tmp_path):
    cfg, out = _run(tmp_path)
    result = _verify(cfg, out)
    for track in ('main', 'sub'):
        assert result[track]['wires'] > 0
        assert result[track]['v_max_cm'] < 3.0, result[track]['v_worst']


def test_vertical_error_detected(tmp_path):
    """상선 전선 하나의 상하각을 1° 틀면 종단 오차로 잡힌다 (횡방향은 그대로)"""
    cfg, out = _run(tmp_path)
    path = os.path.join(out, 'wires.json')
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    row = next(w for w in data['sub'] if w['label'] == '전차선' and w['station'] is None and w['next_pos'])
    row['pitch'] += 1.0
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    result = _verify(cfg, out)['sub']
    assert result['v_max_cm'] > 50
    assert result['v_worst'][0]['pos'] == row['pos']
    assert result['max_cm'] < 0.1
