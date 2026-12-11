"""The Synchronisation tab: choose the cloud project and sync by hand.

The local TinyDB file stays the source of truth; this screen shows what is on
the device, which project it is copied into, and what the last sync moved.
"""

import flet as ft
from flet import (
    Container, Row, Column, Card, OutlinedButton, Divider, Icon, Icons, Colors,
    Padding, ScrollMode, IconButton, MainAxisAlignment, CrossAxisAlignment,
)
from app import mongo_sync
from app.database import count_trees, count_visits
from app.views.settings_view import SettingsView
from app.views.components import latin_text


class SyncView:
    def __init__(self, app):
        self.app = app
        self._loading_projects = False

    def t(self, key: str) -> str:
        return self.app.t(key)

    def _log(self, message: str) -> None:
        logger = getattr(self.app, "logger", None)
        if logger is not None:
            logger.warning(message)

    def setup(self):
        stored = mongo_sync.load_project()
        self.project_dropdown = ft.Dropdown(
            label=self.app.dtext("project", size=10, secondary_size=8),
            hint_text=self.app.dstring("project_select"),
            # The stored project stays selectable, offline or not yet reloaded.
            options=[ft.dropdown.Option(key=stored, text=stored)] if stored else [],
            value=stored or None,
            on_select=self.on_project_change,
            expand=True,
        )
        self.project_refresh_btn = IconButton(
            icon=Icons.REFRESH,
            icon_color=Colors.GREEN_700,
            tooltip=self.app.dstring("projects_refresh"),
            on_click=lambda e: self.app.page.run_task(self.load_projects),
        )

        self.status_holder = Container()
        self.target_holder = Container()
        self.last_sync_holder = Container()
        self.project_holder = Container()
        self.local_trees_holder = Container()
        self.local_visits_holder = Container()
        self.last_batch_holder = Container()

        self.sync_btn = OutlinedButton(
            content=self.app.btn_label("sync_now", color=Colors.GREEN_700, size=12),
            icon=Icons.CLOUD_SYNC,
            icon_color=Colors.GREEN_700,
            on_click=self.sync_now,
        )

        label_style = dict(size=11, secondary_size=8, color=Colors.GREY_700, secondary_color=Colors.GREY_700)

        def row(key: str, holder: Container) -> Row:
            return Row([
                self.app.dtext(key, **label_style),
                holder,
            ], spacing=6, alignment=MainAxisAlignment.SPACE_BETWEEN)

        self.container = Container(
            content=Column([
                self.app.dtext(
                    "sync_title", size=22, secondary_size=14,
                    color=Colors.GREEN_700, secondary_color=Colors.GREEN_700, bold=True,
                ),
                Divider(height=2, color=Colors.GREEN_200),
                Container(height=10),
                Card(
                    content=Container(
                        content=Column([
                            Row([
                                Icon(Icons.FOLDER_SHARED, color=Colors.GREEN_700),
                                Column([
                                    self.app.dtext("projects", size=13, secondary_size=10, bold=True),
                                    self.app.dtext(
                                        "sync_sub", size=11, secondary_size=9,
                                        color=Colors.GREY_600, secondary_color=Colors.GREY_600,
                                    ),
                                ], spacing=2, expand=True, tight=True),
                            ], spacing=10, vertical_alignment=CrossAxisAlignment.CENTER),
                            Divider(height=8),
                            Row([self.project_dropdown, self.project_refresh_btn], spacing=6,
                                vertical_alignment=CrossAxisAlignment.CENTER),
                            row("sync_project", self.project_holder),
                        ], spacing=8, tight=True),
                        padding=Padding(16, 10, 16, 10),
                    ),
                    elevation=2,
                ),
                Container(height=5),
                Card(
                    content=Container(
                        content=Column([
                            Row([
                                Icon(Icons.CLOUD, color=Colors.GREEN_700),
                                Column([
                                    self.app.dtext("database", size=13, secondary_size=10, bold=True),
                                    self.app.dtext(
                                        "sync_auto_note", size=11, secondary_size=9,
                                        color=Colors.GREY_600, secondary_color=Colors.GREY_600,
                                    ),
                                ], spacing=2, expand=True, tight=True),
                            ], spacing=10, vertical_alignment=CrossAxisAlignment.CENTER),
                            Divider(height=8),
                            row("db_status", self.status_holder),
                            row("db_server", self.target_holder),
                            row("last_sync", self.last_sync_holder),
                            Divider(height=8),
                            row("sync_local_trees", self.local_trees_holder),
                            row("sync_local_visits", self.local_visits_holder),
                            row("sync_batches", self.last_batch_holder),
                            Divider(height=8),
                            Row([self.sync_btn], alignment=MainAxisAlignment.CENTER),
                        ], spacing=6, tight=True),
                        padding=Padding(16, 10, 16, 10),
                    ),
                    elevation=2,
                ),
            ], spacing=0, scroll=ScrollMode.AUTO),
            padding=Padding(20, 20, 20, 20),
            expand=True,
            visible=False,
        )

    # ------------------------------------------------------------------ #
    # Display
    # ------------------------------------------------------------------ #

    def _status_content(self, code: str):
        color = SettingsView.DB_STATUS_COLORS.get(code, Colors.GREY_700)
        key = SettingsView.DB_STATUS_KEYS.get(code, "db_status")
        return self.app.dtext(
            key, size=11, secondary_size=9, color=color, secondary_color=color, bold=True,
        )

    def _stamp_content(self, stamp):
        if not stamp:
            return self.app.dtext(
                "never", size=11, secondary_size=9,
                color=Colors.GREY_600, secondary_color=Colors.GREY_600,
            )
        return latin_text(SettingsView._format_stamp(stamp), size=11, color=Colors.GREY_800)

    def refresh(self):
        """Re-read the sync state and the local counts into the screen."""
        status = mongo_sync.status()
        project = status.get("project") or mongo_sync.load_project()
        try:
            local_trees = count_trees()
            local_visits = count_visits()
        except Exception as ex:
            self._log(f"Could not count the local trees: {ex}")
            local_trees = local_visits = 0

        self.status_holder.content = self._status_content(status["code"])
        self.target_holder.content = latin_text(status["target"] or "—", size=10, color=Colors.GREY_600)
        self.last_sync_holder.content = self._stamp_content(status.get("last_sync"))
        self.project_holder.content = latin_text(
            project or self.app.sec("sync_no_project"),
            size=11,
            color=Colors.GREEN_800 if project else Colors.ORANGE_800,
            bold=bool(project),
        )
        self.local_trees_holder.content = latin_text(str(local_trees), size=11, color=Colors.GREY_800)
        self.local_visits_holder.content = latin_text(str(local_visits), size=11, color=Colors.GREY_800)
        self.last_batch_holder.content = latin_text(
            f"↑{status.get('pushed', 0)}  ↓{status.get('pulled', 0)}  ·  "
            f"{status.get('batches', 0) or 0} / {status.get('visits', 0) or 0}",
            size=10, color=Colors.GREY_600,
        )

        for control in (
            self.status_holder, self.target_holder, self.last_sync_holder,
            self.project_holder, self.local_trees_holder, self.local_visits_holder,
            self.last_batch_holder,
        ):
            try:
                control.update()
            except RuntimeError:
                # Not mounted yet, or replaced by a rebuild: the next build reads
                # the state fresh.
                pass

    # ------------------------------------------------------------------ #
    # Project list
    # ------------------------------------------------------------------ #

    async def load_projects(self):
        """Read the project names from the cloud ``FIS.project`` collection."""
        import asyncio

        if self._loading_projects:
            return
        self._loading_projects = True
        try:
            names = await asyncio.to_thread(mongo_sync.list_projects)
        except Exception as ex:
            message = str(ex)
            if message == mongo_sync.NOT_CONFIGURED:
                key = "db_not_configured"
            elif message == mongo_sync.DRIVER_MISSING:
                key = "db_driver_missing"
            else:
                key = "project_offline"
                self._log(f"Could not load the project list: {message}")
            self.app.show_key_snack(key, Colors.ORANGE_800)
            names = []
        finally:
            self._loading_projects = False

        current = mongo_sync.load_project()
        if current and current not in names:
            # Keep the stored choice selectable even if the cloud list changed.
            names = [current] + names
        self.project_dropdown.options = [ft.dropdown.Option(key=n, text=n) for n in names]
        if current:
            self.project_dropdown.value = current
        try:
            self.project_dropdown.update()
        except RuntimeError:
            pass
        if not names and mongo_sync.is_configured():
            self.app.show_key_snack("project_none", Colors.ORANGE_800)
        self.refresh()

    def on_project_change(self, e=None):
        name = self.project_dropdown.value or ""
        if not name:
            return
        if mongo_sync.set_project(name):
            self.app.show_key_snack("project_saved", Colors.GREEN)
            self.refresh()

    # ------------------------------------------------------------------ #
    # Sync
    # ------------------------------------------------------------------ #

    async def sync_now(self, e=None):
        """Copy the whole local database to the selected project, in batches."""
        if not mongo_sync.is_configured():
            self.app.show_key_snack("db_not_configured", Colors.ORANGE_800)
            return
        if not mongo_sync.load_project():
            self.app.show_key_snack("sync_no_project", Colors.ORANGE_800)
            return
        button = getattr(self, "sync_btn", None)
        if button is not None:
            button.disabled = True
            try:
                button.update()
            except RuntimeError:
                pass
        try:
            result = await self.app.run_sync()
        except Exception as ex:
            self._log(f"Sync from the Sync tab failed: {ex}")
            result = {"ok": False, "error": str(ex), "pushed": 0, "pulled": 0, "failed": 0}
        finally:
            if button is not None:
                button.disabled = False
                try:
                    button.update()
                except RuntimeError:
                    pass
        self.refresh()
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

    def show(self):
        self.app.app_bar.leading = self.app.search_button
        self.app._switch_view(self.container)
        self.app.set_nav_index(3)
        self.app.page.update()
        self.refresh()
        self.app.page.run_task(self.load_projects)
