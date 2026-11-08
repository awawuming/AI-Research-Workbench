"""恢复演练（R15 验收）：把最新备份恢复到临时库 arw_drill，逐表对比行数。

用法：backend/.venv/Scripts/python.exe scripts/restore_drill.py
通过标准：arw 与 arw_drill 每张表行数一致。
"""
from __future__ import annotations

import glob
import os
import subprocess
import sys

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(cmd: list[str], **kw) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print(f"命令失败: {' '.join(cmd)}\n{r.stderr[:500]}")
        sys.exit(1)
    return r.stdout


def main() -> None:
    dumps = sorted(glob.glob(os.path.join(PROJECT, "data", "backups", "arw_*.dump")))
    if not dumps:
        print("没有备份文件（先运行 scripts/backup.bat）")
        sys.exit(1)
    dump = dumps[-1]
    print(f"使用最新备份: {os.path.basename(dump)}")

    # 1) 干净的临时库
    run(["docker", "exec", "arw-postgres", "psql", "-U", "arw", "-d", "postgres", "-c",
         "DROP DATABASE IF EXISTS arw_drill;"])
    run(["docker", "exec", "arw-postgres", "psql", "-U", "arw", "-d", "postgres", "-c",
         "CREATE DATABASE arw_drill;"])

    # 2) 拷入并恢复
    name = os.path.basename(dump)
    run(["docker", "cp", dump, f"arw-postgres:/tmp/{name}"])
    run(["docker", "exec", "arw-postgres", "pg_restore", "-U", "arw", "-d", "arw_drill",
         "--no-owner", f"/tmp/{name}"])

    # 3) pgvector 扩展（pg_restore 不含库级扩展时补齐）
    run(["docker", "exec", "arw-postgres", "psql", "-U", "arw", "-d", "arw_drill", "-c",
         "CREATE EXTENSION IF NOT EXISTS vector;"])

    # 4) 逐表行数对比
    tables = ["research_workspace", "research_topic", "paper", "paper_file",
              "document_version", "paper_metadata", "paper_topic", "tag", "paper_tag",
              "parsed_document", "paper_section", "paper_chunk", "processing_job"]
    ok = True
    for t in tables:
        live = run(["docker", "exec", "arw-postgres", "psql", "-U", "arw", "-d", "arw",
                    "-tAc", f"SELECT count(*) FROM {t};"]).strip()
        drill = run(["docker", "exec", "arw-postgres", "psql", "-U", "arw", "-d", "arw_drill",
                     "-tAc", f"SELECT count(*) FROM {t};"]).strip()
        mark = "✓" if live == drill else "✗"
        if live != drill:
            ok = False
        print(f"  {mark} {t}: live={live} drill={drill}")

    # 5) 清理
    run(["docker", "exec", "arw-postgres", "psql", "-U", "arw", "-d", "postgres", "-c",
         "DROP DATABASE arw_drill;"])

    print("恢复演练:", "PASS ✓" if ok else "FAIL ✗（检查上方差异）")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
