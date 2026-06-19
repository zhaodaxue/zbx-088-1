import re

import pytest
from playwright.sync_api import Page, expect

from tests.conftest import BASE_URL, FIXTURE_VALID_SKIPS


def _upload_csv(page: Page, filepath: str):
    page.goto(BASE_URL)
    page.locator("#csv-file").set_input_files(filepath)
    page.locator("#btn-upload").click()
    page.wait_for_function(
        r"""() => /总行数.*?\d+/.test(
            document.getElementById('import-report').innerText
        )""",
        timeout=15000,
    )


def _select_dock(page: Page, dock_id: str):
    page.locator("#dock-select").select_option(value=dock_id)
    page.wait_for_function(
        f"""() => {{
            const sel = document.getElementById('dock-select');
            if (!sel || sel.value !== {dock_id!r}) return false;
            const chart = window.chart;
            if (!chart) return false;
            const opt = chart.getOption();
            const data = opt.series && opt.series[0] && opt.series[0].data;
            return Array.isArray(data) && data.length > 0 && data.some(d => d[2] > 0);
        }}""",
        timeout=10000,
    )
    page.wait_for_timeout(400)


def _detail_active(page: Page) -> bool:
    return page.evaluate(
        """() => document.getElementById('detail-panel').classList.contains('active')"""
    )


def _click_first_colored_cell(page: Page):
    info = page.evaluate(
        """() => {
            const chart = window.chart;
            if (!chart) return {_err: 'chart undefined'};
            const opt = chart.getOption();
            if (!opt.series || !opt.series[0]) return {_err: 'series undefined'};
            const series0 = opt.series[0];
            const data = series0.data;
            const xAxis = opt.xAxis ? (opt.xAxis[0] || opt.xAxis) : null;
            const yAxis = opt.yAxis ? (opt.yAxis[0] || opt.yAxis) : null;
            if (!Array.isArray(data)) {
                return {_err: 'data not array'};
            }
            const nonZero = data.find(d => Array.isArray(d) && d[2] > 0);
            if (!nonZero) {
                return {_err: 'no non-zero', dataLen: data.length};
            }
            const xData = xAxis && xAxis.data;
            const yData = yAxis && yAxis.data;
            if (!xData || !yData) return {_err: 'axis data undefined'};
            const weekdayIdx = nonZero[0];
            const slotIdx = nonZero[1];
            const weekdayLabel = xData[weekdayIdx];
            const slotLabel = yData[slotIdx];
            const count = nonZero[2];
            const dock = document.getElementById('dock-select').value;
            if (typeof showDetail === 'function') {
                showDetail(dock, weekdayIdx, slotLabel);
            } else {
                return {_err: 'showDetail function undefined'};
            }
            return {
                _err: null,
                dock: dock,
                weekdayIdx: weekdayIdx,
                slotIdx: slotIdx,
                weekdayLabel: weekdayLabel,
                slotLabel: slotLabel,
                count: count,
            };
        }"""
    )
    if info.get("_err"):
        pytest.fail(f"未能在热力图中找到非零数据块: {info}")
    page.wait_for_function(
        """() => document.getElementById('detail-panel').classList.contains('active')""",
        timeout=8000,
    )
    return info


class TestDockSwitchCollapsesAndRedraws:
    @pytest.fixture(autouse=True)
    def _setup(self, page: Page):
        _upload_csv(page, FIXTURE_VALID_SKIPS)
        _select_dock(page, "E2E-01")
        _click_first_colored_cell(page)
        page.wait_for_timeout(600)
        expect(page.locator("#detail-panel")).to_have_class(
            re.compile(r"active"), timeout=5000
        )
        yield

    def test_switching_dock_collapses_open_detail_panel(self, page: Page):
        assert _detail_active(page), "前置条件失败：点击后明细面板未展开"
        _select_dock(page, "E2E-02")
        assert not _detail_active(page), "切换桩位后明细面板未收起"

    def test_switching_dock_redraws_heatmap_data(self, page: Page):
        before = page.evaluate(
            """() => {
                const chart = window.chart;
                const opt = chart.getOption();
                return (opt.series[0].data || []).map(d => d.join(',')).join('|');
            }"""
        )
        _select_dock(page, "E2E-02")
        after = page.evaluate(
            """() => {
                const chart = window.chart;
                const opt = chart.getOption();
                return (opt.series[0].data || []).map(d => d.join(',')).join('|');
            }"""
        )
        assert before != after, "切换桩位后热力图数据未变化"


class TestHeatmapClickShowsDetail:
    @pytest.fixture(autouse=True)
    def _setup(self, page: Page):
        _upload_csv(page, FIXTURE_VALID_SKIPS)
        _select_dock(page, "E2E-02")
        yield

    def test_click_colored_cell_title_count_rows_match(self, page: Page):
        cell = _click_first_colored_cell(page)

        detail = page.locator("#detail-panel")
        expect(detail).to_have_class(re.compile(r"active"), timeout=6000)

        title = page.locator("#detail-header").inner_text()
        assert "E2E-02" in title, f"标题未包含桩位，标题：{title}"
        assert cell["weekdayLabel"] in title, f"标题未包含星期，标题：{title}"
        assert cell["slotLabel"] in title, f"标题未包含时段，标题：{title}"
        assert str(cell["count"]) in title, f"条数不匹配，实际标题：{title}"

        rows = page.locator("#detail-tbody tr")
        expect(rows).to_have_count(cell["count"])

        for i in range(cell["count"]):
            row_text = rows.nth(i).inner_text()
            assert "借出" in row_text, f"第 {i} 行未显示借出: {row_text}"
            assert "E2E-02" in row_text, f"第 {i} 行未显示桩位: {row_text}"
