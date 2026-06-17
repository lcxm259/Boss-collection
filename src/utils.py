"""日志配置、重试装饰器、路径工具"""

import sys
import time
from pathlib import Path
from typing import Any

import yaml
from loguru import logger
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type


# ============================================================
# 日志配置
# ============================================================

def setup_logging(log_dir: str = "logs") -> None:
    """配置 loguru：控制台 + 按天轮转的日志文件"""
    logger.remove()  # 移除默认 handler

    # 控制台输出
    logger.add(
        sys.stderr,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
        level="INFO",
        colorize=True,
    )

    # 文件输出（按天轮转，保留7天）
    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)
    logger.add(
        log_path / "scraper_{time:YYYY-MM-DD}.log",
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} | {message}",
        level="DEBUG",
        rotation="00:00",
        retention="7 days",
        encoding="utf-8",
    )


# ============================================================
# 配置加载
# ============================================================

def load_config(config_path: str = "config/config.yaml") -> dict[str, Any]:
    """从 YAML 文件加载配置"""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"配置文件不存在: {path.absolute()}")

    with open(path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)

    logger.info(f"已加载配置: {path}")
    return config


# ============================================================
# 路径工具
# ============================================================

def get_project_root() -> Path:
    """返回项目根目录（boss-scraper/）"""
    return Path(__file__).resolve().parent.parent


def ensure_dirs() -> None:
    """确保所有必要目录存在"""
    root = get_project_root()
    for d in ["data", "sessions", "logs"]:
        (root / d).mkdir(parents=True, exist_ok=True)


# ============================================================
# 城市代码映射
# ============================================================

CITY_CODE_MAP: dict[str, str] = {
    # 一线城市
    "北京": "101010100",
    "上海": "101020100",
    "广州": "101280100",
    "深圳": "101280600",
    # 新一线城市
    "杭州": "101210100",
    "成都": "101270100",
    "武汉": "101200100",
    "南京": "101190100",
    "西安": "101110100",
    "重庆": "101040100",
    "天津": "101030100",
    "苏州": "101190400",
    "长沙": "101250100",
    "郑州": "101180100",
    "东莞": "101280500",
    "青岛": "101120200",
    "沈阳": "101070100",
    "宁波": "101210400",
    "昆明": "101290100",
    # 二线城市
    "厦门": "101230200",
    "福州": "101230100",
    "合肥": "101220100",
    "无锡": "101190200",
    "济南": "101120100",
    "大连": "101070200",
    "佛山": "101280800",
    "珠海": "101280700",
    "贵阳": "101260100",
    "南昌": "101240100",
    "南宁": "101300100",
    "海口": "101310100",
    "石家庄": "101090100",
    "哈尔滨": "101050100",
    "太原": "101100100",
    "兰州": "101160100",
    "乌鲁木齐": "101130100",
    "呼和浩特": "101080100",
    "银川": "101170100",
    "西宁": "101150100",
    "拉萨": "101140100",
}


def resolve_city_code(city_name: str) -> str:
    """
    将城市名称解析为 Boss 直聘的城市代码。
    支持模糊匹配：如输入"北京海淀"→"101010100"。

    Args:
        city_name: 城市名称，如 "北京"、"上海"

    Returns:
        城市代码，如 "101010100"。找不到则返回原字符串。
    """
    if not city_name:
        return ""

    # 精确匹配
    if city_name in CITY_CODE_MAP:
        return CITY_CODE_MAP[city_name]

    # 模糊匹配：输入中包含城市名
    for name, code in CITY_CODE_MAP.items():
        if name in city_name or city_name in name:
            return code

    logger.warning(f"未找到城市代码: {city_name}，将直接使用原始值")
    return city_name


def list_cities() -> str:
    """列出所有支持的城市名称"""
    return "、".join(CITY_CODE_MAP.keys())


# ============================================================
# 反爬封锁检测
# ============================================================

BLOCKED_URL_PATTERNS = [
    "/web/common/security/",
    "/verify",
    "/captcha",
    "/security/check",
]


def is_blocked(page_url: str, page_title: str = "") -> bool:
    """
    检测当前页面是否为反爬封锁页面。

    Args:
        page_url: 当前页面 URL
        page_title: 当前页面标题

    Returns:
        True=被封锁, False=正常
    """
    url_lower = page_url.lower()

    # URL 匹配
    for pattern in BLOCKED_URL_PATTERNS:
        if pattern in url_lower:
            logger.warning(f"检测到封锁页面: {page_url}")
            return True

    # 标题匹配
    title_lower = page_title.lower()
    blocked_keywords = ["验证", "verify", "captcha", "security", "滑块", "拼图"]
    for kw in blocked_keywords:
        if kw in title_lower:
            logger.warning(f"检测到验证页面: title='{page_title}'")
            return True

    return False


class BlockedError(Exception):
    """反爬封锁异常 — 触发时不应重试，应立即保存进度并退出"""
    pass


# ============================================================
# 网络重试装饰器
# ============================================================

def make_retry_decorator(max_attempts: int = 3, backoff_base: int = 5):
    """创建一个 tenacity 重试装饰器，用于网络相关操作"""
    return retry(
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=1, min=backoff_base, max=backoff_base * 25),
        retry=retry_if_exception_type((TimeoutError, ConnectionError, OSError)),
        before_sleep=lambda retry_state: logger.warning(
            f"重试 {retry_state.attempt_number}/{max_attempts}，"
            f"原因: {retry_state.outcome.exception() if retry_state.outcome else 'unknown'}"
        ),
    )
