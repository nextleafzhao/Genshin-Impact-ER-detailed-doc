"""只改当前版的标识和编译入口。正文陈述、历史版号和章节编号留给编辑核对。"""
from datetime import date
import difflib
import re
import tempfile

from .book import MAIN, ROOT, OUTPUT, check, current, read, render_index, require, sources, write
from .plan import git, load_plan


def prepare(args):
    v = args.version
    plan = load_plan(v)
    old = current()
    require(plan["原版本"] == old and v != old, "仅在升版前执行一次。勘误可直接编辑正文")
    when = date.fromisoformat(args.date)
    title = args.title.strip()
    require(title and not re.search(r"[\r\n\\~#%{}&_$^]", title), "版本标题为空或含 TeX 控制字符")
    check()
    stamp = f"{when.year} 年 {when.month} 月 {when.day} 日"
    s = re.escape(old)
    before, after = {}, {}

    def sub(name, pattern, replacement):
        if name not in before:
            before[name] = read(ROOT/name)
            after[name] = before[name]
        after[name], count = re.subn(pattern, lambda m: replacement, after[name])
        require(count == 1, f"{name} 应命中 1 次，实际命中 {count} 次。请核对 {pattern}")

    sub("part1.tex", r"\\hfill " + s + r"\\quad [^\\\n]+\\par", r"\hfill " + v + r"\quad " + title + r"\par")
    sub("part1.tex", r"\\hfill [^\\\n]+\\quad \d{4}\.\d\d\.\d\d\\par",
        r"\hfill 审阅稿\quad " + when.strftime("%Y.%m.%d") + r"\par")
    sub("preamble.tex", "详解 · 原神 " + s + "}", "详解 · 原神 " + v + "}")
    sub("preamble.tex", r"原神 \\textbf\{" + s + "}", r"原神 \textbf{" + v + "}")
    sub("preamble.tex", r"伤害计算（[^）]+）", "伤害计算（审阅稿）")
    for prefix, suffix in [("截至 ", " 可通过课业"), ("截至 ", " 的天赋文字"), ("{starroles}{", " 可开启")]:
        sub("part2.tex", re.escape(prefix + old + suffix), prefix + v + suffix)
    sub("part6.tex", "版本截止《原神》" + s + r"，核对日期 [^。\n]+", f"版本截止《原神》{v}，核对日期 {stamp}")
    sub("README.md", r"^# 元素反应机制详解（原神 [^）]+）", f"# 元素反应机制详解（原神 {v} 版审阅稿）")
    sub("README.md", r"本版以「[^」]+」为数据边界，核对日期为 [^。]+", f"本版以「{title}」为数据边界，核对日期为 {stamp}")
    for name in (MAIN.format(old), f"详解-{old}版.pdf", f"调研/{old}-索引.json", f"调研/05-{old}来源.md"):
        after["README.md"] = after["README.md"].replace(name, name.replace(old, v))
    before[MAIN.format(old)] = read(ROOT/MAIN.format(old))
    after[MAIN.format(v)] = before[MAIN.format(old)]
    after[f"调研/{v}-索引.json"] = read(ROOT/"调研"/f"{old}-索引.json")
    after[f"调研/05-{v}来源.md"] = render_index(v, sources())[f"调研/05-{v}来源.md"]
    new = after.keys() - before.keys()
    for name in new:
        require(not (ROOT/name).exists(), f"目标已存在，未覆盖 {name}")
    changed = sorted(before.keys() | after.keys())
    diff = []
    for name in changed:
        diff.extend(difflib.unified_diff(before.get(name, "").splitlines(True),
                                         after.get(name, "").splitlines(True), "a/"+name, "b/"+name))
    path = OUTPUT / v / "升版预览.diff"
    write(path, "".join(diff))
    if args.write:
        require(git("branch", "--show-current") not in ("", "main"),
                "请切到维护工作分支再写入，main 与分离头仅预览")
        for name in before:
            require(not (ROOT/name).is_symlink(), f"拒绝写入符号链接 {name}")
        require(not git("status", "--porcelain", "--", *changed), "相关文件有未提交改动，请先核对并保存")
        # 先写临时文件。任一步骤失败，恢复写入前的内容。
        backups = {n: (ROOT/n).read_bytes() for n in before}
        with tempfile.TemporaryDirectory(dir=ROOT) as td:
            from pathlib import Path
            temp = Path(td)
            for n, text in after.items():
                write(temp/n, text)
            try:
                for n in after:
                    (temp/n).replace(ROOT/n)
                (ROOT/MAIN.format(old)).unlink()
                check()
            except BaseException:
                for n in new:
                    (ROOT/n).unlink(missing_ok=True)
                for n, data in backups.items():
                    (ROOT/n).write_bytes(data)
                raise
    return {"预览": str(path), "写入工作区": args.write, "涉及文件": changed,
            "下一步": "核对首页版本摘要、成员表、版本沿革、历史条目、页码及正文里的旧版范围，不要全局替换。"}
