import os
import asyncio
import tempfile

import flet as ft
from flet import (
    Container, Row, Column, ListView, Card, TextField, Dropdown,
    DropdownOption, FilledButton, IconButton, Icon, Icons, Image,
    Colors, Padding, Margin, BorderRadius, KeyboardType,
    InputBorder, TextStyle, Border, Divider, alignment, BoxFit,
    CrossAxisAlignment, MainAxisAlignment,
)
from app.config import TREE_KINDS, TREE_VARIETIES, STATUS_LOOKUP
from app.database import insert_tree, photo_to_base64
from app.views.components import (
    text_pair, latin_text, localized_kind, localized_status,
    LATIN_FONT,
)


class TreeAddView:
    def __init__(self, app):
        self.app = app
        # The captured photo, already encoded so no temp file is kept around.
        self._captured_photo_b64 = ""

    def t(self, key: str) -> str:
        return self.app.t(key)

    def _font(self) -> str:
        return LATIN_FONT

    def _number_label(self, key: str):
        label = self.app.dtext(key, size=10, secondary_size=8, align=ft.TextAlign.CENTER)
        label.horizontal_alignment = CrossAxisAlignment.CENTER
        return label

    def _on_number_change(self, e):
        ctrl = e.control
        raw = ctrl.value or ""
        digits = "".join(ch for ch in raw if ch in "0123456789")
        if digits != raw:
            ctrl.value = digits
            ctrl.update()
        self.update_tree_code()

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

        number_field = dict(
            border=InputBorder.OUTLINE,
            text_style=TextStyle(font_family=LATIN_FONT),
            keyboard_type=KeyboardType.NUMBER,
            input_filter=ft.InputFilter(allow=True, regex_string=r"[0-9]*"),
            text_align=ft.TextAlign.CENTER,
            on_change=self._on_number_change,
        )
        self.add_sector = TextField(label=self._number_label("sector"), **number_field)
        self.add_zone = TextField(label=self._number_label("zone"), **number_field)
        self.add_row = TextField(label=self._number_label("row"), **number_field)
        self.add_tree_number = TextField(label=self._number_label("tree"), **number_field)
        self.add_tree_code = TextField(
            label=self.app.dtext("tree_code", size=10, secondary_size=8),
            hint_text=self.app.dstring("tree_code_hint"),
            border=InputBorder.OUTLINE,
            text_style=TextStyle(font_family=LATIN_FONT),
            read_only=True,
        )
        self.location_tree_code = latin_text("", size=13, color=Colors.GREEN_700, bold=True)
        self.location_coords_badge = Container(
            content=latin_text("", size=10, color=Colors.GREY_800),
            padding=Padding(8, 4, 8, 4),
            border=Border.all(1, Colors.GREY_300),
            border_radius=BorderRadius(12, 12, 12, 12),
            visible=False,
        )
        self.location_gps_btn = IconButton(
            icon=Icons.MY_LOCATION,
            icon_size=18,
            icon_color=Colors.GREEN_700,
            tooltip=self.app.dstring("get_gps"),
            on_click=lambda e: self.get_gps(),
        )
        self.location_card = Card(
            content=Container(
                content=Column([
                    Row([
                        self.app.dtext("location", size=14, secondary_size=11, color=Colors.GREEN_700, secondary_color=Colors.GREEN_700, bold=True),
                        self.location_coords_badge,
                        self.location_gps_btn,
                        self.location_tree_code,
                    ], alignment=MainAxisAlignment.SPACE_BETWEEN),
                    Row([
                        Container(content=self.add_sector, expand=1),
                        Container(content=self.add_zone, expand=1),
                        Container(content=self.add_row, expand=1),
                        Container(content=self.add_tree_number, expand=1),
                    ], spacing=8),
                ], spacing=10),
                padding=Padding(16, 12, 16, 12),
            ),
            elevation=2,
            margin=Margin(0, 0, 0, 12),
        )

        self.add_kind = Dropdown(
            label=self.app.dtext("kind_required", size=10, secondary_size=8),
            options=kind_items,
            border=InputBorder.OUTLINE,
            text_style=TextStyle(font_family=LATIN_FONT),
            on_select=self.on_kind_change,
        )
        self.add_variety = Dropdown(
            label=self.app.dtext("variety", size=10, secondary_size=8),
            hint_text=self.app.dstring("variety_hint"),
            options=[],
            border=InputBorder.OUTLINE,
            text_style=TextStyle(font_family=LATIN_FONT),
            expand=True,
        )
        self.add_status = Dropdown(
            label=self.app.dtext("status_required", size=10, secondary_size=8),
            options=status_items,
            border=InputBorder.OUTLINE,
            text_style=TextStyle(font_family=LATIN_FONT),
            expand=True,
        )
        self.add_notes = TextField(
            label=self.app.dtext("notes", size=10, secondary_size=8),
            border=InputBorder.OUTLINE,
            multiline=True,
            min_lines=2,
            max_lines=4,
            text_style=TextStyle(font_family=LATIN_FONT),
            expand=True,
        )
        self.add_land = TextField(
            label=self.app.dtext("lands", size=10, secondary_size=8),
            border=InputBorder.OUTLINE,
            text_style=TextStyle(font_family=LATIN_FONT),
            expand=True,
        )

        # No fixed width: the photo box follows the card width, so it never
        # overflows on a narrow phone.
        self.add_photo_img = Image(
            src="",
            height=240,
            fit=BoxFit.COVER,
            border_radius=BorderRadius(8, 8, 8, 8),
            visible=False,
        )
        self.add_photo_placeholder = Container(
            content=Column([
                Icon(Icons.CAMERA_ALT, size=64, color=Colors.GREY_400),
                self.app.dtext("no_photo", size=12, secondary_size=10, color=Colors.GREY_500, secondary_color=Colors.GREY_500, align=ft.TextAlign.CENTER),
            ], horizontal_alignment=CrossAxisAlignment.CENTER, spacing=10),
            height=240,
            border=Border.all(2, Colors.GREY_300),
            border_radius=BorderRadius(8, 8, 8, 8),
            alignment=alignment.Alignment(0, 0),
        )
        self.add_take_photo_btn = FilledButton(
            content=self.app.btn_label("take_photo", color=Colors.WHITE, size=13),
            icon=Icons.CAMERA_ALT,
            on_click=lambda e: self.app.page.run_task(self._take_photo),
            style=ft.ButtonStyle(color=Colors.WHITE, bgcolor=Colors.GREEN_700, padding=Padding(16, 12, 16, 12)),
        )

        self.photos_card = Card(
            content=Container(
                content=Column([
                    self.app.dtext("photo", size=14, secondary_size=11, color=Colors.GREEN_700, secondary_color=Colors.GREEN_700, bold=True),
                    Divider(height=12),
                    Column(
                        [self.add_photo_placeholder, self.add_photo_img],
                        spacing=10,
                        horizontal_alignment=CrossAxisAlignment.STRETCH,
                    ),
                    Row([self.add_take_photo_btn], alignment=MainAxisAlignment.CENTER),
                ], spacing=10, horizontal_alignment=CrossAxisAlignment.CENTER),
                padding=Padding(16, 12, 16, 12),
            ),
            elevation=2,
            margin=Margin(0, 0, 0, 12),
        )

        self.tree_details_card = Card(
            content=Container(
                content=Column([
                    self.app.dtext("tree_details", size=14, secondary_size=11, color=Colors.GREEN_700, secondary_color=Colors.GREEN_700, bold=True),
                    Divider(height=12),
                    Row([
                        Container(content=self.add_kind, expand=True),
                        Container(content=self.add_variety, expand=True),
                    ], spacing=10),
                    Container(content=self.add_status, expand=True),
                    Container(content=self.add_notes, expand=True),
                    Container(content=self.add_land, expand=True),
                ], spacing=12),
                padding=Padding(16, 12, 16, 12),
            ),
            elevation=2,
            margin=Margin(0, 0, 0, 12),
        )

        self.add_save_btn = FilledButton(
            content=self.app.btn_label("save_tree", color=Colors.WHITE, size=13),
            icon=Icons.SAVE,
            on_click=self.save_new_tree,
            style=ft.ButtonStyle(
                bgcolor=Colors.GREEN_700,
                color=Colors.WHITE,
                padding=Padding(20, 12, 20, 12),
            ),
        )
        self.add_save_next_btn = FilledButton(
            content=self.app.btn_label("save_next", color=Colors.WHITE, size=13),
            icon=Icons.SKIP_NEXT,
            on_click=self.save_new_tree_next,
            style=ft.ButtonStyle(
                bgcolor=Colors.GREEN_500,
                color=Colors.WHITE,
                padding=Padding(20, 12, 20, 12),
            ),
        )

        self.container = Container(
            content=ListView([
                Container(
                    content=Column([
                        self.app.dtext("add_new_tree", size=20, secondary_size=13, color=Colors.GREEN_700, secondary_color=Colors.GREEN_700, bold=True),
                        Divider(height=12),
                        self.photos_card,
                        Divider(height=8),
                        self.location_card,
                        Divider(height=8),
                        self.tree_details_card,
                        Divider(height=12),
                        Row([self.add_save_btn, self.add_save_next_btn], spacing=10, alignment=MainAxisAlignment.CENTER),
                    ], spacing=12, horizontal_alignment=CrossAxisAlignment.START),
                    padding=Padding(20, 20, 20, 20),
                ),
            ], expand=True, padding=Padding(0, 0, 0, 20)),
            visible=False,
        )

    def show(self):
        self.app.back_btn.on_click = lambda _: self.app.list_view.show()
        self.app.app_bar.leading = self.app.back_btn
        self.reset_form()
        self.app._switch_view(self.container)
        self.app.set_nav_index(1)
        self.app.page.update()

    def reset_form(self):
        if hasattr(self, 'add_sector'):
            self.add_sector.value = ""
            self.add_zone.value = ""
            self.add_row.value = ""
            self.add_tree_number.value = ""
            self.add_kind.value = None
            self.add_variety.value = None
            self.add_variety.options = []
            self.add_status.value = None
            self.add_notes.value = ""
            self._captured_photo_b64 = ""
            self.app.captured_gps_lat = ""
            self.app.captured_gps_lon = ""
            self.add_photo_img.visible = False
            self.add_photo_placeholder.visible = True
            self.add_take_photo_btn.visible = True
            self.update_tree_code()

    def update_tree_code(self):
        try:
            s = self.add_sector.value.strip() if self.add_sector.value else ""
            z = self.add_zone.value.strip() if self.add_zone.value else ""
            r = self.add_row.value.strip() if self.add_row.value else ""
            t = self.add_tree_number.value.strip() if self.add_tree_number.value else ""
            code = f"S{s}Z{z}R{r}T{t}" if (s or z or r or t) else ""
            self.add_tree_code.value = code
            if hasattr(self, 'location_tree_code'):
                self.location_tree_code.value = code
                self.location_tree_code.update()
        except Exception as ex:
            self.app.logger.warning("update_tree_code: %s", ex)

    def on_kind_change(self, e):
        kind = e.data if e.data else (e.control.value if e.control.value else "")
        if kind and kind in TREE_VARIETIES:
            self.add_variety.options = [DropdownOption(text=v, key=v) for v in TREE_VARIETIES[kind]]
        else:
            self.add_variety.options = []
        self.add_variety.value = None
        self.add_variety.update()

    def _save_tree(self, e, next_mode: bool = False):
        try:
            self._save_tree_impl(e, next_mode=next_mode)
        except Exception as ex:
            self.app.logger.error("Save tree failed: %s", ex, exc_info=True)
            self.app.show_key_snack("error_saving", Colors.RED)

    def _save_tree_impl(self, e, next_mode: bool = False):
        tree_code = (self.add_tree_code.value or "").strip()
        kind = self.add_kind.value
        variety = (self.add_variety.value or "").strip()
        latitude = self.app.captured_gps_lat
        longitude = self.app.captured_gps_lon
        status = self.add_status.value
        notes = (self.add_notes.value or "").strip()
        land = (self.add_land.value or "").strip()
        if not land:
            user = getattr(self.app, "current_user", None)
            lands = (user or {}).get("lands") or [""]
            land = lands[0] if lands and lands[0] != "*" else "Land 1"

        if not tree_code:
            self.app.show_key_snack("tree_code_required", Colors.RED)
            return
        if not kind:
            self.app.show_key_snack("kind_required_msg", Colors.RED)
            return
        if not status:
            self.app.show_key_snack("status_required_msg", Colors.RED)
            return

        sector = self.add_sector.value.strip() if self.add_sector.value else ""
        zone = self.add_zone.value.strip() if self.add_zone.value else ""
        row = self.add_row.value.strip() if self.add_row.value else ""
        tree_number = self.add_tree_number.value.strip() if self.add_tree_number.value else ""

        if not sector or not sector.isdigit() or int(sector) <= 0:
            self.app.show_key_snack("sector_positive", Colors.RED)
            return
        if not zone or not zone.isdigit() or int(zone) <= 0:
            self.app.show_key_snack("zone_positive", Colors.RED)
            return
        if not row or not row.isdigit() or int(row) <= 0:
            self.app.show_key_snack("row_positive", Colors.RED)
            return
        if not tree_number or not tree_number.isdigit() or int(tree_number) <= 0:
            self.app.show_key_snack("tree_positive", Colors.RED)
            return

        photo_b64 = self._captured_photo_b64 or None

        try:
            insert_tree(tree_code, kind, variety, latitude, longitude, status, notes, [photo_b64] if photo_b64 else None, land=land)
            self.app.show_key_snack("tree_added_next" if next_mode else "tree_added", Colors.GREEN)
            # Copy the new tree to the selected cloud project when it is reachable.
            request_sync = getattr(self.app, "request_sync", None)
            if request_sync is not None:
                request_sync()
        except Exception as ex:
            self.app.logger.error("Failed to save tree: %s", ex, exc_info=True)
            self.app.show_key_snack("error_saving", Colors.RED)
            return

        if next_mode:
            # Advance both the tree number field and the derived code: leaving the
            # field behind made the next save reuse the previous number.
            try:
                parts = tree_code.replace("S", "").replace("Z", " ").replace("R", " ").replace("T", " ").split()
                if len(parts) == 4:
                    s, z, r, t = parts
                    self.add_tree_number.value = str(int(t) + 1)
                    self.update_tree_code()
            except Exception as ex:
                self.app.logger.warning("save_new_tree_next auto-increment: %s", ex)

            self.add_variety.value = variety
            self.add_land.value = land
            self.add_status.value = None
            self.add_notes.value = ""
            self._captured_photo_b64 = ""
            self.add_photo_img.visible = False
            self.add_photo_placeholder.visible = True
            self.add_take_photo_btn.visible = True
            for ctrl in (self.add_tree_number, self.add_tree_code, self.add_variety,
                         self.add_status, self.add_notes, self.add_photo_img,
                         self.add_photo_placeholder, self.add_take_photo_btn):
                try:
                    ctrl.update()
                except RuntimeError:
                    pass
        else:
            self.reset_form()
            self.app.list_view.show()

    def save_new_tree(self, e):
        self._save_tree(e, next_mode=False)

    def save_new_tree_next(self, e):
        self._save_tree(e, next_mode=True)

    async def _take_photo(self):
        if not self.app.camera_available:
            self.app.show_key_snack("camera_not_available", Colors.RED)
            return
        try:
            self.app.show_key_snack("taking_photo", Colors.BLUE)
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
            self._captured_photo_b64 = photo_b64
            self.add_photo_img.src = photo_b64
            self.add_photo_img.visible = True
            self.add_photo_placeholder.visible = False
            self.add_photo_img.update()
            self.add_photo_placeholder.update()
            self.app.show_key_snack("photo_captured", Colors.GREEN)
        except Exception as ex:
            self.app.logger.error("Camera capture failed: %s", ex, exc_info=True)
            self.app.show_snack(
                self.app.ar("camera_error") + str(ex),
                self.app.sec("camera_error") + str(ex),
                Colors.RED,
            )

    def get_gps(self):
        if not self.app.geolocator_available:
            self.app.show_key_snack("gps_unavailable", Colors.RED)
            return

        async def _get_position():
            try:
                from flet_geolocator import GeolocatorConfiguration, GeolocatorPositionAccuracy, GeolocatorPermissionStatus
                perm = await self.app.geolocator.request_permission()
                if perm in (GeolocatorPermissionStatus.DENIED, GeolocatorPermissionStatus.DENIED_FOREVER):
                    self.app.show_key_snack("gps_unavailable", Colors.RED)
                    return
                pos = await self.app.geolocator.get_current_position(
                    GeolocatorConfiguration(accuracy=GeolocatorPositionAccuracy.HIGH)
                )
                self.app.captured_gps_lat = str(pos.latitude)
                self.app.captured_gps_lon = str(pos.longitude)
                if hasattr(self, 'location_coords_badge'):
                    self.location_coords_badge.content = latin_text(
                        f"{pos.latitude:.6f}, {pos.longitude:.6f}", size=10, color=Colors.GREY_800
                    )
                    self.location_coords_badge.visible = True
                    self.location_coords_badge.update()
                self.app.show_key_snack("gps_captured", Colors.GREEN)
            except Exception as ex:
                self.app.logger.warning("Geolocator failed: %s", ex)
                self.app.show_key_snack("gps_unavailable", Colors.RED)

        self.app._gps_task = asyncio.create_task(_get_position())
        self.app.show_key_snack("gps_getting", Colors.BLUE)
