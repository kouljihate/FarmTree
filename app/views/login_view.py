import flet as ft
from flet import (
    Container, Column, Row, Card, TextField, FilledButton, OutlinedButton,
    Icon, Icons, Colors, Padding, BorderRadius, Divider,
    CrossAxisAlignment, MainAxisAlignment,
)
from app.auth import authenticate, create_user, ensure_default_users, list_users
from app import mongo_sync
from app.views.components import text_pair, latin_text, arabic_text, LATIN_FONT


class LoginView:
    def __init__(self, app):
        self.app = app
        self.register_mode = False

    def t(self, key):
        return self.app.t(key)

    def setup(self):
        self.username_field = TextField(
            label=self.app.dtext("username", size=10, secondary_size=8),
            border=ft.InputBorder.OUTLINE,
            text_style=ft.TextStyle(font_family=LATIN_FONT),
            autofocus=True,
        )
        self.password_field = TextField(
            label=self.app.dtext("password", size=10, secondary_size=8),
            border=ft.InputBorder.OUTLINE,
            text_style=ft.TextStyle(font_family=LATIN_FONT),
            password=True,
            can_reveal_password=True,
        )
        self.lands_field = TextField(
            label=self.app.dtext("lands", size=10, secondary_size=8),
            border=ft.InputBorder.OUTLINE,
            text_style=ft.TextStyle(font_family=LATIN_FONT),
            hint_text="Land 1, Land 2",
            visible=False,
        )
        self.role_dropdown = ft.Dropdown(
            label=self.app.dtext("role", size=10, secondary_size=8),
            options=[
                ft.dropdown.Option(key="worker", text=self.app.dstring("worker")),
                ft.dropdown.Option(key="admin", text=self.app.dstring("admin")),
            ],
            value="worker",
            visible=False,
        )
        stored_project = mongo_sync.load_project()
        self.project_dropdown = ft.Dropdown(
            label=self.app.dtext("project", size=10, secondary_size=8),
            hint_text=self.app.dstring("project_select"),
            # The stored project stays selectable when the cloud list is offline.
            options=[ft.dropdown.Option(key=stored_project, text=stored_project)] if stored_project else [],
            value=stored_project or None,
            on_select=self.on_project_change,
        )
        self.project_refresh_btn = ft.IconButton(
            icon=Icons.REFRESH,
            icon_color=Colors.GREEN_700,
            icon_size=18,
            tooltip=self.app.dstring("projects_refresh"),
            on_click=lambda e: self.app.page.run_task(self.load_projects),
        )
        self.project_note = Container(
            content=self.app.dtext(
                "sync_auto_note", size=9, secondary_size=8,
                color=Colors.GREY_500, secondary_color=Colors.GREY_500,
            ),
        )
        self.submit_btn = FilledButton(
            content=self.app.btn_label("login", color=Colors.WHITE, size=13),
            icon=Icons.LOGIN,
            on_click=self._submit,
            style=ft.ButtonStyle(bgcolor=Colors.GREEN_700, color=Colors.WHITE, padding=Padding(20, 12, 20, 12)),
        )
        self.toggle_btn = OutlinedButton(
            content=self.app.btn_label("register", color=Colors.GREEN_700, size=12),
            icon=Icons.PERSON_ADD,
            on_click=self._toggle_mode,
        )

        self.container = Container(
            content=Column([
                Container(height=40),
                Row([
                    Container(
                        content=Icon(Icons.PARK, size=72, color=Colors.WHITE),
                        bgcolor=Colors.GREEN_800,
                        width=108, height=108,
                        border_radius=BorderRadius(54, 54, 54, 54),
                        alignment=ft.alignment.Alignment(0, 0),
                    ),
                ], alignment=MainAxisAlignment.CENTER),
                self.app.dtext("app_title", size=20, secondary_size=13, color=Colors.GREEN_700, secondary_color=Colors.GREEN_700, bold=True, align=ft.TextAlign.CENTER),
                self.app.dtext("login_subtitle", size=12, secondary_size=10, color=Colors.GREY_600, secondary_color=Colors.GREY_600, align=ft.TextAlign.CENTER),
                Container(height=12),
                Card(
                    content=Container(
                        content=Column([
                            self.username_field,
                            self.password_field,
                            Row([
                                Container(content=self.project_dropdown, expand=1),
                                self.project_refresh_btn,
                            ], spacing=4, vertical_alignment=CrossAxisAlignment.CENTER),
                            self.project_note,
                            self.lands_field,
                            self.role_dropdown,
                            Row([self.submit_btn, self.toggle_btn], spacing=8, alignment=MainAxisAlignment.CENTER, wrap=True),
                        ], spacing=12, tight=True),
                        padding=Padding(20, 20, 20, 20),
                    ),
                    elevation=2,
                ),
            ], horizontal_alignment=CrossAxisAlignment.CENTER, spacing=10, scroll=ft.ScrollMode.AUTO),
            padding=Padding(24, 24, 24, 24),
            expand=True,
            visible=False,
        )

    def show(self):
        ensure_default_users()
        self.app.app_bar.leading = Container()
        self.app._switch_view(self.container)
        self.app.set_nav_index(0)
        try:
            self.app.page.update()
        except Exception:
            pass
        # Read the project names from the cloud when the login screen opens.
        try:
            self.app.page.run_task(self.load_projects)
        except Exception as ex:
            self.app.logger.warning("Could not start the project list load: %s", ex)

    def _set_project_note(self, key: str, color=Colors.GREY_500):
        self.project_note.content = self.app.dtext(
            key, size=9, secondary_size=8, color=color, secondary_color=color,
        )
        try:
            self.project_note.update()
        except RuntimeError:
            pass

    async def load_projects(self):
        """Fill the project list from the cloud ``FIS.project`` collection."""
        import asyncio

        try:
            names = await asyncio.to_thread(mongo_sync.list_projects)
        except Exception as ex:
            message = str(ex)
            if message == mongo_sync.NOT_CONFIGURED:
                self._set_project_note("db_not_configured", Colors.ORANGE_800)
            elif message == mongo_sync.DRIVER_MISSING:
                self._set_project_note("db_driver_missing", Colors.RED)
            else:
                self.app.logger.warning("Could not load the project list: %s", message)
                self._set_project_note("project_offline", Colors.RED)
            return

        current = mongo_sync.load_project()
        if current and current not in names:
            names = [current] + names
        self.project_dropdown.options = [ft.dropdown.Option(key=n, text=n) for n in names]
        if current:
            self.project_dropdown.value = current
        try:
            self.project_dropdown.update()
        except RuntimeError:
            pass
        self._set_project_note("sync_auto_note" if names else "project_none",
                               Colors.GREY_500 if names else Colors.ORANGE_800)

    def on_project_change(self, e=None):
        name = self.project_dropdown.value or ""
        if name and mongo_sync.set_project(name):
            self._set_project_note("sync_auto_note")

    def _toggle_mode(self, e=None):
        self.register_mode = not self.register_mode
        self.lands_field.visible = self.register_mode
        self.role_dropdown.visible = self.register_mode
        if self.register_mode:
            self.submit_btn.content = self.app.btn_label("register", color=Colors.WHITE, size=13)
            self.submit_btn.icon = Icons.PERSON_ADD
            self.toggle_btn.content = self.app.btn_label("login", color=Colors.GREEN_700, size=12)
        else:
            self.submit_btn.content = self.app.btn_label("login", color=Colors.WHITE, size=13)
            self.submit_btn.icon = Icons.LOGIN
            self.toggle_btn.content = self.app.btn_label("register", color=Colors.GREEN_700, size=12)
        try:
            self.container.update()
        except Exception:
            pass

    def _submit(self, e=None):
        username = (self.username_field.value or "").strip()
        password = self.password_field.value or ""
        if not username or not password:
            self.app.show_key_snack("credentials_required", Colors.RED)
            return
        if self.register_mode:
            lands = [x.strip() for x in (self.lands_field.value or "").split(",") if x.strip()]
            if not lands:
                lands = ["*"]
            role = self.role_dropdown.value or "worker"
            if create_user(username, password, lands=lands, role=role):
                self.app.show_key_snack("account_created", Colors.GREEN)
                self.register_mode = False
                self._toggle_mode()
            else:
                self.app.show_key_snack("user_exists", Colors.RED)
            return
        user = authenticate(username, password)
        if not user:
            self.app.show_key_snack("login_failed", Colors.RED)
            return
        # The chosen project is what the local database is copied into.
        project = self.project_dropdown.value or mongo_sync.load_project()
        if project:
            mongo_sync.set_project(project)
        from app.auth import save_session
        save_session(username)
        self.app.current_user = user
        self.app.apply_user_filter()
        self.app.list_view.show()
        # Pull every tree from the cloud into the local store on login.
        try:
            self.app.page.run_task(self.app.run_sync)
        except Exception:
            pass
        self.app.show_snack(
            f"{self.app.ar('welcome')} {username}",
            f"{self.app.sec('welcome')} {username}",
            Colors.GREEN,
        )
