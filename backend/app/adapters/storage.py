"""blob 存储：sha256 命名、两级散列分片、只读（DATA-MODEL §3）。

属于适配层：不知道任何业务实体，只管字节的存取与校验。
"""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path


class BlobStore:
    def __init__(self, data_dir: Path):
        self.blobs_dir = Path(data_dir) / "blobs"
        self.exports_dir = Path(data_dir) / "exports"
        self.derived_dir = Path(data_dir) / "derived"

    # ---- 写入（仅导入时调用一次；之后只读） ----
    def put_bytes(self, content: bytes) -> tuple[str, str]:
        """写入内容，返回 (sha256, 相对路径)。同一内容幂等。"""
        sha = hashlib.sha256(content).hexdigest()
        rel = f"blobs/{sha[:2]}/{sha[2:4]}/{sha}.pdf"
        dest = Path(self.blobs_dir).parent / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".tmp")
        if not dest.exists():
            tmp.write_bytes(content)
            tmp.replace(dest)  # 原子落盘
        return sha, rel

    def put_bytes_verify(self, content: bytes, sha256: str) -> str:
        """按已知 sha256 落盘（用于数据库里已有记录但文件缺失的修复）。"""
        rel = f"blobs/{sha256[:2]}/{sha256[2:4]}/{sha256}.pdf"
        dest = Path(self.blobs_dir).parent / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            actual = hashlib.sha256(content).hexdigest()
            if actual != sha256:
                raise ValueError(f"sha256 不匹配: 期望 {sha256}, 实际 {actual}")
            tmp = dest.with_suffix(".tmp")
            tmp.write_bytes(content)
            tmp.replace(dest)
        return rel

    # ---- 读取 ----
    def resolve(self, rel_path: str) -> Path:
        return Path(self.blobs_dir).parent / rel_path

    def exists(self, rel_path: str) -> bool:
        return self.resolve(rel_path).exists()

    def size(self, rel_path: str) -> int:
        return self.resolve(rel_path).stat().st_size

    def delete(self, rel_path: str) -> None:
        """仅 purge 流程使用（P2+）；当前保留实现以便测试。"""
        p = self.resolve(rel_path)
        if p.exists():
            p.unlink()
        for parent in (p.parent, p.parent.parent):
            try:
                parent.rmdir()
            except OSError:
                break

    # ---- 导出 ----
    def export_target(self, name: str) -> Path:
        d = self.exports_dir / name
        d.mkdir(parents=True, exist_ok=True)
        return d
