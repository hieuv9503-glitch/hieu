import re


def _windows(p: str, size: int, overlap: int) -> list[str]:
    out, i = [], 0
    while i < len(p):
        j = min(i + size, len(p))
        if j < len(p):
            k = p.rfind(" ", i + size // 2, j)
            if k > 0:
                j = k
        out.append(p[i:j].strip())
        if j >= len(p):
            break
        i = max(j - overlap, i + 1)
    return [w for w in out if w]


def chunk_text(text: str, size: int = 1000, overlap: int = 150) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        if len(p) > size:
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.extend(_windows(p, size, overlap))
        elif len(cur) + len(p) + 2 <= size:
            cur = f"{cur}\n\n{p}" if cur else p
        else:
            chunks.append(cur)
            cur = p
    if cur:
        chunks.append(cur)
    return chunks
