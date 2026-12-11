import flet as ft
from flet import (
    Container, Row, Column, Card, ListTile, AlertDialog, OutlinedButton,
    TextButton, Divider, Icon, Icons, Colors, Padding,
    ScrollMode, IconButton, BorderRadius,
    MainAxisAlignment, CrossAxisAlignment,
)
from app.config import LOCAL_ONLY
from app import mongo_sync
from app.database import export_backup_bytes, import_backup_bytes
from app.settings import LANGUAGES, FONT_SCALES
from app.views.components import latin_text, arabic_text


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
                self._font_size_card(),
                Container(height=5),
                self._database_card(),
                Container(height=5),
                self._backup_card(),
                Container(height=5),
                Card(
                    content=ListTile(
                        leading=Icon(Icons.LOGOUT, color=Colors.RED_700),
                        title=self.app.dtext("logout", size=13, secondary_size=10, bold=True),
                        subtitle=self.app.dtext("logout", size=11, secondary_size=9, color=Colors.GREY_600, secondary_color=Colors.GREY_600),
                        on_click=lambda e: self.app.logout(),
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

    def _dialog_width(self, default: int = 420) -> int:
        """Dialog width that still fits a phone screen."""
        width = getattr(self.app.page, "width", None)
        if not isinstance(width, (int, float)) or width <= 0:
            return default
        return int(max(240, min(default, width - 48)))

    def _backup_card(self):
        return Card(
            content=Container(
                content=Column([
                    Row([
                        Icon(Icons.BACKUP, color=Colors.GREEN_700),
                        Column([
                            self.app.dtext("backup", size=13, secondary_size=10, bold=True),
                            self.app.dtext(
                                "backup_sub", size=11, secondary_size=9,
                                color=Colors.GREY_600, secondary_color=Colors.GREY_600,
                            ),
                        ], spacing=2, expand=True, tight=True),
                    ], spacing=10, vertical_alignment=CrossAxisAlignment.CENTER),
                    Divider(height=8),
                    Row([
                        OutlinedButton(
                            content=self.app.btn_label("backup_action", color=Colors.GREEN_700, size=12),
                            icon=Icons.SAVE_ALT,
                            icon_color=Colors.GREEN_700,
                            on_click=self.backup_data,
                        ),
                        OutlinedButton(
                            content=self.app.btn_label("restore_action", color=Colors.ORANGE_800, size=12),
                            icon=Icons.RESTORE,
                            icon_color=Colors.ORANGE_800,
                            on_click=self.restore_data,
                        ),
                    ], spacing=8, wrap=True, alignment=MainAxisAlignment.CENTER),
                ], spacing=8, tight=True),
                padding=Padding(16, 10, 16, 10),
            ),
            elevation=2,
        )

    # ------------------------------------------------------------------ #
    # Database / cloud sync
    # ------------------------------------------------------------------ #
    DB_STATUS_KEYS = {
        mongo_sync.NOT_CONFIGURED: "db_not_configured",
        mongo_sync.DRIVER_MISSING: "db_driver_missing",
        mongo_sync.READY: "db_ready",
        mongo_sync.OK: "db_ok",
        mongo_sync.ERROR: "db_error",
    }
    DB_STATUS_COLORS = {
        mongo_sync.OK: Colors.GREEN_700,
        mongo_sync.READY: Colors.BLUE_700,
        mongo_sync.NOT_CONFIGURED: Colors.ORANGE_800,
        mongo_sync.DRIVER_MISSING: Colors.RED_700,
        mongo_sync.ERROR: Colors.RED_700,
    }

    def _db_status_pair(self, code: str):
        color = self.DB_STATUS_COLORS.get(code, Colors.GREY_700)
        return self.app.dtext(
            self.DB_STATUS_KEYS.get(code, "db_status"),
            size=11, secondary_size=9, color=color, secondary_color=color, bold=True,
        )

    def _db_last_sync_pair(self, stamp):
        if not stamp:
            return self.app.dtext(
                "never", size=11, secondary_size=9,
                color=Colors.GREY_600, secondary_color=Colors.GREY_600,
            )
        return latin_text(self._format_stamp(stamp), size=11, color=Colors.GREY_800)

    @staticmethod
    def _format_stamp(stamp: str) -> str:
        """UTC ISO stamp from the sync state, shown in the device's local time."""
        from datetime import datetime
        try:
            moment = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        except ValueError:
            return str(stamp)
        try:
            moment = moment.astimezone()
        except Exception:
            pass
        return moment.strftime("%Y-%m-%d %H:%M")

    def _database_card(self):
        """Status of the store plus the last sync, in Settings → General."""
        status = mongo_sync.status()
        self.db_status_holder = Container(content=self._db_status_pair(status["code"]))
        self.db_last_sync_holder = Container(
            content=self._db_last_sync_pair(status["last_sync"])
        )
        self.db_target_holder = Container(
            content=latin_text(status["target"], size=10, color=Colors.GREY_600),
            visible=bool(status["target"]),
        )
        self.db_sync_btn = OutlinedButton(
            content=self.app.btn_label("sync_now", color=Colors.GREEN_700, size=12),
            icon=Icons.SYNC,
            icon_color=Colors.GREEN_700,
            on_click=self.sync_cloud,
        )
        return Card(
            content=Container(
                content=Column([
                    Row([
                        Icon(Icons.CLOUD, color=Colors.GREEN_700),
                        Column([
                            self.app.dtext("database", size=13, secondary_size=10, bold=True),
                            self.app.dtext(
                                "database_sub", size=11, secondary_size=9,
                                color=Colors.GREY_600, secondary_color=Colors.GREY_600,
                            ),
                        ], spacing=2, expand=True, tight=True),
                    ], spacing=10, vertical_alignment=CrossAxisAlignment.CENTER),
                    Divider(height=8),
                    Row([
                        self.app.dtext(
                            "db_status", size=11, secondary_size=8,
                            color=Colors.GREY_700, secondary_color=Colors.GREY_700,
                        ),
                        self.db_status_holder,
                    ], spacing=6, alignment=MainAxisAlignment.SPACE_BETWEEN),
                    self.db_target_holder,
                    Row([
                        self.app.dtext(
                            "last_sync", size=11, secondary_size=8,
                            color=Colors.GREY_700, secondary_color=Colors.GREY_700,
                        ),
                        self.db_last_sync_holder,
                    ], spacing=6, alignment=MainAxisAlignment.SPACE_BETWEEN),
                    Divider(height=8),
                    Row([
                        self.db_sync_btn,
                        OutlinedButton(
                            content=self.app.btn_label("db_connection", color=Colors.BLUE_700, size=12),
                            icon=Icons.KEY,
                            icon_color=Colors.BLUE_700,
                            on_click=self.edit_connection,
                        ),
                    ], spacing=8, wrap=True, alignment=MainAxisAlignment.CENTER),
                ], spacing=6, tight=True),
                padding=Padding(16, 10, 16, 10),
            ),
            elevation=2,
        )

    def _refresh_db_status(self):
        """Re-read the sync state into the controls that are already on screen."""
        status = mongo_sync.status()
        try:
            self.db_status_holder.content = self._db_status_pair(status["code"])
            self.db_last_sync_holder.content = self._db_last_sync_pair(status["last_sync"])
            self.db_target_holder.content = latin_text(status["target"], size=10, color=Colors.GREY_600)
            self.db_target_holder.visible = bool(status["target"])
            for control in (self.db_status_holder, self.db_last_sync_holder, self.db_target_holder):
                control.update()
        except (AttributeError, RuntimeError):
            # Not built yet, or detached by a language/font rebuild: the next
            # Settings build reads the state fresh anyway.
            pass

    async def sync_cloud(self, e=None):
        """Manual sync from Settings; the app also syncs on its own when online."""
        if not mongo_sync.is_configured():
            self.app.show_key_snack("db_not_configured", Colors.ORANGE_800)
            return
        button = getattr(self, "db_sync_btn", None)
        if button is not None:
            button.disabled = True
            try:
                button.update()
            except RuntimeError:
                pass
        try:
            result = await self.app.run_sync()
        except Exception as ex:
            # Never let a sync failure surface as Flet's red error banner.
            self.app.logger.warning("Sync from Settings failed: %s", ex)
            result = {"ok": False, "error": str(ex), "pushed": 0, "pulled": 0, "failed": 0}
        finally:
            if button is not None:
                button.disabled = False
                try:
                    button.update()
                except RuntimeError:
                    pass
        self._refresh_db_status()
        if result.get("ok") and result.get("failed"):
            self.app.show_snack(
                f"{self.app.ar('sync_partial')} ({result['failed']})",
                f"{self.app.sec('sync_partial')} ({result['failed']})",
                Colors.ORANGE_800,
            )
        elif result.get("ok"):
            self.app.show_snack(
                f"{self.app.ar('sync_done')} ↑{result.get('pushed', 0)} ↓{result.get('pulled', 0)}",
                f"{self.app.sec('sync_done')} ↑{result.get('pushed', 0)} ↓{result.get('pulled', 0)}",
                Colors.GREEN,
            )
        else:
            key = "sync_busy" if result.get("error") == "busy" else "sync_failed"
            self.app.show_key_snack(key, Colors.RED)

    def edit_connection(self, e=None):
        """Enter the cloud connection string. It is never shown again in full."""
        status = mongo_sync.status()

        field = ft.TextField(
            label=self.app.dstring("db_connection"),
            hint_text=self.app.dstring("db_connection_hint"),
            password=True,
            can_reveal_password=True,
            autofocus=True,
        )

        def close(_=None):
            self.app.page.pop_dialog()

        def save(_=None):
            if not mongo_sync.set_uri(field.value or ""):
                self.app.show_key_snack("db_invalid", Colors.RED)
                return
            close()
            self._refresh_db_status()
            self.app.show_key_snack("db_saved", Colors.GREEN)

        def forget(_=None):
            mongo_sync.clear_uri()
            close()
            self._refresh_db_status()
            self.app.show_key_snack("db_cleared", Colors.GREEN)

        actions = [
            TextButton(content=self.app.btn_label("cancel", color=Colors.GREY_800, size=13), on_click=close),
            TextButton(content=self.app.btn_label("save", color=Colors.GREEN_700, size=13), on_click=save),
        ]
        if status["configured"]:
            actions.insert(0, TextButton(
                content=self.app.btn_label("clear", color=Colors.RED_700, size=13),
                on_click=forget,
            ))

        self.app.page.show_dialog(AlertDialog(
            title=self.app.dtext("db_connection", size=16, bold=True),
            content=Column([
                self.app.dtext(
                    "db_connection_sub", size=11, secondary_size=9,
                    color=Colors.GREY_600, secondary_color=Colors.GREY_600,
                ),
                latin_text(status["target"] or "—", size=10, color=Colors.GREY_700),
                field,
            ], spacing=8, tight=True),
            actions=actions,
        ))

    async def backup_data(self, e=None):
        picker = getattr(self.app, "file_picker", None)
        if picker is None:
            self.app.show_key_snack("file_picker_unavailable", Colors.RED)
            return
        from datetime import datetime
        try:
            data = export_backup_bytes()
            path = await picker.save_file(
                dialog_title=self.app.dstring("backup"),
                file_name=f"farmtree-backup-{datetime.now():%Y%m%d-%H%M}.json",
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["json"],
                src_bytes=data,
            )
        except Exception as ex:
            self.app.logger.error("Backup failed: %s", ex, exc_info=True)
            self.app.show_key_snack("backup_failed", Colors.RED)
            return
        if path:
            self.app.show_key_snack("backup_done", Colors.GREEN)

    async def restore_data(self, e=None):
        picker = getattr(self.app, "file_picker", None)
        if picker is None:
            self.app.show_key_snack("file_picker_unavailable", Colors.RED)
            return
        try:
            files = await picker.pick_files(
                dialog_title=self.app.dstring("restore_title"),
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["json"],
                allow_multiple=False,
                with_data=True,
            )
        except Exception as ex:
            self.app.logger.error("Restore pick failed: %s", ex, exc_info=True)
            self.app.show_key_snack("restore_failed", Colors.RED)
            return
        if not files:
            return
        data = files[0].bytes
        if not data:
            self.app.show_key_snack("restore_failed", Colors.RED)
            return
        self._confirm_restore(data)

    def _confirm_restore(self, data: bytes):
        async def do_restore(e=None):
            self.app.page.pop_dialog()
            try:
                count = import_backup_bytes(data)
            except Exception as ex:
                self.app.logger.error("Restore failed: %s", ex, exc_info=True)
                self.app.show_key_snack("restore_failed", Colors.RED)
                return
            self.app.logger.info("Restored %s trees from a backup", count)
            self.app.list_view.show()
            self.app.show_snack(
                f"{self.app.ar('restore_done')} ({count})",
                f"{self.app.sec('restore_done')} ({count})",
                Colors.GREEN,
            )

        def cancel(e=None):
            self.app.page.pop_dialog()

        self.app.page.show_dialog(AlertDialog(
            title=self.app.dtext("restore_title", size=16, bold=True),
            content=self.app.dtext("restore_confirm", size=13),
            actions=[
                TextButton(content=self.app.btn_label("cancel", color=Colors.GREY_800, size=13), on_click=cancel),
                TextButton(content=self.app.btn_label("restore_action", color=Colors.ORANGE_800, size=13), on_click=do_restore),
            ],
        ))

    def _font_size_card(self):
        return Card(
            content=Container(
                content=Column([
                    Row([
                        Icon(Icons.FORMAT_SIZE, color=Colors.GREEN_700),
                        Column([
                            self.app.dtext("font_size", size=13, secondary_size=10, bold=True),
                            self.app.dtext(
                                "font_size_sub", size=11, secondary_size=9,
                                color=Colors.GREY_600, secondary_color=Colors.GREY_600,
                            ),
                        ], spacing=2, expand=True, tight=True),
                    ], spacing=10, vertical_alignment=CrossAxisAlignment.CENTER),
                    Divider(height=8),
                    self._font_size_stepper("ar"),
                    Divider(height=8),
                    self._font_size_stepper("sec"),
                ], spacing=8, tight=True),
                padding=Padding(16, 10, 16, 10),
            ),
            elevation=2,
        )

    def _font_size_stepper(self, kind: str):
        """One row: label, a sample in that script, and -/+ step buttons."""
        index = self.app.font_scale_index(kind)
        is_ar = kind == "ar"
        label_key = "arabic_font_size" if is_ar else "sec_font_size"
        # The sample is built at the current step, so it previews the real size.
        sample = (
            arabic_text(self.app.ar("tree"), size=14, color=Colors.GREY_700)
            if is_ar else
            latin_text(self.app.sec("tree"), size=14, color=Colors.GREY_700)
        )
        step_key = self.app.font_scale_key(kind)
        return Row([
            Column([
                self.app.dtext(label_key, size=12, secondary_size=9, bold=True),
                sample,
            ], spacing=0, expand=True, tight=True),
            IconButton(
                Icons.REMOVE, icon_color=Colors.GREEN_700, icon_size=18,
                disabled=index == 0, tooltip=self.app.dstring("font_scale_small"),
                on_click=lambda _, k=kind: self.app.step_font_scale(k, -1),
            ),
            Column([
                arabic_text(self.app.ar(step_key), size=11, color=Colors.GREEN_800, bold=True),
                latin_text(self.app.sec(step_key), size=9, color=Colors.GREY_700),
            ], spacing=0, tight=True, alignment=MainAxisAlignment.CENTER),
            IconButton(
                Icons.ADD, icon_color=Colors.GREEN_700, icon_size=18,
                disabled=index == len(FONT_SCALES) - 1, tooltip=self.app.dstring("font_scale_xlarge"),
                on_click=lambda _, k=kind: self.app.step_font_scale(k, 1),
            ),
        ], spacing=4, vertical_alignment=CrossAxisAlignment.CENTER)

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
        self.app.app_bar.leading = self.app.search_button
        self.app._switch_view(self.container)
        self.app.set_nav_index(2)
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

    def _logs_db_row(self):
        """DB status and last sync, repeated inside the log dialog."""
        status = mongo_sync.status()
        self.logs_db_status_holder = Container(content=self._db_status_pair(status["code"]))
        self.logs_db_stamp_holder = Container(content=self._db_last_sync_pair(status["last_sync"]))
        label = dict(size=10, secondary_size=8, color=Colors.GREY_700, secondary_color=Colors.GREY_700)
        return Column([
            Row([
                Icon(Icons.CLOUD, size=14, color=Colors.GREEN_700),
                self.app.dtext("db_status", **label),
                self.logs_db_status_holder,
            ], spacing=6, vertical_alignment=CrossAxisAlignment.CENTER),
            Row([
                self.app.dtext("last_sync", **label),
                self.logs_db_stamp_holder,
            ], spacing=6, vertical_alignment=CrossAxisAlignment.CENTER),
        ], spacing=2, tight=True)

    def _refresh_logs_db(self):
        status = mongo_sync.status()
        try:
            self.logs_db_status_holder.content = self._db_status_pair(status["code"])
            self.logs_db_stamp_holder.content = self._db_last_sync_pair(status["last_sync"])
            self.logs_db_status_holder.update()
            self.logs_db_stamp_holder.update()
        except (AttributeError, RuntimeError):
            pass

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
            self._refresh_logs_db()

        async def sync_from_logs(e):
            await self.sync_cloud(e)
            self._refresh_logs_db()
            log_body.controls = make_lines()
            log_body.update()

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
            IconButton(
                Icons.CLOUD_SYNC, icon_color=Colors.GREEN_700,
                on_click=sync_from_logs, tooltip=self.app.dstring("sync_now"),
            ),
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
            content=Column([
                self._logs_db_row(),
                Divider(height=6),
                Container(log_body, width=self._dialog_width(420), height=420),
            ], spacing=4, tight=True),
            actions=[Row(actions, spacing=4, alignment=MainAxisAlignment.END)],
            actions_padding=Padding(12, 8, 12, 8),
        )
        self.app.page.show_dialog(dlg)
