import os

import pytest

BASE_URL = os.environ.get("TEST_BASE_URL", "http://127.0.0.1:5000")

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES_DIR = os.path.join(PROJECT_ROOT, "tests", "fixtures")

FIXTURE_BASELINE = os.path.join(FIXTURES_DIR, "baseline.csv")
FIXTURE_VALID_SKIPS = os.path.join(FIXTURES_DIR, "valid_with_skips.csv")
FIXTURE_BAD_FORMAT = os.path.join(FIXTURES_DIR, "bad_format.txt")

OUTPUT_DIR = os.path.join(PROJECT_ROOT, "tests", "output")
SCREENSHOT_DIR = os.path.join(OUTPUT_DIR, "screenshots")
TRACE_DIR = os.path.join(OUTPUT_DIR, "traces")

for d in (OUTPUT_DIR, SCREENSHOT_DIR, TRACE_DIR):
    os.makedirs(d, exist_ok=True)


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    return {**browser_context_args, "viewport": {"width": 1440, "height": 900}}


@pytest.fixture
def app_base_url():
    return BASE_URL


@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when == "call" and report.failed:
        page = item.funcargs.get("page") or item.funcargs.get("_module_page")
        if page is not None:
            try:
                safe_name = item.name.replace("/", "_").replace("\\", "_")
                page.screenshot(
                    path=os.path.join(SCREENSHOT_DIR, f"fail_{safe_name}.png"),
                    full_page=True,
                )
            except Exception:
                pass
