"""Playwright 浏览器启动器 — stealth 配置 + 反检测注入"""

import json
from pathlib import Path
from typing import Any

from loguru import logger
from playwright.sync_api import BrowserContext, Playwright, sync_playwright


# 反检测 JavaScript 注入脚本
ANTI_DETECTION_SCRIPT = """
// 1. 覆盖 navigator.webdriver
Object.defineProperty(navigator, 'webdriver', { get: () => undefined });

// 2. 伪造 chrome.runtime
window.chrome = {
    runtime: {},
    loadTimes: function() {},
    csi: function() {},
    app: {}
};

// 3. 伪造 plugins 数量（真实 Chrome 有多个插件）
Object.defineProperty(navigator, 'plugins', {
    get: () => [1, 2, 3, 4, 5]
});

// 4. 伪造 languages
Object.defineProperty(navigator, 'languages', {
    get: () => ['zh-CN', 'zh', 'en']
});

// 5. 覆盖 permissions
const originalQuery = window.navigator.permissions.query;
window.navigator.permissions.query = (parameters) => (
    parameters.name === 'notifications' ?
        Promise.resolve({ state: Notification.permission }) :
        originalQuery(parameters)
);

// 6. 伪造 hardwareConcurrency（常见值）
Object.defineProperty(navigator, 'hardwareConcurrency', {
    get: () => 8
});
"""


def create_context(
    playwright: Playwright,
    storage_state_path: str = "sessions/auth_state.json",
    headless: bool = False,
    viewport: dict[str, int] | None = None,
    locale: str = "zh-CN",
    timezone_id: str = "Asia/Shanghai",
    slow_mo: int = 150,
) -> BrowserContext:
    """
    创建配置完整的 Playwright BrowserContext。

    关键反检测配置：
    - 有头模式（非 headless）
    - 持久化 storage_state（保留登录态）
    - 大陆桌面分辨率 + 中文 locale
    - stealth.js + 自定义 init_script 双重注入
    """
    if viewport is None:
        viewport = {"width": 1440, "height": 900}

    # 确保 sessions 目录存在
    storage_path = Path(storage_state_path)
    storage_path.parent.mkdir(parents=True, exist_ok=True)

    # 加载已有登录态
    storage_state = None
    if storage_path.exists():
        try:
            with open(storage_path, "r", encoding="utf-8") as f:
                storage_state = json.load(f)
            logger.info(f"已加载登录态: {storage_path}")
        except (json.JSONDecodeError, KeyError) as e:
            logger.warning(f"登录态文件损坏，将重新登录: {e}")

    # 启动浏览器
    browser = playwright.chromium.launch(
        headless=headless,
        slow_mo=slow_mo,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
            "--disable-infobars",
            "--disable-dev-shm-usage",
        ],
    )

    # 创建上下文
    context = browser.new_context(
        viewport=viewport,
        locale=locale,
        timezone_id=timezone_id,
        storage_state=storage_state,
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
    )

    # 对每个新页面注入反检测脚本
    context.on("page", lambda page: _on_page_open(page))

    logger.info("浏览器上下文已创建 (headless=%s, viewport=%dx%d)",
                headless, viewport["width"], viewport["height"])
    return context


def _on_page_open(page) -> None:
    """新页面打开时的回调：注入反检测脚本 + 应用 stealth"""
    page.add_init_script(ANTI_DETECTION_SCRIPT)

    # tf-playwright-stealth 需要在页面加载后应用
    def _apply_stealth():
        try:
            from playwright_stealth import stealth_sync
            stealth_sync(page)
        except Exception as e:
            logger.debug(f"stealth_sync 应用失败（非致命）: {e}")

    page.on("load", lambda: _apply_stealth())


def save_storage_state(context: BrowserContext, path: str = "sessions/auth_state.json") -> None:
    """保存浏览器上下文状态（cookies, localStorage）到文件"""
    storage_path = Path(path)
    storage_path.parent.mkdir(parents=True, exist_ok=True)

    state = context.storage_state()
    with open(storage_path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    logger.info(f"登录态已保存: {storage_path}")


def launch_browser(config: dict[str, Any]) -> BrowserContext:
    """便捷入口：从配置字典创建浏览器上下文"""
    scraping = config.get("scraping", {})
    viewport = scraping.get("viewport", {"width": 1440, "height": 900})

    pw = sync_playwright().start()
    context = create_context(
        playwright=pw,
        storage_state_path="sessions/auth_state.json",
        headless=scraping.get("headless", False),
        viewport=viewport,
        locale=scraping.get("locale", "zh-CN"),
        timezone_id=scraping.get("timezone_id", "Asia/Shanghai"),
        slow_mo=scraping.get("slow_mo", 150),
    )
    return context
