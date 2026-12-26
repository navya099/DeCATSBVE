# 기본 화면 (Qt)

뷰포트를 화면 가운데에 두고, 테이블·속성은 옆에 붙이는 새 메인 창. 결정(2026-12): Tk 를 늘리지 않고 Qt 로 새로 만든다.
미리보기가 이미 Qt(pyqtgraph)이고, 노선 전체를 다시 그리는 속도와 3D 가 Tk+matplotlib 로는 부족하기 때문이다.

실행: `python main.py [노선.dat]` (모듈: `python -m pip install -r requirements.txt`. `PyOpenGL` 이 없으면 3D 칸에 안내만).
이전 Tk 화면은 `python main_tk.py` 로 열고, `pyqtgraph`·`PyQt5` 가 없으면 `main.py` 도 Tk 로 연다. `.dat` 는 두 화면이 같이 쓴다.

## 단계

- [x] 1. 창·평면·종단·전주 테이블·속성(보기 전용), `.dat` 열기, 선택 연동, 한 칸 크게 보기
- [x] 2. 단면·3D 뷰포트 → 4분할, 앞/다음 전주(Alt+←/→)
- [x] 3. 속성창·표 편집, 전주 추가·삭제·±1m, 평면·종단에서 끌어 옮기기, 되돌리기, `.dat` 저장 (5단계에서 당김)
- [x] 4. 전선·구간·정거장 패널(아래 탭), 일괄 편집, 경간 재배치, 전주번호 정리, 전주 배치표(엑셀)
- [x] 5. 실행 설정(구간 위치 지정·데이터셋 편집 포함)·CSV 저장·도면·물량표를 옮기고 기본 화면 교체

## 구조

| 파일 | 역할 |
|---|---|
| `core/drawing/scene.py` | runner → 평면·종단·3D 좌표 배열 (GUI 없음). 도면(DXF)과 같은 좌표인지 테스트로 확인 |
| `xref_module/preview/mesh_scene.py` | 전주·브래킷·설비·정거장 빔 메시를 단면·3D 좌표로 (GUI 없음). 미리보기 창과 같은 목록(`PreviewService.collect`)·같은 배치, 오브젝트 파일은 한 번만 읽음 |
| `gui_qt/document.py` | 열린 runner, 선택(트랙 + `PoleUnit.key`), 편집(`edit`)·되돌리기·저장, 신호 |
| `gui_qt/commands.py` | 화면의 편집 요청 → 코어 편집 함수 (입력 글자 해석, 전주는 키로 다시 찾음) |
| `gui_qt/run_dialog.py`, `section_layout.py`, `dataset_editor.py` | 실행 설정·구간 위치 지정·데이터셋 편집 창 (검사·적용은 `core/run_settings.py`·`section_layout.py`·`dataset_edit.py`) |
| `gui_qt/busy.py` | 오래 걸리는 일(배치·라이브러리 받기·저장)을 뒤에서 하고 진행 창 표시 (`run_busy`) |
| `gui_qt/dialogs.py` | 전주 추가·구성품 추가·도면 축척 입력창 |
| `gui_qt/wires.py`, `sections.py`, `stations.py` | 전선·구간·정거장 패널과 그 추가·이동·규칙 창 |
| `gui_qt/pole_dialogs.py` | 일괄 편집·경간 재배치·전주번호 정리 창 |
| `gui_qt/widgets.py` | 공통 표(`Table`)·미리보기 편집 창 틀(`EditDialog`) |
| `gui_qt/viewports.py` | 뷰포트 공통(그리기·고르기·전주번호)과 평면·종단·단면, 배치 `ViewportArea` |
| `gui_qt/view3d.py` | 3D (OpenGL): 노선 전체는 선, 보고 있는 측점 앞뒤 250m 는 실제 메시 |
| `gui_qt/panels.py` | 전주 테이블, 속성창 |
| `gui_qt/main_window.py` | 메인 창·메뉴·도킹 |

## 단면·3D 표시

- 단면은 선택 전주와 같은 측점의 모든 트랙(+정거장 기둥·빔)을 본선 기준 x 에 그린다. 점은 그 측점에서 시작하는 전선.
- 3D 의 레일·전선은 선으로만 그린다 (궤도·노반·전선 오브젝트 메시는 넣지 않음). 캔트 기울임은 단면 배경에만 있다.
- 찾지 못한 오브젝트는 제목줄 '누락 N' 에 (마우스를 올리면 목록). 오브젝트 파일을 바꾼 뒤에는 도구 > 오브젝트 파일 다시 읽기.

## 실행·저장

- 새로 배치: 설정을 검사한 뒤 새 runner 에서 배치하고, 끝나야 지금 노선과 바꾼다 — 실패하면 지금 노선·설정 창이 그대로 남는다.
  마지막 설정은 사용자 설정(`run_settings`)에, 열린 노선이 있으면 그 노선의 설정으로 창을 연다.
- 방금 배치한 노선은 저장하지 않은 상태(●)로 시작한다. 닫거나 다시 배치할 때 저장할지 묻는다.
- "다시 배치하지 않고 적용"은 데이터셋·에어조인트 방식·복주 설정만 바꾸는 편집 하나 (되돌리기 가능).
- `.dat` 를 열면 데이터셋은 지금 파일로 다시 읽고(없으면 저장된 것), 인덱스 라이브러리는 저장된 것을 쓴다 — 최신은 도구 > 인덱스 라이브러리 갱신 (편집 하나로 기록).
- BVE CSV·도면·물량표는 지금 노선을 내보내기만 한다 (`bve/export.py`, `core/drawing`, `core/quantities.py`).

## 규칙

- 화면끼리 직접 부르지 않는다. 선택은 `Document.select(track, key, source)`, 갱신은 신호로만.
- 전주 객체를 붙잡아 두지 않는다. 키로 다시 찾는다 (되돌리기를 하면 전주가 새 객체가 된다).
- 편집은 `commands` → `Document.edit(작업 이름, action)` 하나로: action 이 코어 함수를 부르고, edit 가 `rebuild` → 기록 →
  `model_changed` 를 한다. 코어가 `ValueError` 로 거부하면 바뀐 것 없이 이유를 보이고, 예상 못 한 오류면 편집 전으로 되돌린다.
- 코어가 도중에 거부할 수 있는 편집(정거장·배치표)은 `edit(…, partial=True)` — 거부돼도 마지막 기록 상태로 되돌린다.
- 전주·구간 객체를 들고 있는 미리보기 창(`EditDialog.closes_on_change`)은 메인 창을 막고, 데이터가 바뀌면 닫힌다.
  열어 두고 쓰는 창(구간·정거장 추가)은 데이터·선택이 바뀔 때마다 다시 계산한다.
- 입력 칸·마우스 처리 안에서 바로 편집하지 않는다 (`QTimer.singleShot(0, …)`) — 편집하면 표·그래프가 새로 만들어진다.
- 편집 뒤 갱신(`selection_changed(document)`)은 보던 화면 위치를 옮기지 않는다. 전체 보기는 새 노선을 열 때(`opening`)만.
