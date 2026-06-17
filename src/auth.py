"""Boss 直聘登录模块 — 扫码登录 + session 持久化 + 有效性校验"""

import time
from pathlib import Path

from loguru import logger
from playwright.sync_api import BrowserContext, Page

from src.browser import save_storage_state

# Boss 直聘的关键 URL
LOGIN_URL = "https://www.zhipin.com/web/user/?ka=header-login"
CHAT_PAGE_URL = "https://www.zhipin.com/web/geek/chat"
PROTECTED_URL = "https://www.zhipin.com/web/geek/job"

# 登录成功的标志 cookie
AUTH_COOKIE_NAMES = ["zp_token", "wt2", "__zp_stoken__"]

# 超时设置
QR_SCAN_TIMEOUT = 180  # 扫码超时（秒）
POLL_INTERVAL = 2      # 轮询间隔（秒）


def is_authenticated(context: BrowserContext) -> bool:
    """
    检查当前 session 是否有效。
    通过访问一个需要登录的页面来判断。
    """
    try:
        page = context.new_page()
        page.goto(PROTECTED_URL, wait_until="domcontentloaded", timeout=15000)
        time.sleep(1)

        current_url = page.url

        # 如果被重定向到登录页，说明 session 失效
        if "/web/user/" in current_url or "/user.md" in current_url:
            page.close()
            logger.info("Session 已过期，需要重新登录")
            return False

        # 检查关键 cookie
        cookies = context.cookies()
        cookie_names = {c["name"] for c in cookies}
        has_auth = any(name in cookie_names for name in AUTH_COOKIE_NAMES)

        page.close()

        if has_auth:
            logger.info("Session 有效")
            return True
        else:
            logger.info("未检测到登录 cookie")
            return False

    except Exception as e:
        logger.warning(f"Session 校验异常: {e}")
        return False


def qr_login(context: BrowserContext) -> bool:
    """
    打开 Boss 直聘登录页，提示用户扫码。

    流程：
    1. 打开登录页
    2. 等待用户用 Boss 直聘 App 扫码
    3. 检测登录成功（轮询 URL 变化 / cookie 出现）
    4. 保存 session 到文件

    Returns:
        True=登录成功, False=超时/失败
    """
    page: Page = context.new_page()

    try:
        logger.info("正在打开登录页...")
        page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=30000)
        time.sleep(2)

        # Boss 直聘默认展示微信扫码，需要切到 App 扫码
        # 尝试点击 "App 扫码登录" 标签
        try:
            app_tab = page.locator('text="App扫码登录"').first
            if app_tab.is_visible(timeout=3000):
                app_tab.click()
                logger.info("已切换到 App 扫码登录")
        except Exception:
            # 可能已经在 App 扫码页，或页面结构不同
            logger.debug("无需切换登录方式（可能已在 App 扫码页）")

        print("\n" + "=" * 50)
        print("📱 请打开 Boss 直聘 App，扫描屏幕上的二维码")
        print(f"   等待时间：{QR_SCAN_TIMEOUT} 秒")
        print("=" * 50 + "\n")

        # 轮询检测登录状态
        start_time = time.time()
        while time.time() - start_time < QR_SCAN_TIMEOUT:
            time.sleep(POLL_INTERVAL)

            # 方法1：检查 URL 是否已跳离登录页
            current_url = page.url
            if "/web/user/" not in current_url and "/user.md" not in current_url:
                logger.info("检测到页面跳转，登录可能成功")

                # 再等一小会确保 cookie 写入
                time.sleep(2)

                # 方法2：验证 cookie
                cookies = context.cookies()
                cookie_names = {c["name"] for c in cookies}
                if any(name in cookie_names for name in AUTH_COOKIE_NAMES):
                    elapsed = time.time() - start_time
                    logger.info(f"✅ 登录成功！耗时 {elapsed:.0f}s")
                    save_storage_state(context)
                    page.close()
                    return True

            # 检查页面标题/文案变化
            try:
                title = page.title()
                if "聊天" in title or "消息" in title:
                    logger.info("检测到登录成功标识")
                    time.sleep(1)
                    save_storage_state(context)
                    page.close()
                    return True
            except Exception:
                pass

        # 超时
        logger.error(f"扫码超时（{QR_SCAN_TIMEOUT}s），登录失败")
        page.close()
        return False

    except Exception as e:
        logger.error(f"登录流程异常: {e}")
        try:
            page.close()
        except Exception:
            pass
        return False


def ensure_auth(context: BrowserContext) -> bool:
    """
    确保当前 session 有效。无效则触发扫码登录。

    Returns:
        True=已认证, False=认证失败
    """
    # 先检查本地 session
    storage_path = Path("sessions/auth_state.json")
    if storage_path.exists():
        if is_authenticated(context):
            return True
        else:
            logger.warning("本地 session 已失效，删除并重新登录")
            storage_path.unlink(missing_ok=True)

    # 需要新登录
    logger.info("需要扫码登录")
    return qr_login(context)
