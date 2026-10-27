import os
import logging
import flet as ft

from flet import (
    Page, AppBar, IconButton, Icon, Icons, TextField,
    Colors, Container, Stack, Row, Column, Text, SnackBar, SafeArea,
    TextStyle,
    Padding, FontWeight, CrossAxisAlignment, MainAxisAlignment,
    PopupMenuItem, BottomSheet, ListView, AlertDialog, TextButton,
    ListTile, alignment, ProgressRing, LinearGradient, BorderRadius,
)
from app.config import STATUS_LOOKUP
from app.database import init_db, delete_tree, get_tree, update_tree_status, invalidate_cache
from app.logger import get_logger
from app.views.components import (
    TRANSLATIONS, build_visit_card, text_pair, latin_text, arabic_text,
    AR_FONT, AR_BOLD_FONT, LATIN_FONT, LATIN_BOLD_FONT,
    localized_status, localized_kind,
)
from app.settings import get_secondary_lang, set_secondary_lang
from app.views.list_view import TreeListView
from app.views.add_view import TreeAddView
from app.views.edit_view import TreeEditView
from app.views.detail_view import TreeDetailView
from app.views.settings_view import SettingsView
from app.views.stats_view import StatsView
import version


class TreesApp:
    def __init__(self, page: Page):
        self.page = page
        self.page.title = "Farm Tree Manager"
        self.page.theme_mode = ft.ThemeMode.LIGHT
        self.page.theme = ft.Theme(
            color_scheme_seed=Colors.GREEN_700,
            font_family="Comfortaa",
        )

        _is_desktop = self.page.platform in (ft.PagePlatform.WINDOWS, ft.PagePlatform.MACOS, ft.PagePlatform.LINUX)
        if _is_desktop:
            self.page.window.width = 420
            self.page.window.height = 780
            self.page.window.min_width = 360
            self.page.window.min_height = 600

        self.search_query = ""
        self.filter_kind = None
        self.filter_status = None
        self.current_tree_id = None
        self.current_tree_data = None
        self.captured_photo_path = None
        self.captured_gps_lat = ""
        self.captured_gps_lon = ""
        self.secondary_lang = get_secondary_lang()
        self.version = version.version
        self._gps_task = None

        self.logger = get_logger()

        try:
            self.db = init_db()
        except Exception as ex:
            self.logger.error("Failed to init DB: %s", ex, exc_info=True)
            raise

    def ar(self, key: str) -> str:
        return TRANSLATIONS["ar"].get(key, key)

    def sec(self, key: str) -> str:
        return TRANSLATIONS.get(self.secondary_lang, TRANSLATIONS["en"]).get(key, key)

    def t(self, key: str) -> str:
        return self.sec(key)

    def dtext(self, key: str, **kwargs):
        return text_pair(self.ar(key), self.sec(key), **kwargs)

    def dstring(self, key: str) -> str:
        return f"{self.ar(key)} / {self.sec(key)}"

    def btn_label(self, key: str, color=Colors.WHITE, size: int = 14, bold: bool = True):
        return text_pair(
            self.ar(key), self.sec(key),
            size=size, color=color, secondary_color=color, bold=bold,
        )

    def show_key_snack(self, key: str, color, duration: int = 3000):
        self.show_snack(self.ar(key), self.sec(key), color, duration)

    def _visible_view(self) -> str:
        for name, view in (
            ("list", self.list_view),
            ("add", self.add_view),
            ("edit", self.edit_view),
            ("detail", self.detail_view),
            ("settings", self.settings_view),
            ("stats", self.stats_view),
        ):
            if view.container.visible:
                return name
        return "list"

    def set_secondary_language(self, lang: str):
        if lang not in ("en", "fr"):
            lang = "en"
        previous = self._visible_view()
        self.secondary_lang = lang
        set_secondary_lang(lang)
        self.apply_language()
        if previous == "settings":
            self.settings_view.show()
        elif previous == "add":
            self.add_view.show()
        elif previous == "stats":
            self.stats_view.show()

    def _font(self) -> str:
        return LATIN_FONT

    def setup_ui(self):
        fonts_dir = os.path.join(os.path.dirname(__file__), "assets", "fonts")
        font_files = {
            "Comfortaa": "Comfortaa-Regular.ttf",
            "Comfortaa-Bold": "Comfortaa-Bold.ttf",
            "Comfortaa-Light": "Comfortaa-Light.ttf",
            "VIP-Rawy": "VIP-Rawy-Regular.ttf",
            "VIP-Rawy-Bold": "VIP-Rawy-Bold.ttf",
        }
        fonts = {
            family: os.path.join(fonts_dir, filename)
            for family, filename in font_files.items()
            if os.path.exists(os.path.join(fonts_dir, filename))
        }
        if fonts:
            self.page.fonts = fonts
        self.page.rtl = True

        self.setup_app_bar()
        self.setup_navigation()

        self.geolocator = None
        self.camera = None
        self.clipboard = None
        self.camera_available = False
        self.geolocator_available = False
        self.clipboard_available = False

        _is_desktop = self.page.platform in (ft.PagePlatform.WINDOWS, ft.PagePlatform.MACOS, ft.PagePlatform.LINUX)
        if not _is_desktop:
            try:
                from flet_geolocator import Geolocator, GeolocatorConfiguration, GeolocatorPositionAccuracy
                self.geolocator = Geolocator(
                    configuration=GeolocatorConfiguration(accuracy=GeolocatorPositionAccuracy.HIGH),
                )
                self.page.services.append(self.geolocator)
                self.geolocator_available = True
            except Exception as ex:
                self.logger.warning("Geolocator not available: %s", ex)

            try:
                from flet_camera import Camera
                self.camera = Camera(preview_enabled=False)
                self.page.overlay.append(self.camera)
                self.camera_available = True
            except Exception as ex:
                self.logger.warning("Camera init failed: %s", ex)

            try:
                self.clipboard = ft.Clipboard()
                self.page.services.append(self.clipboard)
                self.clipboard_available = True
            except Exception as ex:
                self.logger.warning("Clipboard not available: %s", ex)
        else:
            self.logger.info("Camera and Geolocator skipped on desktop platform: %s", self.page.platform)
            try:
                self.clipboard = ft.Clipboard()
                self.page.services.append(self.clipboard)
                self.clipboard_available = True
            except Exception as ex:
                self.logger.warning("Clipboard not available: %s", ex)

        self.list_view = TreeListView(self)
        self.add_view = TreeAddView(self)
        self.edit_view = TreeEditView(self)
        self.detail_view = TreeDetailView(self)
        self.settings_view = SettingsView(self)
        self.stats_view = StatsView(self)

        self.list_view.setup()
        self.add_view.setup()
        self.edit_view.setup()
        self.detail_view.setup()
        self.settings_view.setup()
        self.stats_view.setup()

        self.splash_container = Container(
            content=Column([
                Container(
                    content=Icon(Icons.PARK, size=80, color=Colors.WHITE),
                    bgcolor=Colors.GREEN_800,
                    width=120,
                    height=120,
                    border_radius=BorderRadius(60, 60, 60, 60),
                    alignment=alignment.Alignment(0, 0),
                ),
                self.dtext(
                    "app_title",
                    size=20,
                    secondary_size=13,
                    color=Colors.WHITE,
                    secondary_color=Colors.GREEN_100,
                    bold=True,
                    align=ft.TextAlign.CENTER,
                ),
                self.dtext(
                    "tagline",
                    size=13,
                    secondary_size=11,
                    color=Colors.GREEN_100,
                    secondary_color=Colors.GREEN_200,
                    align=ft.TextAlign.CENTER,
                ),
                Container(height=20),
                ProgressRing(
                    width=36,
                    height=36,
                    stroke_width=4,
                    color=Colors.WHITE,
                ),
                Container(height=10),
                self.dtext(
                    "loading",
                    size=11,
                    secondary_size=9,
                    color=Colors.GREEN_200,
                    secondary_color=Colors.GREEN_200,
                    align=ft.TextAlign.CENTER,
                ),
            ],
                horizontal_alignment=CrossAxisAlignment.CENTER,
                alignment=MainAxisAlignment.CENTER,
                spacing=12,
            ),
            gradient=LinearGradient(
                begin=alignment.Alignment(0, -1),
                end=alignment.Alignment(0, 1),
                colors=[Colors.GREEN_900, Colors.GREEN_700, Colors.GREEN_600],
            ),
            expand=True,
            alignment=alignment.Alignment(0, 0),
        )

        self.main_container = Stack([
            self.splash_container,
            self.list_view.container,
            self.add_view.container,
            self.edit_view.container,
            self.detail_view.container,
            self.settings_view.container,
            self.stats_view.container,
        ], expand=True)
        safe_main = SafeArea(
            content=self.main_container,
            expand=True,
            avoid_intrusions_top=True,
            avoid_intrusions_bottom=True,
            maintain_bottom_view_padding=True,
        )
        self.page.add(safe_main)
        self.splash_container.visible = True
        for c in (self.list_view.container, self.add_view.container, self.edit_view.container,
                  self.detail_view.container, self.settings_view.container, self.stats_view.container):
            c.visible = False
        self.page.update()

        import asyncio
        async def _hide_splash():
            await asyncio.sleep(2)
            self.splash_container.visible = False
            self.list_view.container.visible = True
            self.list_view.show()
            self.page.update()

        self.page.run_task(_hide_splash)

    def setup_app_bar(self):
        self.search_field = TextField(
            hint_text=self.dstring("search_hint"),
            hint_style=TextStyle(color=Colors.GREY_500, font_family="Comfortaa"),
            border=None,
            content_padding=Padding(10, 0, 10, 0),
            on_change=self.on_search_change,
            expand=True,
            text_size=16,
            text_style=TextStyle(font_family="Comfortaa"),
        )

        self.search_clear_btn = IconButton(
            icon=Icons.CLOSE,
            icon_color=Colors.GREY_500,
            visible=False,
            on_click=self.clear_search,
            tooltip=self.dstring("search_clear"),
        )

        self.search_button = IconButton(
            icon=Icons.SEARCH,
            icon_color=Colors.WHITE,
            icon_size=32,
            on_click=self.trigger_search,
            tooltip=self.dstring("search"),
        )

        self.tree_count_badge = Container(
            visible=False,
            padding=Padding(6, 2, 6, 2),
            border_radius=ft.BorderRadius(10, 10, 10, 10),
            bgcolor=Colors.GREEN_700,
        )

        self.search_input_container = Container(
            content=Row([
                self.search_field,
                self.tree_count_badge,
                self.search_clear_btn,
            ], spacing=8, alignment=MainAxisAlignment.END, vertical_alignment=CrossAxisAlignment.CENTER),
            width=280,
            height=40,
            bgcolor=Colors.WHITE,
            margin=ft.Margin(0, 0, 4, 0),
            border_radius=ft.BorderRadius(20, 20, 20, 20),
            padding=Padding(8, 0, 8, 0),
        )

        self.back_btn = IconButton(icon=Icons.ARROW_BACK, icon_color=Colors.WHITE, icon_size=32, tooltip=self.dstring("back"))
        self.stats_btn = IconButton(icon=Icons.ANALYTICS_OUTLINED, icon_color=Colors.WHITE, icon_size=32, on_click=lambda _: self.stats_view.show(), tooltip=self.dstring("statistics"))
        self.app_bar = AppBar(
            leading=None,
            title=None,
            bgcolor=Colors.GREEN_700,
            actions=[
                self.search_input_container,
                self.search_button,
                self.stats_btn,
                IconButton(icon=Icons.REFRESH, icon_color=Colors.WHITE, icon_size=32, on_click=lambda _: self.list_view.load_trees(), tooltip=self.dstring("refresh")),
            ],
            toolbar_height=48,
        )
        self.page.appbar = self.app_bar

    NAV_ITEMS = [
        (Icons.LIST_ALT, "nav_trees"),
        (Icons.ADD_CIRCLE, "nav_add"),
        (Icons.SETTINGS, "nav_settings"),
    ]

    def setup_navigation(self):
        self.nav_index = getattr(self, "nav_index", 0)
        self.nav_items_row = Row(spacing=0)
        self.nav_bar = Container(
            content=Column([
                ft.Divider(height=1, color=Colors.GREY_200),
                self.nav_items_row,
            ], spacing=0, tight=True),
            bgcolor=Colors.WHITE,
            padding=Padding(0, 0, 0, 4),
        )
        self._render_nav_items()
        self.page.navigation_bar = self.nav_bar

    def _render_nav_items(self):
        items = []
        for idx, (icon, key) in enumerate(self.NAV_ITEMS):
            selected = idx == self.nav_index
            color = Colors.GREEN_800 if selected else Colors.GREY_500
            items.append(
                Container(
                    content=Column([
                        Container(
                            content=Icon(icon, size=22, color=color),
                            bgcolor=Colors.GREEN_100 if selected else None,
                            padding=Padding(14, 3, 14, 3),
                            border_radius=BorderRadius(14, 14, 14, 14),
                        ),
                        self.dtext(
                            key,
                            size=10,
                            secondary_size=8,
                            color=color,
                            secondary_color=color,
                            bold=selected,
                            align=ft.TextAlign.CENTER,
                        ),
                    ], spacing=2, tight=True, horizontal_alignment=CrossAxisAlignment.CENTER, alignment=MainAxisAlignment.CENTER),
                    expand=True,
                    padding=Padding(0, 6, 0, 2),
                    on_click=lambda _, i=idx: self.on_nav_select(i),
                )
            )
        self.nav_items_row.controls = items

    def set_nav_index(self, idx: int):
        self.nav_index = idx
        self._render_nav_items()
        self.nav_bar.update()

    def on_nav_select(self, idx: int):
        if idx == 0:
            self.list_view.show()
        elif idx == 1:
            self.add_view.show()
        elif idx == 2:
            self.settings_view.show()
        self.set_nav_index(idx)

    def _switch_view(self, container):
        for c in (self.list_view.container, self.add_view.container, self.edit_view.container,
                  self.detail_view.container, self.settings_view.container, self.stats_view.container):
            c.visible = (c is container)
        self._remove_old_bottomsheets()
        self.main_container.update()

    def _remove_old_bottomsheets(self):
        if hasattr(self.page.overlay, 'controls'):
            self.page.overlay.controls = [
                c for c in self.page.overlay.controls
                if not isinstance(c, BottomSheet)
            ]
        else:
            self.page.overlay[:] = [
                c for c in self.page.overlay
                if not isinstance(c, BottomSheet)
            ]

    def apply_language(self):
        self.page.rtl = True
        self.page.update()
        self._rebuild_all_views()

    def _rebuild_all_views(self):
        self.setup_app_bar()
        self.setup_navigation()
        self.list_view.setup()
        self.add_view.setup()
        self.edit_view.setup()
        self.detail_view.setup()
        self.settings_view.setup()
        self.stats_view.setup()
        self.main_container.controls = [
            self.list_view.container,
            self.add_view.container,
            self.edit_view.container,
            self.detail_view.container,
            self.settings_view.container,
            self.stats_view.container,
        ]
        self.main_container.update()
        self.list_view.show()

    def trigger_search(self, e=None):
        if hasattr(self, 'search_field'):
            import asyncio
            asyncio.create_task(self.search_field.focus())
            self.list_view.current_page = 0
            self.list_view.load_trees()
        else:
            self.list_view.show()

    def on_search_change(self, e):
        self.search_query = e.control.value.strip()
        self.search_clear_btn.visible = bool(self.search_query)
        self.search_clear_btn.update()
        self.list_view.current_page = 0
        self.list_view.load_trees()

    def clear_search(self, e):
        self.search_field.value = ""
        self.search_query = ""
        self.search_clear_btn.visible = False
        self.search_clear_btn.update()
        self.search_field.update()
        invalidate_cache()
        self.list_view.current_page = 0
        self.list_view.load_trees()

    def show_snack(self, ar_message: str, second_message: str = None, color: str = Colors.GREY_800, duration: int = 3000):
        self.page.show_dialog(
            SnackBar(
                content=text_pair(
                    ar_message,
                    second_message if second_message is not None else ar_message,
                    size=13,
                    secondary_size=11,
                    color=Colors.WHITE,
                    secondary_color=Colors.WHITE,
                ),
                bgcolor=color,
                duration=duration,
            )
        )

    def show_error_popup(self, error_id: str, description: str):
        self.logger.error("Error %s: %s", error_id, description)

        def close_dlg(e):
            self.page.pop_dialog()

        dlg = AlertDialog(
            title=Row([
                Icon(Icons.ERROR, color=Colors.RED, size=24),
                text_pair(
                    f"{self.ar('error_title')} {error_id}",
                    f"{self.sec('error_title')} {error_id}",
                    size=15, color=Colors.RED, secondary_color=Colors.RED, bold=True,
                ),
            ]),
            content=Container(
                content=Column([
                    latin_text(description, size=12, color=Colors.GREY_800, selectable=True),
                ], spacing=8),
                width=350,
                padding=Padding(0, 8, 0, 0),
            ),
            actions=[
                TextButton(content=self.btn_label("ok", color=Colors.GREEN_700, size=13), on_click=close_dlg),
            ],
        )
        self.page.show_dialog(dlg)

    def confirm_delete_current(self):
        def confirm(e):
            self.page.pop_dialog()
            self.delete_current_tree()

        def cancel(e):
            self.page.pop_dialog()

        dlg = AlertDialog(
            title=self.dtext("delete_title", size=16, bold=True),
            content=self.dtext("confirm_delete", size=13),
            actions=[
                TextButton(content=self.btn_label("cancel", color=Colors.GREY_800, size=13), on_click=cancel),
                TextButton(content=self.btn_label("delete", color=Colors.RED, size=13), on_click=confirm),
            ],
        )
        self.page.show_dialog(dlg)

    def delete_current_tree(self):
        if self.current_tree_id:
            try:
                photos = delete_tree(self.current_tree_id)
            except Exception as ex:
                import uuid as _uuid
                error_id = _uuid.uuid4().hex[:8].upper()
                self.show_error_popup(error_id, f"Failed to delete tree: {ex}")
                return
            for p in photos:
                if not p or not os.path.isfile(p):
                    continue
                try:
                    os.remove(p)
                except Exception as ex:
                    self.logger.warning("Failed to remove photo %s: %s", p, ex)
            self.logger.info("Tree %s deleted", self.current_tree_id)
            self.show_key_snack("tree_deleted", Colors.GREEN)
            self.list_view.show()

    def show_tree_context_menu(self, tree: dict):
        def make_handler(fn):
            def handler(e):
                self.page.pop_dialog()
                fn()
            return handler

        def on_edit():
            self.current_tree_id = tree["id"]
            self.current_tree_data = tree
            self.edit_view.show(tree)

        def on_delete():
            self.current_tree_id = tree["id"]
            self.confirm_delete_current()

        def on_history():
            self.show_history_bottom_sheet(tree["id"])

        items = Column([
            ListTile(leading=Icon(Icons.EDIT), title=self.dtext("edit_action", size=13), on_click=make_handler(on_edit)),
            ListTile(leading=Icon(Icons.FLAG), title=self.dtext("quick_status", size=13), on_click=make_handler(lambda: self.show_status_picker(tree))),
            ListTile(leading=Icon(Icons.HISTORY), title=self.dtext("view_history", size=13), on_click=make_handler(on_history)),
            ListTile(leading=Icon(Icons.DELETE), title=self.dtext("delete_action", size=13), on_click=make_handler(on_delete)),
        ], spacing=0)

        bs = BottomSheet(
            content=Container(
                content=Column([
                    self.dtext("actions", size=17, bold=True),
                    ft.Divider(),
                    items,
                ], spacing=8, tight=True),
                padding=Padding(20, 20, 20, 20),
            ),
        )
        self.page.show_dialog(bs)

    def show_status_picker(self, tree: dict):
        def on_status_click(status):
            update_tree_status(tree["id"], status)
            self.show_snack(
                f"{self.ar('status_updated')}: {localized_status(status, 'ar')}",
                f"{self.sec('status_updated')}: {localized_status(status, self.secondary_lang)}",
                Colors.GREEN,
            )
            self.list_view.load_trees()
            self.page.pop_dialog()

        items = []
        for status, color in STATUS_LOOKUP.items():
            items.append(
                PopupMenuItem(
                    content=Row([
                        Container(width=12, height=12, bgcolor=color, border_radius=ft.BorderRadius(6, 6, 6, 6)),
                        text_pair(
                            localized_status(status, "ar"),
                            localized_status(status, self.secondary_lang),
                            size=12,
                        ),
                    ], spacing=10),
                    on_click=lambda _, s=status: on_status_click(s),
                )
            )

        bs = BottomSheet(
            content=Container(
                content=Column([
                    self.dtext("change_status", size=17, bold=True),
                    ft.Divider(),
                    Container(
                        content=Column(items, spacing=4, scroll=ft.ScrollMode.AUTO, tight=True),
                        height=380,
                    ),
                ], spacing=8, tight=True),
                padding=Padding(20, 20, 20, 20),
            ),
        )
        self.page.show_dialog(bs)

    def show_history_bottom_sheet(self, tree_id: int):
        tree = get_tree(tree_id)
        if not tree:
            return

        visits = tree.get("visits", [])
        items = [build_visit_card(self, v) for v in reversed(visits)]

        bs = BottomSheet(
            content=Container(
                content=Column([
                    self.dtext("visit_history", size=17, bold=True),
                    ft.Divider(),
                    Container(
                        content=Column(items, spacing=8, scroll=ft.ScrollMode.AUTO, tight=True)
                        if items else self.dtext("no_visits", size=13, secondary_size=10),
                        height=300,
                    ),
                ], spacing=8, tight=True),
                padding=Padding(20, 20, 20, 20),
                height=400,
            ),
        )
        self.page.show_dialog(bs)


def main(page: Page):
    try:
        app = TreesApp(page)
        app.logger.info("App started")
        app.setup_ui()
    except Exception as ex:
        logging.basicConfig(level=logging.DEBUG)
        logging.getLogger("farmtree").error("Startup failed: %s", ex, exc_info=True)
        raise


if __name__ == "__main__":
    try:
        ft.run(main, assets_dir="assets")
    except Exception as ex:
        logging.basicConfig(level=logging.DEBUG)
        logging.getLogger("farmtree").critical("Unhandled exception: %s", ex, exc_info=True)
        raise
