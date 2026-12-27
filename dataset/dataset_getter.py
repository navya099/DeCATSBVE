

class DatasetGetter:
    """데이터셋 겟터"""
    # 실행 설정(UI)에서 입력한 복주 쌍 전주 간격. None 이면 데이터셋 값 (runner.apply_dataset_options 가 설정)
    double_pole_spacing_override = None
    double_pole_feeder_override = None   # 'both' | 'front' | None(데이터셋 값)

    def __init__(self, dataset):
        self.dataset = dataset

    def get_prefix(self):
        return self.dataset['design']['prefix']

    def get_design_speed(self):
        return self.dataset['design']['speed']

    def get_airjoint_offset(self, bracket_type):
        """에어조인트구간 전차선 상호이격거리 반환"""
        return self.dataset['airjoint']['offset'][bracket_type]

    def get_airsection_offset(self, bracket_type):
        """에어섹션구간 전차선 상호이격거리 반환"""
        return self.dataset['airsection']['offset'][bracket_type]

    def get_feeder_insulator_idx(self, current_structure):
        """설계속도와 구조물에 따른 피더 애자 인덱스 반환 (JSON 기반)"""
        return self.dataset['feeder'][current_structure]

    def get_spreader_idx(self, current_structure, length: str):
        """평행구간 평행틀 인덱스 반환"""
        spreader_dictionary = self.dataset['spreader']
        spreader_values = spreader_dictionary.get(current_structure, {})
        return spreader_values.get(length, None)

    def get_spreader_parts(self, length: str):
        """상부·하부로 나눈 평행틀 {'upper': 인덱스, 'lower': 인덱스} (데이터셋 spreader_parts.<1m|1.6m>, 350급 —
        각각 계산 상·하부 고리에 놓음, core/parts/cantilever350_poles.place_frames). 없으면 None (한 몸 평행틀 spreader)"""
        value = (self.dataset.get('spreader_parts') or {}).get(length)
        if value is None:
            return None
        if not isinstance(value, dict) or any(
                isinstance(value.get(k), bool) or not isinstance(value.get(k), int) for k in ('upper', 'lower')):
            raise ValueError(f'spreader_parts.{length} 는 {{upper: 인덱스, lower: 인덱스}} 여야 합니다 ({value!r})')
        return {'upper': value['upper'], 'lower': value['lower']}

    def get_airjoint_middle_spreader(self):
        """에어조인트 3호주(중앙주) 평행틀 길이 '1m' / '1.6m' (데이터셋 airjoint.middle_spreader, 기본 '1.6m' —
        350급은 조립도 A04C06 1m)"""
        value = (self.dataset.get('airjoint') or {}).get('middle_spreader', '1.6m')
        if value not in ('1m', '1.6m'):
            raise ValueError(f"airjoint.middle_spreader 는 '1m' 또는 '1.6m' 여야 합니다 ({value!r})")
        return value

    TUNNEL_ANCHOR_DEFAULTS = {'offset': 1.0, 'along': 0, 'hanger': None, 'hanger_rotation': 'mast'}
    TUNNEL_ANCHOR_ROTATIONS = ('mast', 'anchor')

    def get_tunnel_airjoint_anchor(self):
        """터널 에어조인트 1·5호주 인류(장력장치) — core/airjoint/tunnel_anchor.py
        {'offset': 복선 선로중심 ~ 장력장치 거리 m (측면 쪽, 기본 1.0),
        'along': 장력장치를 브래킷 전주 측점에서 에어조인트 바깥쪽으로 옮기는 거리 m (정수 — 무효선 경간표, 단선·복선,
        기본 0 = 전주 측점), 'hanger': 장력장치를 매다는 터널 하수강 인덱스
        (없으면 mast.index.일반개소.터널), 'hanger_rotation': 'mast'(전주 하수강과 같은 방향, 기본) | 'anchor'(장력장치와
        같은 회전 — 전선 방향으로 만든 메시)}. 형식이 틀리면 ValueError"""
        data = (self.dataset.get('airjoint') or {}).get('tunnel_anchor') or {}
        offset = data.get('offset', self.TUNNEL_ANCHOR_DEFAULTS['offset'])
        if isinstance(offset, bool) or not isinstance(offset, (int, float)) or offset <= 0:
            raise ValueError(f'airjoint.tunnel_anchor.offset 는 0보다 큰 수(m)여야 합니다: {offset!r}')
        along = data.get('along', self.TUNNEL_ANCHOR_DEFAULTS['along'])
        if isinstance(along, bool) or not isinstance(along, int) or along < 0:
            raise ValueError(f'airjoint.tunnel_anchor.along 은 0 이상의 정수(m)여야 합니다 (무효선 경간표가 정수 경간): '
                             f'{along!r}')
        hanger = data.get('hanger')
        if hanger is None:
            hanger = ((self.dataset.get('mast') or {}).get('index') or {}).get('일반개소', {}).get('터널')
        if hanger is not None and (isinstance(hanger, bool) or not isinstance(hanger, int)):
            raise ValueError(f'airjoint.tunnel_anchor.hanger 는 정수 인덱스여야 합니다: {hanger!r}')
        rotation = data.get('hanger_rotation', self.TUNNEL_ANCHOR_DEFAULTS['hanger_rotation'])
        if rotation not in self.TUNNEL_ANCHOR_ROTATIONS:
            raise ValueError(f"airjoint.tunnel_anchor.hanger_rotation 은 'mast' 또는 'anchor' 여야 합니다: {rotation!r}")
        return {'offset': float(offset), 'along': along, 'hanger': hanger, 'hanger_rotation': rotation}

    def get_bracket_codes(self, bracket_type: str, current_structure: str, base_type: str | None = None):
        """
        브래킷 타입과 구조물에 따른 인덱스 반환
        - bracket_type: '일반개소', '에어조인트', 'F브래킷' 등
        - current_structure: '토공', '교량', '터널'
        - base_type: 'I' 또는 'O' (일반개소처럼 방향 구분이 필요한 경우만 사용)
        """
        path = ['bracket', 'index', bracket_type, current_structure] + ([base_type] if base_type else [])
        return self._lookup(path, f"지원하지 않는 브래킷 타입/구조물/방향입니다: {bracket_type}, {current_structure}, {base_type}")

    def _lookup(self, path, message):
        """dataset 중첩 키 조회. 실패 시 어느 단계의 키가 없는지, 그 위치의 실제 키, 데이터셋 파일을 알려준다."""
        node = self.dataset
        for depth, key in enumerate(path):
            if not isinstance(node, dict) or key not in node:
                where = '.'.join(str(k) for k in path[:depth]) or '(최상위)'
                available = list(node.keys()) if isinstance(node, dict) else type(node).__name__
                source = self.dataset.get('_source', '알 수 없음') if isinstance(self.dataset, dict) else '알 수 없음'
                raise ValueError(f"{message} — '{where}' 아래에 키 {key!r} 없음 "
                                 f"(있는 키: {available}, 데이터셋 파일: {source})")
            node = node[key]
        return node


    def get_fittings(self):
        """에어조인트 금구류 데이터를 가져옴"""
        return self.get_contact_wire_fitting(), self.get_messenger_wire_fittings(), self.get_steady_arm_fittings()

    def get_contact_wire_fitting(self):
        """전차선지지금구 무효인상용"""
        fitting_data = self.get_bracket_fitting_data()
        return fitting_data['전차선지지금구']['무효인상용']

    def get_messenger_wire_fittings(self):
        """조가선지지금구"""
        fitting_data = self.get_bracket_fitting_data()
        return fitting_data['조가선지지금구']

    def get_steady_arm_fittings(self):
        """곡선당김금구"""
        fitting_data = self.get_bracket_fitting_data()
        return fitting_data['곡선당김금구']

    def get_bracket_fitting_data(self):
        """브래킷 금구류 데이터를 반환 (JSON 기반)"""
        return self.dataset['bracket']['fitting']

    def get_mast_index(self, current_structure, section):
        """설계속도와 구조물에 따른 전주 인덱스와 이름 반환 (JSON 기반)"""
        if section is None:
            return self.dataset['mast']['index']['일반개소'][current_structure]
        else:
            return self.dataset['mast']['index']['평행개소'][current_structure]

    def get_pole_gauge(self, current_structure):
        """건식게이지 """
        return self.dataset['mast']['gauge'][current_structure]

    def get_airjoint_bracket_data(self):
        """에어조인트 브래킷 데이터를 반환 (JSON 기반)"""
        return self.dataset['bracket']['index']['에어조인트']

    def get_F_bracket_data(self):
        """F브래킷 데이터를 반환 (JSON 기반)"""
        return self.dataset['bracket']['index']['F브래킷']

    def get_contact_wire_span(self, currentspan, current_structure):
        """전차선 경간에 따른 인덱스 반환"""
        if current_structure in ['토공', '교량']:
            return self._get_span(currentspan, '토공전차선')
        else:
            return self._get_span(currentspan, '터널전차선')

    def get_feeder_span(self, currentspan):
        """SPAN에 해당하는 급전선 인덱스"""
        return self._get_span(currentspan, '급전선')

    def get_protection_wire_span(self, currentspan):
        """SPAN에 해당하는 보호선 인덱스"""
        return self._get_span(currentspan, '보호선')

    def get_inactive_cw_span(self, currentspan):
        """SPAN에 해당하는 무효전차선 인덱스"""
        return self._get_span(currentspan, '무효용전차선')

    def get_inactive_mw_span(self, currentspan):
        """SPAN에 해당하는 무효조가선 인덱스"""
        return self._get_span(currentspan, '무효용조가선')

    def _get_span(self, currentspan, key):
        """공통 스판 조회 메서드. 경간표(1m 단위)에 있는 길이는 그 인덱스, 정수에서 wire.parametric.snap 이내면
        가까운 정수 길이 인덱스, 그 밖의 소수 경간은 파라메트릭 전선 인덱스 (core/wire/parametric_wire.py —
        같은 종류의 가까운 정수 길이 메시를 선로방향으로 늘려 저장할 때 만든다). 경간표 범위 밖이면 ValueError"""
        span_data = self.dataset['span_data']
        values = span_data[key]
        if currentspan in values:
            return values[currentspan]
        from core.wire.parametric_wire import parametric_index
        index = parametric_index(self, key, currentspan)
        if index is None:
            raise ValueError(f"유효하지 않은 경간 값: {currentspan}")
        return index

    WIRE_PARAMETRIC_DEFAULTS = {'index_start': 5000, 'object_dir': 'DeCATSBVE\\전선', 'snap': 0.05, 'step': 0.1,
                                'max_objects': 1000}

    def get_wire_parametric(self):
        """소수 경간 파라메트릭 전선 설정 (데이터셋 wire.parametric, 없는 키는 기본값). 형식이 틀리면 ValueError.
        index_start: 생성 인덱스 시작 (전선 종류 × 길이 칸으로 고정 배정 — core/wire/parametric_wire.py),
        object_dir: Object 폴더 기준 메시 폴더, snap: 정수 길이에서 이 거리(m) 이내면 라이브러리 전선 그대로,
        step: 길이 묶음 단위(m), max_objects: 생성 오브젝트 수 상한 (넘는 경간은 반올림 길이 전선 + 오류)"""
        base = self.WIRE_PARAMETRIC_DEFAULTS
        data = (self.dataset.get('wire') or {}).get('parametric') or {}
        value = {**base, **{k: v for k, v in data.items() if k in base}}
        for name in ('index_start', 'max_objects'):
            v = value[name]
            if isinstance(v, bool) or not isinstance(v, int) or v < (0 if name == 'index_start' else 1):
                raise ValueError(f'wire.parametric.{name} 는 {"0" if name == "index_start" else "1"} 이상의 정수여야 합니다 ({v!r})')
        if not isinstance(value['object_dir'], str) or not value['object_dir'].strip():
            raise ValueError('wire.parametric.object_dir 는 폴더 이름(문자)이어야 합니다')
        for name, low, high in (('snap', 0.0, 0.5), ('step', 0.0, 1.0)):
            v = value[name]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high or (name == 'step' and v == 0):
                raise ValueError(f'wire.parametric.{name} 는 {low}~{high} 사이 숫자여야 합니다 ({v!r})')
        return {k: (float(value[k]) if k in ('snap', 'step') else value[k]) for k in base}

    def get_af_offset(self, current_structure):
        """구조물에 해당하는 급전선 오프셋 {'x', 'y'} — 급전선설비 af 포트(core/parts/feeders.py)가 없을 때만 쓰는 대체값.
        데이터셋에 없으면 None (포트 조립 4단계: 카탈로그에 있는 설비만 쓰는 데이터셋은 이 표를 빼도 됨)"""
        return ((self.dataset.get('wire') or {}).get('offset') or {}).get('AF', {}).get(current_structure)

    FPW_MOUNTS = ('A', 'B')

    def get_fpw_mount(self):
        """보호선 지지 방식: 'A' = 가동브래킷용 하부 밴드에 같이 걸림 (표준, 밴드 fpw 포트를 따름),
        'B' = 별도 독립 밴드 (지금은 데이터셋 wire.offset.FPW 값). 없으면 'A'"""
        value = str((self.dataset.get('wire') or {}).get('fpw_mount', 'A')).upper()
        if value not in self.FPW_MOUNTS:
            raise ValueError(f"wire.fpw_mount 는 {'/'.join(self.FPW_MOUNTS)} 중 하나: {value}")
        return value

    FPW_BAND_DEFAULTS = {'P10': 1113, 'P12': 1114}   # 비절연보호선용밴드1호 (통합 인덱스 2026-12 추가)

    def get_fpw_band_index(self, size):
        """보호선 타입 B 독립 밴드 인덱스 (mast.band.index.보호선용, 없으면 기본값). 그 기둥 규격이 없으면 None (350급 H형주)"""
        table = ((self.dataset.get('mast') or {}).get('band') or {}).get('index') or {}
        value = table.get('보호선용')
        return (self.FPW_BAND_DEFAULTS if value is None else value or {}).get(size)

    def get_fpw_offset(self, current_structure):
        """구조물에 해당하는 보호선 오프셋"""
        fpw_offset_values = self.dataset['wire']['offset']['FPW']
        return fpw_offset_values.get(current_structure, (0, 0))

    def get_contact_wire_and_massanger_wire_info(self, current_structure):
        """전차선 가고와 높이정보 반환 (JSON 기반)"""
        return self.get_system_height(current_structure), self.get_contact_wire_height(current_structure)

    def get_contact_wire_height(self, current_structure):
        """전차선 높이 반환"""
        return self.dataset['wire']['offset']['CW'][current_structure]

    def get_system_height(self, current_structure):
        """가고 정보 반환"""
        return self.dataset['wire']['system_height'][current_structure]

    def get_airjoint_f_bracket_height(self):
        """에어조인트구간 f브래킷 인상높이 반환"""
        return self.dataset['airjoint']['bracket_height']

    # 설비 오브젝트 인덱스 (데이터셋 equipment). 없으면 이전 코드에 고정돼 있던 값 (구버전 커스텀 데이터셋 호환)
    EQUIPMENT_DEFAULTS = {'장력장치': 1247, '지선': 674, '인류장치': 682, '장간애자': 678,
                          '흐름방지장치': 679, '봉강지선': 674}

    # 지선 끝 기초 (core/parts/guy_foundation.py): 구조물별 기초 인덱스 (없으면 mast.foundation 의 그 구조물 기초),
    # 전주 ~ 기초 원점 선로 방향 거리 (숫자 하나 또는 구조물별 — 교량기초는 봉강이 RL 에 닿는 6.9, 지선기초_토공은 봉강 끝 7.274).
    # 기본값은 교량만 — 구버전 데이터셋의 지선(674 봉강지선)은 토공 앵커 블록을 품고 있다
    GUY_DEFAULTS = {'structures': ['교량'], 'foundation_distance': 6.9}

    def get_guy_foundation(self):
        """{'structures': [구조물], 'foundation': {구조물: 인덱스|None}, 'distance': {구조물: m}}. 형식이 틀리면 ValueError"""
        data = self.dataset.get('guy') or {}
        structures = list(data.get('structures', self.GUY_DEFAULTS['structures']))
        bases = (self.dataset.get('mast') or {}).get('foundation') or {}
        table = data.get('foundation') or {}
        raw = data.get('foundation_distance', self.GUY_DEFAULTS['foundation_distance'])
        foundation, distance = {}, {}
        for s in structures:
            index = table.get(s, bases.get(s))
            if index is not None and not isinstance(index, int):
                raise ValueError(f'guy.foundation.{s} 는 정수 인덱스여야 합니다: {index!r}')
            foundation[s] = index
            value = raw.get(s, self.GUY_DEFAULTS['foundation_distance']) if isinstance(raw, dict) else raw
            distance[s] = float(value)
            if distance[s] <= 0:
                raise ValueError(f'guy.foundation_distance.{s} 는 0보다 커야 합니다: {value}')
        return {'structures': structures, 'foundation': foundation, 'distance': distance}

    TUNNEL_POLES_DEFAULTS = {'portal_distance': 5.0, 'stagger': {}, 'shared_hanger': False}

    def get_tunnel_poles(self):
        """터널 전주 배치: {'portal_distance': 갱구에서 안쪽 고정 전주 거리(m), 'stagger': {트랙: 오프셋 m}}

        stagger: 복선 터널 안(두 고정 전주 사이) 전주를 트랙별로 옮기는 거리 — 350급 본선 -5·상선 +5 (하선·상선 브래킷
        엇갈림). 없으면 엇갈림 없음.
        shared_hanger: 복선 터널 일반개소를 선로 사이 가운데 하수강 하나에 (150·250급 true — 편위는 그대로, 곡선당김금구
        훅이 브래킷 파이프 범위 안일 때만, core/pole/tunnel_shared_hanger.py). 없으면 false = 선로마다 하수강.
        형식이 틀리면 ValueError"""
        data = self.dataset.get('tunnel_poles') or {}
        distance = data.get('portal_distance', self.TUNNEL_POLES_DEFAULTS['portal_distance'])
        if not isinstance(distance, (int, float)) or distance < 0:
            raise ValueError(f'tunnel_poles.portal_distance 는 0 이상의 수여야 합니다: {distance!r}')
        stagger = data.get('stagger') or {}
        if not isinstance(stagger, dict):
            raise ValueError(f'tunnel_poles.stagger 는 {{트랙: 오프셋}} 이어야 합니다: {stagger!r}')
        for track, value in stagger.items():
            if not isinstance(value, int) or isinstance(value, bool):
                raise ValueError(f'tunnel_poles.stagger.{track} 는 정수(m)여야 합니다 (경간표가 정수 경간): {value!r}')
            if abs(value) > distance:
                raise ValueError(f'tunnel_poles.stagger.{track} 는 portal_distance({distance}) 이하여야 합니다 '
                                 f'(고정 전주가 터널 밖으로 나감): {value}')
        shared = data.get('shared_hanger', False)
        if not isinstance(shared, bool):
            raise ValueError(f'tunnel_poles.shared_hanger 는 true/false 여야 합니다: {shared!r}')
        return {'portal_distance': float(distance), 'stagger': dict(stagger), 'shared_hanger': shared}

    def get_equipment_index(self, name):
        """설비 오브젝트 인덱스: 장력장치·지선·인류장치·장간애자·흐름방지장치·봉강지선"""
        table = {**self.EQUIPMENT_DEFAULTS, **(self.dataset.get('equipment') or {})}
        if name not in table:
            raise ValueError(f"데이터셋 equipment 에 '{name}' 인덱스가 없습니다.")
        return table[name]

    DOUBLE_POLE_DEFAULTS = {'spacing': 1.0, 'feeder': 'both'}
    DOUBLE_POLE_FEEDER = ('both', 'front')

    def get_double_pole_settings(self):
        """복주 에어조인트 설정 {'spacing': 쌍 전주 선로방향 간격(m), 'feeder': 'both'(두 전주) | 'front'(앞 전주만)}.
        데이터셋에 없으면 기본값 (구버전 커스텀 데이터셋 호환). 간격·급전선설비는 실행 설정 입력값이 있으면 그 값"""
        value = {**self.DOUBLE_POLE_DEFAULTS, **(self.dataset.get('airjoint', {}).get('double_pole') or {})}
        if self.double_pole_spacing_override is not None:
            value['spacing'] = self.double_pole_spacing_override
        if self.double_pole_feeder_override is not None:
            value['feeder'] = self.double_pole_feeder_override
        spacing = float(value['spacing'])
        if spacing <= 0:
            raise ValueError(f'airjoint.double_pole.spacing 은 0보다 커야 합니다: {spacing}')
        if value['feeder'] not in self.DOUBLE_POLE_FEEDER:
            raise ValueError(f"airjoint.double_pole.feeder 는 {'/'.join(self.DOUBLE_POLE_FEEDER)} 중 하나: "
                             f"{value['feeder']}")
        return {'spacing': spacing, 'feeder': value['feeder']}

    # 정거장구간 (빔) 표준값 — 구버전 커스텀 데이터셋에는 없으므로 기본값. 실행 설정(UI) 입력이 있으면 그 값
    STATION_DEFAULTS = {
        'gauge': 3.5,                                   # 최외곽 선로 → 기둥 건식게이지 (m)
        'mast': {'type': '강관주', 'spec': 'P12', 'length': 9.0},
        'middle_pole_min_spacing': 6.0,                 # 이웃 선로 간격이 이 값 이상이면 그 사이에 중간 기둥
        # 빔 길이 상한 표 (짧은 것부터). 하수강 설치 시 상한(max_length_with_hanger)이 있으면 그 값
        'beam': [
            {'type': '트러스빔', 'max_length': 22.0, 'max_length_with_hanger': 18.0},
            {'type': '트러스라멘빔', 'max_length': 38.0},
        ],
        # 빔에 다는 선로별 지지: 하수강 + 가동브래킷 (선로 중심 → 하수강 거리)
        'bracket_gauge': 2.1,
        'bracket': {'I': 1250, 'O': 1251},              # G2.1-I / G2.1-O (일반철도)
        # 하수강 (빔 형식별, 원점 중심 모델 — 선로 중심에서 bracket_gauge 만큼 띄워 놓는다)
        'hanger': {'트러스빔': 1318, '트러스라멘빔': 748, '강관빔': 1318},   # H하수강 / H하수강-트러스라멘빔용
        # 하수강을 놓는 높이 y(m, 빔 형식별, 없으면 0). H하수강은 모델이 높이 4.89~7.99m 로 그려져 0,
        # H하수강-트러스라멘빔용은 0~3.5m 로 그려져 위끝을 트러스라멘빔 윗면(7.315 + 1.0)에 맞춘 4.815
        'hanger_y': {'트러스라멘빔': 4.815},
        # 하수강에 같은 방향 브래킷 둘(분기 목 두 번째 브래킷 등)을 나눠 다는 평행틀 (일반철도용_평행틀-G2.1)
        'hanger_spreader': {'1m': 537, '1.6m': 538},
        # 승강장 (form_info — 홈겸용주 판정): edge 선로 중심 → 승강장 끝 (m), side_width 상대식(L/R) 승강장 폭 (m)
        'platform': {'edge': 1.7, 'side_width': 6.0},
        # 빔 계열: 'truss'(트러스빔·트러스라멘빔, 위 beam 표) / 'pipe'(강관빔, 아래 pipe_beam 표) /
        # 'portal'(350급 고속철도 문형 조립 빔, 아래 portal_beam 표 — core/station/portal_beam.py)
        'beam_family': 'truss',
        # 문형 조립 빔 (KRS PW 1803 Portal Beam/HSL): 기둥 간 거리(SPAN) 범위별 형식. 빔 길이 L = first_length +
        # step × k (k = SPAN 이 first_span 을 넘는 step 수, 부도 1·6 표), 표시 marks[k].
        # 단면: 네 모서리 ㄱ형강 angle [다리, 두께], 현재 사이 폭 width, 높이 끝 depth_end → 가운데 depth_mid
        # (끝 end 구간 그대로, taper 구간에서 깊어짐 — 아랫면만 내려가고 윗면은 수평), 수직재·횡재 간격 panel.
        # bottom: 빔 가운데 아랫면 높이 (레일면 기준, 호남고속 역구내 표준장주도: 조가선 6.5 + 1.02)
        # column: 정거장 기둥 (사용자 결정 2026-12: 두 형식 모두 350급 파라메트릭 H형강주 — 장주도대로. 사양서의
        # ㄷ조립철주 500 은 상세 치수가 없음). types[].column = mast.parametric.sections 의 단면 이름.
        # 호남고속 역구내 표준장주도: 기둥 상단 RL + 8.68, 길이 11.9 → 밑동 foot RL − 3.22, 지면(기초 상단) ground RL − 0.82.
        # 길이 = mast.length.<structure> 길이표에서 밑동 + 길이 ≥ 빔 윗면 + head 인 가장 짧은 것 (8.17 + 0.5 → G 11.9)
        'portal_beam': {
            'bottom': 7.52,
            'color': [170, 170, 170],
            'column': {'foot': -3.22, 'head': 0.5, 'ground': -0.82, 'structure': '토공'},
            # 정거장 가동브래킷 상부 고리 높이 (레일면 기준, 기둥·하수강 같음 — 사용자 결정, 장주도 7.28). 하부 고리는
            # 350급 계산 그대로 (전차선 + m, A04B01)
            'hinge_upper': 7.28,
            # 정거장 상부 고리 허용 하한 (사용자 결정: 정거장구간은 역구간 장주도 규칙 — 일반 구간의 조가선 + upper_clearance
            # 대신 이 값까지 허용). 필요 높이 = min(조가선 + upper_clearance, min_upper)
            'min_upper': 7.28,
            # 하수강 (KRS PW 1806 부도 5 하수강 A12D01: 사각파이프 100×100×6, 표시별 길이). 위끝 = 빔 윗면 (빔 현재 사이를
            # 지나 윗면 지지금구에 — 장주도), 길이 = 아래끝이 하부 밴드(하부 고리 − f) − gap 이하가 되는 가장 짧은 것
            'hanger': {'part': 'A12D01', 'size': 0.1, 'wall': 0.006, 'gap': 0.05,
                       'lengths': {'101': 2.8, '102': 2.95, '103': 3.25, '104': 3.55, '105': 3.85, '106': 4.15,
                                   '107': 4.45}},
            # 급전선 전주대용물 (호남고속 고정용 — 추진계획 37쪽 '빔폭에 따라 급전선 높이를 일정하게 유지하는 고정 길이 하수강',
            # 기둥 = 고정 하수강 A04D49 사각파이프 125×125×6, KRS PW 1806 부도 3). 장주도에서 잰 값: 선로 중심 → 기둥
            # offset 0.39 (원래 전주 쪽), 빔 아랫면 → 팔 윗면 rise 2.55 (빔 윗면 → 팔 1.858), 기둥 아래끝 = 빔 아랫면 − below,
            # 팔 arm 1.213 (기둥 중심 → 현수점, 바깥쪽), 팔 단면 arm_size, 팔 → 급전선 drop 0.76 (현수애자 + 클램프)
            'feeder': {'part': 'A04D49', 'size': 0.125, 'wall': 0.006, 'offset': 0.39, 'rise': 2.55, 'below': 0.14,
                       'arm': 1.213, 'arm_size': 0.08, 'drop': 0.76},
            'types': [
                {'type': '포탈빔-A10D04', 'min_span': 10.8, 'max_span': 19.8, 'first_span': 11.55,
                 'first_length': 12.5, 'step': 0.75, 'marks': [114] + list(range(101, 112)),
                 'angle': [0.1, 0.01], 'width': 0.305, 'depth_end': 0.3, 'depth_mid': 0.55, 'end': 1.05,
                 'taper': 2.15, 'panel': 0.75, 'column': 'H형주-300X305'},
                {'type': '포탈빔-A10D03', 'min_span': 19.8, 'max_span': 30.3, 'first_span': 20.55,
                 'first_length': 21.5, 'step': 0.75, 'marks': list(range(101, 115)),
                 'angle': [0.13, 0.012], 'width': 0.505, 'depth_end': 0.44, 'depth_mid': 0.65, 'end': 1.065,
                 'taper': 2.125, 'panel': 0.75, 'column': 'H형주-300X305'},
            ],
        },
        # 강관빔 (원도 KR DR E-03090-06 빔 종별): 길이 상한 → 강관 지름, 단수(1단/2단), 2단 강관 중심 간격(=클램프 높이)
        'pipe_beam': [
            {'max_length': 14.0, 'diameter': 0.2674, 'tiers': 1},
            {'max_length': 18.0, 'diameter': 0.3185, 'tiers': 1},
            {'max_length': 22.0, 'diameter': 0.3556, 'tiers': 1},
            {'max_length': 26.0, 'diameter': 0.3185, 'tiers': 2, 'tier_spacing': 0.87},
            {'max_length': 30.0, 'diameter': 0.3185, 'tiers': 2, 'tier_spacing': 0.87},
            {'max_length': 34.0, 'diameter': 0.3556, 'tiers': 2, 'tier_spacing': 1.07},
        ],
        # 길이별로 만드는 기둥·빔 오브젝트: 인덱스 시작 번호, BVE Object 폴더 기준 경로
        'custom_index_start': 3000,
        'custom_object_dir': 'DeCATSBVE\\정거장',
        # 강관주 규격 → 지름 (m, KS 강관 바깥지름). 길이별 강관주 메시 생성에 사용
        'pipe_diameter': {'P10': 0.2674, 'P12': 0.3185, 'P14': 0.3556, 'P16': 0.4064, 'P18': 0.4572, 'P20': 0.508},
        # 브래킷 설치 규칙 기본값 (정거장 편집기에서 범위마다 바꿈, core/station/bracket_rules.py)
        # 짝짓기: 'nearest'(선로간격이 가까운 쌍부터) / 'left'(왼쪽부터 둘씩)
        'bracket_pairing': 'outer',
        # 짝이 남는 선로: 'hanger'(자기 하수강) / 'column'(기둥 옆 선로는 기둥에 직접)
        'single_track_support': 'hanger',
        # 정거장 자동 판정: 이어진 빔 측점이 이 개수 미만이면 짧은 측선 토막으로 보고 정거장으로 잡지 않음
        # (건넘선은 따로 판정해 정거장에 넣는다 — station.crossover)
        'auto_min_positions': 3,
        # 건넘선 (core/station/crossover.py): 정거장 구내로 보고 한가운데에 빔, 건넘선 선로는 현수애자 + 조가선지지금구.
        # max_length: 이보다 짧게 그려지고 두 선로를 잇는 레일을 건넘선으로, match_tolerance: 끝점이 선로 위인지(m),
        # join_distance: 정거장 범위·다른 건넘선과 이 거리(m) 안이면 같은 정거장으로,
        # insulator: 빔 아래 현수애자(T-s), fitting: 조가선지지금구 (None 이면 bracket.fitting 조가선지지금구 일반용)
        # anchor_spans: 건넘선 전차선 인류 (KR DR E-03190-02 평면교차) — 분기주축전주(D)에서 분기기 앞쪽(모선 쪽)으로
        # 이 경간 수만큼 모선을 따라 연장해 마지막 전주(A)에 인류. C(편위 0)·B(무효선, 에어조인트 F형 편위·높이)·A(장력장치·지선).
        # 0 이면 인류 없이 건넘선 레일 끝에서 끝냄
        'crossover': {'max_length': 400.0, 'match_tolerance': 0.6, 'join_distance': 100.0,
                      'insulator': 677, 'fitting': None, 'anchor_spans': 3},
        # 정거장 자동 판정: 조건이 안 되는 전주가 이 개수 이하로 끼어 있으면 앞뒤를 한 정거장으로
        'auto_merge_gap': 1,
        # 정거장 단면에 넣는 선로: 본선에서 이웃 선로 간격이 이 거리(m) 이하로 이어지는 선로만
        # (rail_info 의 멀리 떨어진 다른 노선 레일 제외. 섬식 승강장 사이 선로간격도 들어가게)
        'max_track_gap': 15.0,
        # 분기주축(이론교점) 전주끼리 이보다(m) 가까우면 한 빔을 같이 씀 (core/station/turnout.py)
        'turnout_min_spacing': 10.0,
        # 이 거리(m) 안에 붙은 레일은 한 선로 (분기 목) — 단면·짝짓기에서 빼고, 이웃 선로 지지점(하수강·기둥)에
        # 두 번째 브래킷을 단다 (KR DR E-03190-02 평면교차: 두 전차선 편위는 두 궤도 중심 사이)
        'same_track_gap': 2.5,
        # 선로 높이 허용차(m): 본선과 이 안에서 같은 높이로 이어지는 레일만 선로 (사면·지형을 레일로 그린 노선 —
        # core/station/portal.track_blocks)
        'track_height_tolerance': 0.3,
        # 정거장 안 에어조인트 (사용자 결정 2026-12 — 호남고속 익산 병행 구간처럼 빔 구간 안에서 에어조인트):
        # True = 빔 지지 에어조인트로 그 자리에 둔다 (분기주축 재배치·건넘선과 겹치는 것만 밖으로),
        # False = 예전처럼 모두 정거장 밖으로 옮김 (core/station/section_relocate.py). 에어섹션은 늘 밖으로
        'airjoint_in_station': True,
        # 빔은 분기구간에만 (사용자 결정 2026-12 — 고속선 정거장은 승강장 구간에 빔 없이 선로마다 개별 전주):
        # True = 분기·건넘선에서 갈라진 선로가 본선과 평행해진 측점은 빔 없이 본선·상선은 원래 전주, 다른 선로는 본선
        # 전주와 엇갈린 측점(경간 가운데)에 개별 전주 (core/station/mast_zone.py). 정거장마다 바꿀 수 있음
        'beams_at_turnouts_only': False,
        # 급전선(AF)·보호선(FPW) — 참고도면 KR DR E-03080 "B" 절연보호방식: 빔 위 전주대용물에 AF, 바깥 기둥에 FPW.
        # mode 'single': 본선·상선 빔 지지점마다 원래 전주 쪽(선로 중심 ± offset)에 전주대용물-1선용 (frame)
        #      'double': 본선·상선이 같은 빔에 있으면 두 선로 가운데에 전주대용물-2선용 하나 (frame_double),
        #                AF 는 그 가운데 ± af_spacing/2 (본선·상선 순서는 위치대로). 다른 빔이면 1선용
        # 전주대용물 오브젝트는 바닥이 frame_base(트러스빔 윗면 7.96) — 다른 빔은 빔 윗면과의 차이만큼 올리고 내림.
        # af_height(_double) = 전주대용물 현수점(AF) 높이 (assets/preview 오브젝트: 1선용 8.76, 2선용 8.83)
        'feeder': {
            'mode': 'single',
            'frame': {'트러스빔': 1119, '트러스라멘빔': 1119, '강관빔': 1123},   # 전주대용물-1선용 / 강관빔-1선용
            'frame_double': {'트러스빔': 1120, '트러스라멘빔': 1120, '강관빔': 1124},   # 2선용 / 강관빔-2선용
            'offset': 1.0,
            'frame_base': 7.96,
            'af_height': 8.76,
            'af_height_double': 8.83,
            'af_spacing': 1.2,
        },
    }
    station_overrides = None   # {'gauge': .., 'mast': {...}, 'middle_pole_min_spacing': ..} 실행 설정 입력

    @staticmethod
    def _flag(value, key):
        """참/거짓 설정값 (JSON true/false, 문자열 'true'/'false'·'1'/'0' 도 허용)"""
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in ('true', '1', 'yes', 'on'):
            return True
        if text in ('false', '0', 'no', 'off', ''):
            return False
        raise ValueError(f'{key} 는 true/false 여야 합니다: {value!r}')

    def _portal_beam(self, data):
        """station.portal_beam (없는 키는 기본값). 형식이 틀리면 ValueError"""
        base = self.STATION_DEFAULTS['portal_beam']
        data = data or {}
        where = 'station.portal_beam'

        def positive(v, what):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
                raise ValueError(f'{where}.{what} 는 0 보다 큰 숫자여야 합니다 ({v!r})')
            return float(v)
        color = data.get('color', base['color'])
        if not isinstance(color, list) or len(color) != 3 or any(
                isinstance(c, bool) or not isinstance(c, int) or not 0 <= c <= 255 for c in color):
            raise ValueError(f'{where}.color 는 [R, G, B] (0~255) 여야 합니다 ({color!r})')
        column = {**base['column'], **(data.get('column') or {})}
        for key in ('foot', 'head', 'ground'):
            if isinstance(column[key], bool) or not isinstance(column[key], (int, float)):
                raise ValueError(f'{where}.column.{key} 는 숫자여야 합니다 ({column[key]!r})')
        if not column['foot'] < column['ground'] or column['head'] < 0:
            raise ValueError(f'{where}.column: 밑동 foot < 지면 ground, head ≥ 0 이어야 합니다')
        table = self.get_mast_lengths(column['structure'])
        if table is None:
            raise ValueError(f"{where}.column.structure: mast.length 에 {column['structure']!r} 길이표가 없습니다")
        mast = self.get_mast_parametric()
        column = {'foot': float(column['foot']), 'head': float(column['head']), 'ground': float(column['ground']),
                  'structure': column['structure'], 'lengths': sorted(set(table['lengths'].values())),
                  'sections': {}, 'color': mast['color'], 'concrete': mast['concrete'],
                  'foundation': mast['foundation'].get(column['structure']), 'fpw_clamp': mast['fpw_clamp']}
        types, previous = [], 0.0
        for row in data.get('types') or base['types']:
            name = row.get('type') if isinstance(row, dict) else None
            if not name:
                raise ValueError(f'{where}.types 항목에 type 이 없습니다 ({row!r})')
            section = row.get('column', base['types'][0]['column'])
            if section not in mast['sections']:
                raise ValueError(f'{where}.{name}.column: 단면 {section!r} 이 mast.parametric.sections 에 없습니다')
            column['sections'][section] = mast['sections'][section]
            out = {'type': str(name), 'column': section}
            for key in ('min_span', 'max_span', 'first_span', 'first_length', 'step', 'width', 'depth_end',
                        'depth_mid', 'end', 'taper', 'panel'):
                out[key] = positive(row.get(key), f'{name}.{key}')
            angle = row.get('angle')
            if not isinstance(angle, list) or len(angle) != 2:
                raise ValueError(f'{where}.{name}.angle 는 [다리, 두께] 여야 합니다 ({angle!r})')
            out['angle'] = [positive(v, f'{name}.angle') for v in angle]
            marks = row.get('marks')
            count = round((out['max_span'] - out['first_span']) / out['step']) + 1
            if not isinstance(marks, list) or len(marks) != count:
                raise ValueError(f'{where}.{name}.marks 는 SPAN 범위 수({count})만큼의 표시 목록이어야 합니다')
            out['marks'] = list(marks)
            if not out['min_span'] < out['first_span'] <= out['max_span'] or out['min_span'] < previous - 1e-9:
                raise ValueError(f'{where}.{name}: min_span < first_span ≤ max_span, 형식은 SPAN 이 커지는 순서여야 합니다')
            if out['depth_mid'] < out['depth_end'] or out['angle'][1] >= out['angle'][0]:
                raise ValueError(f'{where}.{name}: 가운데 높이 ≥ 끝 높이, ㄱ형강 두께 < 다리여야 합니다')
            types.append(out)
            previous = out['max_span']
        hanger = {**base['hanger'], **(data.get('hanger') or {})}
        lengths = hanger['lengths']
        if not isinstance(lengths, dict) or not lengths:
            raise ValueError(f'{where}.hanger.lengths 는 {{표시: 길이}} 여야 합니다')
        hanger = {'part': str(hanger['part']), 'size': positive(hanger['size'], 'hanger.size'),
                  'wall': positive(hanger['wall'], 'hanger.wall'),
                  'gap': float(hanger['gap']) if hanger['gap'] == 0 else positive(hanger['gap'], 'hanger.gap'),
                  'lengths': {str(k): positive(v, f'hanger.lengths.{k}') for k, v in lengths.items()}}
        if 2 * hanger['wall'] >= hanger['size']:
            raise ValueError(f'{where}.hanger: 두께가 단면보다 큽니다')
        feeder = {**base['feeder'], **(data.get('feeder') or {})}
        feeder = {'part': str(feeder['part']),
                  **{k: positive(feeder[k], f'feeder.{k}') for k in base['feeder'] if k != 'part'}}
        if 2 * feeder['wall'] >= feeder['size'] or feeder['drop'] >= feeder['rise'] + feeder['below']:
            raise ValueError(f'{where}.feeder: 두께 < 단면, 급전선 drop 이 기둥 길이보다 짧아야 합니다')
        return {'bottom': positive(data.get('bottom', base['bottom']), 'bottom'), 'color': list(color),
                'column': column, 'feeder': feeder, 'hinge_upper': positive(data.get('hinge_upper', base['hinge_upper']), 'hinge_upper'),
                'min_upper': positive(data.get('min_upper', base['min_upper']), 'min_upper'),
                'hanger': hanger, 'types': types}

    def get_station_settings(self):
        """정거장구간 설정 (데이터셋 station + 기본값 + 실행 설정 입력). 형식이 틀리면 ValueError"""
        base = self.STATION_DEFAULTS
        data = self.dataset.get('station') or {}
        over = self.station_overrides or {}
        value = {
            'gauge': float(over.get('gauge', data.get('gauge', base['gauge']))),
            'mast': {**base['mast'], **(data.get('mast') or {}), **(over.get('mast') or {})},
            'middle_pole_min_spacing': float(over.get('middle_pole_min_spacing',
                                                      data.get('middle_pole_min_spacing',
                                                               base['middle_pole_min_spacing']))),
            'beam': [dict(b) for b in (data.get('beam') or base['beam'])],
            'bracket_gauge': float(over.get('bracket_gauge', data.get('bracket_gauge', base['bracket_gauge']))),
            'bracket': {**base['bracket'], **(data.get('bracket') or {})},
            'hanger': data.get('hanger', base['hanger']),
            'hanger_y': {k: float(v) for k, v in (data.get('hanger_y', base['hanger_y']) or {}).items()},
            'hanger_spreader': {**base['hanger_spreader'], **(data.get('hanger_spreader') or {})},
            'platform': {**base['platform'], **(data.get('platform') or {})},
            'custom_index_start': int(data.get('custom_index_start', base['custom_index_start'])),
            'custom_object_dir': str(data.get('custom_object_dir', base['custom_object_dir'])),
            'beam_family': str(over.get('beam_family', data.get('beam_family', base['beam_family']))),
            'portal_beam': self._portal_beam(data.get('portal_beam')),
            'pipe_beam': [dict(r) for r in (data.get('pipe_beam') or base['pipe_beam'])],
            'pipe_diameter': {k: float(v) for k, v in
                              {**base['pipe_diameter'], **(data.get('pipe_diameter') or {})}.items()},
            'bracket_pairing': str(over.get('bracket_pairing', data.get('bracket_pairing', base['bracket_pairing']))),
            'single_track_support': str(over.get('single_track_support',
                                                 data.get('single_track_support', base['single_track_support']))),
            'feeder': {**base['feeder'], **(data.get('feeder') or {})},
            'airjoint_in_station': self._flag(over.get('airjoint_in_station',
                                                       data.get('airjoint_in_station', base['airjoint_in_station'])),
                                              'station.airjoint_in_station'),
            'beams_at_turnouts_only': self._flag(over.get('beams_at_turnouts_only',
                                                          data.get('beams_at_turnouts_only',
                                                                   base['beams_at_turnouts_only'])),
                                                 'station.beams_at_turnouts_only'),
            'track_height_tolerance': float(over.get('track_height_tolerance',
                                                     data.get('track_height_tolerance',
                                                              base['track_height_tolerance']))),
            'turnout_min_spacing': float(over.get('turnout_min_spacing',
                                                  data.get('turnout_min_spacing', base['turnout_min_spacing']))),
            'same_track_gap': float(over.get('same_track_gap', data.get('same_track_gap', base['same_track_gap']))),
            'max_track_gap': float(over.get('max_track_gap', data.get('max_track_gap', base['max_track_gap']))),
            'auto_merge_gap': int(over.get('auto_merge_gap', data.get('auto_merge_gap', base['auto_merge_gap']))),
            'crossover': {**base['crossover'], **(data.get('crossover') or {})},
            'auto_min_positions': int(over.get('auto_min_positions',
                                               data.get('auto_min_positions', base['auto_min_positions']))),
        }
        spans = int(value['crossover'].get('anchor_spans', 3))
        if not 0 <= spans <= 5:
            raise ValueError(f"station.crossover.anchor_spans 는 0~5 여야 합니다: {spans}")
        value['crossover']['anchor_spans'] = spans
        feeder = value['feeder']
        frame = feeder['frame']
        if not isinstance(frame, dict):        # 인덱스 하나면 모든 빔 형식에 같은 전주대용물
            frame = {t: frame for t in ('트러스빔', '트러스라멘빔', '강관빔')}
        feeder['frame'] = {**base['feeder']['frame'], **frame}
        frame = feeder['frame_double']
        if not isinstance(frame, dict):
            frame = {t: frame for t in ('트러스빔', '트러스라멘빔', '강관빔')}
        feeder['frame_double'] = {**base['feeder']['frame_double'], **frame}
        portal_types = [t['type'] for t in value['portal_beam']['types']]
        for key in ('frame', 'frame_double'):   # 포탈빔: 정해지기 전까지 트러스빔 전주대용물 (350급 정거장 5단계)
            feeder[key] = {**{t: feeder[key].get('트러스빔') for t in portal_types}, **feeder[key]}
        for key in ('offset', 'frame_base', 'af_height', 'af_height_double', 'af_spacing'):
            feeder[key] = float(feeder[key])
        from core.station.bracket_rules import check_feeder_mode
        check_feeder_mode(feeder['mode'])
        if feeder['offset'] < 0:
            raise ValueError(f"station.feeder.offset 은 0 이상이어야 합니다: {feeder['offset']}")
        from core.station.bracket_rules import check_rules
        check_rules(value['bracket_pairing'], value['single_track_support'])
        if value['bracket_gauge'] <= 0:
            raise ValueError(f"station.bracket_gauge 는 0 보다 커야 합니다: {value['bracket_gauge']}")
        if set(value['bracket']) != {'I', 'O'}:
            raise ValueError("station.bracket 은 I, O 두 인덱스여야 합니다.")
        if value['beam_family'] not in ('truss', 'pipe', 'portal'):
            raise ValueError(f"station.beam_family 는 truss / pipe / portal 중 하나: {value['beam_family']}")
        previous = 0.0
        for row in value['pipe_beam']:
            row['max_length'], row['diameter'] = float(row['max_length']), float(row['diameter'])
            row['tiers'] = int(row.get('tiers', 1))
            if row['max_length'] <= previous or row['diameter'] <= 0 or row['tiers'] not in (1, 2):
                raise ValueError('station.pipe_beam 은 max_length 가 커지는 순서, 지름 > 0, tiers 1·2 여야 합니다.')
            if row['tiers'] == 2 and float(row.get('tier_spacing', 0)) <= 0:
                raise ValueError('station.pipe_beam 2단 항목에 tier_spacing 이 없습니다.')
            previous = row['max_length']
        hanger = value['hanger']
        types = [b['type'] for b in value['beam']] + ['강관빔'] + portal_types
        if not isinstance(hanger, dict):        # 인덱스 하나면 모든 빔 형식에 같은 하수강
            hanger = {t: hanger for t in types}
        # 구버전 데이터셋: 강관빔·포탈빔은 트러스빔 하수강 (포탈빔 하수강은 350급 정거장 4단계에서 파라메트릭으로)
        hanger = {**{t: hanger.get('트러스빔') for t in ['강관빔'] + portal_types}, **hanger}
        missing = [t for t in types if hanger.get(t) is None]
        if missing:
            raise ValueError(f"station.hanger 에 빔 형식 {', '.join(missing)} 의 하수강 인덱스가 없습니다.")
        value['hanger'] = {k: int(v) for k, v in hanger.items()}
        value['mast']['length'] = float(value['mast']['length'])
        if value['gauge'] <= 0:
            raise ValueError(f"station.gauge 는 0 보다 커야 합니다: {value['gauge']}")
        if value['mast']['length'] <= 0:
            raise ValueError(f"station.mast.length 는 0 보다 커야 합니다: {value['mast']['length']}")
        if value['middle_pole_min_spacing'] <= 0:
            raise ValueError(f"station.middle_pole_min_spacing 은 0 보다 커야 합니다: {value['middle_pole_min_spacing']}")
        previous = 0.0
        for b in value['beam']:
            if not b.get('type'):
                raise ValueError('station.beam 항목에 type 이 없습니다.')
            b['max_length'] = float(b['max_length'])
            if b['max_length'] <= previous:
                raise ValueError('station.beam 은 max_length 가 커지는 순서여야 합니다.')
            previous = b['max_length']
            if b.get('max_length_with_hanger') is not None:
                b['max_length_with_hanger'] = float(b['max_length_with_hanger'])
        if not value['beam']:
            raise ValueError('station.beam 이 비어 있습니다.')
        return value

    def get_airsection_f_bracket_height(self):
        """에어섹션구간 f브래킷 인상높이 반환"""
        return self.dataset['airsection']['bracket_height']

    def get_post_base(self, current_structure):
        """전철주 기초 인덱스 반환"""
        return self.dataset['mast']['foundation'][current_structure]

    # 기초 상단 높이 (RL 레일 상면 기준, m) — 포트 조립 (core/parts/assemble.py): 기초 'top' 을 이 높이에, 기둥 'base' 를
    # 기초 'top' 에. 토공은 지면 아래 0.381 (원형기초 상단), 교량은 교면(RL) 위 교량기초
    FOUNDATION_LEVEL_DEFAULTS = {'토공': -0.381, '교량': 0.0, '터널': 0.0}

    def get_foundation_level(self, current_structure):
        """RL 기준 기초 상단 높이 (데이터셋 mast.foundation_level, 없으면 기본값 — 구버전 데이터셋 호환)"""
        table = {**self.FOUNDATION_LEVEL_DEFAULTS, **((self.dataset.get('mast') or {}).get('foundation_level') or {})}
        return float(table[current_structure])

    # 350급 고속철도 가동브래킷 기하 (core/parts/cantilever350.py, 단위 m): 전주면~브래킷 피팅, 고정금구~피팅 높이차 f,
    # 상·하부 피팅 간격 h, 밴드 간격, 전차선~수평파이프 높이. 하부 고정금구 높이는 전차선 높이에서 계산 (A04B01 m 규칙)
    CANTILEVER_DEFAULTS = {'mast_to_fitting': 0.2, 'fitting_rise': 0.11, 'spacing': 1.8,
                           'band_spacing': 1.91, 'arm_height': 0.6,
                           # 에어조인트·에어섹션 (A04B01 8-5·8-6, De-CAT350 교재 80쪽): 기준 전차선 ~ 조가선
                           'f_messenger': 1.8, 'axis_messenger_high': 2.0, 'axis_messenger_low': 1.3,
                           # 평행틀 간격 (A04C06 1m, A04C07 1.6m — 에어섹션 중앙주)
                           'spreader': 1.0, 'spreader_axis': 1.6,
                           # 상부 고리 = 전주 상단 − 2.0 (KRS PW 1802 부도 3 천공형별 H 구멍 B, S 는 부도 4 상단 − 0.2),
                           # 전주 길이는 상부 고리 ≥ 조가선 + 0.47 인 가장 짧은 것 (A10A04 길이표 역산 — get_mast_lengths)
                           'top_to_upper': 2.0, 'top_to_upper_s': 0.2, 'upper_clearance': 0.47}

    CANTILEVER_FLAGS = {'i_arm': True}     # I 형 수평·보조파이프 (False: 곡선당김금구를 경사파이프에 — 터널 메시 형상)

    # 350급 H형주 길이 (조립도 A10A04 '전주길이 및 기초상세도'): {구조물: {foot: RL 기준 전주 밑동 높이, lengths: {표시: 길이}}}.
    # 교량 foot = 베이스플레이트 A (+ 위), 토공(묻힘) foot = 0.10 − A — 표를 '상부 고리 ≥ 조가선 + 0.47' 로 역산하면 교량은
    # 모든 칸이 맞고 토공은 A 를 0.10 깊게 잡아야 맞는다. 토공 A 기본 1.65 (표 1.45~3.85). 터널(하수강)은 길이 선택 없음.
    # 길이 표시·값은 자재사양서 KRS PW 1802 부도 1(토공 T~O)·부도 5(좌판식 ET~EN). drilling = 천공형별 'H'/'S',
    # hole_group = 교량 B 구멍 묶음 {base, pitch, rows} (없으면 상부 고리 = 상단 − top_to_upper)
    MAST_LENGTH_DEFAULTS = {
        '토공': {'foot': -1.55, 'drilling': 'H',
               'lengths': {'T': 8.6, 'S': 9.0, 'A': 9.4, 'B': 9.8, 'C': 10.2, 'D': 10.6, 'E': 11.0, 'F': 11.4, 'G': 11.9,
                           'J': 12.5, 'I': 12.9, 'K': 13.5, 'L': 13.9, 'N': 14.9, 'O': 15.9}},
        '교량': {'foot': 0.0, 'drilling': 'H',
               'lengths': {'ET': 6.6, 'ES': 7.0, 'EA': 7.4, 'EB': 7.8, 'EC': 8.2, 'ED': 8.6, 'EE': 9.0, 'EF': 9.4,
                           'EG': 9.8, 'EH': 10.2, 'EI': 10.6, 'EJ': 11.0, 'EK': 11.4, 'EL': 11.9, 'EM': 12.5, 'EN': 12.9},
               # 교량용 H형강 천공형별 H 의 B 구멍 묶음 (부도 12~14): 가운데 = 밑동(좌판 포함) + 7.20 (A1 = 길이 − 7.20,
               # 최소 2.00 = EE), Φ18 7단 50 간격 (± 0.15)
               'hole_group': {'base': 7.2, 'pitch': 0.05, 'rows': 7}},
    }

    def get_mast_lengths(self, structure):
        """350급 전주 길이표 {foot, lengths} (데이터셋 mast.length.<구조물>, 없는 키는 기본값). 표가 없는 구조물은 None"""
        given = ((self.dataset.get('mast') or {}).get('length') or {}).get(structure) or {}
        default = self.MAST_LENGTH_DEFAULTS.get(structure)
        if default is None and not given:
            return None
        value = {**(default or {'foot': 0.0, 'lengths': {}}), **given}
        foot, lengths, group = value['foot'], value['lengths'], value.get('hole_group')
        drilling = value.get('drilling', 'H')
        if drilling not in ('H', 'S'):
            raise ValueError(f"mast.length.{structure}.drilling 은 'H' 또는 'S' 여야 합니다 ({drilling!r})")
        if group is not None and (not isinstance(group, dict) or any(
                isinstance(group.get(k), bool) or not isinstance(group.get(k), (int, float)) or group.get(k) <= 0
                for k in ('base', 'pitch', 'rows')) or group['rows'] != int(group['rows'])):
            raise ValueError(f'mast.length.{structure}.hole_group 은 {{base, pitch, rows(정수)}} (>0) 여야 합니다')
        if isinstance(foot, bool) or not isinstance(foot, (int, float)):
            raise ValueError(f'mast.length.{structure}.foot 는 숫자여야 합니다 ({foot!r})')
        if not isinstance(lengths, dict) or not lengths or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0 for v in lengths.values()):
            raise ValueError(f'mast.length.{structure}.lengths 는 {{표시: 길이(>0)}} 여야 합니다')
        return {'foot': float(foot), 'drilling': drilling,
                'lengths': {str(k): float(v) for k, v in lengths.items()},
                'hole_group': None if group is None else {'base': float(group['base']), 'pitch': float(group['pitch']),
                                                          'rows': int(group['rows'])}}

    def get_cantilever_settings(self, structure=None):
        """350급 가동브래킷 계산 상수 (데이터셋 bracket.cantilever, 없는 키는 기본값 — 구버전 데이터셋 호환).
        structure 를 주면 bracket.cantilever.구조물.<구조물> 의 값으로 덮어씀 (예: 터널은 하수강에 바로 붙음)"""
        given = (self.dataset.get('bracket') or {}).get('cantilever') or {}
        known = {**self.CANTILEVER_DEFAULTS, **self.CANTILEVER_FLAGS}
        value = {**known, **{k: v for k, v in given.items() if k in known}}
        if structure is not None:
            over = (given.get('구조물') or {}).get(structure) or {}
            value.update({k: v for k, v in over.items() if k in known})
        for key, v in value.items():
            if key in self.CANTILEVER_FLAGS:
                if not isinstance(v, bool):
                    raise ValueError(f'bracket.cantilever.{key} 는 true/false 여야 합니다 ({v!r})')
            elif isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                raise ValueError(f'bracket.cantilever.{key} 는 0 이상의 숫자여야 합니다 ({v!r})')
        return {k: (v if k in self.CANTILEVER_FLAGS else float(v)) for k, v in value.items()}

    # 350급 파라메트릭 브래킷 (사용자 결정 2026-12: 표준 라이브러리 브래킷 대신 계산 제원으로 파이프 메시 생성,
    # core/parts/cantilever350_mesh.py). 지름 (De-CAT350 교육 교재·자재사양서, 사용자 확인 2026-12): 경사·상부·하부(= 보조)
    # 파이프 Φ49, 수평·곡선당김금구용 수직파이프 Φ38 (A04D16 Φ38-4), 사각파이프 □28 (정사각 단면 한 변).
    # round = 같은 메시로 묶는 치수 단위, sides = 원통 다각형 수
    PARAMETRIC_DEFAULTS = {'index_start': 12000, 'object_dir': 'DeCATSBVE\\브래킷', 'round': 0.01, 'sides': 8,
                           'color': [200, 200, 200],
                           'diameter': {'slope': 0.049, 'top': 0.049, 'arm': 0.038, 'rigid': 0.049, 'strut': 0.028,
                                        'drop': 0.038},
                           # 파이프 클램프 단순 메시 (KRS PW 1417 — Φ49: A05D13 부도 4, Φ38: A04D16 부도 1, 모양 같음):
                           # 길이(상대 파이프 축 방향) 65, 슬리브 두께 4 (바깥 R ≈ 파이프 반지름 + 4, A04D16 R23.1),
                           # 클레비스 귀 폭 30·두께 16, 핀 ~ 파이프 축 52, 핀 너머 R12.5
                           'clamp': {'length': 0.065, 'wall': 0.004, 'lug_width': 0.03, 'lug_thickness': 0.016,
                                     'lug_margin': 0.0125},
                           # 장간애자 단순 메시 (KRS PW 0055 고속철도용 장간애자 T-mx 부도 1·2): 취부 길이 625(아이 구멍
                           # 중심 ~ 캡), 아이 폭 49·두께 16, 몸체 Φ52, 갓 대 Φ155·소 Φ125 번갈아 13장, 캡에 Φ49 파이프 86 꽂힘
                           'insulator': {'length': 0.625, 'eye_width': 0.049, 'eye_thickness': 0.016,
                                         'eye_length': 0.03, 'end_length': 0.08, 'end_diameter': 0.065,
                                         'core': 0.052, 'shed_large': 0.155, 'shed_small': 0.125, 'sheds': 13,
                                         'shed_thickness': 0.006, 'shed_from': 0.14, 'shed_to': 0.58,
                                         'cap_length': 0.1, 'cap_diameter': 0.065, 'insertion': 0.086,
                                         'sides': 12, 'color': [150, 150, 150]},
                           # 지지금구·가동고리 단순 메시 (core/parts/mount350.py — 3D 모델 TF-3·HT-3·BST-180/260·HS-3):
                           # 설치면 ~ 수직핀 138, 수직핀 ~ 고리 핀 60(상부)·62(하부), 하부 수직핀 = 판 가운데 + 110,
                           # 하부 고리 핀 = 수직핀 가운데 + 33. lower_widths = [[플랜지 폭 상한, 판 폭], …]
                           # (긴 구멍 바깥 끝 122·162 에서 볼트가 플랜지에 닿지 않는 폭)
                           'mount': {'plate_thickness': 0.015, 'plate_height': 0.08, 'pin': 0.138,
                                     'upper_eye': 0.06, 'upper_width': 0.12, 'lower_eye': 0.062,
                                     'lower_rise': 0.11, 'lower_eye_rise': 0.033,
                                     'lower_widths': [[0.228, 0.285], [0.308, 0.365]],
                                     'color': [185, 185, 185]}}

    # 350급 파라메트릭 H형강주 (core/parts/mast350_mesh.py, KRS PW 1802): 단면은 카탈로그 기둥 이름별 [H, B, t1, t2]
    # (부도 1 200X200 = 208×202×10×16, 부도 9 250×255×14×14), 베이스판은 좌판식(교량) 부도 9 — 620(선로 방향)×670×30,
    # 선로 쪽 면에서 135 나감. 인덱스 11900~ (가동브래킷 12000 앞, 소수 경간 전선 5000~11005 뒤)
    MAST_PARAMETRIC_DEFAULTS = {'index_start': 11900, 'object_dir': 'DeCATSBVE\\전주', 'color': [170, 170, 170],
                                'sections': {'H형주-208X202': [0.208, 0.202, 0.010, 0.016],
                                             'H형주-250X255': [0.25, 0.255, 0.014, 0.014],
                                             'H형주-300X305': [0.3, 0.305, 0.015, 0.015],
                                             'H형주-310X305': [0.31, 0.305, 0.015, 0.020]},
                                # 크기별 길이 범위 [최소, 최대] (부도 1 토공 200 T~I · 250 S~K · 300 C~O, 부도 5 좌판식
                                # 200·250 ET~EK · 300 ET~EN) — 작은 크기부터. 배치된 기둥 크기부터 고른 길이가 드는 첫 크기
                                # (사용자 결정: 기본 유지, 넘으면 올림 · 300 계열은 300×305)
                                'size': {'토공': {'H형주-208X202': [8.6, 12.9], 'H형주-250X255': [9.0, 13.5],
                                                 'H형주-300X305': [10.2, 15.9]},
                                         '교량': {'H형주-208X202': [6.6, 11.4], 'H형주-250X255': [6.6, 11.4],
                                                 'H형주-300X305': [6.6, 12.9]}},
                                'base_plate': {'교량': {'depth': 0.67, 'width': 0.62, 'thickness': 0.03,
                                                        'inner': 0.135}},
                                # 묻힘식 콘크리트 기초 (조립도 A10A04 토공개소 — 치수 없는 그림이라 비례로): 정사각 width,
                                # 상단 = 기초 상단(mast.foundation_level), 바닥 = 밑동 − below, 색 concrete
                                'foundation': {'토공': {'width': 0.75, 'below': 0.2}},
                                'concrete': [190, 190, 185],
                                # 보호선 지지크램프 (KR DR E-03270-02 일반개소(철주) — 밴드 없이 바깥 플랜지에 직접 볼트,
                                # 플랜지 끝에서 edge): 보호선 높이(레일면 기준), 바깥 플랜지 면 ~ 보호선 clearance.
                                # 기본값은 208 단면에서 데이터셋 wire.offset.FPW (축 + 0.153, 5.505) 와 같은 점. null 이면 크램프 없음
                                'fpw_clamp': {'height': 5.505, 'clearance': 0.049, 'edge': 0.035}}

    def get_mast_parametric(self):
        """350급 파라메트릭 전주 설정 (데이터셋 mast.parametric, 없는 키는 기본값). 형식이 틀리면 ValueError"""
        base = self.MAST_PARAMETRIC_DEFAULTS
        data = (self.dataset.get('mast') or {}).get('parametric') or {}
        value = {**base, **{k: v for k, v in data.items() if k in base}}
        where = 'mast.parametric'

        def positive(v, what):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
                raise ValueError(f'{where}.{what} 는 0 보다 큰 숫자여야 합니다 ({v!r})')
            return float(v)
        start = value['index_start']
        if isinstance(start, bool) or not isinstance(start, int) or start < 0:
            raise ValueError(f'{where}.index_start 는 0 이상의 정수여야 합니다 ({start!r})')
        if not isinstance(value['object_dir'], str) or not value['object_dir'].strip():
            raise ValueError(f'{where}.object_dir 는 폴더 이름(문자)이어야 합니다')
        for key in ('color', 'concrete'):
            color = value[key]
            if not isinstance(color, list) or len(color) != 3 or any(
                    isinstance(c, bool) or not isinstance(c, int) or not 0 <= c <= 255 for c in color):
                raise ValueError(f'{where}.{key} 는 [R, G, B] (0~255) 여야 합니다 ({color!r})')
        sections = {}
        for name, dims in (value['sections'] or {}).items():
            if not isinstance(dims, list) or len(dims) != 4:
                raise ValueError(f'{where}.sections.{name} 는 [H, B, t1, t2] 여야 합니다 ({dims!r})')
            h, b, t1, t2 = (positive(v, f'sections.{name}') for v in dims)
            if 2 * t2 >= h or t1 >= b:
                raise ValueError(f'{where}.sections.{name}: 두께가 단면보다 큽니다 ({dims!r})')
            sections[name] = [h, b, t1, t2]
        plates = {}
        for structure, plate in (value['base_plate'] or {}).items():
            if plate is None:
                continue
            if not isinstance(plate, dict) or set(plate) != {'depth', 'width', 'thickness', 'inner'}:
                raise ValueError(f'{where}.base_plate.{structure} 는 {{depth, width, thickness, inner}} 여야 합니다')
            plates[structure] = {k: positive(v, f'base_plate.{structure}.{k}') for k, v in plate.items()}
        sizes = {}
        for structure, ranges in (value['size'] or {}).items():
            if not isinstance(ranges, dict):
                raise ValueError(f'{where}.size.{structure} 는 {{단면 이름: [최소, 최대]}} 여야 합니다')
            for name, span in ranges.items():
                if name not in sections:
                    raise ValueError(f'{where}.size.{structure}: 단면 {name} 이 sections 에 없습니다')
                if not isinstance(span, list) or len(span) != 2:
                    raise ValueError(f'{where}.size.{structure}.{name} 는 [최소, 최대] 여야 합니다 ({span!r})')
                low, high = (positive(v, f'size.{structure}.{name}') for v in span)
                if low > high:
                    raise ValueError(f'{where}.size.{structure}.{name}: 최소가 최대보다 큽니다 ({span!r})')
            sizes[structure] = {name: [float(a) for a in span] for name, span in ranges.items()}
        foundations = {}
        for structure, found in (value['foundation'] or {}).items():
            if found is None:
                continue
            if not isinstance(found, dict) or set(found) != {'width', 'below'}:
                raise ValueError(f'{where}.foundation.{structure} 는 {{width, below}} 여야 합니다')
            foundations[structure] = {k: positive(v, f'foundation.{structure}.{k}') for k, v in found.items()}
        clamp = value['fpw_clamp']
        if clamp is not None:
            if not isinstance(clamp, dict) or set(clamp) != {'height', 'clearance', 'edge'}:
                raise ValueError(f'{where}.fpw_clamp 는 {{height, clearance, edge}} 또는 null 이어야 합니다')
            clamp = {k: positive(v, f'fpw_clamp.{k}') for k, v in clamp.items()}
        return {'index_start': start, 'object_dir': value['object_dir'], 'color': list(value['color']),
                'concrete': list(value['concrete']), 'sections': sections, 'size': sizes, 'base_plate': plates,
                'foundation': foundations, 'fpw_clamp': clamp}

    def get_bracket_parametric(self):
        """350급 파라메트릭 브래킷 설정 (데이터셋 bracket.parametric, 없는 키는 기본값). 형식이 틀리면 ValueError"""
        base = self.PARAMETRIC_DEFAULTS
        data = (self.dataset.get('bracket') or {}).get('parametric') or {}
        value = {**base, **{k: v for k, v in data.items() if k in base}}
        value['diameter'] = {**base['diameter'], **(data.get('diameter') or {})}
        value['clamp'] = {**base['clamp'], **(data.get('clamp') or {})}
        value['insulator'] = {**base['insulator'], **(data.get('insulator') or {})}
        value['mount'] = {**base['mount'], **(data.get('mount') or {})}

        def number(v, what, minimum=0.0):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= minimum:
                raise ValueError(f'bracket.parametric.{what} 는 {minimum} 보다 큰 숫자여야 합니다 ({v!r})')
            return v
        if isinstance(value['index_start'], bool) or not isinstance(value['index_start'], int) \
                or value['index_start'] < 0:
            raise ValueError(f"bracket.parametric.index_start 는 0 이상의 정수여야 합니다 ({value['index_start']!r})")
        if not isinstance(value['object_dir'], str) or not value['object_dir'].strip():
            raise ValueError('bracket.parametric.object_dir 는 폴더 이름(문자)이어야 합니다')
        number(value['round'], 'round')
        if isinstance(value['sides'], bool) or not isinstance(value['sides'], int) or value['sides'] < 3:
            raise ValueError(f"bracket.parametric.sides 는 3 이상의 정수여야 합니다 ({value['sides']!r})")
        def rgb(color, what):
            if not isinstance(color, list) or len(color) != 3 or any(
                    isinstance(c, bool) or not isinstance(c, int) or not 0 <= c <= 255 for c in color):
                raise ValueError(f'bracket.parametric.{what} 는 [R, G, B] (0~255) 여야 합니다 ({color!r})')
        rgb(value['color'], 'color')
        for name in base['diameter']:
            number(value['diameter'][name], f'diameter.{name}')
        for name in base['clamp']:
            number(value['clamp'][name], f'clamp.{name}')
        mount = value['mount']
        for name in base['mount']:
            if name == 'color':
                rgb(mount[name], 'mount.color')
            elif name == 'lower_widths':
                sizes = mount[name]
                if not isinstance(sizes, list) or not sizes or any(
                        not isinstance(s, list) or len(s) != 2 for s in sizes):
                    raise ValueError(f'bracket.parametric.mount.{name} 는 [[플랜지 폭 상한, 판 폭], …] 이어야 합니다 ({sizes!r})')
                for size in sizes:
                    for v in size:
                        number(v, f'mount.{name}')
            else:
                number(mount[name], f'mount.{name}')
        ins = value['insulator']
        for name in base['insulator']:
            if name == 'color':
                rgb(ins[name], 'insulator.color')
            elif name in ('sheds', 'sides'):
                if isinstance(ins[name], bool) or not isinstance(ins[name], int) or ins[name] < (1 if name == 'sheds' else 3):
                    raise ValueError(f'bracket.parametric.insulator.{name} 는 정수여야 합니다 ({ins[name]!r})')
            else:
                number(ins[name], f'insulator.{name}')
        if ins['insertion'] > ins['cap_length'] or not ins['shed_from'] < ins['shed_to'] <= ins['length'] \
                or ins['eye_length'] + ins['end_length'] >= ins['shed_from']:
            raise ValueError('bracket.parametric.insulator: 꽂힘 ≤ 캡 길이, 단말 금구 < 갓 시작 < 갓 끝 ≤ 취부 길이여야 합니다')
        return {'index_start': value['index_start'], 'object_dir': value['object_dir'], 'round': float(value['round']),
                'sides': value['sides'], 'color': list(value['color']),
                'diameter': {k: float(value['diameter'][k]) for k in base['diameter']},
                'clamp': {k: float(value['clamp'][k]) for k in base['clamp']},
                'insulator': {k: v if k in ('sheds', 'sides', 'color') else float(v) for k, v in ins.items()
                              if k in base['insulator']},
                'mount': {k: list(v) if k == 'color' else [[float(a), float(b)] for a, b in v] if k == 'lower_widths'
                          else float(v) for k, v in mount.items() if k in base['mount']}}

    def get_mast_band_index(self, band_type, size):
        """전주 밴드 인덱스"""
        return self.dataset['mast']['band']['index'][band_type][size]

    def get_mast_band_offset(self, band_type, current_structure):
        """전주 밴드 오프셋
        """
        return self.dataset['mast']['band']['yoffset'][band_type][current_structure]

    def get_extra_band_index(self):
        """추가 전주 밴드"""
        return self.dataset['mast']['band']['index'].get('기타', None)
    def get_extra_band_offset(self):
        """추가 전주 오프셋"""
        return self.dataset['mast']['band']['yoffset'].get('기타', None)

    def get_extra_wire_dictionary(self):
        """추가전선 오프셋 딕셔너리 반환"""
        return self.dataset['wire']['offset'].get('Extra', None)
