"""Detect a usable local browser for opt-in rendering regressions."""
from contextlib import suppress
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def browser_available():
    """Launch and close Chromium once; a missing browser means NOT_VERIFIED."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return False
    try:
        with sync_playwright() as driver:
            engine = driver.chromium
            options = {"headless": True, "chromium_sandbox": True}
            if not Path(engine.executable_path).is_file():
                options["channel"] = "chrome"
            browser = engine.launch(**options)
            with suppress(Exception):
                browser.close()
        return True
    except Exception:
        return False
