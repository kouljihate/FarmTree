import flet as ft
from flet import (
    Container, Text, Row, Column, ListView, Card, ListTile, IconButton,
    Icon, Icons, Colors, Padding, Margin, BorderRadius, FontWeight,
    CrossAxisAlignment, MainAxisAlignment, ProgressRing, BottomAppBar,
    Stack, alignment, TextStyle,
)
from app.config import STATUS_LOOKUP
from app.database import get_trees_slice, search_trees, count_trees, invalidate_cache
from app.views.components import (
    text_pair, latin_text, arabic_text, localized_kind, localized_status,
    LATIN_FONT, LATIN_BOLD_FONT,
)


class TreeListView:
    SORT_OPTIONS = {
        "last_visit_dt": "sort_last_visit",
        "tree_code": "sort_tree_code",
        "kind": "sort_kind",
        "variety": "sort_variety",
        "last_status": "sort_status",
    }

    def __init__(self, app):
        self.app = app
        self.per_page = 20
        self.current_page = 0
        self._total = 0
        self._is_loading = False
        self.sort_by = "last_visit_dt"

    def t(self, key: str) -> str:
        return self.app.t(key)

    def _font(self) -> str:
        return LATIN_FONT

    def setup(self):
        self.tree_list = ListView(expand=True, spacing=8, padding=Padding(10, 10, 10, 90))
        self.loading_indicator = ProgressRing(visible=False, color=Colors.GREEN_700)
        self.empty_state = Container(
            content=Column([
                Icon(Icons.PARK, size=80, color=Colors.GREY_300),
                self.app.dtext("no_trees_found", size=16, secondary_size=13, color=Colors.GREY_500, secondary_color=Colors.GREY_500, align=ft.TextAlign.CENTER),
                self.app.dtext("tap_to_add", size=12, secondary_size=10, color=Colors.GREY_400, secondary_color=Colors.GREY_400, align=ft.TextAlign.CENTER),
            ], horizontal_alignment=CrossAxisAlignment.CENTER, spacing=10),
            alignment=alignment.Alignment(0, 0),
            expand=True,
            visible=False,
        )

        self.sort_dropdown = ft.Dropdown(
            options=[
                ft.dropdown.Option(key=key, text=self.app.dstring(label_key))
                for key, label_key in self.SORT_OPTIONS.items()
            ],
            value=self.sort_by,
            width=180,
            border=ft.InputBorder.OUTLINE,
            text_style=TextStyle(font_family=LATIN_FONT, size=10),
        )
        self.sort_dropdown.on_change = self._on_sort_change

        self.prev_btn = IconButton(
            icon=Icons.CHEVRON_LEFT,
            on_click=lambda _: self.prev_page(),
            disabled=True,
        )
        self.next_btn = IconButton(
            icon=Icons.CHEVRON_RIGHT,
            on_click=lambda _: self.next_page(),
            disabled=True,
        )
        self.page_label_ar = arabic_text("", size=12, bold=True)
        self.page_label_sec = latin_text("", size=10, color=Colors.GREY_600)
        self.page_label = Column(
            [self.page_label_ar, self.page_label_sec],
            spacing=0,
            tight=True,
            horizontal_alignment=CrossAxisAlignment.CENTER,
        )
        self.pagination_controls = Row([
            self.prev_btn,
            self.page_label,
            self.sort_dropdown,
            self.next_btn,
        ], alignment=MainAxisAlignment.CENTER, spacing=6)

        self.pagination_bar = BottomAppBar(
            content=Container(
                content=self.pagination_controls,
                bgcolor=Colors.WHITE,
                padding=Padding(0, 4, 0, 4),
            ),
            bgcolor=Colors.WHITE,
        )

        self.loading_overlay = Container(
            content=Column([
                Container(height=180),
                ProgressRing(width=56, height=56, color=Colors.GREEN_700),
                Container(height=20),
                self.app.dtext("loading", size=16, secondary_size=13, color=Colors.GREEN_700, secondary_color=Colors.GREEN_700, bold=True),
                self.app.dtext("loading_sub", size=12, secondary_size=10, color=Colors.GREY_500, secondary_color=Colors.GREY_500),
            ], horizontal_alignment=CrossAxisAlignment.CENTER, spacing=4),
            alignment=alignment.Alignment(0, 0),
            bgcolor=Colors.with_opacity(0.92, Colors.WHITE),
            expand=True,
            visible=False,
        )

        self.container = Container(
            content=Stack([
                Column([
                    self.loading_indicator,
                    self.tree_list,
                    self.empty_state,
                ], expand=True),
                self.loading_overlay,
            ], expand=True),
            expand=True,
            visible=True,
        )

    def show(self):
        self.app.app_bar.leading = None
        self.app._switch_view(self.container)
        self.app.page.bottom_appbar = self.pagination_bar
        self.app.page.update()
        invalidate_cache()
        self.current_page = 0
        self.load_trees()

    def show_loading_overlay(self):
        self.loading_overlay.visible = True
        self.loading_overlay.update()

    def hide_loading_overlay(self):
        self.loading_overlay.visible = False
        self.loading_overlay.update()

    def load_trees(self):
        self._is_loading = True
        self.show_loading_overlay()
        self.tree_list.controls.clear()

        try:
            if self.app.search_query or self.app.filter_kind or self.app.filter_status:
                trees = search_trees(self.app.search_query, self.app.filter_kind, self.app.filter_status)
            else:
                total = count_trees()
                trees = get_trees_slice(0, total)
            trees = self._sort_trees(trees)
            total = len(trees)
            self._total = total
        except Exception as ex:
            self.app.logger.error("Failed to load trees: %s", ex, exc_info=True)
            self.app.show_key_snack("error_loading", Colors.RED)
            self.hide_loading_overlay()
            self._is_loading = False
            return

        self.app.tree_count_badge.content = latin_text(str(total), size=11, bold=True, color=Colors.WHITE)
        self.app.tree_count_badge.visible = total > 0

        if not total:
            self.current_page = 0
            self.tree_list.visible = False
            self.empty_state.visible = True
            self.pagination_bar.visible = False
        else:
            total_pages = max(1, (total + self.per_page - 1) // self.per_page)
            if self.current_page >= total_pages:
                self.current_page = total_pages - 1
            self.tree_list.visible = True
            self.empty_state.visible = False
            self.pagination_bar.visible = True
            start = self.current_page * self.per_page
            end = min(start + self.per_page, total)
            for tree in trees[start:end]:
                self.tree_list.controls.append(self._create_tree_card(tree))

        self._update_pagination(total)
        self.app.tree_count_badge.update()
        self.tree_list.update()
        self.empty_state.update()
        self.hide_loading_overlay()
        self._is_loading = False

    def _sort_trees(self, trees):
        key = self.sort_by if self.sort_by in self.SORT_OPTIONS else "last_visit_dt"
        reverse = key == "last_visit_dt"
        return sorted(trees, key=lambda t: (t.get(key) or ""), reverse=reverse)

    def _update_pagination(self, total):
        total_pages = max(1, (total + self.per_page - 1) // self.per_page)
        if self.current_page >= total_pages:
            self.current_page = total_pages - 1
        self.prev_btn.disabled = self.current_page == 0
        self.next_btn.disabled = self.current_page >= total_pages - 1
        self.page_label_ar.value = f"{self.app.ar('page')}{self.current_page + 1} / {total_pages}"
        self.page_label_sec.value = f"{self.app.sec('page')}{self.current_page + 1} / {total_pages}"
        self.pagination_controls.visible = total > 0
        self.page_label.update()
        self.pagination_controls.update()
        self.pagination_bar.update()

    def prev_page(self):
        if self.current_page > 0:
            self.current_page -= 1
            self.load_trees()

    def next_page(self):
        total_pages = max(1, (self._total + self.per_page - 1) // self.per_page)
        if self.current_page + 1 < total_pages:
            self.current_page += 1
            self.load_trees()

    def _on_sort_change(self, e):
        self.sort_by = e.control.value or "last_visit_dt"
        self.current_page = 0
        self.load_trees()

    def _photo_src(self, photo: str) -> str:
        if not photo:
            return ""
        if photo.startswith(("data:", "http://", "https://")):
            return photo
        if "\\" in photo or (len(photo) > 2 and photo[1] == ":"):
            return ""
        return f"data:image/jpeg;base64,{photo}"

    def _create_tree_card(self, tree: dict):
        tree_code = tree.get("tree_code", "Unknown")
        kind = tree.get("kind", "")
        variety = tree.get("variety", "")
        last_status = tree.get("last_status", "")
        last_photo = tree.get("last_photo", "")
        lat = tree.get("latitude", "")
        lon = tree.get("longitude", "")

        status_color = STATUS_LOOKUP.get(last_status, "#455A64")
        status_ar = localized_status(last_status, "ar") or self.app.ar("no_visits")
        status_sec = localized_status(last_status, self.app.secondary_lang) or self.app.sec("no_visits")
        status_badge = Container(
            content=text_pair(
                status_ar,
                status_sec,
                size=11,
                secondary_size=9,
                color=Colors.WHITE,
                secondary_color=Colors.WHITE,
                bold=True,
            ),
            bgcolor=status_color,
            padding=Padding(8, 3, 8, 3),
            border_radius=BorderRadius(12, 12, 12, 12),
        )

        photo_src = self._photo_src(last_photo)
        if photo_src:
            leading = Container(
                width=60, height=60,
                border_radius=BorderRadius(8, 8, 8, 8),
                clip_behavior=ft.ClipBehavior.HARD_EDGE,
                content=ft.Image(src=photo_src, fit=ft.BoxFit.COVER, width=60, height=60),
            )
        else:
            leading = Container(
                width=60, height=60,
                border_radius=BorderRadius(8, 8, 8, 8),
                content=Icon(Icons.PARK, size=30, color=Colors.GREEN_700),
                bgcolor=Colors.GREEN_50,
            )

        kind_ar = localized_kind(kind, "ar")
        kind_sec = localized_kind(kind, self.app.secondary_lang)
        if variety:
            kind_sec = f"{kind_sec} • {variety}" if kind_sec else variety
        kind_control = text_pair(kind_ar, kind_sec, size=12, secondary_size=10)

        if lat or lon:
            location_control = text_pair(
                f"{self.app.ar('location')}: {lat}, {lon}",
                f"{self.app.sec('location')}: {lat}, {lon}",
                size=11,
                secondary_size=9,
                color=Colors.GREY_600,
                secondary_color=Colors.GREY_600,
            )
        else:
            location_control = self.app.dtext(
                "no_location", size=11, secondary_size=9,
                color=Colors.GREY_500, secondary_color=Colors.GREY_500,
            )

        subtitle = Column([kind_control, location_control, Row([status_badge])], spacing=3, tight=True)

        def on_tap(e):
            self.app.detail_view.show_tree_detail(tree)

        def on_long_press(e):
            self.app.show_tree_context_menu(tree)

        return Card(
            content=ListTile(
                leading=leading,
                title=latin_text(tree_code, size=15, bold=True),
                subtitle=subtitle,
                trailing=IconButton(icon=Icons.CHEVRON_RIGHT, on_click=lambda _, t=tree: self.app.detail_view.show_tree_detail(t)),
                on_click=on_tap,
                on_long_press=on_long_press,
                content_padding=Padding(10, 8, 10, 8),
            ),
            elevation=2,
            margin=Margin(0, 0, 0, 0),
        )
