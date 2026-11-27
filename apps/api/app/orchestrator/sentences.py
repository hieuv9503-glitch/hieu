import re

_END = re.compile(r"(?<=[.!?…])\s+|\n+")


class SentenceBuffer:
    """Gom token LLM thành câu hoàn chỉnh để đẩy sang TTS sớm nhất có thể."""

    def __init__(self, min_len: int = 25):
        self.buf, self.min_len = "", min_len

    def push(self, tok: str) -> list[str]:
        self.buf += tok
        out = []
        while True:
            for m in _END.finditer(self.buf):
                if m.start() >= self.min_len:
                    out.append(self.buf[:m.start()].strip())
                    self.buf = self.buf[m.end():]
                    break
            else:
                return [s for s in out if s]

    def flush(self) -> list[str]:
        rest, self.buf = self.buf.strip(), ""
        return [rest] if rest else []


def speakable(text: str) -> str:
    """Bỏ markdown và ký hiệu trích dẫn [1] trước khi đưa vào TTS."""
    text = re.sub(r"\[\d+\]", "", text)
    text = re.sub(r"[*_`#>]+", "", text)
    return re.sub(r"\s+", " ", text).strip()
