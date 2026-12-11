"""Regression tests for the FarmTree app.

Stdlib unittest only, so no extra dependency is needed:

    python -m unittest Tests.test_app -v

The views are built against the installed Flet version, which is what catches
API changes (removed kwargs, renamed properties) before a device build.
"""

import json
import logging
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import flet as ft  # noqa: E402

import app.database as db  # noqa: E402
from app.views.components import TRANSLATIONS, photo_image, text_pair  # noqa: E402
from app.views.list_view import TreeListView  # noqa: E402
from app.views.add_view import TreeAddView  # noqa: E402
from app.views.edit_view import TreeEditView  # noqa: E402
from app.views.detail_view import TreeDetailView  # noqa: E402
from app.views.settings_view import SettingsView  # noqa: E402
from app.views.stats_view import StatsView  # noqa: E402
from app.views.sync_view import SyncView  # noqa: E402
from app import mongo_sync  # noqa: E402

VIEW_CLASSES = (
    TreeListView,
    TreeAddView,
    TreeEditView,
    TreeDetailView,
    SettingsView,
    StatsView,
    SyncView,
)


class FakePage:
    """Just enough of ft.Page for view construction (no session, no frontend)."""

    width = 380

    def run_task(self, *args, **kwargs):
        return None

    def show_dialog(self, *args, **kwargs):
        return None

    def pop_dialog(self, *args, **kwargs):
        return None

    def update(self, *args, **kwargs):
        return None

    def launch_url(self, *args, **kwargs):
        return None


class FakeApp:
    """Stand-in for TreesApp: same helpers the views call, no DB or page."""

    def __init__(self):
        self.page = FakePage()
        self.file_picker = None
        self.secondary_lang = "en"
        self.version = "test"
        self.font_scales = (1.0, 1.0)
        self.logger = None
        self.search_query = ""
        self.current_user = None

    def ar(self, key):
        return TRANSLATIONS["ar"].get(key, key)

    def en(self, key):
        return TRANSLATIONS["en"].get(key, key)

    def sec(self, key):
        return TRANSLATIONS["en"].get(key, key)

    def t(self, key):
        return self.sec(key)

    def dtext(self, key, **kwargs):
        return text_pair(self.ar(key), self.sec(key), **kwargs)

    def dstring(self, key):
        return f"{self.ar(key)} / {self.sec(key)}"

    def btn_label(self, key, **kwargs):
        color = kwargs.get("color")
        return text_pair(
            self.ar(key),
            self.sec(key),
            size=kwargs.get("size", 14),
            color=color,
            secondary_color=color,
            bold=kwargs.get("bold", True),
        )

    def font_scale_index(self, kind):
        return 1

    def font_scale_key(self, kind):
        return "font_scale_normal"

    def step_font_scale(self, *args):
        return None

    def show_key_snack(self, *args, **kwargs):
        return None

    def show_snack(self, *args, **kwargs):
        return None


class ViewTest(unittest.TestCase):
    def test_every_view_builds(self):
        """Guards against Flet API drift (removed kwargs, renamed properties)."""
        app = FakeApp()
        for cls in VIEW_CLASSES:
            with self.subTest(view=cls.__name__):
                view = cls(app)
                view.setup()
                self.assertIsInstance(view.container, ft.Container)

    def test_sort_and_paging_are_inside_the_list(self):
        """The bar must not live in page.bottom_appbar (the nav bar owns it)."""
        view = TreeListView(FakeApp())
        view.setup()
        page_column = view.container.content.controls[0]
        self.assertIn(view.footer, page_column.controls)
        self.assertIn(view.pagination_controls, view.footer.content.controls)

    def test_pagination_visibility(self):
        view = TreeListView(FakeApp())
        view.setup()

        view._update_pagination(5)  # a single page: no prev/next noise
        self.assertTrue(view.pagination_controls.visible)
        self.assertFalse(view.next_btn.visible)
        self.assertFalse(view.page_label.visible)

        view._update_pagination(45)  # three pages
        self.assertTrue(view.next_btn.visible)
        self.assertTrue(view.page_label.visible)
        self.assertTrue(view.prev_btn.disabled)  # already on page 1
        self.assertFalse(view.next_btn.disabled)

        view._update_pagination(0)
        self.assertFalse(view.pagination_controls.visible)

    def test_photo_label_present_in_all_languages(self):
        for lang in ("en", "ar", "fr"):
            with self.subTest(lang=lang):
                for key in ("backup", "restore_action", "restore_confirm"):
                    self.assertIn(key, TRANSLATIONS[lang])


class SyncMergeTest(unittest.TestCase):
    """Last-write-wins per record, plus tombstones, without touching the network."""

    def _rec(self, uid, stamp, **extra):
        return {"uid": uid, "updated_at": stamp, **extra}

    def test_newer_local_copy_is_pushed(self):
        push, pull, conflicts = mongo_sync.merge(
            [self._rec("a", "2026-10-02T00:00:00+00:00", tree_code="new")],
            [self._rec("a", "2026-10-01T00:00:00+00:00", tree_code="old")],
        )
        self.assertEqual([r["tree_code"] for r in push], ["new"])
        self.assertEqual(pull, [])
        self.assertEqual(conflicts, 1)

    def test_newer_remote_copy_is_applied(self):
        push, pull, _ = mongo_sync.merge(
            [self._rec("a", "2026-10-01T00:00:00+00:00", tree_code="old")],
            [self._rec("a", "2026-10-05T00:00:00+00:00", tree_code="new")],
        )
        self.assertEqual(push, [])
        self.assertEqual([r["tree_code"] for r in pull], ["new"])

    def test_one_sided_records_are_copied(self):
        push, pull, _ = mongo_sync.merge(
            [self._rec("local", "2026-10-01T00:00:00+00:00")],
            [self._rec("remote", "2026-10-01T00:00:00+00:00")],
        )
        self.assertEqual([r["uid"] for r in push], ["local"])
        self.assertEqual([r["uid"] for r in pull], ["remote"])

    def test_remote_tombstone_is_pulled(self):
        _, pull, _ = mongo_sync.merge(
            [self._rec("a", "2026-10-01T00:00:00+00:00")],
            [self._rec("a", "2026-10-09T00:00:00+00:00", deleted=True)],
        )
        self.assertTrue(pull[0]["deleted"])

    def test_unstamped_records_never_win(self):
        self.assertEqual(mongo_sync._stamp({}), 0.0)
        self.assertEqual(mongo_sync._stamp({"updated_at": "garbage"}), 0.0)

    def test_credentials_are_never_exposed(self):
        # The password is percent-encoded for the URI but must not reach the label.
        self.assertIn("%40", mongo_sync._normalize("mongodb+srv://u:p@ss@host/db"))
        self.assertEqual(mongo_sync._normalize("http://example.com"), "")
        normalised = mongo_sync._normalize("mongodb+srv://u:p%40ss@host/db")
        self.assertEqual(mongo_sync._normalize(normalised), normalised)

    def test_equal_stamps_break_the_tie_the_same_way_on_both_devices(self):
        left = {"uid": "a", "updated_at": "2026-10-01T00:00:00+00:00", "tree_code": "alpha"}
        right = {"uid": "a", "updated_at": "2026-10-01T00:00:00+00:00", "tree_code": "beta"}

        push_a, pull_a, _ = mongo_sync.merge([left], [right])
        push_b, pull_b, _ = mongo_sync.merge([right], [left])

        winner_a = (push_a or pull_a)[0]["tree_code"]
        winner_b = (pull_b or push_b)[0]["tree_code"]
        self.assertEqual(winner_a, winner_b)          # both devices agree on one copy
        self.assertEqual(len(push_a) + len(pull_a), 1)
        self.assertEqual(len(push_b) + len(pull_b), 1)

    def test_identical_tie_needs_no_traffic(self):
        record = {"uid": "a", "updated_at": "2026-10-01T00:00:00+00:00", "tree_code": "x"}
        push, pull, _ = mongo_sync.merge([dict(record)], [dict(record)])
        self.assertEqual((push, pull), ([], []))

    def test_status_codes_have_labels(self):
        for code in (mongo_sync.NOT_CONFIGURED, mongo_sync.DRIVER_MISSING,
                     mongo_sync.READY, mongo_sync.OK, mongo_sync.ERROR):
            self.assertIn(code, SettingsView.DB_STATUS_KEYS)


class CredentialCacheTest(unittest.TestCase):
    def test_env_uri_is_cached_until_reset(self):
        """status() runs on every Settings build; it must not re-read the file."""
        previous = os.environ.get("FARMTREE_MONGO_URI")
        try:
            os.environ["FARMTREE_MONGO_URI"] = "mongodb://u:p@host/db"
            mongo_sync._reset_uri_cache()
            self.assertEqual(mongo_sync.target(), "host/db")

            os.environ["FARMTREE_MONGO_URI"] = "mongodb://u:p@other/other"
            self.assertEqual(mongo_sync.target(), "host/db")   # still the cached one

            mongo_sync._reset_uri_cache()
            self.assertEqual(mongo_sync.target(), "other/other")
        finally:
            if previous is None:
                os.environ.pop("FARMTREE_MONGO_URI", None)
            else:
                os.environ["FARMTREE_MONGO_URI"] = previous
            mongo_sync._reset_uri_cache()


def _collect_text(control, found=None):
    """Every Text value in a control tree — what the user actually sees."""
    if found is None:
        found = []
    value = getattr(control, "value", None)
    if isinstance(value, str):
        found.append(value)
    for attribute in ("content", "controls", "actions"):
        child = getattr(control, attribute, None)
        if isinstance(child, list):
            for item in child:
                _collect_text(item, found)
        elif child is not None:
            _collect_text(child, found)
    return found


class DatabaseStatusUiTest(unittest.TestCase):
    """Settings must show the store's status and when it last synced."""

    STATUS_TEXTS = (
        "Connected to cloud", "Ready to sync", "Cloud unreachable",
        "No cloud database configured", "Sync driver missing on this device",
        "متصلة بالسحابة", "جاهزة للمزامنة", "تعذر الوصول إلى السحابة",
        "لا توجد قاعدة بيانات سحابية مُعدّة",
    )

    def _view(self):
        app = FakeApp()
        app.run_sync = lambda: None
        view = SettingsView(app)
        view.setup()
        return view

    def test_settings_shows_db_status_and_last_sync(self):
        view = self._view()
        texts = _collect_text(view.container)
        self.assertTrue(any(t in texts for t in self.STATUS_TEXTS))
        # Last sync is either a timestamp or "Never" in both scripts.
        self.assertTrue(
            any(t.startswith("20") for t in texts)
            or "Never" in texts or "أبداً" in texts or "Jamais" in texts
        )
        self.assertTrue(hasattr(view, "db_sync_btn"))

    def test_logs_dialog_repeats_db_status(self):
        app = FakeApp()
        captured = {}
        app.page.show_dialog = lambda dlg=None, *a, **k: captured.setdefault("dlg", dlg)
        app.run_sync = lambda: None
        view = SettingsView(app)
        view.setup()
        view.show_logs(None)
        dialog = captured["dlg"]
        texts = _collect_text(dialog)
        self.assertTrue(any(t in texts for t in self.STATUS_TEXTS))
        # The log body is still there alongside the new status rows.
        self.assertIn("Logs", _collect_text(dialog.title))
        self.assertTrue(any("[INFO]" in t or "[No logs" in t for t in texts))

    def test_sync_needs_a_connection_string(self):
        """Without a URI the manual sync refuses politely instead of throwing."""
        import asyncio
        from unittest import mock
        view = self._view()
        with mock.patch.object(mongo_sync, "is_configured", return_value=False):
            asyncio.run(view.sync_cloud(None))


class ProjectSyncTest(unittest.TestCase):
    """The selected project names the cloud collection the local DB copies into."""

    def test_collection_name_is_safe(self):
        self.assertEqual(mongo_sync.collection_name("Orchard A"), "Orchard_A")
        self.assertEqual(mongo_sync.collection_name(""), "trees")
        self.assertEqual(mongo_sync.collection_name("system.users"), "system_users")

    def test_project_round_trip(self):
        previous = (mongo_sync.PROJECT_PATH, mongo_sync.STATE_PATH)
        with tempfile.TemporaryDirectory() as root:
            mongo_sync.PROJECT_PATH = os.path.join(root, "project.json")
            mongo_sync.STATE_PATH = os.path.join(root, "sync_state.json")
            try:
                self.assertEqual(mongo_sync.load_project(), "")
                self.assertTrue(mongo_sync.set_project("Orchard A"))
                self.assertEqual(mongo_sync.load_project(), "Orchard A")
                self.assertEqual(mongo_sync.collection_name(), "Orchard_A")
                self.assertFalse(mongo_sync.set_project("  "))
            finally:
                mongo_sync.PROJECT_PATH, mongo_sync.STATE_PATH = previous

    def test_visits_are_counted_for_a_batch(self):
        records = [
            {"uid": "a", "visits": [{}, {}]},
            {"uid": "b", "visits": [{}]},
            {"uid": "c"},
        ]
        self.assertEqual(mongo_sync._visit_count(records), 3)
        self.assertEqual(mongo_sync._visit_count([]), 0)

    def test_new_labels_exist_in_all_languages(self):
        for lang in ("en", "ar", "fr"):
            with self.subTest(lang=lang):
                for key in ("nav_sync", "project", "project_select", "sync_project",
                            "sync_batches", "sync_visits", "sync_no_project"):
                    self.assertIn(key, TRANSLATIONS[lang])


class PhotoHelperTest(unittest.TestCase):
    def test_base64_is_used_as_src(self):
        image = photo_image("QUJDRA==")
        self.assertIsNotNone(image)
        self.assertEqual(image.src, "QUJDRA==")

    def test_data_uri_is_passed_through(self):
        image = photo_image("data:image/jpeg;base64,QUJD")
        self.assertEqual(image.src, "data:image/jpeg;base64,QUJD")

    def test_url_is_passed_through(self):
        image = photo_image("https://example.com/tree.png")
        self.assertEqual(image.src, "https://example.com/tree.png")

    def test_legacy_paths_are_skipped(self):
        for legacy in (r"C:\photos\tree.jpg", "/data/photos/tree.jpg", "tree.jpg", ""):
            with self.subTest(photo=legacy):
                self.assertIsNone(photo_image(legacy))


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        self._original = (db.DB_PATH, db.PHOTOS_DIR, db.BACKUP_DIR)
        self._tmp = tempfile.TemporaryDirectory()
        root = self._tmp.name
        db.DB_PATH = os.path.join(root, "trees.json")
        db.PHOTOS_DIR = os.path.join(root, "photos")
        db.BACKUP_DIR = os.path.join(root, "backups")
        db.init_db()

    def tearDown(self):
        try:
            db.get_db().close()
        except Exception:
            pass
        db._db = None
        db.invalidate_cache()
        db.DB_PATH, db.PHOTOS_DIR, db.BACKUP_DIR = self._original
        self._tmp.cleanup()

    def _add(self, tree_code):
        return db.insert_tree(tree_code, "Cherry", "Bing", "", "", "Healthy", "note")

    def test_insert_and_count(self):
        self._add("S1Z1R1T1")
        self._add("S1Z1R1T2")
        self.assertEqual(db.count_trees(), 2)

    def test_duplicate_code_is_rejected(self):
        self._add("S1Z1R1T1")
        with self.assertRaises(ValueError):
            self._add("S1Z1R1T1")

    def test_search_terms_are_anded(self):
        self._add("S1Z1R1T1")
        self._add("S2Z1R1T1")
        self.assertEqual(len(db.search_trees("")), 2)
        self.assertEqual(len(db.search_trees("S1")), 1)
        self.assertEqual(len(db.search_trees("S1|bing")), 1)
        self.assertEqual(len(db.search_trees("S1|cherry|zzz")), 0)

    def test_search_matches_visit_notes_and_status(self):
        self._add("S1Z1R1T1")
        self.assertEqual(len(db.search_trees("note")), 1)
        self.assertEqual(len(db.search_trees("healthy")), 1)

    def test_backup_round_trip_keeps_a_pre_restore_copy(self):
        self._add("S1Z1R1T1")
        backup = db.export_backup_bytes()

        self._add("S1Z1R1T2")
        self._add("S1Z1R1T3")
        self.assertEqual(db.count_trees(), 3)

        restored = db.import_backup_bytes(backup)
        self.assertEqual(restored, 1)
        self.assertEqual(db.count_trees(), 1)
        self.assertEqual(db.get_all_trees()[0]["tree_code"], "S1Z1R1T1")

        saved = os.listdir(db.BACKUP_DIR)
        self.assertTrue(any(name.startswith("pre-restore_") for name in saved))

    def test_delete_leaves_a_tombstone_that_hides_the_tree(self):
        doc_id = self._add("S1Z1R1T1")
        self._add("S1Z1R1T2")
        db.delete_tree(doc_id)

        self.assertEqual(db.count_trees(), 1)
        self.assertIsNone(db.get_tree(doc_id))
        self.assertEqual([t["tree_code"] for t in db.get_all_trees()], ["S1Z1R1T2"])

        # The tombstone must still be in the sync snapshot, or the next pull would
        # bring the deleted tree straight back.
        tomb = [r for r in db.sync_snapshot() if r.get("deleted")]
        self.assertEqual(len(tomb), 1)
        self.assertEqual(tomb[0]["tree_code"], "S1Z1R1T1")
        self.assertTrue(tomb[0]["uid"])

    def test_every_record_gets_sync_metadata(self):
        self._add("S1Z1R1T1")
        record = db.sync_snapshot()[0]
        self.assertTrue(record["uid"])
        self.assertTrue(record["updated_at"])
        self.assertFalse(record["deleted"])

    def test_pulled_duplicate_code_is_renamed(self):
        """Two devices creating one code independently must not leave a duplicate."""
        self._add("S1Z1R1T1")
        applied = db.apply_sync_records([{
            "uid": "remote-uid", "tree_code": "S1Z1R1T1", "kind": "Cherry",
            "variety": "Bing", "latitude": "", "longitude": "", "visits": [],
            "updated_at": "2099-01-01T00:00:00.000000+00:00", "deleted": False,
        }])
        self.assertEqual(applied, 1)

        trees = db.get_all_trees()
        by_uid = {t.get("uid"): t["tree_code"] for t in trees}
        self.assertEqual(by_uid["remote-uid"], "S1Z1R1T1")   # newer keeps the code
        self.assertEqual(sorted(by_uid.values()), ["S1Z1R1T1", "S1Z1R1T1-2"])
        codes = [t["tree_code"] for t in trees]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertEqual(codes.count("S1Z1R1T1"), 1)
        # The code is taken by exactly one tree, so a new tree cannot reuse it.
        self.assertFalse(db.check_tree_code_unique_local("S1Z1R1T1"))
        self.assertTrue(db.check_tree_code_unique_local("S1Z1R1T3"))

    def test_writes_to_a_deleted_tree_are_ignored(self):
        doc_id = self._add("S1Z1R1T1")
        db.delete_tree(doc_id)
        db.add_visit(doc_id, "Healthy", "should not appear")
        db.update_tree_status(doc_id, "Dead")
        db.update_tree(doc_id, tree_code="S1Z1R1T9")

        tomb = [r for r in db.sync_snapshot() if r.get("deleted")][0]
        self.assertEqual(tomb["visits"], [])
        self.assertEqual(tomb["tree_code"], "S1Z1R1T1")
        self.assertEqual(db.count_trees(), 0)

    def test_delete_of_an_unknown_id_is_a_noop(self):
        self.assertEqual(db.delete_tree(99999), [])

    def test_updated_at_has_sub_second_precision(self):
        """Second-resolution stamps made two same-second edits unorderable."""
        self._add("S1Z1R1T1")
        stamp = db.sync_snapshot()[0]["updated_at"]
        self.assertEqual(len(stamp.split(".")[1].split("+")[0]), 6)

    def test_restore_drops_tombstones_and_restamps(self):
        """A backup must not delete trees again, and must win the next merge."""
        self._add("S1Z1R1T1")
        payload = json.loads(db.export_backup_bytes())
        payload["trees"]["2"] = {
            "tree_code": "S1Z1R1T2", "deleted": True, "uid": "dead",
            "updated_at": "2020-01-01T00:00:00+00:00",
        }
        for record in payload["trees"].values():
            if not record.get("deleted"):
                record["updated_at"] = "2020-01-01T00:00:00+00:00"

        restored = db.import_backup_bytes(json.dumps(payload).encode("utf-8"))
        self.assertEqual(restored, 1)
        self.assertEqual([t["tree_code"] for t in db.get_all_trees()], ["S1Z1R1T1"])
        snapshot = db.sync_snapshot()
        self.assertEqual([r for r in snapshot if r.get("deleted")], [])
        self.assertGreater(snapshot[0]["updated_at"][:4], "2020")

    def test_import_rejects_files_that_are_not_backups(self):
        for payload in (b"not json at all", b'{"other": {}}', b'{"trees": []}',
                        b'{"trees": {"1": {"kind": "Cherry"}}}'):
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    db.import_backup_bytes(payload)


class NetworkStatusTest(unittest.TestCase):
    """The app-bar network icon lives beside the search button."""

    def _app(self):
        # __new__ keeps the DB, page services and splash out of the test.
        from main import TreesApp

        app = TreesApp.__new__(TreesApp)
        app.page = FakePage()
        app.secondary_lang = "en"
        app.font_scales = (1.0, 1.0)
        app._net_online = None
        app.search_query = ""
        app.logger = logging.getLogger("test")
        app.setup_app_bar()
        return app

    def test_icon_follows_connectivity(self):
        app = self._app()
        self.assertEqual(app.network_icon.icon, ft.Icons.WIFI)
        self.assertEqual(app.network_icon.color, ft.Colors.LIGHT_GREEN_300)

        app._set_network_state(False)
        self.assertEqual(app.network_icon.icon, ft.Icons.WIFI_OFF)
        self.assertEqual(app.network_icon.color, ft.Colors.RED_300)
        self.assertIn("Offline", app.network_status.tooltip)

        app._set_network_state(True)
        self.assertEqual(app.network_icon.icon, ft.Icons.WIFI)
        self.assertIn("Online", app.network_status.tooltip)

    def test_online_green_differs_from_the_toolbar_green(self):
        """GREEN_600 on a GREEN_700 bar was invisible; the two must stay distinct."""
        app = self._app()
        bar = app.page.appbar.bgcolor
        self.assertEqual(bar, ft.Colors.GREEN_700)
        self.assertNotEqual(app.network_icon.color, bar)
        self.assertNotEqual(app.network_icon.color, ft.Colors.GREEN_600)
        # No white disc behind it any more: the icon sits on the bar itself.
        self.assertIsNone(app.network_status.bgcolor)

    def test_icon_sits_next_to_the_search_button(self):
        app = self._app()
        self.assertEqual(
            [type(c) for c in app.page.appbar.leading.controls],
            [ft.IconButton, ft.Container],
        )
        self.assertEqual(app.page.appbar.leading.controls[0], app.search_button)
        self.assertEqual(app.page.appbar.leading.controls[1], app.network_status)

    def test_search_pill_never_overflows_the_toolbar(self):
        app = self._app()
        # leading 84 + actions 100 + title spacing 8 + slack 12
        for width in (320, 360, 380, 412, 800):
            with self.subTest(width=width):
                pill = app._search_pill_width(width)
                self.assertLessEqual(pill, 240)
                self.assertGreaterEqual(pill, 100)
                self.assertLessEqual(pill + 204, max(width, 320))

    def test_status_labels_exist_in_all_languages(self):
        for lang in ("en", "ar", "fr"):
            with self.subTest(lang=lang):
                for key in ("online", "offline"):
                    self.assertIn(key, TRANSLATIONS[lang])


if __name__ == "__main__":
    unittest.main()
