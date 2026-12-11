import os
import tempfile

import flet as ft
from flet import (
    Container, Row, Column, ListView, Card, TextField, Dropdown,
    DropdownOption, FilledButton, OutlinedButton, Icons, Image,
    Colors, Padding, Margin, BorderRadius,
    InputBorder, TextStyle, Divider, BoxFit,
    CrossAxisAlignment, MainAxisAlignment,
)
from app.config import TREE_KINDS, TREE_VARIETIES, STATUS_LOOKUP
from app.database import update_tree, add_visit, photo_to_base64
from app.views.components import (
    build_visit_card, text_pair, localized_kind, localized_status,
    LATIN_FONT,
)


class TreeEditView:
    def __init__(self, app):
        self.app = app
        self.new_photos = []
        self.from_detail = False

    def t(self, key: str) -> str:
        return self.app.t(key)

    def _font(self) -> str:
        return LATIN_FONT

    def setup(self):
        status_items = [
            DropdownOption(
                key=label,
                content=text_pair(
                    localized_status(label, "ar"),
                    localized_status(label, self.app.secondary_lang),
                    size=11,
                    secondary_size=9,
                ),
            )
            for label in STATUS_LOOKUP
        ]
        kind_items = [
            DropdownOption(
                key=kind,
                content=text_pair(
                    localized_kind(kind, "ar"),
                    localized_kind(kind, self.app.secondary_lang),
                    size=11,
                    secondary_size=9,
                ),
            )
            for kind in TREE_KINDS
        ]

        self.edit_tree_code = TextField(
            label=self.app.dtext("tree_code", size=10, secondary_size=8),
            border=InputBorder.OUTLINE,
            text_style=TextStyle(font_family=LATIN_FONT),
            read_only=True,
        )
        self.edit_kind = Dropdown(
            label=self.app.dtext("kind_required", size=10, secondary_size=8),
            options=kind_items,
            border=InputBorder.OUTLINE,
            text_style=TextStyle(font_family=LATIN_FONT),
            expand=True,
            on_select=self.on_edit_kind_change,
        )
        self.edit_variety = Dropdown(
            label=self.app.dtext("variety", size=10, secondary_size=8),
            hint_text=self.app.dstring("variety_hint"),
            options=[],
            border=InputBorder.OUTLINE,
            text_style=TextStyle(font_family=LATIN_FONT),
            expand=True,
        )
        self.edit_land = TextField(
            label=self.app.dtext("lands", size=10, secondary_size=8),
            border=InputBorder.OUTLINE,
            text_style=TextStyle(font_family=LATIN_FONT),
            expand=True,
        )
        self.edit_visits_list = Column(spacing=8)
        self.add_visit_status = Dropdown(
            label=self.app.dtext("visit_status", size=10, secondary_size=8),
            options=status_items,
            border=InputBorder.OUTLINE,
            text_style=TextStyle(font_family=LATIN_FONT),
        )
        self.add_visit_notes = TextField(
            label=self.app.dtext("visit_notes", size=10, secondary_size=8),
            border=InputBorder.OUTLINE,
            multiline=True,
            min_lines=2,
            max_lines=4,
            text_style=TextStyle(font_family=LATIN_FONT),
        )
        # A wrapping Row instead of a GridView: a scrollable grid inside the
        # page ListView would be given unbounded height by Flutter.
        self.add_visit_photos_grid = Row(spacing=8, run_spacing=8, wrap=True)
        self.add_visit_photo_btn = OutlinedButton(
            content=self.app.btn_label("add_photos", color=Colors.GREEN_700, size=12),
            icon=Icons.PHOTO_CAMERA,
            on_click=lambda e: self.app.page.run_task(self._take_visit_photo),
        )
        self.edit_save_btn = FilledButton(
            content=self.app.btn_label("save_changes", color=Colors.WHITE, size=13),
            icon=Icons.SAVE,
            on_click=self.save_edit_changes,
            style=ft.ButtonStyle(
                bgcolor=Colors.GREEN_700,
                color=Colors.WHITE,
                padding=Padding(20, 12, 20, 12),
            ),
        )
        self.edit_delete_btn = OutlinedButton(
            content=self.app.btn_label("delete_tree", color=Colors.RED, size=12),
            icon=Icons.DELETE,
            icon_color=Colors.RED,
            on_click=lambda _: self.app.confirm_delete_current(),
        )

        self.container = Container(
            content=ListView([
                Container(
                    content=Column([
                        self.app.dtext("edit_tree", size=20, secondary_size=13, color=Colors.GREEN_700, secondary_color=Colors.GREEN_700, bold=True),
                        Divider(height=12),
                        Card(
                            content=Container(
                                content=Column([
                                    self.app.dtext("tree_details", size=14, secondary_size=11, color=Colors.GREEN_700, secondary_color=Colors.GREEN_700, bold=True),
                                    Divider(height=12),
                                    self.edit_tree_code,
                                    Row([self.edit_kind, self.edit_variety], spacing=10),
                                    self.edit_land,
                                ], spacing=12),
                                padding=Padding(16, 12, 16, 12),
                            ),
                            elevation=2,
                            margin=Margin(0, 0, 0, 12),
                        ),
                        Divider(height=8),
                        self.app.dtext("visit_history", size=16, secondary_size=12, bold=True),
                        self.edit_visits_list,
                        Divider(height=10),
                        self.app.dtext("add_new_visit", size=16, secondary_size=12, bold=True),
                        self.add_visit_status,
                        self.add_visit_notes,
                        self.app.dtext("visit_photos", size=13, secondary_size=10, color=Colors.GREY_700, secondary_color=Colors.GREY_700, bold=True),
                        self.add_visit_photos_grid,
                        self.add_visit_photo_btn,
                        Divider(height=20),
                        Row([self.edit_save_btn, self.edit_delete_btn], spacing=10, alignment=MainAxisAlignment.CENTER),
                    ], spacing=12, horizontal_alignment=CrossAxisAlignment.START),
                    padding=Padding(20, 20, 20, 20),
                ),
            ], expand=True, padding=Padding(0, 0, 0, 20)),
            visible=False,
        )

    def show(self, tree: dict, from_detail: bool = False):
        self.app.current_tree_id = tree["id"]
        self.app.current_tree_data = tree
        self.from_detail = from_detail
        self.app.back_btn.on_click = self.go_back
        self.app.app_bar.leading = self.app.back_btn
        self.populate_form(tree)
        self.app._switch_view(self.container)
        self.app.set_nav_index(0)
        self.app.page.update()

    def go_back(self, e=None):
        """Return to where the edit screen was opened from."""
        if self.from_detail and self.app.current_tree_data:
            self.app.detail_view.show_tree_detail(self.app.current_tree_data)
        else:
            self.app.list_view.show()

    def populate_form(self, tree: dict):
        self.edit_tree_code.value = tree.get("tree_code", "")
        self.edit_kind.value = tree.get("kind", "")
        self.edit_variety.value = tree.get("variety", "")
        self.edit_land.value = tree.get("land", "")

        self.edit_visits_list.controls.clear()
        visits = tree.get("visits", [])
        self.edit_visits_list.controls.extend(build_visit_card(self.app, v, photo_size=40) for v in reversed(visits))

        self.add_visit_status.value = None
        self.add_visit_notes.value = ""
        self.add_visit_photos_grid.controls.clear()
        self.new_photos = []

        self.edit_tree_code.update()
        self.edit_kind.update()
        self.edit_variety.update()
        self.edit_visits_list.update()
        self.add_visit_status.update()
        self.add_visit_notes.update()
        self.add_visit_photos_grid.update()

    def on_edit_kind_change(self, e):
        kind = e.data if e.data else (e.control.value if e.control.value else "")
        if kind and kind in TREE_VARIETIES:
            self.edit_variety.options = [DropdownOption(text=v, key=v) for v in TREE_VARIETIES[kind]]
        else:
            self.edit_variety.options = []
        self.edit_variety.value = None
        self.edit_variety.update()

    def save_edit_changes(self, e):
        if not self.app.current_tree_id:
            return
        tree_code = (self.edit_tree_code.value or "").strip()
        kind = self.edit_kind.value
        variety = (self.edit_variety.value or "").strip()
        land = (self.edit_land.value or "").strip()

        latitude = self.app.current_tree_data.get("latitude", "") if self.app.current_tree_data else ""
        longitude = self.app.current_tree_data.get("longitude", "") if self.app.current_tree_data else ""

        if not tree_code:
            self.app.show_key_snack("tree_code_required", Colors.RED)
            return
        if not kind:
            self.app.show_key_snack("kind_required_msg", Colors.RED)
            return

        try:
            update_tree(self.app.current_tree_id, tree_code, kind, variety, latitude, longitude, land=land)
            status = self.add_visit_status.value
            notes = (self.add_visit_notes.value or "").strip()
            if not status and self.new_photos:
                self.app.show_key_snack("visit_status_required", Colors.RED)
                return
            if status:
                add_visit(self.app.current_tree_id, status, notes, self.new_photos or None)
            self.app.show_key_snack("tree_updated", Colors.GREEN)
            # Push the edited tree with its new visits to the cloud project.
            request_sync = getattr(self.app, "request_sync", None)
            if request_sync is not None:
                request_sync()
        except Exception as ex:
            self.app.logger.error("Failed to update tree %s: %s", self.app.current_tree_id, ex, exc_info=True)
            self.app.show_key_snack("error_updating", Colors.RED)
            return
        self.app.list_view.show()

    async def _take_visit_photo(self):
        if not self.app.camera_available:
            self.app.show_key_snack("camera_not_available", Colors.RED)
            return
        try:
            from flet_camera import ResolutionPreset
            cameras = await self.app.camera.get_available_cameras()
            if not cameras:
                self.app.show_key_snack("no_camera_found", Colors.RED)
                return
            await self.app.camera.initialize(
                description=cameras[0],
                resolution_preset=ResolutionPreset.HIGH,
                enable_audio=False,
            )
            img_bytes = await self.app.camera.take_picture()
            tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
            tmp.write(img_bytes)
            tmp.close()
            try:
                photo_b64 = photo_to_base64(tmp.name)
            finally:
                try:
                    os.remove(tmp.name)
                except OSError:
                    pass
            if not photo_b64:
                self.app.show_key_snack("error_saving_photo", Colors.RED)
                return
            self.new_photos.append(photo_b64)
            self.add_visit_photos_grid.controls.append(
                Container(
                    content=Image(src=photo_b64, fit=BoxFit.COVER, border_radius=BorderRadius(8, 8, 8, 8)),
                    width=80, height=80, border_radius=BorderRadius(8, 8, 8, 8), clip_behavior=ft.ClipBehavior.HARD_EDGE,
                )
            )
            self.add_visit_photos_grid.update()
            self.app.show_key_snack("photo_captured", Colors.GREEN)
        except Exception as ex:
            self.app.logger.error("Camera capture failed: %s", ex, exc_info=True)
            self.app.show_snack(
                self.app.ar("camera_error") + str(ex),
                self.app.sec("camera_error") + str(ex),
                Colors.RED,
            )
