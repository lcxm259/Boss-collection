"""Boss 直聘岗位爬取工具 — CLI 入口"""

import argparse
import subprocess
import sys
from pathlib import Path

from loguru import logger

from src.auth import ensure_auth
from src.browser import launch_browser, save_storage_state
from src.detail_scraper import scrape_details
from src.parser import parse_records
from src.searcher import search_jobs
from src.storage import export_all
from src.utils import BlockedError, ensure_dirs, list_cities, load_config, resolve_city_code, setup_logging


def sync_to_feishu(csv_path: str, enabled: bool = True) -> bool:
    """
    调用飞书 CLI 将 CSV 导入为飞书电子表格。

    Args:
        csv_path: CSV 文件路径
        enabled: 是否启用飞书同步

    Returns:
        True=同步成功, False=跳过或失败
    """
    if not enabled:
        logger.info("飞书同步已禁用，跳过")
        return False

    if not csv_path or not Path(csv_path).exists():
        logger.warning(f"CSV 文件不存在，跳过飞书同步: {csv_path}")
        return False

    logger.info("正在同步到飞书...")

    # 检查 lark-cli 是否可用
    try:
        result = subprocess.run(
            ["lark-cli", "--version"],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode != 0:
            logger.warning("lark-cli 未安装或未登录，跳过飞书同步")
            logger.info("安装方法: npx @larksuite/cli@latest install && lark-cli auth login")
            return False
    except FileNotFoundError:
        logger.warning("lark-cli 未找到，跳过飞书同步")
        logger.info("安装方法: npx @larksuite/cli@latest install && lark-cli auth login")
        return False
    except Exception as e:
        logger.warning(f"检查 lark-cli 失败: {e}")
        return False

    # 执行导入
    try:
        abs_path = str(Path(csv_path).resolve())
        cmd = ["lark-cli", "drive", "+import", "--type", "sheet", abs_path]
        logger.info(f"执行: {' '.join(cmd)}")

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)

        if result.returncode == 0:
            logger.info("✅ 飞书同步成功！")
            if result.stdout:
                logger.info(f"飞书输出: {result.stdout.strip()}")
            return True
        else:
            logger.error(f"飞书同步失败 (exit={result.returncode})")
            if result.stderr:
                logger.error(f"错误: {result.stderr.strip()}")
            if result.stdout:
                logger.info(f"输出: {result.stdout.strip()}")
            return False

    except subprocess.TimeoutExpired:
        logger.error("飞书同步超时")
        return False
    except Exception as e:
        logger.error(f"飞书同步异常: {e}")
        return False


def main() -> None:
    """主入口"""
    # ----- 解析命令行参数 -----
    parser = argparse.ArgumentParser(
        description="Boss 直聘岗位批量爬取工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python -m src.main                          # 使用默认配置
  python -m src.main --config config/my.yaml  # 自定义配置
  python -m src.main --max-pages 2            # 测试运行（只爬2页）
  python -m src.main --max-detail 10          # 限制详情页数量
  python -m src.main --no-feishu              # 禁用飞书同步
  python -m src.main --resume                 # 断点续传
        """,
    )
    parser.add_argument(
        "--config", "-c",
        default="config/config.yaml",
        help="配置文件路径（默认: config/config.yaml）",
    )
    parser.add_argument(
        "--city",
        default=None,
        help=f"城市名称（如：北京、上海）。支持的城市：{list_cities()}",
    )
    parser.add_argument(
        "--city-code",
        default=None,
        help="城市代码（如：101010100），与 --city 二选一，--city 优先",
    )
    parser.add_argument(
        "--query", "-q",
        default=None,
        help="搜索关键词/岗位名称",
    )
    parser.add_argument(
        "--salary",
        default=None,
        help="期望薪资范围（如：15K-25K），仅用于记录和日志",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="覆盖配置文件中的 max_pages",
    )
    parser.add_argument(
        "--max-detail",
        type=int,
        default=None,
        help="覆盖配置文件中的 max_detail_jobs（0=不限制）",
    )
    parser.add_argument(
        "--no-feishu",
        action="store_true",
        help="禁用飞书同步",
    )
    parser.add_argument(
        "--no-excel",
        action="store_true",
        help="不导出 Excel 文件",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="断点续传模式（复用已有的详情抓取进度）",
    )

    args = parser.parse_args()

    # ----- 初始化 -----
    ensure_dirs()
    setup_logging()

    # 加载配置
    config = load_config(args.config)

    # CLI 参数覆盖配置 — 搜索条件
    if args.city:
        city_code = resolve_city_code(args.city)
        config.setdefault("search", {})["city_code"] = city_code
        logger.info(f"城市: {args.city} → {city_code}")
    elif args.city_code:
        config.setdefault("search", {})["city_code"] = args.city_code

    if args.query:
        config.setdefault("search", {})["query"] = args.query
        logger.info(f"岗位: {args.query}")

    if args.salary:
        logger.info(f"期望薪资: {args.salary}")

    # CLI 参数覆盖配置 — 爬取控制
    if args.max_pages is not None:
        config.setdefault("scraping", {})["max_pages"] = args.max_pages
    if args.max_detail is not None:
        config.setdefault("scraping", {})["max_detail_jobs"] = args.max_detail
    if args.no_feishu:
        config.setdefault("feishu", {})["enabled"] = False

    scraping_cfg = config.get("scraping", {})
    output_cfg = config.get("output", {})
    feishu_cfg = config.get("feishu", {})

    logger.info("=" * 50)
    logger.info("Boss 直聘岗位爬取工具")
    logger.info(f"搜索关键词: {config.get('search', {}).get('query', '?')}")
    logger.info(f"最大翻页: {scraping_cfg.get('max_pages', '?')}")
    logger.info(f"最大详情: {scraping_cfg.get('max_detail_jobs', '不限制')}")
    logger.info(f"飞书同步: {'启用' if feishu_cfg.get('enabled', True) else '禁用'}")
    logger.info("=" * 50)

    # ----- 主流程 -----
    context = None
    csv_path = ""

    try:
        # 1. 启动浏览器 + 登录
        context = launch_browser(config)
        if not ensure_auth(context):
            logger.error("登录失败，退出")
            sys.exit(1)

        # 2. 阶段1：搜索 API 拦截
        logger.info("=" * 50)
        logger.info("阶段1：搜索岗位列表")
        logger.info("=" * 50)
        basic_jobs = search_jobs(context, config)

        if not basic_jobs:
            logger.error("未获取到任何岗位，退出")
            sys.exit(1)

        # 3. 阶段2：抓取详情页
        logger.info("=" * 50)
        logger.info("阶段2：抓取岗位详情")
        logger.info("=" * 50)
        detail_jobs = scrape_details(context, config, basic_jobs)

        # 4. 数据解析与合并
        logger.info("=" * 50)
        logger.info("数据解析与合并")
        logger.info("=" * 50)
        records = parse_records(basic_jobs, detail_jobs)
        logger.info(f"生成 {len(records)} 条标准化记录")

        # 5. 数据导出
        logger.info("=" * 50)
        logger.info("数据导出")
        logger.info("=" * 50)
        export_results = export_all(
            records,
            output_dir="data",
            prefix=output_cfg.get("filename_prefix", "boss_jobs"),
            save_csv_flag=output_cfg.get("csv", True),
            save_excel_flag=output_cfg.get("excel", True) and not args.no_excel,
        )
        csv_path = export_results.get("csv", "")

        # 6. 飞书同步
        logger.info("=" * 50)
        logger.info("飞书同步")
        logger.info("=" * 50)
        sync_to_feishu(csv_path, enabled=feishu_cfg.get("enabled", True))

        # 完成
        logger.info("=" * 50)
        logger.info("✅ 全部完成！")
        if csv_path:
            logger.info(f"📄 数据文件: {Path(csv_path).resolve()}")
        logger.info("=" * 50)

    except BlockedError as e:
        logger.error(f"🚫 触发反爬封锁: {e}")
        logger.info("建议: 等待一段时间后重试，或更换 IP")
        if csv_path:
            logger.info(f"已导出的部分数据: {csv_path}")
        sys.exit(1)

    except KeyboardInterrupt:
        logger.warning("用户中断操作")
        if csv_path:
            logger.info(f"已导出的数据: {csv_path}")
        sys.exit(130)

    except Exception as e:
        logger.exception(f"运行异常: {e}")
        sys.exit(1)

    finally:
        if context:
            try:
                # 保存最新登录态
                save_storage_state(context)
                context.close()
            except Exception:
                pass


if __name__ == "__main__":
    main()
