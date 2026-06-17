"""拟人化行为模拟 — 随机延迟、平滑滚动、贝塞尔鼠标移动"""

import random
import time

from loguru import logger
from playwright.sync_api import Page


# ============================================================
# 延迟
# ============================================================

def random_delay(lo: float, hi: float, reason: str = "") -> None:
    """在 [lo, hi] 秒区间内均匀随机等待"""
    duration = random.uniform(lo, hi)
    if reason:
        logger.debug(f"{reason} — 等待 {duration:.1f}s")
    time.sleep(duration)


# ============================================================
# 页面滚动
# ============================================================

def human_scroll(page: Page, direction: str = "down", distance: int | None = None) -> None:
    """
    模拟人类滚动行为：分段滚动 + 中间停顿。

    Args:
        page: Playwright 页面对象
        direction: "down" 或 "up"
        distance: 滚动距离（像素），默认随机 300-800
    """
    if distance is None:
        distance = random.randint(300, 800)
    if direction == "up":
        distance = -distance

    # 分段滚动（模拟不匀速）
    steps = random.randint(2, 4)
    per_step = distance // steps

    for _ in range(steps):
        page.evaluate(f"window.scrollBy({{top: {per_step}, behavior: 'smooth'}})")
        time.sleep(random.uniform(0.1, 0.3))

    logger.debug(f"滚动: {direction} {abs(distance)}px ({steps}步)")


def scroll_page_naturally(page: Page, pause_range: tuple[float, float] = (0.5, 2.0)) -> None:
    """
    模拟浏览行为：向下滚动几次，中间停顿。
    用于触发懒加载内容。
    """
    scrolls = random.randint(2, 5)
    for i in range(scrolls):
        human_scroll(page, "down", random.randint(400, 900))
        random_delay(pause_range[0], pause_range[1], f"滚动停顿 {i+1}/{scrolls}")


# ============================================================
# 鼠标移动（贝塞尔曲线）
# ============================================================

def _bezier_curve(
    start: tuple[float, float],
    end: tuple[float, float],
    steps: int = 25,
) -> list[tuple[float, float]]:
    """生成二次贝塞尔曲线上的中间点"""
    # 随机控制点（制造弧线）
    cx = (start[0] + end[0]) / 2 + random.uniform(-100, 100)
    cy = (start[1] + end[1]) / 2 + random.uniform(-80, 80)

    points = []
    for i in range(steps + 1):
        t = i / steps
        x = (1 - t) ** 2 * start[0] + 2 * (1 - t) * t * cx + t ** 2 * end[0]
        y = (1 - t) ** 2 * start[1] + 2 * (1 - t) * t * cy + t ** 2 * end[1]
        points.append((x, y))
    return points


def human_mouse_move(page: Page, target_x: int, target_y: int) -> None:
    """
    用贝塞尔曲线轨迹将鼠标移动到目标坐标。
    比线性移动更接近人类操作。
    """
    # 获取当前鼠标位置（近似）
    try:
        pos = page.evaluate("() => ({x: window.mouseX || 0, y: window.mouseY || 0})")
        start_x, start_y = pos.get("x", 0), pos.get("y", 0)
    except Exception:
        start_x, start_y = 0, 0

    if start_x == 0 and start_y == 0:
        # 首次移动：从一个随机位置开始
        start_x = random.randint(100, 400)
        start_y = random.randint(100, 500)

    points = _bezier_curve((start_x, start_y), (target_x, target_y), steps=random.randint(20, 35))

    for px, py in points:
        page.mouse.move(px, py)
        time.sleep(random.uniform(0.005, 0.015))  # 每步微小延迟

    logger.debug(f"鼠标移动: ({start_x:.0f},{start_y:.0f}) → ({target_x},{target_y})")


# ============================================================
# 打字模拟
# ============================================================

def human_type(page: Page, selector: str, text: str, char_delay: tuple[float, float] = (0.05, 0.2)) -> None:
    """
    逐字符输入文本，模拟人类打字速度。

    Args:
        page: Playwright 页面
        selector: 目标输入框选择器
        text: 要输入的文本
        char_delay: 每字符延迟的 [min, max] 范围
    """
    element = page.locator(selector)
    element.click()
    element.fill("")  # 清空

    for char in text:
        element.type(char, delay=random.randint(
            int(char_delay[0] * 1000),
            int(char_delay[1] * 1000),
        ))
    logger.debug(f"输入完成: {len(text)} 字符")


# ============================================================
# 随机视口微调（指纹抖动）
# ============================================================

def random_viewport_jitter(page: Page) -> None:
    """轻微随机调整视口尺寸，增加指纹多样性"""
    w = random.randint(1430, 1450)
    h = random.randint(890, 910)
    page.set_viewport_size({"width": w, "height": h})
    logger.debug(f"视口微调: {w}x{h}")
