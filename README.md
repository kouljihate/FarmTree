# Farm Tree Manager

A cross-platform mobile application for managing farm trees, built with Flet (Flutter for Python).

## Project Status

This is a **complete working application** with the following structure:

### Core Files

#### `main.py` (~556 lines)
- App entry point, navigation, and view orchestration
- Splash screen with animated loading
- GPS and camera service initialization (overlay-based for Camera)
- Context menus, status picker, history bottom sheet
- Error popup with unique Error ID (8-char hex UUID)
- Safe handler wrapper for all button callbacks
- Desktop-only window sizing (Android/mobile unaffected)

#### `app/views/` - UI Views
- `add_view.py` (~450 lines) - Add tree form with GPS, photo, and details
- `edit_view.py` (~235 lines) - Edit tree and add visits with camera support
- `detail_view.py` (~270 lines) - Tree detail display with photo wall and audio playback
- `list_view.py` (~330 lines) - Tree list with in-list sort and pagination, plus search
- `settings_view.py` (~430 lines) - Secondary-language picker (EN/FR), Arabic/second-language font size, backup/restore, help, about, logs
- `stats_view.py` (~280 lines) - Statistics: heatmap + bar chart
- `components.py` (~530 lines) - Shared UI, TRANSLATIONS (ar/en/fr), bilingual text helpers, build_visit_card()

#### `app/config.py` (109 lines)
- `TREE_KINDS`: Cherry, Prunes, Nectarine, Peach, Citrus, Figue
- `TREE_VARIETIES`: Detailed variety mappings for each kind
- `TREE_STATUSES`: Color-coded status list with hex colors
- `STATUS_LOOKUP`: Dictionary mapping status labels to colors

#### `app/database.py` (~340 lines)
- Local-first storage: TinyDB (default) with opt-in Firestore
- Functions for inserting, updating, searching, and paginating trees
- Uniqueness validation for tree codes
- Shared read cache: list, search and stats all use the same snapshot
- Backup/restore: JSON export to a file the user picks, restore keeps a
  `data/backups/pre-restore_*.json` copy of what was replaced

#### `app/firestore_db.py` (~350 lines)
- Firebase Firestore REST API integration
- Collection: `Trees` (capital T)
- Query support with `runQuery` endpoint
- Automatic ID generation via POST

#### `app/logger.py` (50 lines)
- Rotating file logger with 5MB max size and 3 backup files
- Logs at DEBUG level to `data/logs/app.log`

### Supporting Files

- `assets/fonts/Comfortaa-Regular.ttf` - Latin font (regular)
- `assets/fonts/Comfortaa-Bold.ttf` - Latin font (bold)
- `assets/fonts/Comfortaa-Light.ttf` - Latin font (light)
- `assets/fonts/VIP-Rawy-Regular.ttf` - Arabic font (VIP-Rawy)
- `assets/fonts/VIP-Rawy-Bold.ttf` - Arabic font, bold weight
- `app/settings.py` - Local preferences (`data/settings.json`): secondary language and the Arabic / second-language font size steps
- `assets/firebase_config.json` - Firebase configuration
- `assets/icon.png` - App launcher icon (1024x1024, generated)
- `generate_icon.py` - Generates `assets/icon.png` (requires Pillow)
- `data/trees.json` - TinyDB document store (the live database)
- `data/mongo_uri.txt` - Cloud connection string, this device only (gitignored, 0600)
- `data/sync_state.json` - Last sync time, result and counts (gitignored)
- `app/mongo_sync.py` - Two-way sync with MongoDB Atlas
- `data/photos/` - Photo storage directory (gitignored)
- `version.py` - Version string

### Tests/

- `test_app.py` - Regression suite (stdlib `unittest`): every view is built against the
  installed Flet version, plus photo rendering, search, paging and backup/restore
  ```bash
  python -m unittest Tests.test_app -v
  ```
- `generate_trees.py` - Generates sample trees in the local database (no network)
- `clean_db.py` - Clears all local tree records and photo files

### Build Tools

- `build_apk_android15.py` - Android APK build script (JDK 17, UTF-8)
- `run_build.bat` - Launches the APK build in the background
- `pyproject.toml` - flet build settings; overrides the app-shell `jni` pin the current
  Android plugins no longer compile against (see `AGENTS.md` section 19)
- `requirements.txt` - Dependencies

### Key Features

- Tree management (add, edit, delete)
- GPS location capture (flet-geolocator)
- Photo capture from camera (flet-camera, overlay-based)
- Visit tracking with status/notes
- Real-time search (use `|` for AND between terms)
- Sort by last visit, tree code, kind, variety or status, 20 trees per page, with the
  sort/paging bar inside the list itself
- Status picker with color badges
- Statistics: heatmap + bar chart (flet-charts)
- Local-first storage that works offline; optional Firestore backend
- Error popup with unique Error ID for debugging
- Splash screen with animated loading
- Material Design 3 components
- Cross-platform support (Android, iOS, Web, Desktop)
- Performance optimized with caching
- Bilingual UI everywhere: Arabic on top (VIP-Rawy) and English or French below (Comfortaa), in labels, buttons, dialogs and the bottom navigation bar
- Secondary language saved locally and restored on restart
- Backup and restore of all tree data to/from a JSON file, so records survive a lost
  phone or cleared app data

### Firestore Data Layout

```
Trees/{tree_id}:
  tree_code: string (unique, e.g., "S1Z1R1T1")
  kind: string (Cherry, Peach, etc.)
  variety: string (Bing, Redhaven, etc.)
  latitude: string
  longitude: string
  created_at: string (datetime)
  updated_at: string (datetime)
  last_status: string (cached from latest visit)
  last_visit_dt: string (cached from latest visit)
  visits: [
    {
      visit_dt: string (datetime)
      status: string
      notes: string
      photos: [string]
    }
  ]
```

### Storage & Credentials

- **On-device first**: TinyDB at `data/trees.json`, logs at `data/logs/app.log`, and photos
  inside the tree records as base64. The app is fully usable with no network or account.
- **Cloud sync (optional)**: while the device is online, `app/mongo_sync.py` syncs the file with
  the `farmtree.trees` collection in MongoDB Atlas — every 5 minutes, and on demand from
  Settings → Database → *Sync now*. Settings shows the database status and the last sync time,
  and the Logs dialog repeats both.
- **The connection string is never committed or shipped.** It comes from `FARMTREE_MONGO_URI`
  (desktop) or from `data/mongo_uri.txt`, which Settings → *Connection string* writes on the
  phone. `data/` is excluded from the APK, so a fresh install starts unconfigured. A password
  containing `@` is percent-encoded automatically.
- Sync is last-write-wins per tree on `updated_at` (microsecond stamps, with a deterministic
  tie-break); deletions travel as tombstones, so a tree deleted on one device disappears on the
  others instead of coming back.
- Restoring a backup drops tombstones from the file and stamps the restored trees as the newest
  write, so the restore is not undone by the next sync.
- A sync downloads only ids and timestamps first and fetches full records just for the trees it
  has to pull; uploads are batched. One oversized record fails alone instead of the whole sync.
- The Firestore backend is still hard-disabled by `LOCAL_ONLY = True` in `app/config.py`. Sync is
  a layer over the local file, not a replacement store; the Firestore module is never called.
- The tracked `assets/firebase_config.json` is intentionally empty. Never commit Firebase
  credentials or `keystore.properties`; the APK build reads the keystore password from
  `keystore.properties` (gitignored) or `FARMTREE_STOREPASSWORD` / `FARMTREE_KEYPASSWORD`.
- In local-only mode the logs dialog hides "Share to WhatsApp"; Copy, Export and all
  storage stay on-device.
- The secondary language is stored locally in `data/settings.json`.

### Architecture

- **Mobile-first**: Responsive layout (window sizing only on desktop)
- **Modular views**: Each view in `app/views/` with setup/show pattern
- **Camera as overlay**: Camera widget mounted in `page.overlay` (not services)
- **View stacking**: Uses `Container.visible` for routing
- **One bottom slot**: the custom navigation bar owns `page.navigation_bar`; the list's
  sort/paging bar lives inside the list container, never in `page.bottom_appbar`
  (see `AGENTS.md` section 20)
- **Back gesture**: `_set_back_guard()` keeps the system back gesture inside the app
  while a sub-screen is open and returns to the tree list
- **Local-first storage**: TinyDB is the source of truth; Firestore is opt-in
- **Bilingual text**: `text_pair()` stacks Arabic (VIP-Rawy) above the second language
  (Comfortaa); the custom bottom bar uses the same helper because Material's
  `NavigationBarDestination.label` only accepts a single string
- **Responsive design** with Material Design 3

### Technologies

- **Flet** - Flutter UI for Python
- **flet-camera** - Camera integration
- **flet-charts** - Charts (BarChart, PieChart, LineChart)
- **flet-geolocator** - Device GPS location
- **TinyDB** - Document-based JSON storage (active while `LOCAL_ONLY = True`)
- **Firebase Firestore** - Optional cloud backend
- **Python 3.12+**
- **Cross-platform** support (Android, iOS, Web, Desktop)

### Build Commands

```bash
# Desktop
python main.py

# Web with hot reload
flet run main.py --web

# Android APK (requires JDK 17)
python build_apk_android15.py
```

The APK build automatically picks up `assets/icon.png` as the launcher icon (flet detects it from the app's `assets/` directory). Regenerate the icon (requires Pillow) with:

```bash
python generate_icon.py
```

### What goes into the APK

flet only excludes `build/` on its own, so `pyproject.toml` (`[tool.flet.app] exclude`)
keeps the git history, the virtualenv, `Tests/`, the local `data/` folder, dev scripts
and the keystore out of the packaged app. The app bundle (`build/python-app`) should be
about 1 MB and the APK about 55-60 MB; anything near 200 MB means the exclusion list is
no longer applied. `assets/` and `version.py` must stay included.

### Build Requirements

- **JDK 17** (required by Gradle 8.14 / AGP 8.11.1)
- **Android SDK** with platforms up to API 36
- **Flutter** 3.44+
- **Pillow** (only to regenerate the app icon via `generate_icon.py`)
- **PYTHONUTF8=1** for Windows console emoji support

### Android Permissions

Only `camera`, `photo_library` and `location` are requested. Microphone recording was
removed and background location is never used, so the build also passes
`--android-permissions ...=false` for `RECORD_AUDIO` (declared by the camera plugin) and
`ACCESS_BACKGROUND_LOCATION` (added by flet's `location` group) to strip both from the
merged manifest. Check a build with `aapt2 dump badging` before shipping.

---

**Status**: COMPLETE WORKING APPLICATION
**Version**: 1.24.1
