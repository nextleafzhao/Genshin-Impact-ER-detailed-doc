"""原神元素反应文档的维护入口，Python 3.10+。"""
import argparse
import json
from pathlib import Path
import sys
from maint import book, plan, prepare, review


def parser():
    cli = argparse.ArgumentParser(description="查找受影响的章节，维护版本和来源，交给人审阅 Git 差异。")
    cli.add_argument("--json", action="store_true", help="向 Agent 返回结构化结果，放在子命令前")
    cmds = cli.add_subparsers(dest="command", required=True, title="可用操作")

    def command(name, help_text, handler, version=False):
        sub = cmds.add_parser(name, help=help_text, description=help_text)
        if version:
            sub.add_argument("version", help="目标版本，如 7.3")
        sub.set_defaults(handler=handler)
        return sub

    command("check", "校验当前源码、资料索引、交叉引用与数值", lambda _: book.check())
    command("build", "校验并双遍编译到 .维护/当前版本/预览.pdf", lambda _: book.build())
    sub = command("find", "从正文、来源编号与机制关联规则定位章节", lambda a: plan.impact(a.query))
    sub.add_argument("query", help="角色名、关键词、页签或资料编号，如 星扩散、B5")
    sub = command("plan", "新建版本任务清单与影响分析，已有清单不覆盖", plan.make_plan, True)
    sub.add_argument("--notes", type=Path, help="本地 UTF-8 公告摘录，每个非空行对应一项")
    sub.add_argument("--character", action="append", default=[], help="新角色名，可重复指定")
    sub.add_argument("--mechanic", action="append", default=[], help="新机制名，可重复指定")
    command("impact", "根据现有任务重新生成影响清单", lambda a: plan.guide(a.version), True)
    sub = command("prepare", "预览升版差异，提供 --write 才写入", prepare.prepare, True)
    sub.add_argument("--title", required=True, help="经核对的正式版本标题")
    sub.add_argument("--date", required=True, help="核对日期 YYYY-MM-DD")
    sub.add_argument("--write", action="store_true", help="写入独立工作分支，保留旧版资料清单")
    sub = command("source", "预览新增来源和任务关联，提供 --write 才写入", plan.add_source, True)
    sub.add_argument("group", choices=list(book.HEADS), help="A 公告、B 规则、C 角色、D 实测")
    sub.add_argument("--task", action="append", required=True, help="任务编号，如 T01，可重复")
    for flag, tip in [("title", "组标题"), ("note", "支持什么结论"), ("label", "简短链接名"), ("url", "原文 HTTPS 链接")]:
        sub.add_argument("--"+flag, required=True, help=tip)
    sub.add_argument("--write", action="store_true", help="写入索引、任务及生成文件")
    sub = command("compare", "生成两个 Git 提交之间的离线对照页", review.compare)
    sub.add_argument("base", help="起点提交、分支或标签")
    sub.add_argument("to", help="终点提交、分支或标签")
    for name, help_text, handler in [("review", "为暂存区生成离线审阅页", review.review),
                                     ("verify", "核对人工导出的决定与当前暂存内容", review.verify)]:
        sub = command(name, help_text, handler, True)
        sub.add_argument("--pdf", action="store_true", help="同时执行 XeLaTeX 排版检查")
        if name == "verify":
            sub.add_argument("decision", type=Path, help="人工导出的审阅记录 JSON")
    return cli


def main():
    args = parser().parse_args()
    try:
        result = args.handler(args)
        if args.json:
            print(book.dump(result), end="")
        elif args.command == "find":
            for pg in result["涉及主题"]:
                print(f"{pg['位置']}  {pg['页签']}  {pg['标题']}  {'、'.join(pg['资料'])}")
            for hint in result["检查项"]:
                print("·", hint)
        else:
            for key, value in result.items():
                if isinstance(value, (dict, list)):
                    value = json.dumps(value, ensure_ascii=False)
                print(f"{key}　{value}")
        return int(bool(result.get("待处理")))
    except (ValueError, TypeError, KeyError, IndexError, OSError, AttributeError) as e:
        if args.json:
            print(book.dump({"错误": str(e)}), end="")
        else:
            print(f"未完成　{e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    if sys.version_info < (3, 10):
        raise SystemExit("需要 Python 3.10 或更高版本")
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
