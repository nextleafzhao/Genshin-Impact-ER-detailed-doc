"""用 Git 的索引树固定审核对象。生成可离线打开的审阅页，不传输代码和评语。"""
from pathlib import Path
import json
import re

from .book import ROOT, OUTPUT, check, build, sources, topics, read, require, write, TOPIC
from .plan import git, commit, ledger, load_plan, problems


def changes(base, tree):
    opts = ("diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames")
    paths = git(*opts, "--name-status", "-z", base, tree, "--").rstrip("\0").split("\0")
    require(len(paths) > 1, "基线与目标没有差异")
    files = []
    for kind, name in zip(paths[::2], paths[1::2]):
        # 只读取 Git 的差异。历史文件不会被检出，旧代码也不会被执行。
        text = git(*opts, "-U2", base, tree, "--", ":(literal)" + name)
        lines = text.splitlines()
        patch = lines[next((i for i, line in enumerate(lines) if line.startswith("@@ ")), len(lines)):]
        added = sum(x.startswith("+") for x in patch)
        deleted = sum(x.startswith("-") for x in patch)
        note = ""
        if not patch:
            note = "二进制或仅文件属性有变动，请在本地检查原文件。"
        elif len(text.encode()) > 600_000:
            note = "差异超过 600 KB，请用 Git 查看全文。"
            patch = []
        files.append(dict(name=name, kind=kind, added=added, deleted=deleted, lines=patch, note=note))
    return sorted(files, key=lambda f: (not f["name"].startswith("part"), f["name"]))


def emit(path, data):
    template = read(Path(__file__).with_name("review.html"))
    # 任何文件内容都只能进入 JSON 数据区，页面用 textContent 展示。
    payload = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    write(path, template.replace("/*DATA*/", payload))
    return {"审阅页": str(path), "基线": data["base"], "目标": data["tree"], "文件数": len(data["files"]),
            "待处理": data["issues"]}


def compare(args):
    start, end = commit(args.base), commit(args.to)
    path = OUTPUT / f"历史-{start[:8]}-{end[:8]}.html"
    return emit(path, dict(mode="history", title=f"{args.base} → {args.to}", base=start, tree=end,
                           files=changes(start, end), tasks=[], refs={}, issues=[], checks={}))


def staged(v):
    plan = load_plan(v)
    base = plan["基线"]
    git("merge-base", "--is-ancestor", base, "HEAD")
    require(not git("diff", "--name-only", "--"), "存在未暂存的改动。请先用 git diff 核对，再选择要暂存的文件")
    not_added = git("ls-files", "--others", "--exclude-standard", "-z").split("\0")
    for f in not_added:
        if (f.endswith(".tex") or (f.startswith(("工具/", "维护/", "icons/"))
                and f.endswith((".py", ".png", ".json", ".html"))) or f.endswith("-索引.json")):
            raise ValueError(f"尚未纳入 Git 的输入文件 {f}，请先确认是否加入")
    track = ledger(v).relative_to(ROOT).as_posix()
    tree = git("write-tree")
    require(git("show", tree + ":" + track).replace("\r\n", "\n").lstrip("\ufeff") == read(ledger(v)).strip(), "任务未暂存")
    return plan, tree


def changed_topics(base, pages):
    """逐小节对照，避免改同一文件的另一页就被视为一项任务已完成。"""
    known = set(git("ls-tree", "--name-only", base).splitlines())
    originals = {}
    for name in {pg.file for pg in pages.values()} & known:
        text = re.sub(r"(?m)(?<!\\)%.*$", "", git("show", base + ":" + name).replace("\r\n", "\n"))
        hits = list(TOPIC.finditer(text))
        for i, m in enumerate(hits):
            end = hits[i+1].start() if i+1 < len(hits) else len(text)
            originals[m[1]] = text[m.start():end].strip()
    return {k for k, pg in pages.items() if originals.get(k) != pg.text.strip()}


def audit(v, pdf=False):
    plan, tree = staged(v)
    checks = build() if pdf else check()
    issues = problems(plan)
    files = changes(plan["基线"], tree)
    pages = topics()
    changed = changed_topics(plan["基线"], pages)
    checks["改动页签"] = sorted(changed)
    covered = set()
    for task in plan["任务"]:
        if task["状态"] != "已修订":
            continue
        matched = changed.intersection(task["页签"])
        covered.update(matched)
        if not matched:
            issues.append(task["编号"] + " 标记为已修订，但所列主题均未变动，请核对")
        elif not any(set(task["依据"]).intersection(pages[k].sources) for k in matched):
            issues.append(task["编号"] + " 的改动主题中未引用所列依据，请核对")
    # 全书索引和版本标注由工具更新。其他正文变化提示由人判定影响范围。
    checks["待留意页签"] = sorted(changed - covered - {"sources", "links"})
    require(staged(v)[1] == tree, "检查期间候选稿有变动，请重试")
    ref_ids = {code for task in plan["任务"] for code in task["依据"]}
    return dict(mode="review", title=v, base=plan["基线"], tree=tree, files=files, tasks=plan["任务"],
                refs={k: row[1:] for k, row in sources().items() if k in ref_ids},
                issues=issues, checks=checks)


def review(args):
    data = audit(args.version, args.pdf)
    return emit(OUTPUT/args.version/"审阅.html", data)


def verify(args):
    decision = json.loads(read(args.decision))
    data = audit(args.version, args.pdf)
    require(decision.get("format") == 1 and decision.get("mode") == "review" and
            decision.get("base") == data["base"] and decision.get("tree") == data["tree"] and
            decision.get("version") == args.version, "审阅记录与当前 Git 内容不符，请重新生成审阅页")
    want = {f["name"] for f in data["files"]}
    verdicts = decision["files"]
    require(isinstance(verdicts, dict) and set(verdicts) == want, "审阅范围与候选文件不符")
    name = decision["reviewer"].strip()
    require(name, "缺少审阅人")
    issues = data["issues"]
    comments = {}
    for filename, row in verdicts.items():
        if row.get("state") != "通过":
            issues.append(f"{filename} 尚未通过")
        if row.get("comment"):
            comments[filename] = row["comment"]
    return {"通过": not issues, "审阅人": name, "文件数": len(want), "暂存树": data["tree"],
            "待处理": issues, "评语": comments, "说明": "只校验内容、记录与范围的一致性，不验证签名，不执行提交。"}
