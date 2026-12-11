import os
import logging
import socket
import flet as ft

from flet import (
    Page, AppBar, IconButton, Icon, Icons, TextField,
    Colors, Container, Stack, Row, Column, SnackBar, SafeArea,
    TextStyle,
    Padding, CrossAxisAlignment, MainAxisAlignment,
    PopupMenuItem, BottomSheet, AlertDialog, TextButton,
    ListTile, alignment, ProgressRing, LinearGradient, BorderRadius,
)
from app.config import STATUS_LOOKUP
from app.database import init_db, delete_tree, get_tree, update_tree_status, invalidate_cache
from app.logger import get_logger
from app.views.components import (
    TRANSLATIONS, build_visit_card, text_pair, latin_text,
    LATIN_FONT,
    localized_status,
    set_font_scales as apply_font_scales,
)
from app.settings import (
    FONT_SCALES, get_secondary_lang, set_secondary_lang,
    get_font_scales as load_font_scales, set_font_scale as persist_font_scale,
)
from app.views.list_view import TreeListView
from app.views.add_view import TreeAddView
from app.views.edit_view import TreeEditView
from app.views.detail_view import TreeDetailView
from app.views.settings_view import SettingsView
from app.views.stats_view import StatsView
from app.views.login_view import LoginView
from app.views.sync_view import SyncView
from app import auth as auth_mod
from app import mongo_sync
import version


# Network indicator colours. The app bar is GREEN_700, so "green" here has to be a
# different, much lighter green — GREEN_600 was near-indistinguishable from the bar.
ONLINE_COLOR = Colors.LIGHT_GREEN_300
OFFLINE_COLOR = Colors.RED_300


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
        self.current_tree_id = None
        self.current_tree_data = None
        self.captured_gps_lat = ""
        self.captured_gps_lon = ""
        self.secondary_lang = get_secondary_lang()
        self.font_scales = load_font_scales()
        self.current_user = None
        apply_font_scales(*self.font_scales)
        self.version = version.version
        self._gps_task = None
        self._ui_mounted = False
        # None until the first probe finishes; the icon starts green (optimistic)
        # and flips to red as soon as a probe fails.
        self._net_online = None
        self._net_task_started = False
        # Throttles auto-sync so the 15 s connectivity poll does not hammer Atlas.
        self._last_sync_try = 0.0

        self.logger = get_logger()

        try:
            self.db = init_db()
        except Exception as ex:
            self.logger.error("Failed to init DB: %s", ex, exc_info=True)
            raise

    def ar(self, key: str) -> str:
        return TRANSLATIONS["ar"].get(key, key)

    def en(self, key: str) -> str:
        return TRANSLATIONS["en"].get(key, key)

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
            ("sync", self.sync_view),
            ("login", self.login_view),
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

    def font_scale_index(self, kind: str) -> int:
        """Index of the current font size step for "ar" or "sec" (the 2nd language)."""
        current = self.font_scales[0] if kind == "ar" else self.font_scales[1]
        return min(range(len(FONT_SCALES)), key=lambda i: abs(FONT_SCALES[i] - current))

    def font_scale_key(self, kind: str) -> str:
        names = ("font_scale_small", "font_scale_normal", "font_scale_large", "font_scale_xlarge")
        return names[self.font_scale_index(kind)]

    def step_font_scale(self, kind: str, delta: int):
        index = self.font_scale_index(kind) + delta
        if not 0 <= index < len(FONT_SCALES):
            return
        self.set_font_scale(kind, FONT_SCALES[index])

    def set_font_scale(self, kind: str, scale: float):
        """Persist a font size step and rebuild the UI with it applied."""
        if kind not in ("ar", "sec"):
            return
        if not persist_font_scale(kind, scale):
            return
        previous = self._visible_view()
        self.font_scales = load_font_scales()
        apply_font_scales(*self.font_scales)
        self._rebuild_all_views()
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
        self.page.on_resize = self.on_page_resize
        # Keep the system back gesture inside the app while a sub-screen is open.
        self.page.views[0].on_confirm_pop = self.on_confirm_pop
        self.page.on_view_pop = self.on_view_pop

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

        try:
            self.file_picker = ft.FilePicker()
            self.page.services.append(self.file_picker)
        except Exception as ex:
            self.file_picker = None
            self.logger.warning("File picker not available: %s", ex)

        self.list_view = TreeListView(self)
        self.add_view = TreeAddView(self)
        self.edit_view = TreeEditView(self)
        self.detail_view = TreeDetailView(self)
        self.settings_view = SettingsView(self)
        self.stats_view = StatsView(self)
        self.sync_view = SyncView(self)
        self.login_view = LoginView(self)

        self.list_view.setup()
        self.add_view.setup()
        self.edit_view.setup()
        self.detail_view.setup()
        self.settings_view.setup()
        self.stats_view.setup()
        self.sync_view.setup()
        self.login_view.setup()

        self.splash_container = Container(
            content=Column([
                Container(
                    content=ft.Image(src="splash_logo.png", width=100, height=100, fit=ft.BoxFit.CONTAIN),
                    bgcolor=Colors.WHITE,
                    width=132,
                    height=132,
                    border_radius=BorderRadius(66, 66, 66, 66),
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
                Container(height=6),
                latin_text(f"v{self.version}", size=12, color=Colors.GREEN_100, bold=True, text_align=ft.TextAlign.CENTER),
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
            self.sync_view.container,
            self.login_view.container,
        ], expand=True)
        safe_main = SafeArea(
            content=self.main_container,
            expand=True,
            avoid_intrusions_top=True,
            avoid_intrusions_bottom=True,
            maintain_bottom_view_padding=True,
        )
        self.page.add(safe_main)
        self._ui_mounted = True
        self.splash_container.visible = True
        for c in (self.list_view.container, self.add_view.container, self.edit_view.container,
                  self.detail_view.container, self.settings_view.container, self.stats_view.container,
                  self.sync_view.container, self.login_view.container):
            c.visible = False
        self.page.update()

        import asyncio
        async def _hide_splash():
            await asyncio.sleep(2)
            self.splash_container.visible = False
            # Restore a saved session (offline login) before showing the list.
            username = auth_mod.load_session()
            if username:
                user = auth_mod.get_user(username)
                if user:
                    self.current_user = user
                    self.apply_user_filter()
                    self.list_view.container.visible = True
                    self.list_view.show()
                    self.page.update()
                    # Pull the full cloud copy into the local store on login.
                    self.page.run_task(self.run_sync)
                    return
            self.login_view.container.visible = True
            self.login_view.show()
            self.page.update()

        if not self._net_task_started:
            self._net_task_started = True
            self.page.run_task(self.watch_network)

        self.page.run_task(_hide_splash)

    def setup_app_bar(self):
        # The search text follows the second-language font size setting, and the
        # pill grows with it so a larger step never clips the text.
        search_size = self._search_text_size()
        search_height = max(34, search_size + 10)
        self.search_field = TextField(
            hint_text=self.dstring("search_hint"),
            hint_style=TextStyle(color=Colors.GREY_500, font_family="Comfortaa", size=search_size),
            border=None,
            content_padding=Padding(6, 0, 6, 0),
            on_change=self.on_search_change,
            expand=True,
            text_size=search_size,
            text_style=TextStyle(font_family="Comfortaa", size=search_size),
        )

        self.search_clear_btn = IconButton(
            icon=Icons.CLOSE,
            icon_color=Colors.GREY_500,
            icon_size=16,
            width=24,
            height=24,
            padding=Padding(0, 0, 0, 0),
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
            padding=Padding(5, 1, 5, 1),
            border_radius=ft.BorderRadius(8, 8, 8, 8),
            bgcolor=Colors.GREEN_700,
        )

        self.search_input_container = Container(
            content=Row([
                self.search_field,
                self.tree_count_badge,
                self.search_clear_btn,
            ], spacing=2, alignment=MainAxisAlignment.END, vertical_alignment=CrossAxisAlignment.CENTER),
            width=self._search_pill_width(),
            height=search_height,
            bgcolor=Colors.GREY_100,
            border_radius=ft.BorderRadius(search_height // 2, search_height // 2, search_height // 2, search_height // 2),
            padding=Padding(6, 0, 6, 0),
        )

        # Search box sits in the middle of the toolbar: the equal spacers make the
        # pill centred between the leading search button and the trailing actions.
        self.search_title = Row(
            [
                Container(expand=1),
                self.search_input_container,
                Container(expand=1),
            ],
            spacing=0,
            alignment=MainAxisAlignment.CENTER,
            vertical_alignment=CrossAxisAlignment.CENTER,
        )

        self.back_btn = IconButton(icon=Icons.ARROW_BACK, icon_color=Colors.WHITE, icon_size=32, tooltip=self.dstring("back"))
        # Network status sits right after the search button, drawn straight on the
        # GREEN_700 toolbar: ONLINE_COLOR is a much lighter green so it never reads
        # as part of the bar itself, and OFFLINE_COLOR is a light red for the same
        # reason (both carry far more contrast on GREEN_700 than GREEN_600/RED did).
        _online = self._net_online is not False
        self.network_icon = Icon(
            Icons.WIFI if _online else Icons.WIFI_OFF,
            size=22,
            color=ONLINE_COLOR if _online else OFFLINE_COLOR,
            semantics_label=self.dstring("online" if _online else "offline"),
        )
        self.network_status = Container(
            content=self.network_icon,
            width=28,
            height=28,
            alignment=alignment.Alignment(0, 0),
            tooltip=self.dstring("online" if _online else "offline"),
        )
        self.stats_btn = IconButton(icon=Icons.ANALYTICS_OUTLINED, icon_color=Colors.WHITE, icon_size=32, on_click=lambda _: self.stats_view.show(), tooltip=self.dstring("statistics"))
        self.app_bar = AppBar(
            leading=Row(
                [self.search_button, self.network_status],
                spacing=0,
                tight=True,
                vertical_alignment=CrossAxisAlignment.CENTER,
            ),
            leading_width=84,
            title=self.search_title,
            title_spacing=4,
            bgcolor=Colors.GREEN_700,
            actions=[
                self.stats_btn,
                IconButton(icon=Icons.REFRESH, icon_color=Colors.WHITE, icon_size=32, on_click=self.on_refresh, tooltip=self.dstring("refresh")),
            ],
            toolbar_height=48,
        )
        self.page.appbar = self.app_bar

    def _search_text_size(self) -> int:
        """Search text size, following the second-language font size setting."""
        return max(10, int(round(13 * self.font_scales[1])))

    def _search_pill_width(self, page_width=None) -> int:
        """Fit the search pill to the toolbar so it stays compact on every phone.

        The toolbar spends ~84 px on the leading slot (search button + network
        status), ~100 px on the two actions, 8 px on the title spacing and 12 px of
        slack; the rest is shared by the two equal spacers around the pill, so a pill
        this wide stays centred with a small gap on either side at any screen width
        (320 dp phone up to a wide desktop window, where it is capped). The lower
        bound matches what a 320 dp phone leaves over, so the pill never overflows.
        """
        if page_width is None:
            page_width = getattr(self.page, "width", None)
        if not isinstance(page_width, (int, float)) or page_width <= 0:
            page_width = 380
        return int(max(116, min(240, page_width - 204)))

    def apply_search_pill_width(self, page_width=None):
        """Re-size the search pill after a rotation or window resize."""
        container = getattr(self, "search_input_container", None)
        if container is None:
            return
        width = self._search_pill_width(page_width)
        if container.width == width:
            return
        container.width = width
        # Updating before the UI is mounted in the page raises; the width is
        # picked up by the first build anyway.
        if getattr(self, "_ui_mounted", False):
            try:
                container.update()
            except RuntimeError:
                # Only raised by Flet for a control that is not mounted yet.
                pass

    def on_page_resize(self, e):
        self.apply_search_pill_width(getattr(e, "width", None))

    NAV_ITEMS = [
        (Icons.LIST_ALT, "nav_trees"),
        (Icons.ADD_CIRCLE, "nav_add"),
        (Icons.SETTINGS, "nav_settings"),
        (Icons.CLOUD_SYNC, "nav_sync"),
    ]

    def setup_navigation(self):
        self.nav_index = getattr(self, "nav_index", 0)
        self.nav_items_row = Row(spacing=0)
        # Material bottom bars keep their content clear of the phone's own navigation
        # bar by wrapping it in a safe area while the coloured background still fills
        # to the screen edge (Flutter's BottomAppBar does exactly this). Without it the
        # items sit under the system bar, which swallows the taps.
        self.nav_bar = Container(
            content=SafeArea(
                content=Column([
                    ft.Divider(height=1, color=Colors.GREY_200),
                    self.nav_items_row,
                ], spacing=0, tight=True),
                avoid_intrusions_top=False,
                avoid_intrusions_left=False,
                avoid_intrusions_right=False,
                avoid_intrusions_bottom=True,
                maintain_bottom_view_padding=True,
                minimum_padding=Padding(0, 0, 0, 4),
            ),
            bgcolor=Colors.WHITE,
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
        try:
            self.nav_bar.update()
        except RuntimeError:
            # Not mounted yet, or swapped out by a rebuild: the next build draws it.
            pass

    def on_nav_select(self, idx: int):
        try:
            from app.logger import log_click
            log_click("nav_select", str(idx))
        except Exception:
            pass
        if idx == 0:
            self.list_view.show()
        elif idx == 1:
            self.add_view.show()
        elif idx == 2:
            self.settings_view.show()
        elif idx == 3:
            self.sync_view.show()
        self.set_nav_index(idx)

    def _switch_view(self, container):
        for c in (self.list_view.container, self.add_view.container, self.edit_view.container,
                  self.detail_view.container, self.settings_view.container, self.stats_view.container,
                  self.sync_view.container, self.login_view.container):
            c.visible = (c is container)
        # The login screen is full-screen: no app bar and no bottom navigation.
        is_login = (container is self.login_view.container)
        if getattr(self, "app_bar", None) is not None:
            self.page.appbar = None if is_login else self.app_bar
        if getattr(self, "nav_bar", None) is not None:
            self.page.navigation_bar = None if is_login else self.nav_bar
        self._set_back_guard(container is not self.list_view.container)
        self.main_container.update()

    def _set_back_guard(self, guard: bool):
        """Block the system back gesture only while a sub-screen is open.

        Sub-screens are containers inside one View, so without this the gesture
        leaves the app instead of returning to the tree list. On the list the
        guard is off, so back keeps its normal exit behaviour.
        """
        views = getattr(self.page, "views", None)
        if not views:
            return
        root = views[0]
        if root.can_pop == (not guard):
            return
        root.can_pop = not guard
        try:
            self.page.update()
        except RuntimeError:
            pass

    async def on_confirm_pop(self, e=None):
        """System back on a sub-screen: stay in the app and show the tree list."""
        views = getattr(self.page, "views", None)
        try:
            if views:
                await views[0].confirm_pop(False)
        except Exception as ex:
            self.logger.warning("confirm_pop failed: %s", ex)
        self.list_view.show()

    def on_view_pop(self, e=None):
        """Back from the app bar: return to the tree list from a sub-screen."""
        if self._visible_view() != "list":
            self.list_view.show()

    def on_refresh(self, e=None):
        try:
            from app.logger import log_click
            log_click("refresh", self._visible_view())
        except Exception:
            pass
        """Refresh the data behind the screen the user is looking at."""
        if getattr(self, "stats_view", None) is not None and self.stats_view.container.visible:
            self.stats_view.load_stats()
        elif getattr(self, "sync_view", None) is not None and self.sync_view.container.visible:
            self.sync_view.refresh()
        else:
            self.list_view.load_trees()

    def _probe_network(self, timeout: float = 2.0) -> bool:
        """True when a TCP connection to a public resolver actually succeeds.

        A real connect beats interface flags or DNS: it is what the device can do
        right now, and it works the same on Android and on the desktop build.
        """
        try:
            socket.create_connection(("1.1.1.1", 53), timeout=timeout).close()
            return True
        except OSError:
            return False

    async def watch_network(self, interval: float = 15.0):
        """Keep the app-bar network icon in step with real connectivity.

        Runs for the life of the page. The blocking probe goes to a worker thread so
        the UI never stalls for the 2 s connect timeout.
        """
        import asyncio

        while True:
            try:
                online = await asyncio.to_thread(self._probe_network)
            except Exception as ex:
                self.logger.warning("Network probe failed: %s", ex)
                online = False
            self._set_network_state(online)
            # The probe only drives the icon: a network that blocks 1.1.1.1:53
            # still reaches Atlas, so the sync must not be gated on it.
            await self._auto_sync()
            await asyncio.sleep(interval)

    async def _auto_sync(self, min_interval: float = 300.0):
        """Push/pull the cloud copy, at most once per `min_interval`.

        Called from `watch_network`, so it rides the 15 s poll but only actually
        talks to Atlas every `min_interval` seconds — whether or not the probe to
        1.1.1.1 succeeded. Without a configured connection string it is a no-op.
        """
        import time

        if not mongo_sync.is_configured():
            return
        if time.monotonic() - self._last_sync_try < min_interval:
            return
        await self.run_sync()

    def request_sync(self):
        """Sync right after a local write when a cloud project is configured."""
        if not mongo_sync.is_configured():
            return
        try:
            self.page.run_task(self.run_sync)
        except Exception as ex:
            self.logger.warning("Could not start the sync: %s", ex)

    async def run_sync(self) -> dict:
        """Run one cloud sync on a worker thread and refresh what is on screen."""
        import asyncio
        import time

        self._last_sync_try = time.monotonic()
        try:
            result = await asyncio.to_thread(mongo_sync.sync_now)
        except Exception as ex:
            self.logger.warning("Cloud sync crashed: %s", ex)
            return {"ok": False, "error": str(ex), "pushed": 0, "pulled": 0}
        if result.get("ok") and (result.get("pushed") or result.get("pulled")):
            try:
                invalidate_cache()
                view = self._visible_view()
                if view == "list":
                    self.list_view.load_trees()
                elif view == "stats":
                    self.stats_view.load_stats()
            except (AttributeError, RuntimeError) as ex:
                # The UI may not be built yet on the first probe; the next screen
                # load reads the synced data anyway.
                self.logger.warning("Could not refresh the view after sync: %s", ex)
        return result

    def _set_network_state(self, online: bool):
        """Repaint the network icon; safe to call before the bar exists."""
        changed = online != self._net_online
        self._net_online = online
        if not changed:
            return
        icon = getattr(self, "network_icon", None)
        status = getattr(self, "network_status", None)
        if icon is None or status is None:
            return
        label = self.dstring("online" if online else "offline")
        icon.icon = Icons.WIFI if online else Icons.WIFI_OFF
        icon.color = ONLINE_COLOR if online else OFFLINE_COLOR
        icon.semantics_label = label
        status.tooltip = label
        try:
            status.update()
        except RuntimeError:
            # Not mounted, or replaced by a rebuild; the next bar is built from
            # _net_online, so the state is not lost.
            pass

    def apply_user_filter(self):
        from app import database as _db
        user = getattr(self, "current_user", None)
        lands = None
        if user:
            lands = user.get("lands")
        _db.set_allowed_lands(lands)

    def logout(self):
        auth_mod.clear_session()
        self.current_user = None
        self.apply_user_filter()
        self.login_view.show()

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
        self.sync_view.setup()
        self.login_view.setup()
        self.main_container.controls = [
            self.list_view.container,
            self.add_view.container,
            self.edit_view.container,
            self.detail_view.container,
            self.settings_view.container,
            self.stats_view.container,
            self.sync_view.container,
            self.login_view.container,
        ]
        self.main_container.update()
        self.list_view.show()

    def trigger_search(self, e=None):
        if hasattr(self, 'search_field'):
            self.page.run_task(self.search_field.focus)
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
            try:
                update_tree_status(tree["id"], status)
            except Exception as ex:
                self.logger.error("Failed to update tree %s status: %s", tree.get("id"), ex, exc_info=True)
                self.page.pop_dialog()
                self.show_key_snack("error_updating", Colors.RED)
                return
            # Close the sheet first: snackbars share the same dialog stack, so a
            # snackbar shown beforehand would be what pop_dialog() closes.
            self.page.pop_dialog()
            self.show_snack(
                f"{self.ar('status_updated')}: {localized_status(status, 'ar')}",
                f"{self.sec('status_updated')}: {localized_status(status, self.secondary_lang)}",
                Colors.GREEN,
            )
            self.list_view.load_trees()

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
