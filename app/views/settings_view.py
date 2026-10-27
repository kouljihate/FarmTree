import flet as ft
from flet import (
    Container, Row, Column, Card, ListTile, AlertDialog,
    TextButton, Divider, Icon, Icons, Colors, Padding,
    ScrollMode, IconButton, BorderRadius,
    MainAxisAlignment, CrossAxisAlignment,
)
from app.config import LOCAL_ONLY
from app.settings import LANGUAGES
from app.views.components import text_pair, latin_text, arabic_text


class SettingsView:
    def __init__(self, app):
        self.app = app

    def t(self, key: str) -> str:
        return self.app.t(key)

    def setup(self):
        self.lang_choices = Row(spacing=8)
        self._build_lang_choices()

        self.container = Container(
            content=Column([
                self.app.dtext(
                    "settings", size=22, secondary_size=14,
                    color=Colors.GREEN_700, secondary_color=Colors.GREEN_700, bold=True,
                ),
                Divider(height=2, color=Colors.GREEN_200),
                Container(height=10),
                Card(
                    content=Container(
                        content=Column([
                            Row([
                                Icon(Icons.LANGUAGE, color=Colors.GREEN_700),
                                Column([
                                    self.app.dtext("secondary_language", size=13, secondary_size=10, bold=True),
                                    self.app.dtext(
                                        "secondary_language_sub", size=11, secondary_size=9,
                                        color=Colors.GREY_600, secondary_color=Colors.GREY_600,
                                    ),
                                ], spacing=2, expand=True, tight=True),
                                arabic_text("ع", size=18, color=Colors.GREEN_700, bold=True),
                            ], spacing=10, vertical_alignment=CrossAxisAlignment.CENTER),
                            Divider(height=8),
                            self.lang_choices,
                            self.app.dtext(
                                "bilingual_note", size=10, secondary_size=8,
                                color=Colors.GREY_500, secondary_color=Colors.GREY_500,
                            ),
                        ], spacing=8, tight=True),
                        padding=Padding(16, 10, 16, 10),
                    ),
                    elevation=2,
                ),
                Container(height=5),
                Card(
                    content=ListTile(
                        leading=Icon(Icons.HELP, color=Colors.GREEN_700),
                        title=self.app.dtext("help", size=13, secondary_size=10, bold=True),
                        subtitle=self.app.dtext("help_subtitle", size=11, secondary_size=9),
                        on_click=self.show_help,
                    ),
                    elevation=2,
                ),
                Container(height=5),
                Card(
                    content=ListTile(
                        leading=Icon(Icons.INFO, color=Colors.GREEN_700),
                        title=self.app.dtext("about", size=13, secondary_size=10, bold=True),
                        subtitle=Column([
                            self.app.dtext("about", size=11, secondary_size=9),
                            latin_text("v" + str(self.app.version), size=9, color=Colors.GREY_500),
                        ], spacing=0, tight=True),
                        on_click=self.show_about,
                    ),
                    elevation=2,
                ),
                Container(height=5),
                Card(
                    content=ListTile(
                        leading=Icon(Icons.BUG_REPORT, color=Colors.GREEN_700),
                        title=self.app.dtext("view_logs", size=13, secondary_size=10, bold=True),
                        subtitle=self.app.dtext("view_logs_subtitle", size=11, secondary_size=9),
                        on_click=self.show_logs,
                    ),
                    elevation=2,
                ),
            ], spacing=0, scroll=ScrollMode.AUTO),
            padding=Padding(20, 20, 20, 20),
            expand=True,
            visible=False,
        )

    def _build_lang_choices(self):
        self.lang_choices.controls = [
            self._lang_tile("en", "English"),
            self._lang_tile("fr", "Français"),
        ]

    def _lang_tile(self, lang: str, latin_label: str):
        selected = self.app.secondary_lang == lang
        return Container(
            content=Column([
                arabic_text(
                    self.app.ar("english") if lang == "en" else self.app.ar("french"),
                    size=12,
                    color=Colors.WHITE if selected else Colors.GREEN_800,
                    bold=True,
                ),
                latin_text(
                    latin_label,
                    size=10,
                    color=Colors.WHITE if selected else Colors.GREY_700,
                    bold=selected,
                ),
            ], spacing=0, tight=True, alignment=MainAxisAlignment.CENTER),
            bgcolor=Colors.GREEN_700 if selected else Colors.GREEN_50,
            padding=Padding(14, 8, 14, 8),
            border_radius=BorderRadius(10, 10, 10, 10),
            on_click=lambda _, code=lang: self.on_language_change(code),
            expand=True,
        )

    def show(self):
        self._build_lang_choices()
        self.app.app_bar.leading = None
        self.app._switch_view(self.container)
        self.app.set_nav_index(2)
        self.app.page.bottom_appbar = None
        self.app.page.update()

    def on_language_change(self, lang: str):
        if lang not in LANGUAGES or lang == self.app.secondary_lang:
            return
        self.app.set_secondary_language(lang)

    def show_help(self, e):
        def close(e):
            self.app.page.pop_dialog()

        help_rows = Column(spacing=8, tight=True)
        for i in range(1, 7):
            help_rows.controls.append(
                Row([
                    Icon(Icons.CHECK_CIRCLE_OUTLINE, size=16, color=Colors.GREEN_700),
                    Column([
                        arabic_text(self.app.ar(f"help_text_{i}"), size=12),
                        latin_text(self.app.sec(f"help_text_{i}"), size=10, color=Colors.GREY_700),
                    ], spacing=0, tight=True, expand=True),
                ], spacing=8, vertical_alignment=CrossAxisAlignment.START),
            )

        dlg = AlertDialog(
            title=self.app.dtext("help_title", size=17, bold=True),
            content=help_rows,
            actions=[TextButton(content=self.app.btn_label("close", color=Colors.GREEN_700, size=13), on_click=close)],
        )
        self.app.page.show_dialog(dlg)

    def show_about(self, e):
        def close(e):
            self.app.page.pop_dialog()

        dlg = AlertDialog(
            title=self.app.dtext("about_title", size=17, bold=True),
            content=Column([
                self.app.dtext("app_title", size=16, secondary_size=12, bold=True),
                latin_text("v" + str(self.app.version), size=11, color=Colors.GREY_600),
                Divider(),
                self.app.dtext("about_desc", size=12, secondary_size=10),
            ], spacing=8, tight=True),
            actions=[TextButton(content=self.app.btn_label("close", color=Colors.GREEN_700, size=13), on_click=close)],
        )
        self.app.page.show_dialog(dlg)

    def show_logs(self, e):
        from app.logger import read_logs, clear_logs, export_logs
        from datetime import datetime
        from urllib.parse import quote

        def now_text() -> str:
            return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        header_time = latin_text(now_text(), size=10, color=Colors.GREY_600)

        def make_lines():
            return [
                latin_text(line.rstrip(), size=11, color=Colors.GREY_900, selectable=True)
                for line in read_logs(200)
            ]

        log_body = Column(make_lines(), scroll=ScrollMode.AUTO, spacing=2, expand=True)

        def close(e):
            self.app.page.pop_dialog()

        def refresh(e):
            log_body.controls = make_lines()
            header_time.value = now_text()
            log_body.update()
            header_time.update()

        def clear(e):
            clear_logs()
            log_body.controls = [self.app.dtext("no_logs", size=11, secondary_size=9)]
            header_time.value = now_text()
            log_body.update()
            header_time.update()
            self.app.show_key_snack("logs_cleared", Colors.GREEN)

        def export(e):
            path = export_logs()
            if path:
                self.app.show_snack(
                    f"{self.app.ar('exported_to')}: {path}",
                    f"{self.app.sec('exported_to')}: {path}",
                    Colors.GREEN,
                )
            else:
                self.app.show_key_snack("export_failed", Colors.RED)

        async def copy_clipboard(e):
            clipboard = getattr(self.app, "clipboard", None)
            if clipboard is None:
                self.app.show_key_snack("clipboard_unavailable", Colors.RED)
                return
            text = "".join(read_logs(200))
            try:
                await clipboard.set(text)
                self.app.show_key_snack("copied", Colors.GREEN)
            except Exception as ex:
                self.app.logger.warning("Clipboard copy failed: %s", ex)
                self.app.show_key_snack("copy_failed", Colors.RED)

        async def share_whatsapp(e):
            text = "".join(read_logs(200))[:4000]
            if not text.strip():
                self.app.show_key_snack("no_logs", Colors.RED)
                return
            self.app.page.launch_url(f"https://wa.me/?text={quote(text)}")

        header = Row([
            Icon(Icons.BUG_REPORT, size=18, color=Colors.GREEN_700),
            self.app.dtext("logs_title", size=15, secondary_size=11, bold=True),
            header_time,
        ], spacing=8, alignment=MainAxisAlignment.START, vertical_alignment=CrossAxisAlignment.CENTER)

        actions = [
            IconButton(Icons.DELETE_OUTLINE, icon_color=Colors.RED_700, on_click=clear),
            IconButton(Icons.SAVE_ALT, icon_color=Colors.GREEN_700, on_click=export),
            IconButton(Icons.COPY, icon_color=Colors.BLUE_700, on_click=copy_clipboard),
            IconButton(Icons.REFRESH, icon_color=Colors.ORANGE_700, on_click=refresh),
            IconButton(Icons.CLOSE, icon_color=Colors.GREY_600, on_click=close),
        ]
        if not LOCAL_ONLY:
            actions.insert(3, IconButton(Icons.SHARE, icon_color=Colors.PURPLE_700, on_click=share_whatsapp))

        dlg = AlertDialog(
            title=header,
            content=Container(log_body, width=420, height=450),
            actions=[Row(actions, spacing=4, alignment=MainAxisAlignment.END)],
            actions_padding=Padding(12, 8, 12, 8),
        )
        self.app.page.show_dialog(dlg)
