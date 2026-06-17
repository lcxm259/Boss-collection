"""数据清洗与标准化 — 薪资解析、HTML 清洗、记录合并"""

import re
from typing import Any


def normalize_salary(salary_str: str) -> dict[str, Any]:
    """
    将薪资字符串解析为结构化数据。

    支持的格式：
    - "15K-25K"
    - "15K-25K·16薪"
    - "15000-25000元/月"
    - "面议"
    - "25K-50K"
    - "200-300元/天"

    Returns:
        {
            "salary_raw": 原始文本,
            "salary_min": 最低月薪(int or None),
            "salary_max": 最高月薪(int or None),
            "salary_unit": "month"|"day"|"negotiable",
            "salary_months": 发薪月数(int, 默认12)
        }
    """
    if not salary_str or "面议" in salary_str:
        return {
            "salary_raw": salary_str or "面议",
            "salary_min": None,
            "salary_max": None,
            "salary_unit": "negotiable",
            "salary_months": 12,
        }

    result: dict[str, Any] = {
        "salary_raw": salary_str,
        "salary_min": None,
        "salary_max": None,
        "salary_unit": "month",
        "salary_months": 12,
    }

    # 提取发薪月数：16薪、14薪等
    months_match = re.search(r"(\d+)\s*薪", salary_str)
    if months_match:
        result["salary_months"] = int(months_match.group(1))

    # 判断单位：天 or 月
    if "天" in salary_str or "/日" in salary_str:
        result["salary_unit"] = "day"

    # 提取薪资范围
    # 格式1: 15K-25K
    k_match = re.search(r"(\d+\.?\d*)\s*[kK]\s*-\s*(\d+\.?\d*)\s*[kK]", salary_str)
    if k_match:
        result["salary_min"] = int(float(k_match.group(1)) * 1000)
        result["salary_max"] = int(float(k_match.group(2)) * 1000)
        return result

    # 格式2: 15000-25000
    num_match = re.search(r"(\d{4,6})\s*-\s*(\d{4,6})", salary_str)
    if num_match:
        result["salary_min"] = int(num_match.group(1))
        result["salary_max"] = int(num_match.group(2))
        return result

    # 格式3: 单个数字（如 "15K" 或 "15000"）
    single_k = re.search(r"(\d+\.?\d*)\s*[kK]", salary_str)
    if single_k:
        val = int(float(single_k.group(1)) * 1000)
        result["salary_min"] = val
        result["salary_max"] = val
        return result

    single_num = re.search(r"(\d{4,6})", salary_str)
    if single_num:
        val = int(single_num.group(1))
        result["salary_min"] = val
        result["salary_max"] = val
        return result

    return result


def split_description(text: str) -> tuple[str, str]:
    """
    将合并的 JD 文本拆分为「岗位描述」和「岗位需求」。

    策略：
    1. 先找"任职要求"/"岗位要求"等明确标题（带冒号/换行）
    2. 再找正文中出现的关键词
    """
    if not text:
        return "", ""

    # 带标题格式（优先级高）
    titled_patterns = [
        r"【岗位要求】",
        r"【任职要求】",
        r"【任职资格】",
    ]
    for pat in titled_patterns:
        match = re.search(pat, text)
        if match:
            return text[:match.start()].strip(), text[match.start():].strip()

    # 正文中出现的分隔词
    body_separators = [
        "任职要求：", "任职要求:",
        "岗位要求：", "岗位要求:",
        "职位要求：", "职位要求:",
        "工作要求：", "工作要求:",
        "任职资格：", "任职资格:",
        "胜任要求：",
    ]
    for sep in body_separators:
        idx = text.find(sep)
        if idx > 0:
            return text[:idx].strip(), text[idx:].strip()

    return text, ""


def clean_html(html_str: str) -> str:
    """去除 HTML 标签，解码实体，标准化空白"""
    if not html_str:
        return ""

    # 移除 HTML 标签
    text = re.sub(r"<[^>]+>", "", html_str)
    # 常见 HTML 实体
    text = text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    text = text.replace("&quot;", '"').replace("&#39;", "'")
    # 合并连续空白
    text = re.sub(r"\s+", " ", text).strip()
    return text


def build_record(search_data: dict, detail_data: dict | None = None) -> dict[str, Any]:
    """
    合并搜索阶段和详情阶段的数据，构建一个标准化的岗位记录。

    如果 detail_data 为 None，则只用搜索数据构建记录（详情字段为空）。
    """
    merged = {**search_data}
    if detail_data:
        merged.update(detail_data)

    # 解析薪资
    salary_info = normalize_salary(merged.get("salaryDesc", ""))

    record = {
        # 基础信息
        "job_name": merged.get("jobName", ""),
        "company_name": merged.get("brandName", ""),
        "salary_range": merged.get("salaryDesc", ""),
        "salary_min": salary_info["salary_min"],
        "salary_max": salary_info["salary_max"],
        "salary_unit": salary_info["salary_unit"],
        "salary_months": salary_info["salary_months"],
        # 地点
        "city": merged.get("cityName", ""),
        "district": merged.get("areaDistrict", ""),
        "location_address": merged.get("location_address", ""),
        # 要求
        "experience": merged.get("jobExperience", ""),
        "degree": merged.get("jobDegree", ""),
        # 内容
        "description": merged.get("description", ""),
        "requirements": merged.get("requirements", ""),
        "company_intro": merged.get("company_intro", ""),
        # 标签
        "skills": ", ".join(merged.get("skills", [])) if isinstance(merged.get("skills"), list) else merged.get("skills", ""),
        "job_labels": ", ".join(merged.get("jobLabels", [])) if isinstance(merged.get("jobLabels"), list) else merged.get("jobLabels", ""),
        # 公司信息
        "company_size": merged.get("brandScaleName", ""),
        "company_stage": merged.get("brandStageName", ""),
        # 链接
        "detail_url": merged.get("detail_url", ""),
        "job_id": merged.get("jobId") or merged.get("encryptJobId", ""),
    }

    return record


def parse_records(
    search_results: list[dict],
    detail_results: list[dict],
) -> list[dict[str, Any]]:
    """
    批量构建标准化记录。

    以 search_results 为准（它包含所有岗位），
    detail_results 可能只覆盖了部分（被 max_detail_jobs 限制）。
    """
    # 建立 detail 索引
    detail_map: dict[str, dict] = {}
    for d in detail_results:
        key = str(d.get("jobId") or d.get("encryptJobId", ""))
        if key:
            detail_map[key] = d

    records = []
    for search_job in search_results:
        key = str(search_job.get("jobId") or search_job.get("encryptJobId", ""))
        detail = detail_map.get(key)
        record = build_record(search_job, detail)
        records.append(record)

    return records
