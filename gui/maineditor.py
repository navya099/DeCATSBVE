import tkinter as tk
from tkinter import ttk, messagebox
from tkinter.filedialog import askopenfilename

from core.model_rebuilder import alignment_for, rebuild
from core.pole import pole_edit
from core.pole import pole_units
from core.tracks import sort_tracks, track_keys, track_label, track_sort_key
from event.events import MODEL_CHANGED, POLE_SELECTED, POLES_SELECTED, WIRE_SELECTED
from gui.bulk_edit_dialog import BulkEditDialog
from gui.flow import FlowFrame
from gui.pole_add_ui import PoleADDUI
from gui.pole_assembler import PoleEditor
from gui.renumber_dialog import RenumberDialog
from gui.respan_dialog import RespanDialog
from gui.section_editor import SectionEditor
from gui.wireeditor import WireEditor
from vms.editable_pole import EditablePole
from vms.editable_wires import EditableWire


class AutoPoleEditor(tk.Frame):
    def __init__(self, runner, events=None, master=None):
        super().__init__(master)
        self.original_pos = None
        self.selected_wire = None
        self.runner = runner
        self.events = events

        self.editable_poles = {}
        self.editable_wires = {}
        # 이벤트 바인딩
        self.selected_pole = None
        if self.events:
            self.events.bind(MODEL_CHANGED, self.on_model_changed)

        # Notebook: 트랙마다 탭 (본선·상선은 항상, 다선 선로(railN)는 데이터에 있을 때 — core/tracks.py)
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)
        self.trees = {}          # 트랙 → Treeview
        self._tab_tracks = []    # 탭 순서의 트랙 키
        self._ensure_tabs()

        # 데이터 로딩
        self.load_data()

        # Entry + 버튼 영역 (공통) — 표보다 먼저 자리를 잡고(아래쪽), 폭이 모자라면 줄을 넘긴다 (gui/flow.py)
        bottom = tk.Frame(self)
        bottom.pack(side="bottom", fill="x", before=self.notebook)
        frame_controls = FlowFrame(bottom)
        frame_controls.pack(fill="x", pady=5)
        #tk변수
        self.entry_post_number_var = tk.StringVar()
        self.entry_pos_var = tk.DoubleVar()
        self.entry_gauge_var = tk.DoubleVar()
        self.entry_structure_var = tk.StringVar()
        self.entry_section_var = tk.StringVar()
        self.entry_base_type_var = tk.StringVar()

        def field(label, var):
            group = frame_controls.group()
            tk.Label(group, text=label).pack(side="left")
            entry = ttk.Entry(group, width=10, state="readonly", style="Readonly.TEntry", textvariable=var)
            entry.pack(side="left")
            frame_controls.add(group)
            return entry

        self.entry_post_number = field("전주번호", self.entry_post_number_var)
        self.entry_pos = field("측점", self.entry_pos_var)
        self.entry_gauge = field("건식게이지", self.entry_gauge_var)
        self.entry_structure = field("구조물", self.entry_structure_var)
        self.entry_section = field("구간", self.entry_section_var)
        self.entry_base_type = field("기본 타입", self.entry_base_type_var)

        # 버튼
        buttons = FlowFrame(bottom)
        buttons.pack(fill="x")
        # 되돌리기·다시 실행 (메인 창이 undo_handler/redo_handler 를 연결, 버튼 글자·상태도 메인 창이 갱신)
        self.undo_handler = self.redo_handler = None
        self.btn_undo = tk.Button(buttons, text="↶ 되돌리기", state="disabled",
                                  command=lambda: self.undo_handler and self.undo_handler())
        self.btn_redo = tk.Button(buttons, text="↷ 다시 실행", state="disabled",
                                  command=lambda: self.redo_handler and self.redo_handler())
        buttons.add(self.btn_undo)
        buttons.add(self.btn_redo)
        for text, command in (("전주 상세 편집", self.open_equipment_editor),
                              ("전선 상세 편집", self.open_wire_editor),
                              ("전주 추가", self.add_pole),
                              ("전주 삭제", self.delete_pole),
                              ("일괄 편집…", self.open_bulk_edit),
                              ("경간 재배치…", self.open_respan),
                              ("전주번호 정리…", self.open_renumber),
                              ("파일에서 전주 추가", self.add_pole_with_file),
                              ("구간 편집 (에어조인트·에어섹션·흐름방지)", self.open_section_editor),
                              ("정거장 편집", self.open_station_editor)):
            buttons.add(tk.Button(buttons, text=text, command=command))

    # ── 트랙 탭 ─────────────────────────────────────
    COLUMNS = ("전주번호", "측점", '경간', "건식게이지", "구조물", "구간",
               "기본 타입", '곡선반경', '구배', '캔트', '계획고')

    @property
    def tree_main(self):
        return self.trees['main']

    @property
    def tree_sub(self):
        return self.trees['sub']

    def _ensure_tabs(self):
        """본선·상선 + 데이터에 있는 다선 선로 트랙마다 탭 (없는 것은 추가, 없어진 다선 선로 탭은 제거)"""
        tracks = sort_tracks({'main', 'sub', *track_keys(self.runner)} if self.runner else {'main', 'sub'})
        for track in [t for t in self._tab_tracks if t not in tracks]:   # 없어진 다선 선로 (정거장 삭제 등)
            index = self._tab_tracks.index(track)
            self.notebook.forget(index)
            self.trees.pop(track).master.destroy()
            self._tab_tracks.pop(index)
        for track in tracks:
            if track in self.trees:
                continue
            frame = tk.Frame(self.notebook)
            tree = ttk.Treeview(frame, columns=self.COLUMNS, show="headings")
            tree.pack(fill="both", expand=True)
            for col in self.COLUMNS:
                tree.heading(col, text=col)
                tree.column(col, width=100, anchor="center")
            tree.bind("<Double-1>", lambda e, t=track: self.edit_tree_cell(e, t))
            tree.bind("<ButtonRelease-1>", lambda e, t=track: self.on_tree_click(e, t))
            self.trees[track] = tree
            # 탭 순서 = 트랙 순서
            position = sum(1 for t in self._tab_tracks if track_sort_key(t) < track_sort_key(track))
            if position >= len(self._tab_tracks):
                self.notebook.add(frame, text=track_label(track))
            else:
                self.notebook.insert(position, frame, text=track_label(track))
            self._tab_tracks.insert(position, track)

    def _select_tab(self, track):
        self.notebook.select(self._tab_tracks.index(track))

    def on_tree_click(self, event, track):
        tree = self.trees[track]
        selected_item = tree.selection()
        if not selected_item:
            return


        # load_selected 호출
        self.load_selected()

    def load_data(self):
        if not self.runner:
            print("runner가 아직 초기화되지 않았습니다.")
            return

        if not self.runner.poledata:
            print("poledata가 아직 초기화되지 않았습니다.")
            return

        self.refresh_tree()

    def _fill_tree(self, track):
        """트랙 테이블 채우기: 실제 전주 단위 (복주는 앞 '-F' / 뒤 '-B' 두 행, 측점도 각 전주 위치).
        행 iid = PoleUnit.key (전주 uid + 앞/뒤) → 선택·편집·삭제는 iid 로 전주를 찾는다."""
        tree = self.trees[track]
        for row in tree.get_children():
            tree.delete(row)
        for unit in pole_units.track_units(self.runner.poledata.get(track, [])):
            pole = unit.pole
            tree.insert("", "end", iid=unit.key, values=(
                unit.label, unit.station, pole.span, pole.gauge,
                pole.structure, self._section_cell(pole), pole.base_type,
                pole.radius, pole.pitch, pole.cant, pole.z
            ))

    def unit_of_row(self, track, iid):
        """테이블 행 → PoleUnit (전주, 앞/뒤)"""
        return pole_units.find_unit(self.runner.poledata.get(track, []), iid)


    @staticmethod
    def _section_cell(pole):
        """테이블 '구간' 열: 에어조인트/에어섹션 구간, 흐름방지 위치, 일반개소는 None"""
        if pole.section:
            return pole.section
        return getattr(pole, 'flowstop', None)

    # ── 데이터 변경 공통 처리 ─────────────────────────
    def _current_track(self):
        return self._tab_tracks[self.notebook.index(self.notebook.select())]

    def commit_change(self, message=None):
        """runner.poledata 를 고친 뒤 호출: 파생 데이터 재계산 → MODEL_CHANGED 로 모든 화면 갱신.
        재계산에서 새로 빠진 전선이 생기면 경고"""
        before = set(getattr(self.runner, 'wire_errors', None) or [])
        rebuild(self.runner)
        if message:
            self.runner.log(message)
        new_errors = [e for e in (self.runner.wire_errors or []) if e not in before]
        if new_errors:
            for e in new_errors:
                self.runner.log(f'⚠️ {e}')
            messagebox.showwarning('전선 생성 오류', '편집 후 다음 경간의 전선이 만들어지지 않았습니다.\n\n'
                                   + '\n'.join(new_errors[:15])
                                   + (f'\n… 외 {len(new_errors) - 15}건' if len(new_errors) > 15 else ''))
        self.notify_model_changed()

    def notify_model_changed(self):
        if self.events:
            self.events.emit(MODEL_CHANGED)
        else:
            self.on_model_changed()

    def on_model_changed(self):
        """편집용 래퍼(EditablePole/Wire) 재생성, 테이블 갱신, 선택 전주 유지"""
        selected = self.selected_pole.pole if self.selected_pole is not None else None
        selected_which = getattr(self.selected_pole, 'which', None)
        selected_wire = ((self.selected_wire.wire.track_name, self.selected_wire.wire.pos)
                         if self.selected_wire is not None else None)
        self.create_epoles()
        self.create_ewires()
        self.refresh_tree()
        self.selected_pole = None
        self.selected_wire = None
        if selected_wire is not None:
            track, pos = selected_wire
            self.selected_wire = next((w for w in self.editable_wires.get(track, []) if w.wire.pos == pos), None)
            if self.selected_wire is not None and self.events:
                self.events.emit(WIRE_SELECTED, self.selected_wire)  # 전선 편집기도 새 값으로
        if selected is not None:
            for epoles in self.editable_poles.values():
                found = next((e for e in epoles if e.pole is selected), None) or next(
                    (e for e in epoles if e.pole.uid == getattr(selected, 'uid', None)), None)   # 되돌리기: 새 객체
                if found:
                    found.which = selected_which if getattr(selected, 'twin', None) is not None else None
                    self.selected_pole = found
                    if self.events:
                        self.events.emit(POLE_SELECTED, found)  # 다른 화면도 새 래퍼로 갱신
                    break

    def refresh_tree(self):
        if not self.runner.poledata:
            return
        self._ensure_tabs()
        for track in self._tab_tracks:
            self._fill_tree(track)

    def load_selected(self):
        selected_epoles = []
        selected_ewires = []

        track = self._current_track()
        for sel in self.trees[track].selection():
            epole, ewire = self._handle_selection(sel, track=track)
            if epole:
                self.selected_pole = epole
                selected_epoles.append(epole)
                # 다른 트랙의 같은 측점 전주도 함께 (본선 ↔ 상선 등)
                for other, epoles in self.editable_poles.items():
                    if other == track:
                        continue
                    same = next((e for e in epoles if e.pole.pos == epole.pole.pos), None)
                    if same:
                        selected_epoles.append(same)
            if ewire:
                self.selected_wire = ewire
                selected_ewires.append(ewire)

        # 이벤트 발행
        if self.events and selected_epoles:
            # 1. 단일 전주 이벤트 (현재 탭에서 선택된 epole)
            self.events.emit(POLE_SELECTED, self.selected_pole)
            # 2. 복수 전주 이벤트 (본선+상선 두 개 epole)
            self.events.emit(POLES_SELECTED, selected_epoles)
            #전선 선택 이벤트
            self.events.emit(WIRE_SELECTED, self.selected_wire)


    def _handle_selection(self, iid, track, fill_entry=True):
        """테이블 행(iid) → (EditablePole, EditableWire). 복주 행이면 EditablePole.which 에 앞(0)/뒤(1)"""
        tree = self.trees[track]
        post_number, station, span, gauge, structure, section, base_type, radius, pitch, cant, z = \
            tree.item(iid)["values"]
        unit = self.unit_of_row(track, iid)
        if unit is None:
            return None, None
        pos = unit.pole.pos
        epole = next((e for e in self.editable_poles.get(track, []) if e.pole is unit.pole), None)
        if epole is not None:
            epole.which = unit.which
        ewire = next((w for w in self.editable_wires.get(track, []) if w.wire.pos == pos), None)

        if fill_entry and epole:
            self.original_pos = pos
            self.entry_post_number_var.set(post_number)
            self.entry_pos_var.set(station)
            self.entry_gauge_var.set(gauge)
            self.entry_structure_var.set(structure)
            self.entry_section_var.set(section)
            self.entry_base_type_var.set(base_type)

        return epole, ewire

    def create_epoles(self):
        # EditablePole 리스트 생성
        self.editable_poles = {track: [] for track in (self.runner.poledata or {})}
        if not self.runner.poledata:
            print('poledata is empty')
            return

        for track_name, poles in self.runner.poledata.items():
            prev_epole = None
            for pole in poles:
                epole = EditablePole(
                    pole,
                    self.runner.structure_list,
                    self.runner.curvelist,
                    self.runner.pitchlist,
                    alignment_for(self.runner, track_name),
                    prev_pole=prev_epole
                )
                self.editable_poles[track_name].append(epole)
                if prev_epole:
                    prev_epole.next_pole = epole
                prev_epole = epole

    def create_ewires(self):
        # EditableWire 리스트 생성
        self.editable_wires = {track: [] for track in (self.runner.wire_data or {})}
        if not self.runner.wire_data:
            print('wire_data is empty')
            return
        for track_name, wires in self.runner.wire_data.items():
            prev_ewire = None
            for wire in wires:
                ewire = EditableWire(
                    wire,
                    self.runner.structure_list,
                    self.runner.curvelist,
                    self.runner.pitchlist,
                    alignment_for(self.runner, track_name),
                    prev_wire=prev_ewire
                )
                self.editable_wires[track_name].append(ewire)
                if prev_ewire:
                    prev_ewire.next_wire = ewire
                prev_ewire = ewire

    def apply_cell_edit(self, pole, col_index, text):
        """표 셀 편집 반영: 0 전주번호, 1 측점, 3 건식게이지, 6 기본 타입. 반환: 안내 문구 목록"""
        alignment = alignment_for(self.runner, pole.track)
        notices = []
        if col_index == 0:
            pole_edit.rename(self.runner, pole, text)
        elif col_index == 1:
            notices = pole_edit.move_pole(self.runner, pole, float(text), alignment)
        elif col_index == 3:
            _, notices = pole_edit.set_gauge(self.runner, pole, float(text), alignment)
        elif col_index == 6:
            notices = pole_edit.set_base_type(self.runner, pole, text, alignment)
        else:
            raise ValueError('이 열은 편집할 수 없습니다.')
        self.commit_change()
        return notices

    def open_equipment_editor(self):
        """선택한 전주로 전주 상세 편집기 열기 (이후 편집기 선택을 따라감)"""
        return PoleEditor(self.runner, self.events, selection=self.selected_pole)

    def open_station_editor(self):
        """정거장 편집기 (정거장 범위 추가·삭제)"""
        from gui.station_editor import StationEditor
        return StationEditor(self.runner, self.events)

    def open_section_editor(self):
        """구간 편집기 열기 (선택한 전주 = 추가할 구간의 시작 전주, 이후 편집기 선택을 따라감)"""
        return SectionEditor(self.runner, self.events, selection=self.selected_pole, focus_callback=self.focus_pole)

    def select_unit(self, track, key):
        """전주 단위 행(PoleUnit.key) 선택 — 배치도 클릭 선택에서 호출. 다른 화면에 선택 이벤트를 보냄"""
        tree = self.trees.get(track)
        if tree is None or not tree.exists(key):
            return False
        self._select_tab(track)
        tree.selection_set(key)
        tree.see(key)
        self.load_selected()
        return True

    def focus_pole(self, track, pos):
        """테이블에서 해당 전주를 선택하고 다른 화면에도 선택을 알림"""
        tree = self.trees.get(track)
        if tree is None:
            return False
        self._select_tab(track)
        for item in tree.get_children():
            unit = self.unit_of_row(track, item)
            if unit is not None and float(unit.pole.pos) == float(pos):
                tree.selection_set(item)
                tree.see(item)
                self.load_selected()
                return True
        return False

    def open_wire_editor(self):
        """선택한 경간으로 전선 상세 편집기 열기 (이후 편집기 선택을 따라감)"""
        return WireEditor(self.runner, self.events, selection=self.selected_wire)

    def add_pole(self):
        track = self._current_track()
        al = alignment_for(self.runner, track)

        # 기본값: 선택한 전주 뒤 (없으면 마지막 전주 뒤)
        after = None
        selected = self.trees[track].selection()
        if selected:
            unit = self.unit_of_row(track, selected[0])
            after = unit.pole if unit is not None else None
        poles = self.runner.poledata.get(track, []) or []
        try:
            defaults = pole_edit.suggest_new_pole(self.runner, track, after=after or (poles[-1] if poles else None))
        except Exception:  # noqa: BLE001 - 기본값을 못 정해도 입력창은 연다
            defaults = None

        #UI열기
        addui = PoleADDUI(defaults)
        self.wait_window(addui)  # 입력창 닫힐 때까지 대기
        values = addui.comfirm()

        if not values:  # 취소 시
            return
        try:
            new_pole, notices = pole_edit.add_pole(self.runner, track, values['pos'], values['post_number'],
                                                   values['gauge'], values['base_type'], al)
        except ValueError as e:
            messagebox.showerror('전주 추가 불가', str(e))
            return
        self.commit_change(f'전주 추가 성공 {new_pole.post_number} at {new_pole.pos}')
        if notices:
            messagebox.showwarning('전주 추가', '\n'.join(notices))

    def open_respan(self):
        """경간 재배치 창: 두 행 이상 고르면 첫·끝 전주, 한 행이면 그 전주를 둘러싼 고정 전주 사이가 기본 범위"""
        track = self._current_track()
        poles = self.runner.poledata.get(track, []) if self.runner else []
        if len(poles) < 2:
            messagebox.showinfo('경간 재배치', '전주가 두 개 이상 있어야 합니다.')
            return
        units = [self.unit_of_row(track, iid) for iid in self.trees[track].selection()]
        chosen = [u.pole for u in units if u is not None]
        if len(chosen) >= 2:
            ordered = sorted(chosen, key=poles.index)
            start, end = ordered[0], ordered[-1]
        else:
            start, end = pole_edit.respan_range(self.runner, chosen[0] if chosen else poles[0])
            if start is end:
                start, end = poles[max(0, poles.index(start) - 1)], start
        self.respan_dialog = RespanDialog(self, track, start, end)

    def open_bulk_edit(self):
        """여러 전주 일괄 편집: 지금 탭에서 고른 행들 (Shift·Ctrl 클릭으로 여러 개)"""
        if not self.runner:
            return
        track = self._current_track()
        units = [self.unit_of_row(track, iid) for iid in self.trees[track].selection()]
        poles = [u.pole for u in units if u is not None]
        if not poles:
            messagebox.showinfo('일괄 편집', '편집할 전주를 테이블에서 고르세요 (Shift·Ctrl 클릭으로 여러 개).')
            return
        self.bulk_dialog = BulkEditDialog(self, poles)

    def open_renumber(self):
        """전주번호 정리 창 (기본: 데이터가 있는 모든 트랙)"""
        if not self.runner or not any(self.runner.poledata.values()):
            return
        self.renumber_dialog = RenumberDialog(self)

    def delete_pole(self):
        track = self._current_track()
        tree = self.trees[track]
        poles = self.runner.poledata.get(track, [])

        selected_item = tree.selection()
        if selected_item:
            unit = self.unit_of_row(track, selected_item[0])
            if unit is None:
                return
            pole = unit.pole
            post_number = pole.post_number
            try:
                notices = pole_edit.delete_pole(self.runner, pole)
            except ValueError as e:
                messagebox.showerror('전주 삭제 불가', str(e))
                return
            if self.selected_pole is not None and not any(p is self.selected_pole.pole for p in poles):
                self.selected_pole = None
            self.commit_change(f'전주 삭제 {post_number}')
            if notices:
                messagebox.showwarning('전주 삭제', '\n'.join(notices))


    def edit_tree_cell(self, event, track):
        tree = self.trees[track]
        region = tree.identify("region", event.x, event.y)
        if region != "cell":
            return

        row_id = tree.identify_row(event.y)
        col_id = tree.identify_column(event.x)
        if not row_id or not col_id:
            return

        # 편집 불가능한 열 제한
        # 수정 불가 열: 경간, 구조물, 구간(구간 편집기에서만), 곡선반경, 구배, 캔트, 계획고
        non_editable_cols = [2, 4, 5, 7, 8, 9, 10]
        col_index = int(col_id.replace("#", "")) - 1
        if col_index in non_editable_cols:
            return

        item = tree.item(row_id)
        old_value = item["values"][col_index]

        # 구간(에어조인트·에어섹션) 전주는 표에서 다시 만들면 일반개소 구성품으로 바뀌므로 막음
        unit = self.unit_of_row(track, row_id)
        pole = unit.pole if unit is not None else None
        if pole is None:
            return
        if pole.section is not None:
            messagebox.showinfo('전주 편집', f'{pole.post_number} 은(는) {pole.section} 전주입니다.\n'
                                           "구간 전주는 '구간 편집'에서 구간을 삭제한 뒤 편집하세요.")
            return

        # 원래 값 저장
        self._editing_info = {
            "tree": tree,
            "row_id": row_id,
            "col_index": col_index,
            "old_value": old_value
        }

        # 셀 위치 계산
        x, y, width, height = tree.bbox(row_id, col_id)
        #콤보박스 리스트
        base_type_list = ['I', 'O', 'F']

        # 임시 Entry 생성
        col_index_dict = {
            0: tk.StringVar(value=old_value),
            1: tk.StringVar(value=old_value),
            3: tk.StringVar(value=old_value),
            5:tk.StringVar(value=old_value),
            6:tk.StringVar(value=old_value)
        }
        edit_var = col_index_dict.get(col_index)
        entry_dict = {
            0: ttk.Entry(tree, textvariable=edit_var),
            1: ttk.Entry(tree, textvariable=edit_var),
            3: ttk.Entry(tree, textvariable=edit_var),
            6: ttk.Combobox(tree, textvariable=edit_var,values=base_type_list)
        }


        entry = entry_dict.get(col_index)
        entry.place(x=x, y=y, width=width, height=height)

        def save_and_validate(event=None):
            """바뀐 항목만 반영 (전주를 새로 만들지 않아 구성품·전선 편집 유지)"""
            new_value = str(edit_var.get()).strip()
            names = {0: '전주번호', 1: '측점', 3: '건식게이지', 6: '기본 타입'}
            try:
                notices = self.apply_cell_edit(pole, col_index, new_value)
                self.runner.log(f'전주 편집: {pole.post_number} {names[col_index]} → {new_value}')
                if notices:
                    messagebox.showinfo('전주 편집', '\n'.join(notices))
            except (ValueError, tk.TclError) as e:
                messagebox.showerror('전주 편집 실패', str(e))
            entry.destroy()
            self.refresh_tree()
        entry.bind("<Return>", save_and_validate)
        #entry.bind("<FocusOut>", save_and_validate)
        entry.focus()

    def add_pole_with_file(self):
        """전주 배치표(엑셀: 시트 main/sub, 열 전주번호·측점·기본타입·구간)로 전주를 통째로 바꾼다"""
        xlsxname = askopenfilename(filetypes=[('Excel', '*.xlsx *.xls'), ('모든 파일', '*.*')])
        if not xlsxname:
            return
        import pandas as pd
        try:
            sheets = pd.read_excel(xlsxname, sheet_name=None)
            notices = pole_edit.load_pole_table(self.runner, sheets)
        except Exception as e:
            messagebox.showerror('전주 배치표 불러오기 실패', str(e))
            return
        self.selected_pole = None
        self.commit_change(f"엑셀 전주데이터가 로드되었습니다. 계:{len(self.runner.poledata['main'])}")
        if notices:
            messagebox.showwarning('전주 배치표', '\n'.join(notices))
