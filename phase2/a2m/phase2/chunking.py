from __future__ import annotations

from dataclasses import dataclass

from .io import CodeBlock, MergedCodebase


@dataclass
class Chunk:
    index: int
    blocks: list[CodeBlock]

    @property
    def char_count(self) -> int:
        return sum(block.char_count for block in self.blocks)

    @property
    def file_count(self) -> int:
        return len(self.blocks)

    @property
    def paths(self) -> list[str]:
        return [block.path for block in self.blocks]

    def render_for_model(self) -> str:
        lines = [
            f"CHUNK_INDEX: {self.index}\n",
            f"FILE_COUNT: {self.file_count}\n",
            f"CHAR_COUNT: {self.char_count}\n\n",
        ]
        for block in self.blocks:
            lines.extend(
                [
                    "========== FILE BEGIN ==========\n",
                    f"PATH: {block.path}\n",
                    f"SIZE_BYTES: {block.size_bytes}\n",
                    f"ENCODING: {block.encoding}\n",
                    "CONTENT:\n",
                    block.content,
                    "\n========== FILE END ==========\n\n",
                ]
            )
        return "".join(lines)


def build_chunks(codebase: MergedCodebase, max_chunk_chars: int = 250_000) -> list[Chunk]:
    max_chunk_chars = max(20_000, max_chunk_chars)
    chunks: list[Chunk] = []
    current: list[CodeBlock] = []
    current_chars = 0

    for block in codebase.blocks:
        block_chars = max(1, block.char_count)
        if current and current_chars + block_chars > max_chunk_chars:
            chunks.append(Chunk(index=len(chunks) + 1, blocks=current))
            current = []
            current_chars = 0

        if block_chars > max_chunk_chars and not current:
            chunks.append(Chunk(index=len(chunks) + 1, blocks=[block]))
            continue

        current.append(block)
        current_chars += block_chars

    if current:
        chunks.append(Chunk(index=len(chunks) + 1, blocks=current))
    return chunks
