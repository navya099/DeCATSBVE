# 새 화면 (Qt) 계획

뷰포트를 화면 가운데에 두고, 테이블·속성은 옆에 붙이는 새 메인 창. 결정(2026-12): Tk 를 늘리지 않고 Qt 로 새로 만든다.
미리보기가 이미 Qt(pyqtgraph)이고, 노선 전체를 다시 그리는 속도와 3D 가 Tk+matplotlib 로는 부족하기 때문이다.

실행: `python main_qt.py [노선.dat]` (필요: `pyqtgraph`, `PyQt5`). 5단계 전까지 기본 화면은 `main.py`(Tk)이다.

## 단계

- [x] 1. 창·평면·종단·전주 테이블·속성(보기 전용), `.dat` 열기, 선택 연동, 한 칸 크게 보기
- [ ] 2. 단면·3D 뷰포트 → 4분할
- [ ] 3. 속성창 편집, 되돌리기, 뷰포트에서 전주 끌어 옮기기
- [ ] 4. 구간·전선·정거장·일괄 편집 등 나머지 창
- [ ] 5. 실행 설정·저장·도면·물량표를 옮기고 기본 화면 교체

## 구조

| 파일 | 역할 |
|---|---|
| `core/drawing/scene.py` | runner → 평면·종단 좌표 배열 (GUI 없음). 도면(DXF)과 같은 좌표인지 테스트로 확인 |
| `gui_qt/document.py` | 열린 runner 와 선택(트랙 + `PoleUnit.key`), 신호 `model_changed`·`selection_changed` |
| `gui_qt/viewports.py` | 뷰포트 공통(그리기·고르기·전주번호)과 평면·종단, 배치 `ViewportArea` |
| `gui_qt/panels.py` | 전주 테이블, 속성창 |
| `gui_qt/main_window.py` | 메인 창·메뉴·도킹 |

## 규칙

- 화면끼리 직접 부르지 않는다. 선택은 `Document.select(track, key, source)`, 갱신은 신호로만.
- 전주 객체를 붙잡아 두지 않는다. 키로 다시 찾는다 (되돌리기를 하면 전주가 새 객체가 된다).
- 편집은 기존과 같이 코어 함수 → `rebuild(runner)` → `model_changed`.
