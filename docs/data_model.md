# 데이터 모델

## runner (실행 상태)

`core/base_runner.py`. GUI·헤드리스·저장(.dat)이 모두 이 객체 하나를 다룬다.

| 속성 | 내용 |
|---|---|
| `poledata` | `{'main': [PoleDATA...], 'sub': [...]}` 측점 순 |
| `wire_data` | `{'main': [WireData...], ...}` 경간(시작 전주 측점)별 전선 |
| `alignment_by_track`, `polyline_with_sta`, `offset_line_with_25` | 트랙별 선형 (`Alignment`), 상선은 rail_info 실제 레일 또는 일정 간격 오프셋 |
| `curvelist`, `pitchlist`, `structure_list` (+ `*_by_track`) | 곡선·구배·구조물 (25m 블록 단위) |
| `dataprocessor` | `DatasetGetter` (설계 데이터셋) |
| `idxlib` | 인덱스 라이브러리 (인덱스 ↔ 오브젝트 이름·경로) |
| `wire_overrides` | 전선 상세 편집 내용 (경간 uid 단위, 아래) |
| `anticreeping_pr` | 흐름방지 처리기 (사용자 추가/삭제 요청 보관) |
| `airjoint_type`, `double_pole_spacing`, `double_pole_feeder` | 에어조인트 방식(단주/복주)·복주 설정 (데이터셋보다 우선) |
| `fixed_sections` | 자동 배치 구간 위치 지정 [{kind, pos, span, positions}] (`core/section_layout.py`). 비면 1600m 자동, 구버전 .dat 은 없음 → 빈 목록 |
| `pole_errors`, `wire_errors`, `processing_errors()` | 처리 중 빠진 전주·전선 |

`alignment_for(runner, track)` (`core/model_rebuilder.py`) 로 트랙 선형을 얻는다.

### 트랙 (`core/tracks.py`)

| 키 | 화면 이름 | BVE 레일 (`.freeobj` 첫 값) |
|---|---|---|
| `main` | 본선 | 0 |
| `sub` | 상선 | 상선 레일번호(`sub_rail_key`), 지정하지 않으면 1 |
| `railN` | 선로 N | N — 정거장구간 다선 선로 (BVE 에는 선로 이름이 없어 레일 인덱스가 이름) |

트랙을 다루는 코드는 키를 직접 비교하지 말고 `track_keys`(있는 트랙, 정렬)·`track_label`·`rail_index`·`csv_file_names` 를 쓴다.

## PoleDATA (전주 = 지지점)

`core/pole/poledata.py`. 필드는 성격별로 네 가지다.

| 성격 | 필드 | 규칙 |
|---|---|---|
| 입력 | `post_number`, `pos`, `gauge`(건식게이지, 좌 −/우 +), `structure`, `section`, `base_type`(I/O/F), `side`, `track`, `flowstop`, `uid` | 편집 함수(`pole_edit`, `section_edit`)로만 바꾼다 |
| 선형 값 | `coord`, `z`, `radius`, `cant`, `pitch` | `pole_geometry.place_on_alignment` 하나로 계산. rebuild 마다 다시 계산 |
| 이웃 값 | `next_pos`, `span`, `next_gauge`, `next_structure`, `next_z`, `next_base_type`, `next_side` | **속성** — `PoleUpdator` 가 이은 다음 전주(`next_pole`)에서 바로 계산. 잇지 않은 전주(레일 단절 직전·마지막)는 생성 때 값 |
| 구성품 | `mast`(기둥·기초·밴드), `brackets`(브래킷·피팅), `equipments`, `twin`(복주 두 번째 전주) | 자동 배치가 만들고, 전주 상세 편집기로 고친다 |
| 지지 방식 | `support`: `'mast'`(기둥) / `'beam'`(정거장 빔에 하수강·브래킷) / `'bracket'`(다른 선로 기둥에 단 두 번째 브래킷) / `'wire'`(오브젝트 없는 전선 지지점 — 본선이 보이지 않는 기준선인 구간의 본선 전주는 측점 기준만, 전선도 없음) | 정거장 편집(`core/station/station_edit.py`)이 바꾼다. `regenerate` 가 방식에 맞게 구성품을 만든다 |
| 급전선·보호선 위치 | `wire_offsets`: `{'AF': (x, y), 'FPW': (x, y)}` 선로 중심 기준. 없으면 AF 는 급전선설비 `af` 포트, FPW 는 하부 밴드 `fpw` 포트(타입 A, 이은 경간), 그것도 없으면 데이터셋 `wire.offset` × 방향 | 정거장 빔 지지점(`set_station_feeder`)이 넣는다 |
| 홈겸용주 | `PoleDATA.on_platform`, `StationColumn.on_platform` — 승강장 위 (기초 없음) | rebuild 의 `mark_platform_masts`, `compose_portal(platforms)` |
| 밴드가 따르는 브래킷 고리 | `MastAccessory.attach`·`EquipmentDATA.attach` = `'hinge_upper'`/`'hinge_lower'` (자동 생성 가동브래킷용 밴드), 평행틀 `EquipmentDATA.attach='hinge_upper'` (높이가 브래킷 고리를 따름, `core/parts/frames.py`), `''` = 위치 고정 (사용자가 고친 밴드·표와 다른 구버전 밴드) | rebuild 의 `follow_brackets` (`core/parts/bands.py`)가 브래킷 고리 높이로 맞춘다 |
| 사용자가 정한 브래킷 위치 | `BracketDATA.fixed` — 전주 편집기에서 offset 을 고치면 True. False 면 rebuild 가 곡선당김금구(y)·밴드(x)에 맞춰 옮긴다 | `core/parts/brackets.py` |
| 브래킷 측점 보정 | `BracketDATA.dpos` — 한 지지점에 같은 방향 브래킷 둘을 평행틀로 나눌 때 (평행틀 귀 ±0.528·±0.828, 카탈로그에 없는 틀 ±0.8) | rebuild 의 `frame_shared_supports` |
| 건넘선 인류 구간 | `wire_offsets['XO<레일><+/->']` = (x, 인상, 역할 D/C/B/A, 방향) 모선 전주에, 인류 브래킷·장력장치·지선은 `spec='건넘선인류'` | rebuild 의 `attach_anchors` 가 `StationRange.anchors` 로 다시 붙인다 |
| 빔 브래킷 지지점 | `beam_mount`: `'hanger'`(하수강을 냄) / `'shared'`(짝 선로의 하수강에 브래킷만) / `'column'`(정거장 기둥에 직접) / 건넘선 `'crossover'`·`'track'`·`'end'` | 브래킷 설치 규칙(`core/station/bracket_rules.py`), 건넘선(`core/station/crossover.py`)이 정한다. `support='wire'` 는 오브젝트 없는 전선 지지점 |

- `uid`: 전주가 이동·재계산돼도 유지되는 고유 ID. 전선 편집은 `(트랙, 앞 전주 uid, 뒤 전주 uid)` 경간 키로 저장되어 전주를 옮겨도 따라간다.
- 다음 전주 연결은 `.dat` 에 저장하지 않는다 (긴 사슬은 pickle 재귀 한도를 넘음). 불러온 뒤 `normalize` 가 다시 잇는다.

### 복주(TwinPole)

복주 에어조인트 2·3·4호주는 지지점 하나(PoleDATA)에 전주 2개:
- `pole.twin = TwinPole(spacing, mast, equipments)` — 두 번째(뒤) 전주
- 브래킷은 `pole.brackets` 에 함께, `BracketDATA.on_twin` 으로 앞/뒤 구분
- 위치: 앞 전주 `pos − spacing/2`, 뒤 전주 `pos + spacing/2` (`pole.station_offsets`)
- 화면·도면용 "실제 전주 단위"는 `core/pole/pole_units.py` (`PoleUnit`, 번호 `-F`/`-B`, `bracket_stations`)

## 정거장구간 (`core/station/`)

| 속성 | 내용 |
|---|---|
| `runner.station_ranges` | `StationRange(start, end, positions, saved_gauges, uid, …, anchors)` — 사용자가 지정한 범위, 빔 측점, 빔 지지로 바꾼 본선·상선 전주의 원래 건식게이지, 건넘선 인류 계획 |
| `runner.station_portals` | `StationPortal(pos, rails, columns, beams, problems, merged)` — 빔 측점마다 기둥·빔. rebuild 가 빔 지지 전주에서 다시 구성 |
| `runner.rail_alignments` | rail_info 의 모든 레일 `{레일: RailAlignment}`. 다선 선로 트랙 `railN` 의 선형 |

## 구성품과 역할

| 클래스 | 파일 |
|---|---|
| `Mast`(기둥, `base`, `accessories`) / `MastBase` / `MastAccessory` | `core/mast/` |
| `BracketDATA`(`bracket_type`, `stagger`, `fittings`, `on_twin`) / `FittingDATA` | `core/bracket/` |
| `EquipmentDATA`(`type`) | `core/equipment/equipment_data.py` |

공통: `index`(BVE 오브젝트 인덱스), 이름(`name`/`bracket_name`/`label`), `offset`(x, 높이), `rotation`,
**`role`·`spec`** (`enums/component_role.py`).

- `role` = 무엇인지 (`ComponentRole`: 기둥·하수강·기초·밴드·가동브래킷·F형/AJ형 브래킷·전차선/조가선 지지금구·곡선당김금구·급전선설비·평행틀·장력장치·인류장치·지선·흐름방지장치·봉강지선·기타)
- `spec` = 세부 (브래킷 I/O, 곡선당김금구 L/R, 기둥 P10/P12/H…, 밴드 상부/하부, 조가선 지지금구 무효인상용/에어조인트용)
- BVE 오브젝트 이름과 별개다. 예: 250 데이터셋의 일반 개소 브래킷은 `…-AJ-I` 오브젝트지만 역할은 "가동브래킷 I".
- 자동 배치가 만들 때 기록한다. 구버전 데이터·사용자 추가 구성품은 `infer_role`(데이터셋 인덱스 → 이름 순)로 채운다.
- 흐름방지장치·봉강지선은 흐름방지 처리기가 재계산마다 만들므로 읽기 전용.

## 구간 (SectionType)

`enums/section_type.py`. `pole.section` 값이 연속한 전주의 순서로 구간 종류를 이룬다 (`core/section_edit.SECTION_KINDS`).

| 종류 | 전주 | 값 |
|---|---|---|
| 에어조인트 2경간 (단주) | 5 | `AJ_START`, `AJ_2`, `AJ_MIDDLE`, `AJ_4`, `AJ_END` |
| 복주 에어조인트 2경간 | 5 (전주 8) | `AJD_*` — `role` 로 단주 값에 대응, 브래킷·전선 규칙 공유 |
| 에어섹션 단일 / 이중 | 5 / 8 | `AS1_1…AS1_5` / `AS1_1…AS1_4_D, AS2_1…AS2_4` |
| 흐름방지 | 3 | `pole.flowstop` (구간과 별개, `FlowStop.START/MIDDLE/END`) |

`section_role(section)` 은 복주 값을 단주 값으로 바꿔 준다 (처리기는 역할로 분기).

## 전선

- `WireData(pos, span, wires, track_name, insulators)` — 경간 하나 (`core/wire/wire_data.py`), 장간애자는 `insulators`
- `SingleWire`: `label`(전차선·본선전차선·무효전차선·무효조가선·조가선·AF·FPW·흐름방지선…), `index`, `offset`(시작 x, 높이),
  `end_point`(끝 x, 높이), `adjusted_angle`(yaw), `topdown_angle`, `station`(장력장치 구간처럼 시작 측점이 전주와 다를 때)
- 전선 상세 편집 `runner.wire_overrides`: `{(트랙, 앞 uid, 뒤 uid): {전선 키: {...}}}` — 재계산 뒤 `wire_overrides.apply` 가 다시 적용.
  전선 키는 `라벨#순번` (같은 라벨 여러 개를 구분). 흐름방지선은 읽기 전용.

## 저장(.dat)과 호환

- `file_io/filemanager.save_runner/load_runner` = runner pickle.
- 불러오면 `normalize(runner)` 가 보정: 전주 uid, 구간 문자열 → enum, section 에 있던 흐름방지 → `flowstop`,
  구성품 역할 추정, 기둥 offset 버그 복구, 선형 리스트 → `Alignment`, 다음 전주 연결.
- 새 필드는 **기본값 있는 dataclass 필드**로 추가 (구버전 객체는 클래스 기본값을 읽음). 필요하면 `normalize` 에 보정 추가.
