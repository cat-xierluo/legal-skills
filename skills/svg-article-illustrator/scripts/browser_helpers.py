"""Local headless browser for SVG measurement and rendering regressions."""
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def browser_available():
    """Launch and close Chromium once; a missing browser means NOT_VERIFIED."""
    try:
        with measurement_page():
            return True
    except RuntimeError:
        return False


@contextmanager
def measurement_page():
    """Use a fresh, offline headless page for one local measurement job."""
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError as exc:
        raise RuntimeError("缺少 Python Playwright，请在本机浏览器中另行复查") from exc

    try:
        with sync_playwright() as driver:
            engine = driver.chromium
            options = {"headless": True, "chromium_sandbox": True}
            if not Path(engine.executable_path).is_file():
                options["channel"] = "chrome"
            browser = engine.launch(**options)
            try:
                page = browser.new_page(viewport={"width": 920, "height": 1400})
                page.route("**/*", lambda route: route.abort())
                yield page, browser.version
            finally:
                browser.close()
    except Error as exc:
        raise RuntimeError(str(exc).splitlines()[0]) from exc
