"""Small, deterministic checks; citation validity does not prove factual support."""
import math
import re


def validate_vectors(vectors, expected_count: int, dimension: int = 1024) -> None:
    if len(vectors) != expected_count:
        raise RuntimeError("embedding 返回条数不匹配，索引未更新")
    for vector in vectors:
        if (vector is None or len(vector) != dimension
                or not all(math.isfinite(v) for v in vector)
                or not any(v != 0 for v in vector)):
            raise RuntimeError(f"embedding 必须为 {dimension} 维有限非零向量，索引未更新")


def check_citations(answer: str, evidence: list[dict]) -> dict:
    if re.fullmatch(r"\s*未找到[。.!！]?\s*", answer):
        return {"answer": "未找到", "evidence": [], "citation_status": "not_found"}
    referenced = {int(n) for n in re.findall(r"\[(\d+)\]", answer)}
    valid = {e["index"] for e in evidence}
    if not referenced or not referenced <= valid:
        return {"answer": "回答缺少有效引用，请重新提问或查看候选片段。", "evidence": [],
                "citation_status": "invalid"}
    return {"answer": answer.strip(),
            "evidence": [e for e in evidence if e["index"] in referenced],
            "citation_status": "valid"}
