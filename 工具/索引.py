"""按当前版本索引生成两份 TeX 条目与一份可点击的来源清单。"""
from maint.book import current, sync

if __name__ == "__main__":
    sync()
    print(f"已同步 {current()} 来源索引。")
