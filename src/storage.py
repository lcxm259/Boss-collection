"""数据导出 — CSV + Excel 双格式 + 控制台摘要报告"""

from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from loguru import logger


# 输出列顺序（与飞书表格列映射一致）
COLUMNS = [
    "job_name",
    "company_name",
    "salary_range",
    "salary_min",
    "salary_max",
    "salary_unit",
    "salary_months",
    "city",
    "district",
    "location_address",
    "experience",
    "degree",
    "description",
    "requirements",
    "skills",
    "job_labels",
    "company_size",
    "company_stage",
    "company_intro",
    "detail_url",
    "job_id",
]

# 列的中文表头
COLUMN_HEADERS = {
    "job_name": "岗位名称",
    "company_name": "公司名称",
    "salary_range": "薪资范围",
    "salary_min": "薪资下限",
    "salary_max": "薪资上限",
    "salary_unit": "薪资单位",
    "salary_months": "发薪月数",
    "city": "城市",
    "district": "区域",
    "location_address": "工作地址",
    "experience": "经验要求",
    "degree": "学历要求",
    "description": "岗位描述",
    "requirements": "岗位需求",
    "skills": "技能标签",
    "job_labels": "福利标签",
    "company_size": "公司规模",
    "company_stage": "融资阶段",
    "company_intro": "公司简介",
    "detail_url": "详情链接",
    "job_id": "岗位ID",
}


def _build_dataframe(records: list[dict]) -> pd.DataFrame:
    """将记录列表转为 DataFrame，按 COLUMNS 排序并替换中文表头"""
    df = pd.DataFrame(records)

    # 按列顺序排列（只保留存在的列）
    ordered_cols = [c for c in COLUMNS if c in df.columns]
    df = df[ordered_cols]

    # 重命名为中文表头
    df = df.rename(columns={k: v for k, v in COLUMN_HEADERS.items() if k in df.columns})

    return df


def _generate_filename(prefix: str, ext: str) -> str:
    """生成含时间戳的输出文件名"""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{prefix}_{ts}.{ext}"


def save_csv(records: list[dict], output_dir: str = "data", prefix: str = "boss_jobs") -> str:
    """
    保存为 CSV 文件（UTF-8 BOM，Excel 直接打开不乱码）。

    Returns:
        输出的文件路径
    """
    if not records:
        logger.warning("无数据，跳过 CSV 导出")
        return ""

    path = Path(output_dir)
    path.mkdir(parents=True, exist_ok=True)
    filename = _generate_filename(prefix, "csv")
    filepath = path / filename

    df = _build_dataframe(records)
    df.to_csv(filepath, index=False, encoding="utf-8-sig")

    logger.info(f"CSV 已保存: {filepath} ({len(records)} 条)")
    return str(filepath)


def save_excel(records: list[dict], output_dir: str = "data", prefix: str = "boss_jobs") -> str:
    """
    保存为 Excel 文件（自动调整列宽）。

    Returns:
        输出的文件路径
    """
    if not records:
        logger.warning("无数据，跳过 Excel 导出")
        return ""

    path = Path(output_dir)
    path.mkdir(parents=True, exist_ok=True)
    filename = _generate_filename(prefix, "xlsx")
    filepath = path / filename

    df = _build_dataframe(records)

    with pd.ExcelWriter(filepath, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="岗位信息")

        # 自动调整列宽
        worksheet = writer.sheets["岗位信息"]
        for col in worksheet.columns:
            max_len = 0
            col_letter = col[0].column_letter
            for cell in col:
                try:
                    # 中文字符按 2 倍宽度计算
                    cell_len = sum(2 if ord(c) > 127 else 1 for c in str(cell.value or ""))
                    max_len = max(max_len, cell_len)
                except Exception:
                    pass
            # 限制最大宽度
            adjusted = min(max_len + 2, 60)
            worksheet.column_dimensions[col_letter].width = max(adjusted, 8)

    logger.info(f"Excel 已保存: {filepath} ({len(records)} 条)")
    return str(filepath)


def generate_summary(records: list[dict]) -> None:
    """在控制台打印数据摘要报告"""
    if not records:
        logger.info("无数据，跳过摘要")
        return

    df = pd.DataFrame(records)

    print("\n" + "=" * 60)
    print("📊 数据摘要报告")
    print("=" * 60)

    # 总数
    print(f"\n📌 岗位总数: {len(records)}")

    # 公司分布 Top10
    if "company_name" in df.columns:
        top_companies = df["company_name"].value_counts().head(10)
        print(f"\n🏢 公司分布 Top{len(top_companies)}:")
        for company, count in top_companies.items():
            print(f"   {company}: {count} 个岗位")

    # 薪资统计
    if "salary_min" in df.columns and "salary_max" in df.columns:
        salary_df = df[df["salary_min"].notna() & df["salary_max"].notna()]
        if len(salary_df) > 0:
            print(f"\n💰 薪资统计（{len(salary_df)} 个有效数据）:")
            print(f"   最低: {salary_df['salary_min'].min():,.0f} /月")
            print(f"   最高: {salary_df['salary_max'].max():,.0f} /月")
            print(f"   均值: {salary_df['salary_max'].mean():,.0f} /月（上限均值）")
            print(f"   中位: {salary_df['salary_max'].median():,.0f} /月（上限中位）")

    # 城市分布
    if "city" in df.columns:
        top_cities = df["city"].value_counts().head(5)
        print(f"\n🌆 城市分布 Top5:")
        for city, count in top_cities.items():
            print(f"   {city}: {count} 个岗位")

    # 经验要求分布
    if "experience" in df.columns:
        exp_dist = df["experience"].value_counts()
        print(f"\n📋 经验要求分布:")
        for exp, count in exp_dist.items():
            print(f"   {exp}: {count} 个")

    # 学历分布
    if "degree" in df.columns:
        deg_dist = df["degree"].value_counts()
        print(f"\n🎓 学历要求分布:")
        for deg, count in deg_dist.items():
            print(f"   {deg}: {count} 个")

    # 样例展示
    print(f"\n📝 数据样例（前3条）:")
    for i, rec in enumerate(records[:3]):
        print(f"   [{i+1}] {rec.get('jobName', rec.get('job_name', '?'))} | "
              f"{rec.get('brandName', rec.get('company_name', '?'))} | "
              f"{rec.get('salaryDesc', rec.get('salary_range', '?'))}")

    print("=" * 60 + "\n")


def export_all(
    records: list[dict],
    output_dir: str = "data",
    prefix: str = "boss_jobs",
    save_csv_flag: bool = True,
    save_excel_flag: bool = True,
) -> dict[str, str]:
    """
    导出所有格式 + 打印摘要。

    Returns:
        {"csv": csv_path, "xlsx": xlsx_path}
    """
    result: dict[str, str] = {}

    if save_csv_flag:
        csv_path = save_csv(records, output_dir, prefix)
        if csv_path:
            result["csv"] = csv_path

    if save_excel_flag:
        xlsx_path = save_excel(records, output_dir, prefix)
        if xlsx_path:
            result["xlsx"] = xlsx_path

    generate_summary(records)
    return result
