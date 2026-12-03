"""정거장 기둥에 직접 단 브래킷의 가동브래킷용밴드 (코어, GUI 없이 동작)

일반 전주는 기둥(MASTBuilder)이 가동브래킷용밴드 상·하부를 갖지만, 정거장 기둥은 단면(build_portals)으로 따로
출력되어 기둥에 직접 단 브래킷(beam_mount='column')에 밴드가 없었다 (브래킷이 기둥에 떠 보임).
기둥(지지점 x = 선로 x + 건식게이지, 측점)마다 한 벌: 데이터셋 mast.band 가동브래킷용[station.mast.spec(P12)] 의
상부·하부. 높이는 그 기둥 브래킷의 고리를 따른다 (attach — rebuild 가 이어서 core/parts/bands.follow_brackets).
카탈로그에 브래킷이 없으면 mast.band.yoffset — 브래킷을 고른 구조물 표(기둥 거리, column_bracket_structure)의 값
(토공 위 3.5m 기둥은 교량 OPG3.5 브래킷이라 하부 4.9 — 서해선 459m 하부 밴드가 5.1 에 달려 0.2m 어긋남). 터널은 없음.
rebuild 가 부른다. 붙이기 전에 이전 결과(spec=BAND_SPEC)를 지운다.
"""
from enums.component_role import ComponentRole

BAND_SPEC = '정거장기둥밴드'


def band_station_columns(runner):
    """반환: 밴드를 단 기둥 수"""
    from core.equipment.equipment_data import EquipmentDATA
    from core.mast.mast_accessory.accessory_builder import BRACKET_HINGE
    from core.station.crossover_anchor import _x_of
    from core.station.station_processor import column_bracket_structure
    from core.tracks import sort_tracks
    dp = runner.dataprocessor
    size = dp.get_station_settings()['mast']['spec']
    idxlib = getattr(runner, 'idxlib', None)
    done = set()
    count = 0
    for track in sort_tracks(runner.poledata or {}):
        for pole in runner.poledata[track]:
            if any(getattr(e, 'spec', '') == BAND_SPEC for e in pole.equipments):
                pole.equipments = [e for e in pole.equipments if getattr(e, 'spec', '') != BAND_SPEC]
            if getattr(pole, 'support', 'mast') != 'beam' or getattr(pole, 'beam_mount', 'hanger') != 'column':
                continue
            if not pole.brackets or pole.structure == '터널':
                continue
            try:
                key = (pole.pos, round(_x_of(runner, track, pole.pos) + pole.gauge, 1))
                bands = dp.get_mast_band_index(band_type='가동브래킷용', size=size)
                # 밴드 높이는 브래킷과 같은 표에서 — 기둥 브래킷은 기둥 거리로 고른 구조물 브래킷(column_bracket_structure,
                # 예: 토공이라도 3.5m 기둥이면 교량 OPG3.5)이라 그 브래킷의 아래 팔 높이(교량 4.9)에 하부 밴드를 맞춘다
                structure = column_bracket_structure(dp, pole.gauge, pole.structure)
                heights = dp.get_mast_band_offset(band_type='가동브래킷용', current_structure=structure)
            except Exception:  # noqa: BLE001 - 좌표가 없는 선로, 데이터셋에 그 규격 밴드가 없음
                continue
            if key in done or not isinstance(bands, dict):
                continue
            done.add(key)
            rotation = 180 if pole.gauge > 0 else 0
            for where, index in bands.items():
                if index is None or heights.get(where) is None:
                    continue
                pole.equipments.append(EquipmentDATA(
                    name=idxlib.get_name(index) if idxlib is not None else '', index=index,
                    offset=(pole.gauge, heights[where]), rotation=rotation, type='가동브래킷용밴드',
                    role=ComponentRole.BAND_BRACKET, spec=BAND_SPEC, attach=BRACKET_HINGE.get(str(where), '')))
            count += 1
    return count
