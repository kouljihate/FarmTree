# FarmTree — Known Issues & Corrections

Reference for avoiding recurring bugs. Keep this file updated.

---

## 1. Dialog / Snackbar / BottomSheet API (flet 0.86.5)

**Symptom**: `page.snack_bar = ...`, `page.dialog = ...`, `page.overlay.append(bottomsheet)` silently do nothing — no error, no UI.

**Cause**: flet 0.86.5 removed property-setter API for dialogs and snackbars.

**Fix**:
```python
# Snackbar (there is NO page.show_snack in 0.86.5)
page.show_dialog(ft.SnackBar(ft.Text("msg")))

# Dialog
page.show_dialog(ft.AlertDialog(...))
page.pop_dialog()

# BottomSheet (is a DialogControl, NOT a page control)
page.show_dialog(bottomsheet)
page.pop_dialog()
```

**Never**: `page.snack_bar = x`, `page.dialog = x`, `page.show_snack(...)`, `page.overlay.append(bottomsheet)`

**Order matters**: dialogs, bottom sheets and snackbars share one stack, and
`pop_dialog()` closes the most recently opened one. Always close a sheet with
`pop_dialog()` **before** showing a snackbar, otherwise the snackbar is what gets
closed and the sheet stays on screen (`show_status_picker` had exactly this bug).

---

## 2. `FilledButton` / `OutlinedButton` have no `text=` kwarg

**Symptom**: `TypeError: unexpected keyword argument 'text'`

**Fix**:
```python
ft.FilledButton(icon=ft.Icons.SAVE, content=ft.Text("Save"), on_click=fn)
ft.OutlinedButton(content=ft.Text("Cancel"), on_click=fn)
```

---

## 3. `Audio` class lives in `flet_audio`, not `flet`

**Symptom**: `ImportError: cannot import name 'Audio' from 'flet'`

**Fix**:
```python
from flet_audio import Audio
```

---

## 4. `flet_audio_recorder` import crashes app on Android (RESOLVED)

**Status**: RESOLVED - AudioRecorder has been removed from the app.

**Previous Issue**: Red error bar "Unknown control: AudioRecorder" or app crash at startup.

**Root Cause**: flet's APK build system doesn't always bundle third-party control packages. Top-level `import flet_audio_recorder` crashes the entire app if the package is missing from the APK.

**Solution Applied**: 
- Removed `flet_audio_recorder` import from `main.py`
- Removed `audio_recorder` initialization from `setup_ui()`
- Replaced `_take_audio()` in `add_view.py` with a placeholder message
- Removed `_stop_audio()` dependency on `audio_recorder`

**Current State**: Audio recording functionality is disabled. The UI shows "Audio recording not available on this platform" when users try to record audio.

---

## 4b. Python version mismatch causes "Unknown control"

**Symptom**: "Unknown control: AudioRecorder" persists even with try/except guard.

**Cause**: Two Python installations (3.12 and 3.14) with mismatched flet plugin versions. `flet build` uses system Python for packaging — if it picks the Python with outdated plugins (0.86.1 vs 0.86.5), native controls aren't registered.

**Fix**: Keep ALL flet packages at the SAME version across ALL Python installations:
```powershell
# Upgrade both Pythons to match
& "Python312\python.exe" -m pip install --upgrade flet flet-audio flet-audio-recorder flet-camera flet-charts flet-cli flet-geolocator
& "Python314\python.exe" -m pip install --upgrade flet flet-audio flet-audio-recorder flet-camera flet-charts flet-cli flet-geolocator
```

Android permissions are only `camera`, `photo_library` and `location`, **and that is not
enough on its own**. Two permissions still landed in the merged manifest of 1.23.1:

- `ACCESS_BACKGROUND_LOCATION` — flet's own `location` group adds it alongside fine/coarse.
- `RECORD_AUDIO` — added by the `camera_android_camerax` plugin manifest even though the
  app only takes stills (`enable_audio=False`).

Omission cannot remove a permission a library declares, so `build_apk_android15.py` passes
`--android-permissions <name>=false`, which the template renders as
`<uses-permission ... tools:node="remove"/>`:

```python
"--permissions", "camera", "photo_library", "location",
"--android-permissions",
"android.permission.ACCESS_BACKGROUND_LOCATION=false",
"android.permission.RECORD_AUDIO=false",
```

Verify with `aapt2 dump badging` after every build, not just by reading the flags: audio
recording was removed, so `microphone` / `RECORD_AUDIO` must not be requested and
background location is never used — do not add either back without a feature that needs
them (Play reviews both).

---

## 5. `AudioRecorder` must be registered in `main.py`, not in sub-views

**Symptom**: "Unknown control: AudioRecorder" when instantiated inside `add_view.py`.

**Cause**: flet controls must be registered at the page level before use. Sub-views don't have page access at import time.

**Fix**: Create and append `AudioRecorder` to `page.overlay` in `main.py` `setup_ui()`, then pass `self` (app reference) to views. Views access it via `self.app.audio_recorder`.

---

## 6. `page.clipboard` has no setter

**Symptom**: `AttributeError: property 'clipboard' of 'Page' object has no setter`

**Cause**: flet 0.86.5 `page.clipboard` is read-only.

**Fix**:
```python
page.set_clipboard(text)  # setter method
```

**Never**: `page.clipboard = text`

---

## 7. Firestore write / TinyDB read mismatch

**Symptom**: Trees saved but don't appear in list view.

**Cause**: `insert_tree` writes to Firestore but `get_trees_slice` / `count_trees` read from TinyDB directly, bypassing the active store.

**Fix**: `get_trees_slice` and `count_trees` must route through `get_all_trees()` which checks `firestore_db.is_available()` and reads from the active store.

```python
# database.py
def get_trees_slice(offset, limit):
    all_trees = get_all_trees()
    return all_trees[offset:offset+limit]

def count_trees():
    return len(get_all_trees())
```

---

## 8. Photo paths from Windows don't exist on Android

**Symptom**: Broken image icons in tree list cards on Android.

**Cause**: Photos saved with Windows paths (`C:\...`) don't exist on Android filesystem. List cards tried to load them as `Image` controls.

**Fix**: Store photos as base64 and render them through `components.photo_image()`,
which returns `Image(src=<base64>)` or `None`. In flet 0.86.5 there is **no
`src_base64` property** — `Image(src=...)` accepts a URL, a data URI, a local path
or a base64 string, so passing base64 straight to `src` is the supported route.
`photo_image()` skips legacy filesystem paths (`C:\...`, `\\`, `/x/y.jpg`,
`*.jpg`), so callers render a placeholder instead of a broken image. Never build
`data:image/jpeg;base64,...` strings by hand any more.

---

## 9. Base64 storage for photos and audio

**Symptom**: Firestore documents exceed 1MB limit with raw file data. File paths don't cross platforms.

**Fix**: Store photos and audio as base64 strings directly in Firestore documents.

```python
def photo_to_base64(path, max_px=800, quality=75):
    # Resize + compress JPEG, return base64 string

def audio_to_base64(path):
    # Read audio file, return base64 string
```

**Limits**: Photos ~50-100KB base64, audio ~30KB/s. Keep under 1MB total per document.

---

## 10. Build process — Python launcher dies mid-build

**Symptom**: Build appears to hang/fail, no APK produced.

**Cause**: Harness process cleanup kills the Python process. Gradle continues independently.

**Fix**:
1. Launch detached: `Start-Process -FilePath cmd -ArgumentList "/c run_build.bat" -WindowStyle Minimized`
2. Monitor Gradle output directory for APK: `build\flutter\build\app\outputs\apk\release\app-arm64-v8a-release.apk`
3. If Python dies but APK exists, copy manually:
   ```powershell
   Copy-Item "build\flutter\build\app\outputs\apk\release\app-arm64-v8a-release.apk" "build\apk\FarmTree-vX.Y.Z-arm64-v8a.apk"
   ```
4. Kill stale Java/Dart processes before rebuilding: `taskkill /f /im java.exe; taskkill /f /im dart.exe`

---

## 11. `flet build` APK artifact location

**Symptom**: Expected APK not at `build\apk\` — it's nested deeper.

**Actual path**: `build\flutter\build\app\outputs\apk\release\app-arm64-v8a-release.apk`

**Fix**: Always check the Gradle output directory and copy to `build\apk\` with the versioned name.

---

## 12. File locks during rebuild

**Symptom**: `rmdir /s /q build` hangs or fails.

**Cause**: Stale Java/Gradle processes hold file locks.

**Fix**: Always `taskkill /f /im java.exe` and `taskkill /f /im dart.exe` before deleting the build directory.

---

## 13. `Audio` playback from base64

**Symptom**: `Audio(src="data:audio/ogg;base64,...")` doesn't work on Android.

**Fix**: Decode base64 to temp file, play from file path:
```python
import base64, tempfile, os
data = base64.b64decode(audio_b64)
tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".ogg")
tmp.write(data)
tmp.close()
audio = ft.Audio(src=tmp.name, autoplay=True)
page.overlay.append(audio)
page.update()
# Clean up after playback
```

---

## 14. Version tracking

Always update these files together when bumping version:
- `version.py` — `"X.Y.Z"`
- `build_apk_android15.py` — `BUILD_NUMBER` (single constant used everywhere)
- `README.md` — `**Version**: X.Y.Z`

---

## 15. Clipboard API

**Symptom**: `page.set_clipboard(...)` → `AttributeError`; `flet_clipboard` import fails.

**Cause**: `set_clipboard` does not exist in flet 0.86.5, and clipboard is a core flet service (not the `flet_clipboard` package).

**Fix**: register the service once and await it:
```python
# main.py setup_ui()
self.clipboard = ft.Clipboard()
self.page.services.append(self.clipboard)

# async event handler
await self.app.clipboard.set(text)
```

**Never**: `page.set_clipboard(text)`, `page.clipboard = text`, `asyncio.run(...)` inside an event handler.

---

## 16. Storage mode (local only, for now)

`LOCAL_ONLY = True` in `app/config.py` hard-disables cloud storage: `init_db()` always selects
TinyDB and the Firestore module is never called. Everything stays on the device:
- `data/trees.json` — trees and visits (photos are base64 inside the record)
- `data/logs/app.log` — rotating local log (5 MB x 3 backups)
- `data/photos/` — legacy photo files only
- `data/mongo_uri.txt`, `data/sync_state.json` — cloud sync credentials and state (#28)

Do not enable cloud without a migration plan. Setting `LOCAL_ONLY = False` restores the opt-in
path (`FARMTREE_STORAGE=firestore` plus credentials), but existing local records are not uploaded
automatically. Never choose the store per callback — reads and writes must see the same mode.

---

## 17. Secrets

- Never commit `keystore.properties`, `firebase_config.json`, `githubkeys.txt`, `data/mongo_uri.txt` or `procedure*.txt`.
- The APK build reads the keystore password from `keystore.properties` (gitignored) or
  `FARMTREE_STOREPASSWORD` / `FARMTREE_KEYPASSWORD`.
- Firebase credentials go in env vars or the gitignored `data/firebase_config.json`. The tracked
  `assets/firebase_config.json` must stay empty.

---

## 18. Firestore PATCH replaces the whole document

A REST `PATCH` without `updateMask` replaces the document. `update_tree_firestore` must send
`updateMask.fieldPaths=<field>` for every changed field; otherwise fields omitted from the body
(notably `visits`) are deleted. A PATCH that intentionally sends the full document
(`add_visit_firestore`) must include every field.

---

## 19. APK build: `jni` / `jni_flutter` constant evaluation error

**Symptom**: `:app:compileFlutterBuildRelease` fails with
`Constant evaluation error ... The generated bindings expect package:jni ^1.1.0, but 1.0.x was imported`.

**Cause**: the flet 0.86.5 app-shell template pins `jni: 1.0.0` in its pubspec
`dependency_overrides`, but current Android plugins (`shared_preferences_android` 2.5.x,
`jni_flutter` 1.0.4+) require `jni ^1.1.0`.

**Fix**: `pyproject.toml` overrides it, and flet applies these after the template copy:
```toml
[tool.flet.flutter.pubspec.dependency_overrides]
jni = "^1.1.0"
```
Do not add `[project] dependencies` or `[tool.poetry.dependencies]` to that file: when present,
flet stops installing `requirements.txt` and uses them instead.

---

## 20. The custom bottom nav bar must clear the system navigation bar

`page.navigation_bar` is a plain Flet `Container`, and nothing adds insets for it. On Android 15+
(edge-to-edge, targetSdk 35/36) the phone's own navigation bar is drawn **over** the bottom of the
app, so nav items sitting there are visible but untappable. Flutter's `BottomAppBar` avoids this by
wrapping its content in a `SafeArea` *inside* the coloured shape, and `Scaffold` passes the bottom
padding down to the `bottomNavigationBar` slot unchanged (`removeBottomPadding: false`).
`setup_navigation()` mirrors that: white `Container` outside, `SafeArea`
(`avoid_intrusions_bottom=True`, `maintain_bottom_view_padding=True`, `minimum_padding` for the
4 px gap) inside. Keep the `SafeArea`; removing it puts the items back under the system bar.

Also note `Scaffold.bottomNavigationBar` takes **one** widget: `view.dart` uses
`navigation_bar ?? bottom_appbar`, so a permanent `page.navigation_bar` means
`page.bottom_appbar` is never rendered. That is why **nothing in the app assigns
`page.bottom_appbar` any more** — the list's sort/paging bar lives inside the list
container (`TreeListView.footer`), where it is always rendered. Putting a second
bar in `page.bottom_appbar` silently hides it, and with `per_page = 20` that also
hides every tree past the first page.

---

## 21. The app-bar search pill is sized from the page width

`AppBar` gives its title a fixed slot: page width minus the leading slot (~84 px:
search button + network status), the two actions (~100 px), the title spacing (8 px)
and 12 px of slack. A fixed-width pill therefore
looked oversized on big phones and would be clipped on small ones, so
`_search_pill_width()` returns `clamp(page.width - 204, 116, 240)` and
`setup_app_bar()` builds the pill with that width between two equal `expand=1`
spacers (which is what keeps it centred). `page.on_resize` is wired to
`on_page_resize`, which re-applies the width on rotation or window resize and
updates the container only once the UI is mounted (`_ui_mounted`, set after
`page.add`; Flet raises if you `update()` an unmounted control). Keep the pill
compact rather than `expand`ed — it is a search box, not a full-width bar.

The `116` floor is what a 320 dp phone leaves over, so the pill can never push the
row past the toolbar; raise it only together with the overhead constant.

---

## 21b. Network status icon in the app bar

The search button and the network indicator share the `leading` slot as
`Row([search_button, network_status])` with `leading_width=84`. The indicator is the
bare icon drawn **on** the `GREEN_700` toolbar — the 28 px `Container` around it is
transparent (no disc, no `bgcolor`).

Colours are module constants in `main.py`, and the **green must differ from the bar
green**: `ONLINE_COLOR = Colors.LIGHT_GREEN_300`, `OFFLINE_COLOR = Colors.RED_300`.
The original `GREEN_600` was near-indistinguishable from `GREEN_700`, and a white
disc hides the fact that this is a colour-on-green problem rather than a contrast
problem. Both picks are light enough to carry real luminance contrast against the
dark bar; keep that property if you change them, and update
`NetworkStatusTest.test_online_green_differs_from_the_toolbar_green` with it.

Sub-screens replace `leading` with `back_btn`, so the icon is visible wherever the
search button is (the list), not on Add/Detail/Edit/Stats.

State comes from `_probe_network()` — a real TCP connect to `1.1.1.1:53` with a 2 s
timeout, run through `asyncio.to_thread` so the UI never blocks. `watch_network()`
polls every 15 s for the life of the page (`setup_ui` starts it once,
`_net_task_started`). `_set_network_state()` swaps `Icons.WIFI`/`WIFI_OFF` and
`ONLINE_COLOR`/`OFFLINE_COLOR`, refreshes the tooltip + `semantics_label` from `online`/`offline`,
and swallows `RuntimeError` because the bar may be unmounted during
`_rebuild_all_views` — the next bar is built from `_net_online`, so the state survives
a language/font rebuild. The field on `Icon` is `icon`, **not** `name`.

Until the first probe finishes `_net_online` is `None`, which is treated as online;
`Tests.test_app.NetworkStatusTest` covers the flip, the placement and the pill bounds.

---

## 22. Font size setting (Arabic and the second language)

Settings → Font size has one stepper per script. The four steps live in
`app/settings.py` (`FONT_SCALES = 0.85, 1.0, 1.15, 1.3`, `1.0` is the design
size) and are persisted next to the language choice in `data/settings.json` as
`ar_font_scale` / `sec_font_scale` (`_snap_scale` keeps stored values on a real
step).

The multipliers are applied inside `components.arabic_text()` and
`latin_text()`, so **every** label, button, dialog and snackbar scales at once —
which only works because no view builds a bare `Text(...)`. Build text through
`arabic_text` / `latin_text` / `text_pair` / `app.dtext` instead of `Text`, or
that spot silently ignores the setting. `app.btn_label` and every button use
the pair helper, so buttons keep Arabic on top and EN/FR below at any size.

`TreesApp.set_font_scale()` persists the step, refreshes the module-level scales
(`components.set_font_scales`) and calls `_rebuild_all_views()` so already-built
controls pick up the new sizes, then re-shows Settings. Persisted scales are
loaded in `TreesApp.__init__` **before** `setup_ui`, so the splash is drawn at
the chosen size too. Import `app.settings.get_font_scales` under the alias
`load_font_scales`: the old name collided with `components.get_font_scales` and
silently read the stale value.

The app-bar search text follows the second-language step (`_search_text_size()`)
and the pill height/radius grow with it (`max(34, size + 21)`), so a larger step
never clips the hint.

Every stored value on the Tree Detail card goes through `latin_digits()`
(`app/views/components.py`): it maps Arabic-Indic `٠-٩` and Extended Arabic-Indic
`۰-۹` to ASCII, so a code like `S1Z2R3T4` and a coordinate read identically in
Arabic. An Arabic keyboard is what puts those digits into the record, so any new
place that renders a code, coordinate or numeric value must normalise it too —
never localise digits to Arabic numerals.

The card itself is a three-column row per field (`TreeDetailView._value_row`):
English label | value | Arabic label, with `expand=1 / 2 / 1`, the English label
pinned to the left edge, the value centred (`Alignment(0, -1)` plus
`TextAlign.CENTER`), and the Arabic label pinned to the right edge (multi-line notes
pass `value_align="left"` because a centred paragraph is hard to read). The value
is printed once when both languages agree (codes, varieties, coordinates) and as a
`text_pair` when they differ (kind), otherwise the row just repeats itself.

---

## 23. Controls must be attached before `update()`

`Control.update()` in 0.86.5 raises `RuntimeError("... Control must be added to the
page first")` when the control is not in the page tree, and an exception in an event
handler surfaces as the red in-app error banner. The tree list used to call
`page.bottom_appbar = None` on every other screen and then update that detached bar
from the shared app-bar refresh button and the search box.

Rules:
- Keep list/stats chrome **inside** their container (always mounted, just `visible=False`).
- When a control may be unmounted (during `_rebuild_all_views`, for example), use
  `TreeListView._safe_update(...)` or wrap the call in `try/except RuntimeError`.
- The refresh action is shared by every screen: `on_refresh()` refreshes whichever
  screen is visible instead of assuming the list is on screen.

---

## 24. Data backup and restore

All trees live in `data/trees.json` (`LOCAL_ONLY = True`), so Settings → Backup is the
only way to survive a lost phone or cleared app data.

- `database.export_backup_bytes()` flushes the TinyDB cache and returns the raw file.
- `database.import_backup_bytes(data)` validates the payload, copies the current file to
  `data/backups/pre-restore_<timestamp>.json`, replaces it atomically and re-runs
  `init_db()` so the next read sees the restored data.
- The UI uses `ft.FilePicker` (registered in `page.services`). On mobile `save_file()`
  **requires** `src_bytes`; `pick_files(with_data=True)` is what gives you the bytes back.
- Restore is destructive: keep the confirmation dialog and the pre-restore copy.
- `import_backup_bytes()` drops tombstones from the file and re-stamps every restored
  record with `_now_iso()`. A backup is a snapshot of trees, not of deletions: restoring
  a tombstone would delete that tree on the other devices at the next sync, and an old
  stamp would lose to a newer remote tombstone, so the trees just restored would vanish
  again (#28).

---

## 25. Back gesture with a single View

Screens are `Container`s inside one `View` (visibility routing), so there is no view
stack for Android's back gesture to pop. `_switch_view()` calls `_set_back_guard()`:
`page.views[0].can_pop` is `False` while a sub-screen is open and `True` on the tree
list. `on_confirm_pop` cancels the pop (`confirm_pop(False)`) and shows the list, and
`on_view_pop` does the same for app-bar back events. Keep the guard paired with
`_switch_view`; if routing ever moves to real pushed `View`s, remove it.

Every sub-screen must also offer an in-app way back: `Add`, `Detail`, `Edit` and
`Stats` set `app_bar.leading` to `back_btn`. `TreeEditView.show(tree, from_detail=...)`
remembers where it was opened from (`go_back()`).

---

## 26. Tests run without a device

`Tests/test_app.py` (stdlib `unittest`, no extra dependency) builds all six views
against the installed Flet version with a stub app, and covers the photo helper,
search/paging rules and the backup round trip:

```bash
python -m unittest Tests.test_app -v
```

It has already caught real breakage: `Image(src_base64=...)` disappearing, a
one-page list still showing prev/next, and a restore that accepted `"trees": []`.
Run it after any dependency bump or view refactor, before building the APK.

---

## 27. `flet build apk` packages the ENTIRE project directory

**Symptom**: the APK is 234 MB, and `assets/app.zip` inside it holds the git history,
`venv/`, the developer's `data/` and the signing keystore. Installs are slow and the
signing key plus `githubkeys.txt` / `procedure*.txt` ship to every user.

**Cause**: flet's default exclusion list is exactly `["build"]`. Everything else at
the project root goes into the packaged Python app — `.git` (128 MB here) and `venv`
(195 MB) dominate the APK.

**Fix**: an explicit exclusion list in `pyproject.toml` (flet reads it as
`tool.flet.android.app.exclude` or `tool.flet.app.exclude`; the CLI flag is `--exclude`):

```toml
[tool.flet.app]
exclude = [".git", "venv", "build", "Tests", "data", "keystore.jks", ...]
```

Rules:
- **Never** exclude `assets/` (fonts are loaded from `assets/fonts` at runtime) or
  `version.py` / `app/`.
- **Never** exclude `*.pyc` — the packaged app runs compiled bytecode (`main.pyc`).
- `data/` is safe to exclude: `database.py`, `settings.py` and `logger.py` all
  `makedirs` what they need. Shipping it would give fresh installs the developer's
  trees and logs.
- Bare names match a root entry (the same form as flet's own `build` default).
- A `[tool.flet.app]` table is fine, but do **not** add `[project] dependencies` or
  `[tool.poetry.dependencies]`: flet then ignores `requirements.txt` (see #19).

Check before shipping: `build/python-app` should be ~1 MB, and the APK ~55-60 MB.
A 200 MB+ APK means the exclusion list stopped being applied.

---

## 28. Cloud sync to MongoDB Atlas

The device file stays the source of truth; `app/mongo_sync.py` pushes and pulls it to
the `farmtree.trees` collection whenever the device is online. `LOCAL_ONLY = True`
(#16) is unchanged — that flag still governs the *Firestore storage backend*, which
remains off; sync is an overlay on top of the local TinyDB file.

**Credentials.** The URI is a password, so it lives nowhere in the repo or the APK:
`FARMTREE_MONGO_URI` wins, else `data/mongo_uri.txt` (written 0600, gitignored), which
is also what Settings → Database → *Connection string* writes on Android, where there
are no env vars. `data/` is excluded from the APK (#27), so a shipped build starts
unconfigured and the user pastes the string once. `get_uri()` **percent-encodes** the
password (the pasted Atlas form often contains a literal `@`: `user:p@ssw0rd@host`
is not a valid URI) and is idempotent because it unquotes before quoting. Never log,
render or return the URI — `target()` returns only `host/database`.

**Matching and conflicts.** Every record carries `uid` (stable across devices — the
TinyDB `doc_id` is per-device and must never be used) and `updated_at` (UTC ISO).
`database.ensure_sync_fields()` back-fills both for pre-sync records; `insert_tree`,
`add_visit`, `update_tree` and `update_tree_status` stamp `updated_at` on every write,
otherwise a local edit would lose to an older remote copy. `mongo_sync.merge()` is
last-write-wins per `uid`; missing or malformed stamps count as oldest.

`_now_iso()` keeps **microseconds**. Second resolution produced identical stamps for
two edits in the same second, which `merge()` could not order, so both devices kept
their own copy forever. Equal stamps are now broken by the canonical record text
(`_payload()`), so every device picks the same winner and the next sync is a no-op;
identical records on a tie are skipped, not re-uploaded.

A pulled record may carry a `tree_code` another device already uses for a different
tree (both were created independently). `apply_sync_records()` cannot run the UI's
uniqueness check, so it resolves the collision deterministically: the older copy is
renamed to `<code>-2`/`-3` and re-stamped, which pushes that rename back up. Skip this
and the list shows two trees with one code, and the code can never be reused.

**Deletes are tombstones.** `delete_tree()` no longer removes the row: it sets
`deleted: True` (and clears `visits`) so the deletion can propagate. Therefore every
read path must filter them: `get_all_trees()` skips them, `get_tree()` returns `None`,
and `check_tree_code_unique_local()` ignores them. Miss one and deleted trees come
back in the list or block a code from being reused. `database.apply_sync_records()`
writes pulled records in place by `uid`, so an open detail view keeps its `doc_id`.

**When it runs.** `watch_network()` calls `_auto_sync()` on every 15 s probe, throttled
to once per 5 minutes (`_last_sync_try`); Settings → *Sync now* calls `app.run_sync()`
directly. Both go through `asyncio.to_thread(mongo_sync.sync_now)` because pymongo is
blocking. A sync that actually moved data invalidates the cache and reloads the visible
list/stats view.

The sync is **not** gated on the network indicator. `_probe_network()` is a TCP connect
to `1.1.1.1:53`; networks that block it still reach Atlas, so gating the sync on that
probe left those devices never syncing while the app claimed to be offline.

**Cost and failure isolation.** The collection is compared on metadata only
(`find({}, {"updated_at": 1})`), and whole documents are fetched just for the uids that
need pulling. Uploads go out as one `bulk_write`, falling back to per-record writes, so
a document over Mongo's 16 MB limit (a tree with many base64 photos) costs that record
instead of aborting the sync. `sync_now()` reports `failed`; the Settings snackbar says
`sync_partial` when it is non-zero.

**Settings surfaces.** Settings → General has a Database card: status, server,
last sync (local time), *Sync now* and *Connection string*. The Logs dialog repeats the
same status and last-sync strip and has a cloud-sync button. Status codes are
`not_configured` / `driver_missing` / `ready` / `ok` / `error` in `mongo_sync`, mapped
to translated labels by `SettingsView.DB_STATUS_KEYS`; `data/sync_state.json` stores
`last_sync`/`last_ok`/counts so the answer survives a restart. Keep those keys in all
three languages.

`pymongo` (with `dnspython`, needed for `mongodb+srv`) is imported lazily inside
`sync_now()` so the app runs — and Settings renders — without it; `status()` reports
`driver_missing` instead. It is in `requirements.txt`, so an APK build must bundle it.

---

## 29. The write path is serialised

TinyDB with `CachingMiddleware` keeps the whole file in memory and writes it back on
`flush`, and it is not thread-safe. Cloud sync writes from a worker thread
(`asyncio.to_thread`), so `app/database.py` holds one process-wide `threading.RLock`
(`_write_lock`) and **every** mutating function takes it: `insert_tree`, `add_visit`,
`update_tree`, `update_tree_status`, `delete_tree`, `ensure_sync_fields`,
`sync_snapshot`, `apply_sync_records`, `import_backup_bytes` and the tree-code
uniqueness check. It is reentrant because insert/update check uniqueness inside it.
Add a new writer and take the lock, or a save made during a sync is silently
overwritten by the next flush.

The same guards close a subtler hole: `add_visit`, `update_tree_status` and
`update_tree` return early when the row is missing or `deleted`. A screen holding a
stale `doc_id` (the tree was deleted on another device and pulled as a tombstone) used
to write into a hidden record; `delete_tree` on a missing id now returns `[]` instead
of raising `KeyError` from `table.update(doc_ids=[...])`.

Logging defaults to INFO (`FARMTREE_DEBUG=1` gives DEBUG). The shipped build used to
log everything at DEBUG, and the Logs dialog can share that file off the device.

---

## 30. Web build in Docker

The `Dockerfile` (+ `.dockerignore`) serves the same app as a Flet web app on port 8550:

```bash
docker build -t farmtree:web .
docker run -d --name farmtree-web -p 127.0.0.1:8550:8550 \
  -v farmtree-data:/app/data --restart unless-stopped farmtree:web
```

Things that cost time here:

- On a headless Linux host flet already picks the web server (`is_linux_server()`);
  `FLET_FORCE_WEB_SERVER=1` makes it explicit and `FLET_SERVER_PORT` / `FLET_SERVER_IP`
  set the bind address. `ft.run(main, assets_dir="assets")` needs no change.
- `flet-web` is an *extra* of flet, not a dependency: `pip install "flet[web]"` (or
  `flet-web==0.86.5`). Without it the server raises on startup.
- flet-web 0.86.5 still passes `openapi_prefix` to `FastAPI`, which newer releases
  removed. Pin `fastapi==0.115.12` and `starlette==0.45.3` together with it or startup
  dies with `FastAPI.__init__() got an unexpected keyword argument 'openapi_prefix'`.
- The web server does **not** merge the app's `assets/` into its static root, so the
  Flutter client's `/app/assets/fonts/*.ttf` requests 404 and every label falls back to
  a system font (the VIP-Rawy Arabic face is the visible casualty). The image copies
  `assets/fonts/*.ttf` into the packaged flet_web web root at `web/app/assets/fonts`
  (and `web/assets/fonts`), which is what makes them resolve.
- `page.platform` is the *browser's* platform, so a desktop browser reports `WINDOWS`
  and `TreesApp` skips Camera/Geolocator by design; that is expected on the web.
- `data/` is the named volume `farmtree-data`, never baked into the image, so no trees,
  logs or Mongo URI ship inside it (#27, #28).
- Docker Desktop's build network here is throttled (~35 kB/s), so `pip install` from
  PyPI inside a build times out on the 27 MB `flet_web` wheel. Workaround used: fetch
  linux wheels on the host
  (`pip download -r requirements.txt flet-web==0.86.5 --platform manylinux2014_x86_64
  --python-version 3.12 --only-binary=:all:`, plus `uvloop` explicitly, which a Windows
  host resolves away) and install with `--no-index --find-links`.

---

## 31. Project selection and the Sync tab

The login screen and the bottom **Sync** tab list the project names from the shared
cloud collection `FIS.project`. The chosen project is what the whole local TinyDB file
is copied into; nothing is uploaded to the default database any more.

- `mongo_sync.list_projects()` reads `FIS.project` and takes the first non-empty of
  `name` / `project` / `project_name` / `title` / `label`, else `str(_id)`. It is
  blocking (pymongo), so the UI calls it through `asyncio.to_thread` and never in a
  callback. It raises `RuntimeError` with `not_configured` / `driver_missing` or the
  driver message; the message never contains credentials.
- The choice is stored per device in `data/project.json` (gitignored, excluded from
  the APK like the rest of `data/`). `set_project()` writes it through a temp file in
  the **same folder** — `os.replace` cannot cross drives on Windows.
- `collection_name(project)` maps a project name to a Mongo collection in the `FIS`
  database (`Orchard A` → `Orchard_A`; every char outside `A-Za-z0-9_-` becomes `_`).
  With no project selected `sync_now()` falls back to the URI database + `trees`, so
  an old configuration keeps working.
- Uploads are batched: `PUSH_BATCH = 50` records per `bulk_write`, each record holding
  all its visits. `_push_records()` returns `(pushed, failed, batches, visits)` and
  falls back to per-record writes so one oversized document cannot abort the batch.
  The pull side fetches only the uids that need it and applies them in one call.
- `TreesApp.request_sync()` is called after a tree is saved (`add_view`) and after a
  visit is added (`edit_view`). It is a no-op without a connection string; the 15 s
  `watch_network()` loop still syncs on its own every 5 minutes.
- The four nav items are Trees / Add / Settings / Sync. `nav_index` 3 is the Sync tab;
  any new view must be added to `_switch_view`, `_visible_view`, `_rebuild_all_views`
  and the `Stack` in `setup_ui`, or it will never be shown.
- `SyncView` reuses `SettingsView.DB_STATUS_KEYS` / `DB_STATUS_COLORS` for the status
  label, so a new status code must be added there once, not in both views.

---

## Quick Reference: flet 0.86.5 Control Registration

| Control | Where to register | Method |
|---|---|---|
| `Audio` | `page.overlay` | `page.overlay.append(audio)` |
| `Camera` | `page.overlay` | `page.overlay.append(camera)` |
| `FilePicker` | `page.services` | `page.services.append(picker)` |
| `Clipboard` | `page.services` | `page.services.append(clipboard)` |
| `Geolocator` | `page.services` | `page.services.append(geolocator)` |
| `SnackBar` | `page.show_dialog()` | Dialog control, not a property |
| `AlertDialog` | `page.show_dialog()` | Method, not property |
| `BottomSheet` | `page.show_dialog()` | It's a DialogControl |
