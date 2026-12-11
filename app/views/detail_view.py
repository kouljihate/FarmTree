import flet as ft
import base64
import tempfile
import os
from flet import (
    Container, Row, Column, ListView, Card, FilledButton, OutlinedButton,
    TextButton, Icon, Icons, Colors, Padding, BorderRadius,
    Divider, alignment, ClipBehavior,
    CrossAxisAlignment, MainAxisAlignment,
)
from flet_audio import Audio
from app.config import STATUS_LOOKUP
from app.views.components import (
    build_visit_card, text_pair, arabic_text, latin_text, photo_image,
    latin_digits, localized_kind, localized_status,
)


class TreeDetailView:
    def __init__(self, app):
        self.app = app

    def t(self, key: str) -> str:
        return self.app.t(key)

    def setup(self):
        self.detail_tree_code = Column(spacing=0, tight=True)
        self.detail_kind = Column(spacing=0, tight=True)
        self.detail_variety = Column(spacing=0, tight=True)
        self.detail_location = Column(spacing=0, tight=True)
        self.detail_status_badge = Container(
            bgcolor=Colors.GREEN_100,
            padding=Padding(12, 4, 12, 4),
            border_radius=BorderRadius(20, 20, 20, 20),
        )
        self.detail_notes = latin_text("", size=14, color=Colors.GREY_700)
        # Notes is the last row of the same three-column table, but a long
        # paragraph reads better left-aligned than centred like a short value.
        self.detail_notes_row = self._value_row("notes_label", self.detail_notes, value_align="left")
        # A wrapping Row, not a GridView: a scrollable grid inside the page
        # ListView would be given unbounded height by Flutter.
        self.detail_photos_grid = Row(spacing=8, run_spacing=8, wrap=True)
        self.detail_visits_list = Column(spacing=8)

        self.detail_edit_btn = FilledButton(
            content=self.app.btn_label("edit", color=Colors.WHITE, size=13),
            icon=Icons.EDIT,
            on_click=lambda _: self._edit_current_tree(),
            style=ft.ButtonStyle(
                bgcolor=Colors.GREEN_700,
                color=Colors.WHITE,
                padding=Padding(16, 12, 16, 12),
            ),
        )
        self.detail_delete_btn = OutlinedButton(
            content=self.app.btn_label("delete", color=Colors.RED, size=12),
            icon=Icons.DELETE,
            icon_color=Colors.RED,
            style=ft.ButtonStyle(color=Colors.RED),
            on_click=lambda _: self.app.confirm_delete_current(),
        )

        self.detail_add_visit_btn = FilledButton(
            content=self.app.btn_label("new_visit", color=Colors.WHITE, size=12),
            icon=Icons.ADD,
            on_click=lambda _: self._edit_current_tree(),
            style=ft.ButtonStyle(
                bgcolor=Colors.GREEN_500,
                color=Colors.WHITE,
                padding=Padding(12, 12, 12, 12),
            ),
        )

        self.container = Container(
            content=ListView([
                Container(
                    content=Column([
                        self.app.dtext(
                            "tree_details", size=22, secondary_size=14,
                            color=Colors.GREEN_700, secondary_color=Colors.GREEN_700, bold=True,
                        ),
                        Divider(height=10),
                        Card(
                            content=Container(
                                content=Column([
                                    self.detail_tree_code,
                                    self.detail_kind,
                                    self.detail_variety,
                                    self.detail_location,
                                    Row([self.detail_status_badge], alignment=MainAxisAlignment.START),
                                    self.detail_notes_row,
                                ], spacing=10, horizontal_alignment=CrossAxisAlignment.START),
                                padding=Padding(16, 16, 16, 16),
                            ),
                            elevation=2,
                        ),
                        Divider(height=10),
                        self.app.dtext("photos_title", size=16, secondary_size=12, bold=True),
                        self.detail_photos_grid,
                        Divider(height=10),
                        self.app.dtext("visit_history", size=16, secondary_size=12, bold=True),
                        self.detail_visits_list,
                        Divider(height=20),
                        Row([self.detail_edit_btn, self.detail_add_visit_btn, self.detail_delete_btn],
                            spacing=8, alignment=MainAxisAlignment.CENTER, wrap=True),
                    ], spacing=12, horizontal_alignment=CrossAxisAlignment.START),
                    padding=Padding(20, 20, 20, 20),
                ),
            ], expand=True, padding=Padding(0, 0, 0, 20)),
            visible=False,
        )

    def show_tree_detail(self, tree: dict):
        self.app.current_tree_id = tree["id"]
        self.app.current_tree_data = tree
        self.app.back_btn.on_click = lambda _: self.app.list_view.show()
        self.app.app_bar.leading = self.app.back_btn
        self._populate(tree)
        self.app._switch_view(self.container)
        self.app.set_nav_index(0)
        self.app.page.update()

    def _value_row(self, key: str, value_control, value_align="center"):
        """English label at the left, value in the middle, Arabic label at the right.

        The columns are `expand=1 / 2 / 1`: plenty of room for the value, and each
        label is pinned to its own edge of the card. `value_align` is "center" for
        short values and "left" for a paragraph such as the notes.
        """
        centered = value_align == "center"
        return Row([
            Container(
                content=latin_text(
                    self.app.en(key), size=12, color=Colors.GREY_600, bold=True,
                    text_align=ft.TextAlign.LEFT,
                ),
                expand=1,
                alignment=alignment.Alignment(-1, -1),
            ),
            Container(
                content=value_control,
                expand=2,
                alignment=alignment.Alignment(0, -1) if centered else alignment.Alignment(-1, -1),
            ),
            Container(
                content=arabic_text(
                    self.app.ar(key), size=12, color=Colors.GREY_600, bold=True,
                    text_align=ft.TextAlign.RIGHT,
                ),
                expand=1,
                alignment=alignment.Alignment(1, -1),
            ),
        ], spacing=8, vertical_alignment=CrossAxisAlignment.START)

    def _field(self, key: str, value_ar: str, value_second: str, color=None):
        # An Arabic keyboard can store Arabic-Indic digits; a code such as
        # S1Z2R3T4 must read the same in Arabic, so both values are normalised.
        value_ar = latin_digits(value_ar)
        value_second = latin_digits(value_second)
        if value_ar == value_second:
            # Codes, varieties and coordinates read the same in every language,
            # so a second line would just repeat the value.
            value = latin_text(
                value_ar, size=15, color=color or Colors.GREY_900, bold=True,
                text_align=ft.TextAlign.CENTER,
            )
        else:
            value = text_pair(
                value_ar, value_second, size=15, secondary_size=12,
                color=color or Colors.GREY_900,
                secondary_color=color or Colors.GREY_800,
                bold=True,
                align=ft.TextAlign.CENTER,
            )
        return self._value_row(key, value)

    def _populate(self, tree: dict):
        kind = tree.get("kind", "")
        variety = tree.get("variety", "")
        lat = tree.get("latitude", "")
        lon = tree.get("longitude", "")
        location = f"{lat}, {lon}" if (lat or lon) else None

        self.detail_tree_code.controls = [
            self._field("code_label", tree.get("tree_code", "N/A"), tree.get("tree_code", "N/A")),
        ]
        self.detail_kind.controls = [
            self._field("kind_label", localized_kind(kind, "ar") or "—", localized_kind(kind, self.app.secondary_lang) or "—"),
        ]
        self.detail_variety.controls = [
            self._field("variety_label", variety or "—", variety or "—"),
        ]
        self.detail_location.controls = [
            self._field(
                "location_label",
                location or self.app.ar("no_location"),
                location or self.app.sec("no_location"),
            ),
        ]

        last_status = tree.get("last_status", "")
        status_color = STATUS_LOOKUP.get(last_status, "#455A64")
        self.detail_status_badge.bgcolor = status_color
        if last_status:
            self.detail_status_badge.content = text_pair(
                localized_status(last_status, "ar"),
                localized_status(last_status, self.app.secondary_lang),
                size=12,
                secondary_size=10,
                color=Colors.WHITE,
                secondary_color=Colors.WHITE,
                bold=True,
            )
        else:
            self.detail_status_badge.bgcolor = Colors.GREY_400
            self.detail_status_badge.content = self.app.dtext(
                "no_visits", size=12, secondary_size=10,
                color=Colors.WHITE, secondary_color=Colors.WHITE, bold=True,
            )

        notes = (tree.get("last_notes") or "").strip()
        self.detail_notes.value = notes if notes else self.app.sec("no_notes")

        self.detail_photos_grid.controls.clear()
        visits = tree.get("visits", [])
        all_photos = []
        for visit in visits:
            for photo in visit.get("photos", []):
                all_photos.append(photo)
        for photo in all_photos:
            image = photo_image(
                photo,
                fit=ft.BoxFit.COVER,
                border_radius=BorderRadius(8, 8, 8, 8),
            )
            if image is None:
                continue
            self.detail_photos_grid.controls.append(
                Container(
                    content=image,
                    width=120, height=120, border_radius=BorderRadius(8, 8, 8, 8),
                    clip_behavior=ClipBehavior.HARD_EDGE,
                )
            )

        for i, visit in enumerate(reversed(visits)):
            audio_b64 = visit.get("audio", "")
            if not audio_b64:
                continue
            src = f"data:audio/ogg;base64,{audio_b64}" if not audio_b64.startswith("data:") else audio_b64
            idx = len(visits) - 1 - i
            self.detail_photos_grid.controls.append(
                Container(
                    content=Column([
                        Icon(Icons.AUDIOTRACK, size=20, color=Colors.GREEN_700),
                        latin_text(f"{idx + 1}", size=12, color=Colors.GREEN_700),
                    ], spacing=2, alignment=MainAxisAlignment.CENTER),
                    width=120, height=120,
                    border_radius=BorderRadius(8, 8, 8, 8),
                    bgcolor=Colors.GREEN_50,
                    alignment=alignment.Alignment(0, 0),
                    on_click=lambda _, s=src: self._play_audio(s),
                )
            )

        self.detail_visits_list.controls.clear()
        if visits:
            self.detail_visits_list.controls.extend(build_visit_card(self.app, v) for v in reversed(visits))
        else:
            self.detail_visits_list.controls.append(
                self.app.dtext("no_visits", size=13, secondary_size=10, color=Colors.GREY_600, secondary_color=Colors.GREY_600),
            )

        for c in (self.detail_tree_code, self.detail_kind, self.detail_variety,
                  self.detail_location, self.detail_status_badge,
                  self.detail_photos_grid, self.detail_visits_list):
            c.update()
        self.detail_notes.update()

    def _play_audio(self, src):
        tmp_path = None
        if src.startswith("data:audio"):
            b64 = src.split(",", 1)[1] if "," in src else src
            tmp = tempfile.NamedTemporaryFile(suffix=".ogg", delete=False)
            tmp.write(base64.b64decode(b64))
            tmp.close()
            tmp_path = tmp.name
        else:
            tmp_path = src

        def close_dlg(e):
            ctrl = getattr(self, "_audio_ctrl", None)
            if ctrl is not None:
                try:
                    ctrl.release()
                except Exception:
                    pass
                # Drop the player again so repeated playback cannot pile up
                # Audio controls in the overlay.
                try:
                    self.app.page.overlay.remove(ctrl)
                except ValueError:
                    pass
                self._audio_ctrl = None
            if tmp_path and tmp_path.startswith(tempfile.gettempdir()):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
            self.app.page.pop_dialog()
            self.app.page.update()

        dlg = ft.AlertDialog(
            title=self.app.dtext("playing_audio", size=16, bold=True),
            content=Container(
                content=Row([
                    Icon(Icons.PLAY_CIRCLE, size=40, color=Colors.GREEN_700),
                    self.app.dtext("playing", size=13, secondary_size=10),
                ], spacing=12, alignment=MainAxisAlignment.CENTER),
                width=250, height=80, alignment=alignment.Alignment(0, 0),
            ),
            actions=[TextButton(content=self.app.btn_label("stop", color=Colors.GREEN_700, size=13), on_click=close_dlg)],
        )
        self.app.page.show_dialog(dlg)
        self._audio_ctrl = Audio(src=tmp_path, autoplay=True)
        self.app.page.overlay.append(self._audio_ctrl)
        self.app.page.update()

    def _edit_current_tree(self):
        if not self.app.current_tree_data:
            self.app.list_view.show()
            return
        self.app.edit_view.show(self.app.current_tree_data, from_detail=True)
