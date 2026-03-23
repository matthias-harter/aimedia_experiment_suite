from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from a2m.common.config import DEFAULT_OUTPUT_DIRNAME
from .api import OpenAIConfig, OpenAIResponsesClient
from .chunking import Chunk, build_chunks
from .io import MergedCodebase, find_latest_merged_file, load_merged_codebase
from .prompts import MAP_SYSTEM_PROMPT, REDUCE_SYSTEM_PROMPT


@dataclass
class ChunkResult:
    chunk_index: int
    file_count: int
    char_count: int
    paths: list[str]
    output_file: str
    response_id: str | None = None


@dataclass
class ReverseEngineeringReport:
    root: str
    merged_file: str
    created_at: str
    batch_dir: str
    model: str
    effort: str
    verbosity: str
    chunk_count: int
    draft_rtm_file: str
    manifest_file: str
    chunk_results: list[ChunkResult] = field(default_factory=list)


class ReverseEngineeringPipeline:
    def __init__(
        self,
        *,
        root: Path,
        client: OpenAIResponsesClient,
        output_dir: Path | None = None,
        merged_file: Path | None = None,
        max_chunk_chars: int = 250_000,
        map_max_output_tokens: int = 25_000,
        reduce_max_output_tokens: int = 35_000,
        force: bool = False,
    ) -> None:
        self.root = root.resolve()
        self.client = client
        self.output_dir = (output_dir or (self.root / DEFAULT_OUTPUT_DIRNAME)).resolve()
        self.merged_file = merged_file.resolve() if merged_file else find_latest_merged_file(self.root, self.output_dir)
        self.max_chunk_chars = max_chunk_chars
        self.map_max_output_tokens = map_max_output_tokens
        self.reduce_max_output_tokens = reduce_max_output_tokens
        self.force = force

    def dry_inspect(self) -> tuple[MergedCodebase, list[Chunk]]:
        codebase = load_merged_codebase(self.merged_file)
        chunks = build_chunks(codebase, self.max_chunk_chars)
        return codebase, chunks

    def run(self) -> ReverseEngineeringReport:
        codebase, chunks = self.dry_inspect()
        repo_name = self.root.name
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        batch_dir = self.output_dir / f"reverse-{repo_name}-{stamp}"
        chunk_dir = batch_dir / "chunk_outputs"
        chunk_dir.mkdir(parents=True, exist_ok=True)
        draft_file = batch_dir / "requirements_rtm_raw.md"
        manifest_file = batch_dir / "phase2_manifest.json"
        reduce_input_file = batch_dir / "reduce_input.md"

        report = ReverseEngineeringReport(
            root=str(self.root),
            merged_file=str(self.merged_file),
            created_at=datetime.now().isoformat(timespec="seconds"),
            batch_dir=str(batch_dir),
            model=self.client.config.model,
            effort=self.client.config.effort,
            verbosity=self.client.config.verbosity,
            chunk_count=len(chunks),
            draft_rtm_file=str(draft_file),
            manifest_file=str(manifest_file),
        )

        map_outputs: list[str] = []
        original_max_output = self.client.config.max_output_tokens

        for chunk in chunks:
            chunk_file = chunk_dir / f"chunk_{chunk.index:03d}.md"
            response_meta_file = chunk_dir / f"chunk_{chunk.index:03d}_response.json"
            if chunk_file.exists() and not self.force:
                text = chunk_file.read_text(encoding="utf-8")
                response_id = None
            else:
                self.client.config.max_output_tokens = self.map_max_output_tokens
                text, raw = self.client.create_markdown(
                    MAP_SYSTEM_PROMPT,
                    self._build_map_input(codebase, chunk, len(chunks)),
                )
                chunk_file.write_text(text, encoding="utf-8")
                response_meta_file.write_text(json.dumps(raw, indent=2, ensure_ascii=False), encoding="utf-8")
                response_id = raw.get("id") if isinstance(raw, dict) else None
            map_outputs.append(chunk_file.read_text(encoding="utf-8"))
            report.chunk_results.append(
                ChunkResult(
                    chunk_index=chunk.index,
                    file_count=chunk.file_count,
                    char_count=chunk.char_count,
                    paths=chunk.paths,
                    output_file=str(chunk_file),
                    response_id=response_id,
                )
            )
            manifest_file.write_text(json.dumps(asdict(report), indent=2, ensure_ascii=False), encoding="utf-8")

        reduce_input = self._build_reduce_input(codebase, map_outputs)
        reduce_input_file.write_text(reduce_input, encoding="utf-8")

        self.client.config.max_output_tokens = self.reduce_max_output_tokens
        final_text, final_raw = self.client.create_markdown(REDUCE_SYSTEM_PROMPT, reduce_input)
        draft_file.write_text(final_text, encoding="utf-8")
        final_response_file = batch_dir / "final_response.json"
        final_response_file.write_text(json.dumps(final_raw, indent=2, ensure_ascii=False), encoding="utf-8")
        manifest_file.write_text(json.dumps(asdict(report), indent=2, ensure_ascii=False), encoding="utf-8")

        stable_targets = {
            self.output_dir / "requirements_rtm_raw.md": draft_file,
            self.output_dir / "phase2_manifest.json": manifest_file,
            self.output_dir / "reduce_input.md": reduce_input_file,
            self.output_dir / "final_response.json": final_response_file,
        }
        for target, source in stable_targets.items():
            if target.resolve() == source.resolve():
                continue
            shutil.copy2(source, target)

        self.client.config.max_output_tokens = original_max_output
        return report

    @staticmethod
    def _build_map_input(codebase: MergedCodebase, chunk: Chunk, total_chunks: int) -> str:
        lines = [
            f"PROJECT_ROOT: {codebase.root or 'unknown'}\n",
            f"MERGED_FILE: {codebase.merged_file}\n",
            f"TOTAL_CHUNKS: {total_chunks}\n",
            f"CURRENT_CHUNK: {chunk.index}\n",
            f"FILES_IN_CHUNK: {chunk.file_count}\n",
            f"CHAR_COUNT: {chunk.char_count}\n",
            "FOCUS: Extrahiere Requirements-Kandidaten, keine bloßen Codebeobachtungen.\n\n",
            chunk.render_for_model(),
        ]
        return "".join(lines)

    @staticmethod
    def _build_reduce_input(codebase: MergedCodebase, chunk_markdowns: list[str]) -> str:
        lines = [
            f"PROJECT_ROOT: {codebase.root or 'unknown'}\n",
            f"MERGED_FILE: {codebase.merged_file}\n",
            f"CHUNK_ANALYSIS_COUNT: {len(chunk_markdowns)}\n\n",
        ]
        for idx, markdown in enumerate(chunk_markdowns, start=1):
            lines.extend([f"# CHUNK {idx}\n", markdown, "\n\n"])
        return "".join(lines)


def build_client(*, model: str, effort: str, verbosity: str, api_key: str | None = None, max_output_tokens: int = 10_000) -> OpenAIResponsesClient:
    key = api_key or OpenAIResponsesClient.resolve_api_key()
    cfg = OpenAIConfig(model=model, effort=effort, verbosity=verbosity, max_output_tokens=max_output_tokens)
    return OpenAIResponsesClient(api_key=key, config=cfg)
