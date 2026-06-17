"""阶段1：拦截搜索 API，批量获取岗位列表"""

import json
import time
from typing import Any
from urllib.parse import urlencode

from loguru import logger
from playwright.sync_api import BrowserContext, Page, Response

from src.humanize import random_delay, scroll_page_naturally
from src.utils import BlockedError, is_blocked

# Boss 直聘搜索 API 端点特征
SEARCH_API_PATTERN = "joblist.json"
SEARCH_PAGE_URL = "https://www.zhipin.com/web/geek/job"


class JobSearcher:
    """通过拦截搜索 API 获取岗位基础信息列表"""

    def __init__(self, context: BrowserContext, config: dict[str, Any]):
        self.context = context
        self.search_config = config.get("search", {})
        self.scraping_config = config.get("scraping", {})
        self.delay_config = config.get("delays", {})
        self.max_pages = self.scraping_config.get("max_pages", 10)
        self.intercepted_data: list[dict] = []
        self._current_page = 0

    def search(self) -> list[dict[str, Any]]:
        """
        执行搜索并返回去重后的岗位列表。

        Returns:
            [{jobId, jobName, salaryDesc, brandName, cityName,
              jobExperience, jobDegree, skills, encryptJobId, ...}, ...]
        """
        query = self.search_config.get("query", "")
        city_code = self.search_config.get("city_code", "")

        if not query:
            logger.error("搜索关键词不能为空")
            return []

        # 构造搜索 URL
        params = {"query": query}
        if city_code:
            params["city"] = city_code

        # 可选筛选条件
        for key in ["experience", "degree", "scale", "stage"]:
            val = self.search_config.get(key, "")
            if val:
                params[key] = val

        search_url = f"{SEARCH_PAGE_URL}?{urlencode(params)}"
        logger.info(f"搜索 URL: {search_url}")

        page = self.context.new_page()
        all_jobs: dict[int, dict] = {}  # 用 jobId 去重

        try:
            # 导航到搜索结果页
            page.goto(search_url, wait_until="domcontentloaded", timeout=30000)
            time.sleep(2)

            # 反爬检测
            if is_blocked(page.url, page.title()):
                raise BlockedError(f"搜索阶段被封锁: {page.url}")

            # 模拟人类浏览
            scroll_page_naturally(page, self.delay_config.get("scroll", (0.5, 2.0)))

            # 分页抓取
            for page_num in range(1, self.max_pages + 1):
                self._current_page = page_num
                logger.info(f"--- 抓取第 {page_num}/{self.max_pages} 页 ---")

                # 拦截当前页的 API 响应
                jobs = self._intercept_current_page(page, page_num)
                if not jobs:
                    logger.info("API 返回空数据，搜索结束")
                    break

                # 去重并入队
                new_count = 0
                for job in jobs:
                    job_id = job.get("jobId") or job.get("encryptJobId")
                    if job_id and job_id not in all_jobs:
                        all_jobs[job_id] = job
                        new_count += 1

                logger.info(f"第 {page_num} 页: 获取 {len(jobs)} 条，新增 {new_count} 条，累计 {len(all_jobs)} 条")

                # 翻页延迟
                if page_num < self.max_pages:
                    random_delay(
                        *self.delay_config.get("page_transition", (2.0, 5.0)),
                        reason=f"翻页 {page_num}→{page_num+1}",
                    )

                    # 点击下一页
                    try:
                        next_btn = page.locator('.options-pages a:has-text("下一页")').first
                        if next_btn.is_visible(timeout=3000):
                            next_btn.click()
                            time.sleep(1.5)
                            scroll_page_naturally(page)
                        else:
                            logger.info("无下一页按钮，搜索结束")
                            break
                    except Exception:
                        logger.info("翻页失败，搜索结束")
                        break

        finally:
            page.close()

        result = list(all_jobs.values())
        logger.info(f"搜索完成：共获取 {len(result)} 个不重复岗位")
        return result

    def _intercept_current_page(self, page: Page, page_num: int) -> list[dict]:
        """
        拦截当前页的搜索 API 响应，提取岗位数据。

        策略：监听页面发出的所有网络响应，匹配 joblist.json。
        """
        jobs: list[dict] = []

        def on_response(response: Response) -> None:
            nonlocal jobs
            if SEARCH_API_PATTERN in response.url and response.status == 200:
                try:
                    body = response.json()
                    zp_data = body.get("zpData", {})
                    job_list = zp_data.get("jobList", [])

                    if job_list:
                        # 提取关键字段
                        for job in job_list:
                            jobs.append({
                                "jobId": job.get("jobId"),
                                "encryptJobId": job.get("encryptJobId"),
                                "jobName": job.get("jobName", ""),
                                "salaryDesc": job.get("salaryDesc", ""),
                                "brandName": job.get("brandName", ""),
                                "cityName": job.get("cityName", ""),
                                "areaDistrict": job.get("areaDistrict", ""),
                                "businessDistrict": job.get("businessDistrict", ""),
                                "jobExperience": job.get("jobExperience", ""),
                                "jobDegree": job.get("jobDegree", ""),
                                "skills": job.get("skills", []),
                                "jobLabels": job.get("jobLabels", []),
                                "brandStageName": job.get("brandStageName", ""),
                                "brandScaleName": job.get("brandScaleName", ""),
                                "bossName": job.get("bossName", ""),
                                "bossTitle": job.get("bossTitle", ""),
                            })
                        logger.debug(f"拦截到 API 响应: {len(job_list)} 条")
                except (json.JSONDecodeError, KeyError, TypeError) as e:
                    logger.debug(f"API 响应解析失败: {e}")

        # 注册监听
        page.on("response", on_response)

        # 稍微等一下让异步请求完成
        time.sleep(2)

        # 移除监听
        try:
            page.remove_listener("response", on_response)
        except Exception:
            pass

        return jobs


def search_jobs(context: BrowserContext, config: dict[str, Any]) -> list[dict[str, Any]]:
    """便捷入口：执行搜索并返回岗位列表"""
    searcher = JobSearcher(context, config)
    return searcher.search()
