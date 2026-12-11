import flet as ft
from flet import (
    Container, Row, Column, ListView, Card, ListTile, IconButton,
    Icon, Icons, Colors, Padding, Margin, BorderRadius, ProgressRing,
    Divider, Stack, alignment, TextStyle,
    CrossAxisAlignment, MainAxisAlignment,
)
from app.config import STATUS_LOOKUP
from app.database import get_trees_slice, search_trees, count_trees, invalidate_cache
from app.views.components import (
    text_pair, latin_text, arabic_text, localized_kind, localized_status,
    photo_image, LATIN_FONT,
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

    @staticmethod
    def _safe_update(*controls):
        """Update controls that may already have been swapped out by a rebuild."""
        for control in controls:
            try:
                control.update()
            except RuntimeError:
                # Raised by Flet for a control that is not mounted (yet).
                pass

    def setup(self):
        self.tree_list = ListView(expand=True, spacing=8, padding=Padding(10, 10, 10, 10))
        self.loading_indicator = ProgressRing(visible=False, color=Colors.GREEN_700)
        self.empty_state = Container(
            content=Column([
                Icon(Icons.PARK, size=80, color=Colors.GREY_300),
                self.app.dtext("no_trees_found", size=16, secondary_size=13, color=Colors.GREY_500, secondary_color=Colors.GREY_500, align=ft.TextAlign.CENTER),
                self.app.dtext("tap_to_add", size=12, secondary_size=10, color=Colors.GREY_400, secondary_color=Colors.GREY_400, align=ft.TextAlign.CENTER),
            ], horizontal_alignment=CrossAxisAlignment.CENTER, spacing=10),
            alignment=alignment.Alignment(0, 0),
            visible=False,
        )

        self.sort_dropdown = ft.Dropdown(
            options=[
                ft.dropdown.Option(key=key, text=self.app.dstring(label_key))
                for key, label_key in self.SORT_OPTIONS.items()
            ],
            value=self.sort_by,
            width=170,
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
        ], alignment=MainAxisAlignment.CENTER, spacing=6, visible=False)

        # The paging/sort bar lives inside the list, not in page.bottom_appbar:
        # the app owns page.navigation_bar, and a page has a single bottom slot,
        # so a second bar there would never be rendered.
        self.footer = Container(
            content=Column([
                Divider(height=1, color=Colors.GREY_200),
                self.pagination_controls,
            ], spacing=0, tight=True),
            bgcolor=Colors.WHITE,
            padding=Padding(0, 2, 0, 2),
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

        # The empty state is a direct Stack child aligned to the centre of the page
        # area, instead of a Column sibling that would be pushed off-centre by the
        # tree list's flexible space.
        self.container = Container(
            content=Stack([
                Column([
                    self.loading_indicator,
                    self.tree_list,
                    self.footer,
                ], expand=True, spacing=0),
                self.empty_state,
                self.loading_overlay,
            ], expand=True, alignment=alignment.Alignment(0, 0)),
            expand=True,
            visible=True,
        )

    def show(self):
        self.app.app_bar.leading = self.app.search_button
        self.app._switch_view(self.container)
        self.app.page.update()
        invalidate_cache()
        # Keep the page the user was on; load_trees() clamps it when the list has
        # shrunk (deleting the last tree on page 3 must not strand the view), and a
        # new search resets it explicitly.
        self.load_trees()

    def show_loading_overlay(self):
        self.loading_overlay.visible = True
        self._safe_update(self.loading_overlay)

    def hide_loading_overlay(self):
        self.loading_overlay.visible = False
        self._safe_update(self.loading_overlay)

    def load_trees(self):
        self._is_loading = True
        self.show_loading_overlay()
        self.tree_list.controls.clear()

        try:
            if self.app.search_query:
                trees = search_trees(self.app.search_query)
            else:
                trees = get_trees_slice(0, count_trees())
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
        self._safe_update(self.app.tree_count_badge)

        if not total:
            self.current_page = 0
            self.tree_list.visible = False
            self.empty_state.visible = True
        else:
            total_pages = max(1, (total + self.per_page - 1) // self.per_page)
            if self.current_page >= total_pages:
                self.current_page = total_pages - 1
            self.tree_list.visible = True
            self.empty_state.visible = False
            start = self.current_page * self.per_page
            end = min(start + self.per_page, total)
            for tree in trees[start:end]:
                self.tree_list.controls.append(self._create_tree_card(tree))

        self._update_pagination(total)
        self._safe_update(self.tree_list, self.empty_state)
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
        # A single page needs no prev/next, but the sort control stays reachable.
        multiple_pages = total_pages > 1
        self.pagination_controls.visible = total > 0
        self.prev_btn.visible = self.next_btn.visible = multiple_pages
        self.page_label.visible = multiple_pages
        self.footer.visible = total > 0
        self._safe_update(self.page_label, self.pagination_controls, self.footer)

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

        thumb = photo_image(
            last_photo,
            fit=ft.BoxFit.COVER,
            width=60,
            height=60,
        )
        if thumb is not None:
            leading = Container(
                width=60, height=60,
                border_radius=BorderRadius(8, 8, 8, 8),
                clip_behavior=ft.ClipBehavior.HARD_EDGE,
                content=thumb,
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
