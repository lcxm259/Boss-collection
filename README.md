# Boss 直聘岗位批量爬取工具

从 [Boss 直聘](https://www.zhipin.com) 批量获取岗位信息，自动汇总并同步到飞书云文档。

## 采集字段

| 字段 | 说明 |
|------|------|
| 岗位名称 | 职位标题 |
| 公司名称 | 企业名称 |
| 薪资范围 | 原始薪资文本 + 解析后的上下限 |
| 城市/区域 | 工作地点 |
| 经验/学历 | 任职门槛 |
| 岗位描述 | 工作内容 |
| 岗位需求 | 任职要求 |
| 技能标签 | 技术要求 |
| 公司规模/融资 | 企业信息 |
| 详情链接 | Boss 直聘详情页 URL |

## 快速开始

### 1. 环境准备

```bash
# Python 3.10+
pip install -r requirements.txt
playwright install chromium

# 飞书同步（可选）
npx @larksuite/cli@latest install
lark-cli auth login
```

### 2. 修改配置

编辑 `config/config.yaml`：

```yaml
search:
  query: "Python后端开发"    # 搜索关键词
  city_code: "101010100"     # 城市代码（101010100=北京）
```

### 3. 运行

```bash
# 完整运行
python -m src.main

# 测试运行（只爬2页，约30条）
python -m src.main --max-pages 2

# 限制详情页数量
python -m src.main --max-detail 10

# 禁用飞书同步
python -m src.main --no-feishu

# 自定义配置
python -m src.main -c config/my_config.yaml
```

## 输出

- **CSV 文件**: `data/boss_jobs_20260617_143022.csv`（UTF-8 BOM，Excel 直接打开）
- **Excel 文件**: `data/boss_jobs_20260617_143022.xlsx`（自动列宽）
- **飞书电子表格**: 自动在飞书云空间创建（需安装飞书 CLI）

## 城市代码参考

| 城市 | 代码 |
|------|------|
| 北京 | 101010100 |
| 上海 | 101020100 |
| 广州 | 101280100 |
| 深圳 | 101280600 |
| 杭州 | 101210100 |
| 成都 | 101270100 |
| 南京 | 101190100 |
| 武汉 | 101200100 |
| 西安 | 101110100 |
| 苏州 | 101190400 |

## 项目结构

```
boss-scraper/
├── config/config.yaml       # 配置文件
├── src/
│   ├── main.py              # CLI 入口
│   ├── browser.py           # 浏览器 + 反检测
│   ├── auth.py              # 扫码登录
│   ├── searcher.py          # 搜索 API 拦截
│   ├── detail_scraper.py    # 详情页抓取
│   ├── parser.py            # 数据清洗
│   ├── humanize.py          # 拟人化行为
│   ├── storage.py           # 数据导出
│   └── utils.py             # 工具函数
├── data/                    # 输出文件
├── sessions/                # 登录态
├── logs/                    # 日志
├── requirements.txt
└── README.md
```

## 注意事项

- **登录方式**: 首次运行需用 Boss 直聘 App 扫码登录，后续自动复用 session
- **浏览器窗口**: 运行时会打开有头 Chromium（反检测需要），请勿关闭
- **反爬策略**: 已内置多层反检测，但如果频繁运行仍可能触发验证码。触发后等待一段时间再试
- **合规使用**: 请遵守 Boss 直聘的使用条款，仅用于个人合法用途
- **请求节奏**: 每次操作间隔 1.5-5 秒，500 个岗位约需 15-40 分钟
