"""创建 SQLite 表并导入虚构样例。

从项目根目录运行：
    python database/init_db.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 直接执行本文件时，先将项目根目录加入模块搜索路径。
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data.sample_data.seed import seed_sample_data  # noqa: E402
from database.db import SessionLocal, init_database  # noqa: E402


def initialize_database(*, seed: bool = True, reset_sample: bool = False) -> int:
    init_database()
    if not seed:
        return 0
    with SessionLocal() as session:
        return seed_sample_data(session, reset=reset_sample)


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化公章工单智能统筹 Agent 数据库")
    parser.add_argument("--no-seed", action="store_true", help="仅创建数据库表，不导入样例")
    parser.add_argument("--reset-sample", action="store_true", help="重建 30 条 V1.1 虚构样例")
    args = parser.parse_args()
    created = initialize_database(seed=not args.no_seed, reset_sample=args.reset_sample)
    print(f"数据库初始化完成；本次新增虚构样例 {created} 条。")


if __name__ == "__main__":
    main()
