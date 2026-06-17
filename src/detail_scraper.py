"""阶段2：访问岗位详情页，提取完整 JD 描述和需求"""

import json
import time
from pathlib import Path
from typing import Any

from loguru import logger
from playwright.sync_api import BrowserContext, Page, TimeoutError as PlaywrightTimeout

from src.humanize import random_delay, human_scroll
from src.utils import BlockedError, is_blocked

DETAIL_URL_TEMPLATE = "https://www.zhipin.com/job_detail/{encryptJobId}.html"
PARTIAL_FILE = "data/_partial_details.json"


class DetailScraper:
    """逐个访问岗位详情页，提取描述和需求文本"""

    def __init__(self, context: BrowserContext, config: dict[str, Any]):
        self.context = context
        self.scraping_config = config.get("scraping", {})
        self.delay_config = config.get("delays", {})
        self.max_jobs = self.scraping_config.get("max_detail_jobs", 0)  # 0 = 不限制

    # ----- 断点续传支持 -----

    @staticmethod
    def _load_partial() -> list[dict]:
        """加载已保存的进度"""
        path = Path(PARTIAL_FILE)
        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                logger.info(f"已加载断点数据: {len(data)} 条")
                return data
            except (json.JSONDecodeError, IOError) as e:
                logger.warning(f"断点文件损坏，忽略: {e}")
        return []

    @staticmethod
    def _save_partial(data: list[dict]) -> None:
        """保存当前进度到临时文件"""
        path = Path(PARTIAL_FILE)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    # ----- 主流程 -----

    def scrape_all(self, basic_jobs: list[dict]) -> list[dict[str, Any]]:
        """
        批量抓取所有岗位的详情。

        Args:
            basic_jobs: searcher 返回的岗位基础信息列表

        Returns:
            带有 description 和 requirements 字段的完整岗位列表
        """
        if not basic_jobs:
            logger.warning("无岗位数据，跳过详情抓取")
            return []

        # 限制数量
        target_jobs = basic_jobs[:self.max_jobs] if self.max_jobs > 0 else basic_jobs
        total = len(target_jobs)

        logger.info(f"开始抓取 {total} 个岗位的详情页...")

        # 尝试加载已保存的进度（断点续传）
        completed = self._load_partial()
        completed_ids = {j.get("encryptJobId") or j.get("jobId") for j in completed}

        page = self.context.new_page()
        enriched: list[dict] = list(completed)

        try:
            for i, job in enumerate(target_jobs):
                job_id = job.get("encryptJobId") or job.get("jobId")

                # 跳过已抓取的
                if job_id in completed_ids:
                    continue

                logger.info(f"[{i+1}/{total}] {job.get('jobName', '?')} @ {job.get('brandName', '?')}")

                detail = self._scrape_one(page, job)
                if detail:
                    enriched.append(detail)
                    self._save_partial(enriched)

                # 详情页间隔
                if i < total - 1:
                    random_delay(
                        *self.delay_config.get("between_jobs", (1.5, 4.0)),
                        reason=f"岗位间隔 {i+1}/{total}",
                    )

        finally:
            page.close()

        # 清理临时文件
        Path(PARTIAL_FILE).unlink(missing_ok=True)

        logger.info(f"详情抓取完成: {len(enriched)}/{total} 个成功")
        return enriched

    def _scrape_one(self, page: Page, basic: dict) -> dict | None:
        """
        抓取单个岗位详情页。

        Returns:
            合并了 basic 信息 + description + requirements 的 dict，失败返回 None
        """
        encrypt_id = basic.get("encryptJobId")
        if not encrypt_id:
            logger.warning(f"缺少 encryptJobId，跳过: {basic.get('jobName', '?')}")
            return basic  # 返回原始数据，至少保留搜索 API 信息

        url = DETAIL_URL_TEMPLATE.format(encryptJobId=encrypt_id)

        try:
            # 访问详情页
            page.goto(url, wait_until="domcontentloaded", timeout=20000)
            time.sleep(1.5)

            # 反爬检测
            if is_blocked(page.url, page.title()):
                raise BlockedError(f"详情阶段被封锁: {page.url}")

            # 模拟滚动以触发内容加载
            human_scroll(page, "down", 400)
            time.sleep(0.5)

            # 提取字段
            detail_data = self._extract_detail(page, basic)

            # 合并数据
            result = {**basic, **detail_data}
            return result

        except PlaywrightTimeout:
            logger.warning(f"详情页加载超时: {encrypt_id}")
            return basic
        except Exception as e:
            logger.error(f"详情页抓取异常: {encrypt_id} — {e}")
            return basic

    def _extract_detail(self, page: Page, basic: dict) -> dict[str, Any]:
        """
        从详情页 DOM 提取岗位描述和需求。

        Boss 直聘的详情页结构（2025/2026）：
        - 岗位描述通常在 .job-sec-text 或 .job-detail 中
        - 描述和需求通常在同一块文本中，用"岗位要求"/"任职要求"等分隔
        """
        result: dict[str, Any] = {}

        # 尝试多种选择器提取详情文本
        selectors = [
            ".job-sec-text",
            ".job-detail .text",
            ".detail-content .text",
            ".job-detail-text",
            '[class*="job-detail"]',
            '[class*="job-sec"]',
        ]

        full_text = ""
        for selector in selectors:
            try:
                elements = page.locator(selector).all()
                for el in elements:
                    if el.is_visible():
                        text = el.inner_text().strip()
                        if len(text) > len(full_text):
                            full_text = text
            except Exception:
                continue

        if full_text:
            result["description"], result["requirements"] = self._split_jd(full_text)
        else:
            result["description"] = ""
            result["requirements"] = ""

        # 提取公司简介（可选）
        try:
            company_intro = page.locator(".company-info .intro").first
            if company_intro.is_visible(timeout=2000):
                result["company_intro"] = company_intro.inner_text().strip()
        except Exception:
            result["company_intro"] = ""

        # 提取工作地址
        try:
            location = page.locator(".location-address").first
            if location.is_visible(timeout=2000):
                result["location_address"] = location.inner_text().strip()
        except Exception:
            result["location_address"] = basic.get("cityName", "")

        # 生成详情页链接
        encrypt_id = basic.get("encryptJobId", "")
        result["detail_url"] = DETAIL_URL_TEMPLATE.format(encryptJobId=encrypt_id) if encrypt_id else ""

        return result

    @staticmethod
    def _split_jd(text: str) -> tuple[str, str]:
        """
        将合并的 JD 文本拆分为「岗位描述」和「岗位需求」两部分。

        分隔关键词优先级：
        "任职要求" > "岗位要求" > "职位要求" > "工作要求" > "任职资格"
        """
        separators = [
            "任职要求",
            "岗位要求",
            "职位要求",
            "工作要求",
            "任职资格",
            "胜任要求",
            "能力要求",
            "技术要求",
        ]

        for sep in separators:
            idx = text.find(sep)
            if idx > 0:
                desc = text[:idx].strip()
                req = text[idx:].strip()
                return desc, req

        # 没找到分隔符，整段作为描述
        return text, ""


def scrape_details(
    context: BrowserContext,
    config: dict[str, Any],
    basic_jobs: list[dict],
) -> list[dict[str, Any]]:
    """便捷入口：批量抓取详情"""
    scraper = DetailScraper(context, config)
    return scraper.scrape_all(basic_jobs)
