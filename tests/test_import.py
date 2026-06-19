import os
import re

import pytest
from playwright.sync_api import Page, expect

from tests.conftest import (
    BASE_URL,
    FIXTURE_BASELINE,
    FIXTURE_BAD_FORMAT,
    FIXTURE_VALID_SKIPS,
)


def _reset_to_baseline(page: Page):
    page.goto(BASE_URL)
    page.locator("#csv-file").set_input_files(FIXTURE_BASELINE)
    page.locator("#btn-upload").click()
    page.wait_for_function(
        r"""() => {
            const report = document.getElementById('import-report');
            if (!report) return false;
            if (!/总行数.*?\d+/.test(report.innerText)) return false;
            const opts = document.querySelectorAll('#dock-select option');
            return opts.length >= 1 && [...opts].some(o => o.value === 'INIT-01');
        }""",
        timeout=15000,
    )
    page.wait_for_timeout(500)


def _upload_csv(page: Page, filepath: str, wait_for_report: bool = True):
    page.goto(BASE_URL)
    page.locator("#csv-file").set_input_files(filepath)
    page.locator("#btn-upload").click()
    if wait_for_report:
        page.wait_for_function(
            r"""() => {
                const report = document.getElementById('import-report');
                if (!report) return false;
                const txt = report.innerText;
                if (/导入失败/.test(txt)) return true;
                return /总行数.*?\d+/.test(txt);
            }""",
            timeout=15000,
        )
        page.wait_for_timeout(400)


def _report_text(page: Page) -> str:
    return page.locator("#import-report").inner_text()


class TestImportSuccessReport:
    @pytest.fixture(autouse=True)
    def _setup(self, page: Page):
        _reset_to_baseline(page)
        yield

    def test_report_shows_total_valid_skipped_and_two_breakdown_categories(self, page: Page):
        _upload_csv(page, FIXTURE_VALID_SKIPS)

        report = page.locator("#import-report")
        expect(report).to_be_visible(timeout=10000)
        expect(report).not_to_have_class(re.compile(r"error"))

        text = _report_text(page)
        assert "总行数" in text, f"缺少'总行数'，实际：{text}"
        assert "有效行" in text, f"缺少'有效行'，实际：{text}"
        assert "跳过行总计" in text, f"缺少'跳过行总计'，实际：{text}"
        assert "缺 timestamp/dock_id" in text, f"缺少'缺 timestamp/dock_id'，实际：{text}"
        assert "时间格式非法" in text, f"缺少'时间格式非法'，实际：{text}"

    def test_report_exact_skip_breakdown_numbers(self, page: Page):
        _upload_csv(page, FIXTURE_VALID_SKIPS)

        page.wait_for_function(
            r"""() => /总行数.*?\d+/.test(
                document.getElementById('import-report').innerText
            )""",
            timeout=10000,
        )
        text = _report_text(page)

        def _grab(label: str) -> int:
            m = re.search(rf"{re.escape(label)}[：:]\s*(\d+)", text)
            assert m, f"未在报告中找到 '{label}'，实际文本：{text}"
            return int(m.group(1))

        assert _grab("总行数") == 20
        assert _grab("有效行") == 16
        assert _grab("跳过行总计") == 4
        assert _grab("缺 timestamp/dock_id") == 2
        assert _grab("时间格式非法") == 2


class TestImportFailureUI:
    @pytest.fixture(autouse=True)
    def _setup(self, page: Page):
        _reset_to_baseline(page)
        yield

    def test_failure_shows_red_error_box_and_button_recovers_enabled_label(self, page: Page):
        page.goto(BASE_URL)
        btn = page.locator("#btn-upload")

        page.locator("#csv-file").set_input_files(FIXTURE_BAD_FORMAT)
        btn.click()

        report = page.locator("#import-report")
        expect(report).to_be_visible(timeout=10000)
        expect(report).to_have_class(re.compile(r"error"))

        error_text = report.inner_text()
        assert "导入失败" in error_text
        assert len(error_text.strip()) > 5, f"错误信息过短：{error_text!r}"

        expect(btn).to_be_enabled()
        expect(btn).to_have_text("导入 CSV")


class TestImportSyncsDockSelectAndHeatmap:
    @pytest.fixture(autouse=True)
    def _setup(self, page: Page):
        _reset_to_baseline(page)
        yield

    def test_new_docks_appear_in_dropdown_and_heatmap_refreshes(self, page: Page):
        page.wait_for_function(
            """() => {
                const chart = window.chart;
                if (!chart) return false;
                const opt = chart.getOption();
                return opt.series && opt.series[0] && Array.isArray(opt.series[0].data);
            }""",
            timeout=10000,
        )
        baseline_docks = page.evaluate(
            """() => [...document.querySelectorAll('#dock-select option')].map(o => o.value).join(',')"""
        )
        baseline_heatmap = page.evaluate(
            """() => {
                const chart = window.chart;
                if (!chart) return '';
                const opt = chart.getOption();
                return (opt.series && opt.series[0] && (opt.series[0].data || []).map(d=>d.join(',')).join('|')) || '';
            }"""
        )

        _upload_csv(page, FIXTURE_VALID_SKIPS)

        page.wait_for_function(
            f"""() => {{
                const docks = [...document.querySelectorAll('#dock-select option')].map(o => o.value).join(',');
                return docks !== {baseline_docks!r} && docks.includes('E2E-01') && docks.includes('E2E-02');
            }}""",
            timeout=15000,
        )
        dock_select = page.locator("#dock-select")
        options = dock_select.locator("option")
        values = [options.nth(i).get_attribute("value") for i in range(options.count())]
        assert "E2E-01" in values
        assert "E2E-02" in values
        assert "INIT-01" not in values
        assert "INIT-02" not in values

        page.wait_for_function(
            f"""() => {{
                const chart = window.chart;
                if (!chart) return false;
                const opt = chart.getOption();
                const now = (opt.series && opt.series[0] && (opt.series[0].data || []).map(d=>d.join(',')).join('|')) || '';
                return now !== {baseline_heatmap!r} && now.length > 0;
            }}""",
            timeout=15000,
        )
        heatmap_has_data = page.evaluate(
            """() => {
                const chart = window.chart;
                const opt = chart.getOption();
                const data = opt.series[0].data || [];
                return data.some(d => d[2] > 0);
            }"""
        )
        assert heatmap_has_data, "热力图未包含有色（非零）数据点"
