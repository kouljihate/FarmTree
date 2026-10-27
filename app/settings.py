import json
import logging
import os
import tempfile

logger = logging.getLogger("farmtree")

SETTINGS_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "settings.json")
LANGUAGES = ("en", "fr")
DEFAULTS = {"secondary_lang": "en"}


def load_settings() -> dict:
    data = dict(DEFAULTS)
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            stored = json.load(f)
        if isinstance(stored, dict):
            data.update(stored)
    except FileNotFoundError:
        pass
    except Exception as ex:
        logger.warning("Failed to load local settings: %s", ex)
    if data.get("secondary_lang") not in LANGUAGES:
        data["secondary_lang"] = DEFAULTS["secondary_lang"]
    return data


def save_settings(settings: dict) -> bool:
    folder = os.path.dirname(SETTINGS_PATH)
    try:
        os.makedirs(folder, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=folder, prefix=".settings_", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=4, ensure_ascii=False)
        os.replace(tmp_path, SETTINGS_PATH)
        return True
    except Exception as ex:
        logger.warning("Failed to save local settings: %s", ex)
        try:
            if "tmp_path" in locals() and os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        return False


def get_secondary_lang() -> str:
    return load_settings()["secondary_lang"]


def set_secondary_lang(lang: str) -> bool:
    if lang not in LANGUAGES:
        return False
    settings = load_settings()
    settings["secondary_lang"] = lang
    return save_settings(settings)
