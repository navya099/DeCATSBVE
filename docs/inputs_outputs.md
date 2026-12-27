# 입력·출력

## 입력

### BVEParser 출력 (info 폴더)

[BVEParser](https://github.com/navya099/BVEParser) 가 노선(route.csv)에서 추출한다. GUI 는 info 폴더를 고르면 아래를 찾는다.

| 파일 | 내용 |
|---|---|
| `bve_alignment.txt` | **권장.** 25m 블록마다 `측점,X,Y,Z,Bearing,Radius,Cant,Pitch,height` — 좌표·곡선·구배를 한 파일로 |
| `bve_coordinates.txt`, `curve_info.txt`, `pitch_info.txt` | 예전 형식 (bve_alignment.txt 가 없을 때) |
| `rail_info.txt` | 복선 상선: 레일별 실제 좌표와 `visible`(레일이 그려지는지). 상선 레일번호를 지정하면 이 좌표를 상선 선형으로 쓰고, 레일이 끊긴 경간은 잇지 않는다. 없으면 선로중심간격만큼 일정 오프셋. 7번째 열 `drawn`(레일 오브젝트가 무언가를 그리는지, null 이면 0)이 있는 파서는 본선(레일 0)도 기록 — 본선이 200m 이상 null 인 구간은 보이지 않는 기준선으로 보고 본선 전주는 자리만(오브젝트·전선 없음), 정거장 단면에서도 뺀다 |
| `bve_stationcoordinates.txt` | (선택) 정거장 — BVEParser 가 노선 `Track.Sta` 를 (측점, X, Y, 정거장명). rail_info.txt 와 같은 폴더. 정거장구간 출력 파일 이름(`정거장명.txt`)에 씀: 범위 안의 정거장 → 범위에서 500m 안 → 없으면 `정거장_<시작 측점>` (`core/station/station_names.py`) |
| `form_info.txt` | (선택) 승강장 — BVEParser 가 노선 `.Form` 을 블록마다 (측점, 레일1, 레일2 또는 L/R, 지붕, 승강장). rail_info.txt 와 같은 폴더. 있으면 승강장 위 기둥·전주를 홈겸용주로(기초 없음), 섬식 승강장 위에 빔 가운데 기둥. 없으면 그대로 |

- 25m 는 BVE 블록 단위다. 곡선·구배·구조물이 블록마다 정의되고, 측점→블록은 `get_block_index`.
- `Alignment`(`core/alignment/alignment.py`): 측점 → 좌표(`point`)·계획고(`elevation`)·오프셋 점(`offset_point`)·방위, 곡선·구배 조회.

### 구조물 (xlsx)

`교량`, `터널` 시트에 구간(이름, 시작 측점, 끝 측점). 그 밖은 토공. `isbridge_tunnel(pos, structure_list)`.

### 구간 위치 지정 (실행 설정, 선택)

실제 노선의 에어조인트·에어섹션 위치를 넣으면 자동 배치가 그 구간 전주를 먼저 고정하고 나머지를 경간 규칙으로 채운다.
비우면 1600m 배수마다 에어조인트 (`core/section_layout.py`). GUI: 설정의 '구간 위치 지정…', 헤드리스: `sections`.

| 항목 | 내용 |
|---|---|
| `kind` | `airjoint_2span`·`airjoint_2span_double_pole`·`airsection_single`·`airsection_double` (없으면 실행 설정의 에어조인트 단주/복주) |
| `pos` | 구간 중앙 측점 — 5개 구간은 3호주, 이중 에어섹션(8개)은 가운데 경간의 중점 |
| `span` | (선택) 구간 안 경간을 모두 이 값으로. 없으면 측점별 최대 경간(자동 배치 규칙)으로 중앙에서 양쪽 |
| `positions` | (선택) 구간 전주 측점 전부 — 주면 `pos`·`span` 무시 |

배치 범위 밖·구간끼리 겹침·전차선 경간표에 없는 구간 안 경간은 실행 전 오류, 설계 최대 경간 초과는 로그 경고.
터널 갱구 고정 전주가 구간(± 10m)과 겹치면 빼고 구간 전주를 쓴다 (로그 알림). 복선은 두 선로에 같은 구간.

```json
"sections": [{"pos": 5000}, {"kind": "airsection_single", "pos": 12000, "span": 50},
             {"positions": [20880, 20930, 20980, 21030, 21080]}]
```

### 인덱스 라이브러리

BVE `.freeobj(N)` 인덱스 ↔ 오브젝트 이름·경로 (`xref_module/index_libmgr.IndexLibrary`, 열 `인덱스, 파일명, 경로`).

- GUI: Google 스프레드시트 `freeobj` 시트 — 새로 배치할 때마다, 그리고 "인덱스 라이브러리 갱신" 때 받는다 (`xref_module/index_source.py`). 받을 때마다 `~/.decatsbve/index_library.csv` 에 사본을 두고, 인터넷이 안 되면 그 사본으로 배치한다. `.dat` 에는 그 노선의 라이브러리가 들어 있다
- 헤드리스: 구글 드라이브에서 내려받은 통합 인덱스 xlsx(`freeobj` 시트), 위 시트를 내보낸 CSV, 또는 노선의 `.freeobj(N) 경로` 목록 txt (`xref_module/index_source.load_index_library`)
- 경로는 BVE Object 폴더 기준 → 미리보기가 같은 이름 오브젝트를 폴더로 구분해 찾는 데 쓴다.
- 새 오브젝트를 데이터셋에 쓰면 라이브러리(시트·txt)에도 같은 인덱스를 추가해야 이름이 나온다.

### 데이터셋 (설계 기준)

표준: `config/railway_{150,250,350}.JSON` + `config/spandata_{150,250,350}.xlsx` (설계속도별, 항상 소스 폴더 `config/` 에서 읽음).
커스텀: 데이터셋 편집기에서 저장한 JSON + xlsx 를 "커스텀 모드"로 지정. 읽기는 `dataset/dataset_getter.DatasetGetter`.

| 키 | 내용 |
|---|---|
| `design` | `speed`, `prefix` |
| `mast.index` | `일반개소`/`평행개소` × 구조물 → 기둥 인덱스 (터널은 하수강) |
| `mast.gauge` | 구조물별 건식게이지 (m) |
| `mast.foundation` | 구조물별 기초 |
| `guy` | 지선 끝 기초 (`core/parts/guy_foundation.py`): 지선·봉강지선 끝이 `structures` 구조물에 닿으면 그 자리에 `foundation.<구조물>` 기초 (없으면 `mast.foundation` 의 그 구조물 기초). 표준: 교량 626 `교량기초`, 토공 1126 `지선기초_토공` (지선은 1125 `봉강지선_본체` — 674 에서 앵커 블록을 뺀 것). `foundation_distance` 전주 ~ 기초 원점 선로 방향 거리, 숫자 또는 구조물별 (교량 6.9, 토공 7.274). 없으면 교량만 6.9 (구버전 지선 674 는 토공 블록이 한 몸) |
| `tunnel_poles` | 터널 전주 배치 (`utils/comom_util.tunnel_pole_ranges`, `AutoRunner.run`): `portal_distance` 갱구에서 터널 안쪽 고정 전주 거리 m (없으면 5, 모든 급). `stagger` 복선 터널 안(두 고정 전주 사이, 고정 전주 포함) 트랙별 전주 이동 m, 정수·`portal_distance` 이하 — 350급 `{"main": -5, "sub": 5}` (본선(하선)·상선 브래킷 엇갈림). 없으면 엇갈림 없음. `shared_hanger` true 면 복선 터널 일반개소·에어조인트·에어섹션 전주를 가운데 하수강 하나에 (편위 그대로, 곡선당김금구 훅(F형은 조가선 지지금구)이 브래킷 파이프 범위 안일 때만 — `core/pole/tunnel_shared_hanger.py`, 150·250급 true), 없으면 선로마다 하수강 |
| `airjoint.tunnel_anchor` | 터널 에어조인트 1·5호주 인류 (`core/airjoint/tunnel_anchor.py`): `offset` 복선 선로중심 ~ 장력장치 거리 m (건식게이지 반대편 = 측면 쪽, 기본 1.0), `along` 장력장치를 브래킷 전주에서 에어조인트 바깥쪽으로 옮기는 거리 m (정수, 단선·복선, 150·250 = 5, 기본 0), `hanger` 장력장치를 매다는 터널 하수강 인덱스 (null 이면 `mast.index.일반개소.터널`; 150·250 = 1127 도면 전용 메시), `hanger_rotation` 하수강 회전 `mast`(기둥 방향) / `anchor`(장력장치와 같이). 단선 터널은 `along` 만 (`along` 0 이면 그대로) |
| `mast.foundation_level` | 구조물별 기초 상단 높이 (RL 레일 상면 기준, m — 토공 −0.381, 교량 0, 터널 0). 기초 `top`·기둥 `base` 포트를 여기에 맞춤 (`config/parts.json`, docs/port_assembly.md). 없으면 기본값 |
| `config/parts.json` | 부품 카탈로그 — 오브젝트 이름별 포트(기둥 `base`, 기초 `top` …). 사용자 덧씌움 `~/.decatsbve/parts.json`. 점검 `python -m tools.parts check` |
| `mast.band.index` / `yoffset` | `가동브래킷용`(상부·하부)·`완철용`·`기타` × 규격(P10/P12/H…) → 밴드 인덱스·높이 |
| `bracket.index` | `일반개소`/`에어조인트`/`에어섹션`/`F브래킷` × 구조물 × I/O |
| `bracket.fitting` | 전차선지지금구·조가선지지금구(일반용·에어조인트용·무효인상용)·곡선당김금구(I/O/F × L/R) |
| `feeder`, `spreader` | 구조물별 급전선설비, 평행틀(1m·1.6m) — 귀 간격이 그 급의 브래킷 고리 간격(밴드간격 H)과 같아야 함 (150급 1780~1783, 250급 531~535) |
| `equipment` | 장력장치·지선·인류장치·장간애자·흐름방지장치·봉강지선 인덱스 (없으면 이전 고정값) |
| `wire.offset` / `system_height` | 전차선 높이(CW), AF·FPW 위치(x, y), 구조물별 가고 |
| `airjoint` / `airsection` | `offset`(F형·AJ형/AS형 시점·중간·끝 x, y), `bracket_height`(F형 브래킷 인상 — 평행틀 F 취부 구멍 50mm 간격에 맞출 것: 150급 0.3·0.35) |
| `mast.band.index.보호선용` | 보호선 타입 B 독립 밴드 인덱스 `{P10: 1113, P12: 1114}` (없으면 이 기본값) |
| `wire.parametric` | 소수 경간 파라메트릭 전선 (`core/wire/parametric_wire.py`, 없으면 기본값): `index_start` 생성 인덱스 시작(5000, 전선 종류 × 길이 칸으로 고정 배정 — 다른 생성 인덱스 시작 번호가 그 범위에 들면 데이터셋 오류), `object_dir`(`DeCATSBVE\전선`), `snap` 정수 길이에서 이 거리 이내면 라이브러리 전선 그대로(0.05m), `step` 길이 묶음(0.1m), `max_objects` 생성 오브젝트 종류 상한(1000, 넘는 것은 반올림 길이 전선 + 오류) |
| `wire.fpw_mount` | 보호선 지지 방식 `A`(가동브래킷 하부 밴드에 같이, 표준 — 밴드 `fpw` 포트를 따름) / `B`(독립 밴드, 데이터셋 값). 없으면 `A` |
| `airjoint.double_pole` | 복주 `spacing`(m), `feeder`(both/front). 실행 설정 입력이 우선 |
| `station` | 정거장구간: `gauge`(3.5), `mast`(type·spec·length = 강관주·P12·9m), `middle_pole_min_spacing`(6 — 정거장별로 덮어쓸 수 있음: 정거장 편집기 "중간 기둥 간격", headless `stations` 규칙 `middle_spacing`), `beam`(형식별 `max_length`·`max_length_with_hanger`), `bracket_gauge`(2.1), `bracket`(I/O), `hanger`, `hanger_y`(빔 형식별 하수강 높이 — 선택, 저장소 데이터셋엔 없음(코드 기본값 트러스라멘빔 4.815). 하수강이 부품 카탈로그에 없을 때만 — 있으면 `beam` 포트로 빔에 맞춤), `hanger_spreader`(하수강에 같은 방향 브래킷 둘을 나눠 다는 평행틀 1m·1.6m, G2.1 537·538), `platform`(`edge` 1.7 선로 중심→승강장 끝, `side_width` 6.0 상대식 승강장 폭), `custom_index_start`(3000), `custom_object_dir`, `pipe_diameter`(강관주 규격 → 지름), `beam_family`(truss/pipe), `pipe_beam`(강관빔 종별표), `beams_at_turnouts_only`(false, railway_350 true — 평행 구간은 빔 없이 개별 전주, 정거장별 '빔 범위'), `bracket_pairing`(outer 기본/nearest/left), `single_track_support`(hanger/column) — 브래킷 설치 규칙 기본값, `max_track_gap`(15, 정거장 선로로 볼 이웃 선로 간격), `turnout_min_spacing`(10, 이보다 가까운 분기주축은 빔 하나), `same_track_gap`(2.5, 이 안에 붙은 레일은 한 선로 — 두 번째 브래킷), `track_height_tolerance`(0.3, 선로로 볼 레일 높이 차), `auto_min_positions`(3)·`auto_merge_gap`(1) — 자동 판정, `crossover`(건넘선 `max_length`·`match_tolerance`·`join_distance`·`insulator`·`fitting`·`anchor_spans` 3 — 인류까지 경간 수, 0 이면 인류 없음), `feeder`(빔 위 전주대용물 `mode` single/double, `frame`·`frame_double` 빔 형식별, `offset`·`frame_base`·`af_height`·`af_height_double`·`af_spacing`) |
| spandata xlsx | 시트 `토공전차선`·`터널전차선`·`무효용조가선`·`무효용전차선`·`급전선`·`보호선`, 열 `이름·전선종류·길이·인덱스·가고` — 경간 길이 → 전선 오브젝트 |

데이터셋 편집기(`core/dataset_edit.py`)의 검사가 필수 키·타입·경간표를 확인한다.

### 사용자 설정 (PC 별)

`~/.decatsbve/settings.json` (`file_io/user_settings.py`, 환경변수 `DECATSBVE_SETTINGS` 로 위치 변경).
- `bve_object_root`: BVE Object 폴더 (미리보기·도면이 오브젝트를 찾는 곳, 기본 `D:\BVE\루트\Railway\Object`)

## 출력

| 출력 | 파일 | 코드 |
|---|---|---|
| BVE CSV | `전주.txt`, `전차선.txt` (복선: `상선전주.txt`, `상선전차선.txt`; 정거장 다선 선로는 아래 `정거장명.txt` 에) — `측점,.freeobj 레일;인덱스;x;y;yaw…`. 레일은 `core/tracks.rail_index` | `bve/bvecsv.py`, 저장 뒤 번호 겹침 확인 `bve/index_conflicts.py`, 노선에 등록되지 않았거나 파일이 없는 오브젝트 확인 `bve/missing_objects.py` (노선 폴더 `Railway\Route\<노선>` 을 알 때) |
| 도면 | `평면도.dxf`, `종단면도_본선.dxf` (복선 `종단면도_상선.dxf`), 350급 `가동브래킷단면도_<트랙>.dxf`, 정거장마다 `정거장단면도_<정거장명>.dxf`, 터널 갱구 빔이 있으면 `터널갱구빔단면도.dxf` (단면마다 기둥·빔·선로·하수강·브래킷(350급은 계산 기하, 그 밖은 전차선 위치)·기둥·선로 간격, 이름은 정거장 CSV 와 같음) — 'CSV 저장' + '도면 작성 (DXF)' | `core/drawing/` |
| 정거장 | 정거장마다 `정거장명.txt` 하나 — 단면(기둥·빔, 레일 0 기준) + 그 정거장 다선 선로(railN)의 전주·전선 (같은 레일 번호를 여러 정거장이 쓰면 측점으로 나눔), `정거장오브젝트.txt`(새 인덱스 길이별 기둥·빔 목록 — 노선 Structure 에 추가) — 'CSV 저장'. 헤드리스는 `station.txt`·`railN_*.txt` 와 함께 `stations/정거장명.txt`. 터널 갱구 빔(정거장 편집기 '갱구 빔 설치', 헤드리스 `tunnel_portal_beam`)은 정거장과 따로 `터널갱구.txt` (`core/station/tunnel_portal.py`) | `bve/station_csv.py` |
| 소수 경간 전선 | `전선오브젝트.txt`(생성 인덱스 목록 — 노선 Structure 에 추가) + 메시 `DeCATSBVE\전선\*.csv` (같은 종류의 가까운 정수 길이 라이브러리 메시 끝에 `ScaleAll, 1, 1, 비율`, 텍스처는 상대 경로로). 헤드리스도 같은 이름 — 'CSV 저장' | `bve/wire_parametric_files.py` |
| 350급 가동브래킷 | `가동브래킷오브젝트.txt`(계산 제원 파라메트릭 브래킷 목록, 인덱스 12000~ — 노선 Structure 에 추가) + 메시 `DeCATSBVE\브래킷\*.csv` (BVE Object 폴더 설정 시 그 아래). 헤드리스 `bracket350_objects.txt` — 'CSV 저장' | `bve/bracket350_files.py` |
| 350급 H형강주 | `전주오브젝트.txt`(계산 길이 파라메트릭 전주 목록, 인덱스 11900~ — 노선 Structure 에 추가) + 메시 `DeCATSBVE\전주\*.csv` (BVE Object 폴더 설정 시 그 아래). 헤드리스 `mast350_objects.txt` — 'CSV 저장' | `bve/bracket350_files.py` |
| 물량표 | `물량표.csv` (엑셀용 UTF-8 BOM) — 유틸리티 '물량표 저장'. 트랙별 전주 구성품·전선 + 정거장마다(`정거장 <이름>`) 기둥·빔 형식·오브젝트별 개수·총 길이 (이름·인덱스는 정거장 CSV 와 같음), 그 정거장 다선 선로는 `정거장 <이름> / 선로 N` (같은 레일 번호를 여러 정거장이 쓰면 측점으로 나눔), 터널 갱구 빔 기둥·빔은 `터널 갱구 빔`. 순서: 본선·상선 → 정거장마다 기둥·빔, 그 정거장 선로 | `core/quantities.py` |
| 전주 미리보기·DXF | 선택 전주 단면(정면) — 배치도 '전주 미리보기'·'도면 저장' | `xref_module/preview/`, `xref_module/dxf_controller/` |
| 데이터 저장 | `.dat` (runner pickle) | `file_io/filemanager.py` |
| 헤드리스 | 위 CSV(`main_pole.txt` 등) + `wires.json`(검증용) + `summary.json` + `run.log` (+ `--dxf`, `--bom`) | `tools/headless.py` |

미리보기 오브젝트 찾는 순서: 인덱스 라이브러리 경로 → BVE Object 폴더 → 저장소 `assets/preview/` (대소문자 무시) → 이름 검색.
배경(레일·건축한계·선로중심선·노반)은 Object 폴더 → `assets/preview/`. `assets/preview/README.md` 참고.
