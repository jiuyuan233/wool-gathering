"""生成 Pages 前端数据 + README 表格视图。

- docs/data/activities.json：前端读取的全量数据
- docs/data/meta.json：生成时间、统计
- README.md：仓库主页表格视图（GitHub 原生 MD 渲染）
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import (
    DATA_DIR,
    DOCS_DATA_DIR,
    REPO_ROOT,
    is_long_term,
    load_json,
    log,
    now_bj,
    parse_date,
    save_json,
    today_bj,
)


CATEGORIES = ["ai", "open-source", "drive", "games", "shopping", "video-vip", "netdisk-vip", "game-discount"]
CAT_LABEL = {
    "ai": "AI / 云服务优惠",
    "open-source": "开源免费工具",
    "drive": "开车线报",
    "games": "游戏喜加一",
    "shopping": "购物优惠",
    "video-vip": "视频会员",
    "netdisk-vip": "网盘会员",
    "game-discount": "游戏打折",
}
CAT_EMOJI = {"ai": "🤖", "open-source": "🔓", "drive": "🚗", "games": "🎮", "shopping": "🛒", "video-vip": "📺", "netdisk-vip": "💾", "game-discount": "🏷️"}  # README 里用，前端不用

# 开车线报的车型子分类（按标题关键词归类，顺序即分组顺序）
CAR_TYPES: list[tuple[str, list[str]]] = [
    ("云服务器车", ["云服务器", "云服务", "ecs", "主机", "服务器", "vps", "轻量",
                  "华为云", "阿里云", "腾讯云", "百度云", "rainyun", "狗云"]),
    ("AI 车", ["ai", "codex", "deepseek", "大模型", "chatgpt", "claude",
              "gemini", "gpt", "通义", "文心", "kimi", "智谱"]),
    ("会员车", ["vip", "svip", "会员", "年卡", "网盘", "视频", "音乐",
               "爱奇艺", "腾讯视频", "优酷", "芒果"]),
    ("软件工具车", ["软件", "工具", "专业版", "激活", "序列号", "license",
                 "office", "ide", "jetbrains"]),
]


def guess_car_type(title: str) -> str:
    """按标题关键词归类车型（云厂商活动优先归云服务器车，即使标题提 AI）。"""
    low = title.lower()
    for label, kws in CAR_TYPES:
        if any(k.lower() in low for k in kws):
            return label
    return "其他车"


def _all_activities() -> list[dict]:
    out = []
    for cat in CATEGORIES:
        data = load_json(DATA_DIR / cat / "activities.json") or []
        out.extend(data)
    from free_feeds import current_offers
    out += list(current_offers(out, today_bj()))
    return out


def generate_docs_data() -> None:
    """生成前端要读的 JSON。"""
    acts = _all_activities()
    today = today_bj()
    # 给每条加 progress 字段，前端不用再算
    for a in acts:
        s = parse_date(a.get("start_date"))
        e = parse_date(a.get("end_date"))
        if s and e and e >= s:
            total = (e - s).days + 1
            passed = max(0, (today - s).days + 1)
            a["progress_pct"] = round(min(100, max(0, passed / total * 100)), 1)
            a["total_days"] = total
            a["days_left"] = max(0, (e - today).days)
        else:
            a["progress_pct"] = 100 if a["status"] == "active" else 0
            a["total_days"] = None
            a["days_left"] = None

    save_json(DOCS_DATA_DIR / "activities.json", acts)
    import os
    meta = {
        "generated_at": now_bj().isoformat(),
        "today": today.isoformat(),
        "repository": os.environ.get("GITHUB_REPOSITORY", ""),
        "total": len(acts),
        "by_category": {
            cat: {
                "total": sum(1 for a in acts if a["category"] == cat),
                "active": sum(
                    1 for a in acts if a["category"] == cat and a["status"] == "active"
                ),
                "upcoming": sum(
                    1 for a in acts if a["category"] == cat and a["status"] == "upcoming"
                ),
                "ended": sum(
                    1 for a in acts if a["category"] == cat and a["status"] == "ended"
                ),
            }
            for cat in CATEGORIES
        },
    }
    save_json(DOCS_DATA_DIR / "meta.json", meta)
    log(f"已生成 docs/data/activities.json ({len(acts)} 条) 和 meta.json")


def _md_table(acts: list[dict]) -> str:
    if not acts:
        return "_暂无活动_\n"
    # 显式按 end_date 升序（快结束的在上），同 end_date 按 start_date 升序
    # active 优先于 upcoming 优先于 ended
    status_order = {"active": 0, "upcoming": 1, "ended": 2}
    sorted_acts = sorted(
        acts,
        key=lambda a: (
            status_order.get(a.get("status", ""), 3),
            a.get("end_date") or "9999-99-99",
            a.get("start_date") or "9999-99-99",
        ),
    )
    lines = [
        "| 状态 | 活动 | 福利 | 时间 | 剩余 | 领取 |",
        "|------|------|------|------|------|------|",
    ]
    status_icon = {"active": "🟢", "upcoming": "🟡", "ended": "⚫"}
    for a in sorted_acts:
        icon = status_icon.get(a["status"], "⚪")
        title = a["title"].replace("|", "\\|")
        value = (a.get("value") or "—").replace("|", "\\|")
        # end_date 为空 = 长期免费（如开源工具），不显示假日期
        end = a.get("end_date")
        if end:
            time_str = f"{a['start_date']} ~ {end}" if a.get("start_date") else f"截至 {end}"
        else:
            time_str = "未注明截止日" if a.get("free_feed") else "长期免费"
        dl = a.get("days_left")
        left = f"{dl} 天" if dl is not None else "—"
        url = a.get("claim_url") or a.get("source_url") or ""
        link = f"[领取]({url})" if url else "—"
        lines.append(f"| {icon} | {title} | {value} | {time_str} | {left} | {link} |")
    return "\n".join(lines) + "\n"


def _drive_section(acts: list[dict]) -> str:
    """开车线报大分区：内部按车型子分组（组内按 end_date 升序）。"""
    parts = ["#### 🚗 开车线报（" + str(len(acts)) + " 条）", ""]
    groups: dict[str, list[dict]] = {}
    for a in acts:
        groups.setdefault(guess_car_type(a["title"]), []).append(a)
    order = [label for label, _ in CAR_TYPES] + ["其他车"]
    for label in order:
        g = groups.get(label, [])
        if not g:
            continue
        parts.append(f"**{label}**")
        parts.append("")
        parts.append(_md_table(g).rstrip())
        parts.append("")
    return "\n".join(parts).rstrip() + "\n"


README_TEMPLATE = REPO_ROOT / "scripts" / "readme_template.md"


def _guess_pages_url() -> str:
    """从环境变量拿仓库名拼 Pages URL。"""
    import os
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" in repo:
        owner, name = repo.split("/", 1)
        return f"https://{owner}.github.io/{name}/"
    return "https://<your-username>.github.io/wool-gathering/"


def _archived_count() -> int:
    """读归档索引，统计已归档（过期）活动总数。"""
    data = load_json(REPO_ROOT / "docs" / "archive" / "index.json") or []
    return len(data) if isinstance(data, list) else 0


def generate_readme() -> None:
    """读取 scripts/readme_template.md，替换占位符后写入 README.md。

    分类活动按两大超级分区组织：
    - 🆓 纯免费（独立免费目录 + open-source + games + drive）：完全免费、0 元可领取
    - 💰 打折优惠（ai + shopping + video-vip + netdisk-vip + game-discount）：有折扣但仍需付费

    已结束（ended）活动不进 README：finalize 阶段 archive_expired() 会把它们归档到
    docs/archive/，这里再兜底过滤一次，即使归档失败也不会出现在页面上。
    """
    all_acts = _all_activities()
    ended_count = sum(1 for a in all_acts if a["status"] == "ended")
    if ended_count:
        log(f"过滤 {ended_count} 条已结束活动，不进 README")
    acts = [a for a in all_acts if a["status"] != "ended"]
    active = [a for a in acts if a["status"] == "active"]
    upcoming = [a for a in acts if a["status"] == "upcoming"]

    FREE_CATS = ["open-source", "games", "drive"]
    DISCOUNT_CATS = ["ai", "shopping", "video-vip", "netdisk-vip", "game-discount"]

    sections: list[str] = []

    # 🆓 纯免费
    free_acts = [a for a in acts if a["category"] in FREE_CATS or a.get("free_feed")]
    free_active = sum(1 for a in free_acts if a["status"] == "active")
    sections.append(f"### 🆓 纯免费（{len(free_acts)} 条，活跃 {free_active}）\n")
    sections.append("> 领取资格、试用期和超额计费以官方说明为准。游戏 DLC 可能需要本体。\n")
    sections.append("> 来源：[TokenMost](https://github.com/KJAI123/free-ai-tokens)（[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)，已筛选、整理）、[OpenRouter](https://openrouter.ai/models)、[GamerPower](https://www.gamerpower.com/)。\n")
    for cat in ["ai", *FREE_CATS]:
        cat_acts = [a for a in free_acts if a["category"] == cat]
        if not cat_acts:
            continue
        if cat == "drive":
            sections.append(_drive_section(cat_acts))
        else:
            sections.append(f"#### {CAT_EMOJI[cat]} {CAT_LABEL[cat]}（{len(cat_acts)} 条）\n\n" + _md_table(cat_acts))

    # 💰 打折优惠
    discount_acts = [a for a in acts if a["category"] in DISCOUNT_CATS and not a.get("free_feed")]
    discount_active = sum(1 for a in discount_acts if a["status"] == "active")
    sections.append(f"\n### 💰 打折优惠（{len(discount_acts)} 条，活跃 {discount_active}）\n")
    sections.append("> 有折扣但仍需付费的项目\n")
    for cat in DISCOUNT_CATS:
        cat_acts = [a for a in discount_acts if a["category"] == cat]
        if not cat_acts:
            continue
        sections.append(f"#### {CAT_EMOJI[cat]} {CAT_LABEL[cat]}（{len(cat_acts)} 条）\n\n" + _md_table(cat_acts))

    body = "\n".join(sections)

    # 把分类活动写到 docs/分类活动.md
    from utils import REPO_ROOT
    sections_path = REPO_ROOT / "docs" / "分类活动.md"
    sections_path.parent.mkdir(parents=True, exist_ok=True)
    sections_path.write_text("# 🗂 分类活动\n\n" + body + "\n", encoding="utf-8")
    log("已生成 docs/分类活动.md")

    if not README_TEMPLATE.exists():
        log(f"README 模板不存在: {README_TEMPLATE}", level="ERROR")
        return

    template = README_TEMPLATE.read_text(encoding="utf-8")
    pages_url = _guess_pages_url()
    readme = (
        template
        .replace("{{FEED_COUNT}}", str(sum(bool(a.get("free_feed")) for a in active)))
        .replace("{{PAGES_URL}}", pages_url)
        .replace("{{GENERATED_AT}}", now_bj().strftime("%Y-%m-%d %H:%M"))
        .replace("{{ACTIVE_COUNT}}", str(len(active)))
        .replace("{{UPCOMING_COUNT}}", str(len(upcoming)))
        .replace("{{TOTAL_COUNT}}", str(len(acts)))
        .replace("{{ARCHIVED_COUNT}}", str(_archived_count()))
        .replace("{{SECTIONS}}", body)
    )
    (REPO_ROOT / "README.md").write_text(readme, encoding="utf-8")
    log("已生成 README.md")


if __name__ == "__main__":
    generate_docs_data()
    generate_readme()
