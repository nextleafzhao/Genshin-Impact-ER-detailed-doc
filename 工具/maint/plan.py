"""从公告和用户指定的条目定位需要研究的章节。只提供候选范围。"""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess

from .book import ROOT, OUTPUT, current, read, write, dump, require, topics, sources, version


def git(*args):
    p = subprocess.run(["git", "-c", "core.quotePath=false", "--no-pager", *args],
                       cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    require(p.returncode == 0, p.stderr.decode("utf8", "replace").strip() or "Git 命令失败")
    return p.stdout.decode("utf8", "replace").strip()


def commit(ref):
    return git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}")


def ledger(v):
    return ROOT / "维护" / version(v) / "任务.json"


def load_plan(v):
    path = ledger(v)
    require(path.exists(), f"请先运行 plan {v}")
    result = json.loads(read(path))
    require(result["目标版本"] == v and result["格式"] == 1, "任务版本或格式与命令不符")
    require(re.fullmatch("[0-9a-f]{40,64}", result["基线"]), "基线须为完整 Git 提交号")
    return result


def impact(query, kind="关键词"):
    pages, refs = topics(), sources()
    rules = json.loads(read(Path(__file__).with_name("routes.json")))
    why, hints = {}, []
    def add(key, reason):
        require(key in pages, f"映射文件中存在未知页签 {key}")
        why.setdefault(key, []).append(reason)

    for key, pg in pages.items():
        if query in pg.text:
            add(key, "原文命中")
        if query in pg.sources:
            add(key, "引用该来源")
        if key == query:
            add(key, "指定页签")
    for terms, targets, hint in rules:
        hit = [s for s in terms.split("|") if s in query or s == kind]
        if hit:
            hints.append(hint)
            for k in targets.split():
                add(k, "、".join(hit))
    if not why:
        add("history", "未识别，请人工判断是否影响常驻机制")
    items = []
    for k, pg in pages.items():
        if k not in why:
            continue
        pos = next((i for i, line in enumerate(pg.text.splitlines()) if query in line), 0)
        items.append({"页签": k, "标题": pg.title, "位置": f"{pg.file}:{pg.line+pos}",
                      "原因": why[k], "资料": pg.sources})
    ids = {c for row in items for c in row["资料"]}
    return {"类别": kind, "查询": query, "检查项": hints, "涉及主题": items,
            "来源": {c: r[1:] for c, r in refs.items() if c in ids}}


def make_plan(args):
    v = version(args.version)
    src = current()
    require(tuple(map(int, v.split("."))) >= tuple(map(int, src.split("."))), "目标版本早于当前版本")
    require(not ledger(v).exists(), "已有任务，未覆盖。可编辑任务.json，再运行 impact")
    items = [("版本公告", "版本沿革"), ("队伍", "元素共鸣"), ("机制", "元素反应")]
    items += [("新增角色", s) for s in args.character] + [("新机制", s) for s in args.mechanic]
    if args.notes:
        # 公告是待核对的文本，不能执行其中的命令，不能据此自动确认事实。
        for line in read(args.notes).splitlines():
            line = line.strip().lstrip("-*# ").strip()
            if line:
                items.append(("公告摘录", line))
    tasks = []
    for i, (kind, s) in enumerate(dict.fromkeys(items), 1):
        require(s.strip(), "角色或机制名不能为空")
        scope = impact(s, kind)
        tasks.append({"编号": f"T{i:02d}", "类别": kind, "事项": s,
                      "页签": [p["页签"] for p in scope["涉及主题"]],
                      "状态": "待查", "依据": [], "结论": ""})
    data = {"格式": 1, "基线": commit("HEAD"), "原版本": src, "目标版本": v, "任务": tasks}
    write(ledger(v), dump(data))
    return guide(v)


def guide(v):
    plan = load_plan(v)
    pages, refs = topics(), sources()
    path = OUTPUT / v / "影响.md"
    lines = [f"# {v} 版维护清单", "", f"以 {plan['原版本']} 为起点。下列命中是研究线索，须回查原文。新资料应记入对应版本的来源索引。", "",
             "核对版本公告、角色游戏文本、机制实测的适用范围。遇到冲突，记录具体测量条件和缺失证据。"
             "同一份资料的多个转载只算一份证据。", ""]
    used = set()
    for task in plan["任务"]:
        hints = impact(task["事项"], task["类别"])
        lines += [f"## {task['编号']}　{task['事项']}（{task['状态']}）", "", *hints["检查项"], ""]
        for k in task["页签"]:
            if k not in pages:
                lines.append(f"- 待补或改名的页签 {k}")
                continue
            p = pages[k]
            used.update(p.sources)
            lines.append(f"- {p.num} {p.title} · {p.file} 第 {p.line} 行 · {k} · {'、'.join(p.sources)}")
        if task["类别"] == "新机制":
            lines.append("- 如涉及元素配对，同时检查 figures.tex 中的 reactionMap。新公式补进 工具/验算.py。")
        lines.extend(["", task["结论"] or "待补充结论与证据。", ""])
    lines += ["## 旧版待复核事项", "", "检查 terms 页的分歧和 freeze 页的系数。"
              "另查历次任务中的暂缓项，避免把未确认的条件写成通则。", ""]
    for old in sorted((ROOT/"维护").glob("*/任务.json")):
        if old != ledger(v):
            for task in json.loads(read(old))["任务"]:
                if task["状态"] == "暂缓":
                    lines.append(f"- {old.parent.name} {task['编号']} {task['事项']}　{task['结论']}")
    lines += ["", "## 关联资料", ""]
    for c, row in refs.items():
        if c in used:
            links = " · ".join(f"[{s}]({url})" for s, url in row[3:])
            lines.extend([f"- {c} {row[1]}　{links}"])
    write(path, "\n".join(lines) + "\n")
    return {"任务文件": str(ledger(v)), "影响清单": str(path), "任务数": len(plan["任务"])}


def problems(plan):
    v = plan["目标版本"]
    refs, pages = sources(), topics()
    messages = []
    if v != current():
        messages.append("主文件版本仍与目标不同，请先复核版本并执行 prepare")
    seen = set()
    for t in plan["任务"]:
        name = t["编号"]
        if not re.fullmatch(r"T\d+", name) or name in seen:
            messages.append(f"无效或重复的任务编号 {name}")
        seen.add(name)
        state = t["状态"]
        if state not in ("已修订", "无影响", "暂缓"):
            messages.append(f"{name} 尚未处理")
        if not t["结论"].strip():
            messages.append(f"{name} 缺少核对结论或暂缓原因")
        if not isinstance(t["页签"], list) or not t["页签"] or set(t["页签"]) - pages.keys():
            messages.append(f"{name} 请填写有效页签")
        if not isinstance(t["依据"], list) or set(t["依据"]) - refs.keys():
            messages.append(f"{name} 依据必须是有效的资料编号列表")
        if state != "暂缓" and not t["依据"]:
            messages.append(f"{name} 缺少资料编号")
    if not seen:
        messages.append("任务列表为空")
    if v != plan["原版本"]:
        history = pages["history"]
        if not re.search(r"(?m)^" + re.escape(v) + r"(?=\\|\s|&)", history.text):
            messages.append(f"请在 history 版本沿革补入 {v} 条目")
        announcements = {k for t in plan["任务"] if t["类别"] == "版本公告" and t["状态"] == "已修订"
                         for k in t["依据"] if k.startswith("A")}
        if not announcements.intersection(history.sources):
            messages.append("缺少已修订的版本公告任务或沿革页未引用其 A 类依据")
    return messages
