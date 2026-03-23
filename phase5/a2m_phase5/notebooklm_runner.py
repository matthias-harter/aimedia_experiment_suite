from __future__ import annotations

import asyncio
import inspect
import json
import traceback
from pathlib import Path
from typing import Any, Iterable, Sequence

from rich.console import Console

from .control_profile import normalize_profile_for_phase5
from .instructions import (
    build_audio_instructions,
    build_data_table_instructions,
    build_flashcards_instructions,
    build_infographic_instructions,
    build_notebook_config_prompt,
    build_quiz_instructions,
    build_report_append,
    build_report_custom_prompt,
    build_report_description,
    build_report_title,
    build_slide_instructions,
    build_video_instructions,
    load_context_profile,
)
from .models import ArtifactResult, Phase5Inputs, UploadedSource


console = Console()


class Phase5Error(RuntimeError):
    pass


async def create_client(auth_storage: Path | None = None):
    from notebooklm import NotebookLMClient

    if auth_storage:
        return await NotebookLMClient.from_storage(str(auth_storage))
    return await NotebookLMClient.from_storage()


def _enum_or_str(enum_name: str, member_name: str, fallback: Any) -> Any:
    for module_name in ("notebooklm", "notebooklm.rpc", "notebooklm.types"):
        try:
            module = __import__(module_name, fromlist=[enum_name])  # type: ignore
            enum_cls = getattr(module, enum_name)
            return getattr(enum_cls, member_name)
        except Exception:
            continue
    return fallback


def installed_notebooklm_meta() -> dict[str, Any]:
    meta: dict[str, Any] = {}
    try:
        import notebooklm  # type: ignore

        meta["version"] = getattr(notebooklm, "__version__", None)
        meta["module"] = str(getattr(notebooklm, "__file__", ""))
    except Exception as exc:  # noqa: BLE001
        meta["import_error"] = str(exc)
    return meta


def _signature_of(callable_obj: Any) -> str | None:
    try:
        return str(inspect.signature(callable_obj))
    except Exception:
        return None


def _supports_var_kwargs(callable_obj: Any) -> bool:
    try:
        sig = inspect.signature(callable_obj)
    except (TypeError, ValueError):
        return False
    return any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())


def _supports_kwarg(callable_obj: Any, name: str) -> bool:
    try:
        sig = inspect.signature(callable_obj)
    except (TypeError, ValueError):
        return False
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
        return True
    return name in sig.parameters


def _artifact_method(client: Any, name: str):
    method = getattr(client.artifacts, name, None)
    if method is None or not callable(method):
        raise Phase5Error(f"Die installierte notebooklm-Version unterstützt '{name}' nicht.")
    return method


def _pick_supported_key(callable_obj: Any, aliases: Sequence[str]) -> str | None:
    for alias in aliases:
        if _supports_kwarg(callable_obj, alias):
            return alias
    return None


def _format_pref_line(label: str, value: Any) -> str:
    if isinstance(value, str):
        text = value
    else:
        text = str(value)
    return f"Preferred {label}: {text}."


def _augment_text(base: str | None, extra_lines: Iterable[str | None]) -> str:
    text = (base or "").strip()
    lines = [line.strip() for line in extra_lines if line and str(line).strip()]
    if not lines:
        return text
    if text:
        text += "\n\n"
    text += "Formatting preferences:\n- " + "\n- ".join(lines)
    return text


def _common_kwargs(callable_obj: Any, source_ids: Sequence[str], language: str) -> tuple[dict[str, Any], list[str]]:
    kwargs: dict[str, Any] = {}
    fallback_lines: list[str] = []
    if _supports_kwarg(callable_obj, "source_ids"):
        kwargs["source_ids"] = list(source_ids)
    if _supports_kwarg(callable_obj, "language"):
        kwargs["language"] = language
    else:
        fallback_lines.append(f"Output language: {language}.")
    return kwargs, fallback_lines


def _add_option_or_fallback(
    callable_obj: Any,
    kwargs: dict[str, Any],
    fallback_lines: list[str],
    label: str,
    value: Any,
    aliases: Sequence[str],
) -> None:
    key = _pick_supported_key(callable_obj, aliases)
    if key:
        kwargs[key] = value
    else:
        fallback_lines.append(_format_pref_line(label, value))


def _build_text_candidates(
    callable_obj: Any,
    text: str,
    common_kwargs: dict[str, Any],
    *,
    preferred_keys: Sequence[str] = ("instructions", "description", "prompt"),
) -> list[dict[str, Any]]:
    keys = [key for key in preferred_keys if _supports_kwarg(callable_obj, key)]
    if not keys:
        return [dict(common_kwargs)]
    return [{**common_kwargs, key: text} for key in keys]


def _flatten_strings(value: Any) -> list[str]:
    found: list[str] = []
    if isinstance(value, str):
        found.append(value)
    elif isinstance(value, dict):
        for item in value.values():
            found.extend(_flatten_strings(item))
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            found.extend(_flatten_strings(item))
    return found


def _artifact_status_from_result(result: Any) -> Any:
    if isinstance(result, dict):
        task_id = result.get("task_id") or result.get("taskId")
        artifact_id = result.get("artifact_id") or result.get("artifactId") or result.get("id")
        if task_id or artifact_id:
            return type("_Status", (), {"task_id": str(task_id or ""), "artifact_id": str(artifact_id or "")})()
    else:
        task_id = getattr(result, "task_id", None) or getattr(result, "taskId", None)
        artifact_id = getattr(result, "artifact_id", None) or getattr(result, "artifactId", None) or getattr(result, "id", None)
        if task_id or artifact_id:
            return type("_Status", (), {"task_id": str(task_id or ""), "artifact_id": str(artifact_id or "")})()

    # Best-effort extraction for raw RPC responses that may return nested arrays.
    strings = [s.strip() for s in _flatten_strings(result) if str(s).strip()]
    task_candidates = [s for s in strings if any(ch.isdigit() for ch in s) and len(s) >= 6]
    if task_candidates:
        return type("_Status", (), {"task_id": str(task_candidates[0]), "artifact_id": ""})()

    raise Phase5Error(f"Artefaktaufruf lieferte keine task_id: {result!r}")


def _rpc_method_enum() -> Any:
    try:
        from notebooklm.rpc import RPCMethod  # type: ignore
        return RPCMethod
    except Exception:
        from notebooklm.rpc.types import RPCMethod  # type: ignore
        return RPCMethod


async def _generate_report_raw_rpc(
    client: Any,
    notebook_id: str,
    source_ids: Sequence[str],
    title: str,
    description: str,
    language: str,
    prompt: str,
) -> Any:
    core = getattr(client, "_core", None)
    if core is None or not hasattr(core, "rpc_call"):
        raise Phase5Error("NotebookLM-Client bietet keinen Raw-RPC-Zugriff für Report-Generierung.")

    RPCMethod = _rpc_method_enum()
    source_ids_triple = [[[sid]] for sid in source_ids]
    source_ids_double = [[sid] for sid in source_ids]
    params = [
        [2],
        notebook_id,
        [
            None,
            None,
            2,
            source_ids_triple,
            None,
            None,
            None,
            [
                None,
                [
                    title,
                    description,
                    None,
                    source_ids_double,
                    language,
                    prompt,
                    None,
                    True,
                ],
            ],
        ],
    ]
    return await core.rpc_call(
        RPCMethod.CREATE_ARTIFACT,
        params,
        source_path=f"/notebook/{notebook_id}",
        allow_null=True,
    )


async def _invoke_compat(
    callable_obj: Any,
    notebook_id: str,
    candidate_kwargs: Sequence[dict[str, Any]],
    label: str,
) -> tuple[Any, list[str]]:
    errors: list[str] = []
    seen: set[tuple[str, ...]] = set()
    signature = _signature_of(callable_obj)

    for raw in candidate_kwargs:
        kwargs = dict(raw)
        if not _supports_var_kwargs(callable_obj):
            kwargs = {k: v for k, v in kwargs.items() if _supports_kwarg(callable_obj, k)}
        keyset = tuple(sorted(kwargs.keys()))
        if keyset in seen:
            continue
        seen.add(keyset)
        try:
            result = await callable_obj(notebook_id, **kwargs)
            return result, list(keyset)
        except TypeError as exc:
            errors.append(f"{sorted(kwargs.keys())}: {exc}")
            continue

    msg = f"Inkompatible Signatur bei {label}. Erkannt: {signature}."
    if errors:
        msg += " Versuche: " + " | ".join(errors)
    raise Phase5Error(msg)


async def _download_with_optional_format(
    download_method: Any,
    notebook_id: str,
    out_path: Path,
    fmt: str | None = None,
    artifact_id: str | None = None,
) -> list[str]:
    used: list[str] = []
    base_kwargs: dict[str, Any] = {}
    if artifact_id and _supports_kwarg(download_method, "artifact_id"):
        base_kwargs["artifact_id"] = artifact_id
        used.append("artifact_id")
    if fmt:
        if _supports_kwarg(download_method, "output_format"):
            await download_method(notebook_id, str(out_path), output_format=fmt, **base_kwargs)
            used.append("output_format")
            return used
        if _supports_kwarg(download_method, "format"):
            await download_method(notebook_id, str(out_path), format=fmt, **base_kwargs)
            used.append("format")
            return used
    await download_method(notebook_id, str(out_path), **base_kwargs)
    return used


def _normalized_artifact_status(value: Any) -> str:
    if isinstance(value, bool):
        return "completed" if value else "failed"
    if isinstance(value, int):
        return "completed" if value == 3 else str(value)
    text = str(value or "").strip().lower()
    if text in {"3", "complete", "completed", "artifact_status_completed"}:
        return "completed"
    if text in {"", "none", "null"}:
        return "completed"
    return text


def _artifact_result(name: str, status_obj: Any, final_obj: Any, out_path: Path, meta: dict[str, Any] | None = None) -> ArtifactResult:
    artifact_id = _artifact_id_of(final_obj) or _artifact_id_of(status_obj)
    raw_status = getattr(final_obj, "status", "completed")
    return ArtifactResult(
        name=name,
        task_id=str(getattr(status_obj, "task_id", "")),
        output_path=out_path,
        status=_normalized_artifact_status(raw_status),
        url=getattr(final_obj, "url", None),
        artifact_id=artifact_id,
        meta=meta,
    )


def _prompt_dir(out_dir: Path) -> Path:
    path = out_dir / "prompt_audit"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _prompt_preview(text: str, limit: int = 280) -> str:
    compact = " ".join((text or "").split())
    return compact if len(compact) <= limit else compact[:limit].rstrip() + "…"


def _save_prompt_text(out_dir: Path, filename: str, text: str) -> Path:
    path = _prompt_dir(out_dir) / filename
    path.write_text((text or "").strip() + "\n", encoding="utf-8")
    return path


def audio_format_value(name: str) -> Any:
    mapping = {
        "deep-dive": ("AudioFormat", "DEEP_DIVE", "deep-dive"),
        "brief": ("AudioFormat", "BRIEF", "brief"),
        "critique": ("AudioFormat", "CRITIQUE", "critique"),
        "debate": ("AudioFormat", "DEBATE", "debate"),
    }
    enum_name, member, fallback = mapping[name]
    return _enum_or_str(enum_name, member, fallback)


def audio_length_value(name: str) -> Any:
    mapping = {
        "short": ("AudioLength", "SHORT", "short"),
        "default": ("AudioLength", "DEFAULT", "default"),
        "long": ("AudioLength", "LONG", "long"),
    }
    enum_name, member, fallback = mapping[name]
    return _enum_or_str(enum_name, member, fallback)


def report_format_value(name: str) -> Any:
    mapping = {
        "briefing-doc": ("ReportFormat", "BRIEFING_DOC", "briefing-doc"),
        "study-guide": ("ReportFormat", "STUDY_GUIDE", "study-guide"),
        "blog-post": ("ReportFormat", "BLOG_POST", "blog-post"),
        "custom": ("ReportFormat", "CUSTOM", "custom"),
    }
    enum_name, member, fallback = mapping[name]
    return _enum_or_str(enum_name, member, fallback)


def video_format_value(name: str) -> Any:
    mapping = {
        "explainer": ("VideoFormat", "EXPLAINER", "explainer"),
        "brief": ("VideoFormat", "BRIEF", "brief"),
    }
    enum_name, member, fallback = mapping[name]
    return _enum_or_str(enum_name, member, fallback)


def video_style_value(name: str) -> Any:
    mapping = {
        "auto-select": ("VideoStyle", "AUTO_SELECT", "auto-select"),
        "classic": ("VideoStyle", "CLASSIC", "classic"),
        "whiteboard": ("VideoStyle", "WHITEBOARD", "whiteboard"),
        "kawaii": ("VideoStyle", "KAWAII", "kawaii"),
        "anime": ("VideoStyle", "ANIME", "anime"),
    }
    enum_name, member, fallback = mapping[name]
    return _enum_or_str(enum_name, member, fallback)


def quiz_quantity_value(name: str) -> Any:
    mapping = {
        "fewer": ("QuizQuantity", "FEWER", "fewer"),
        "standard": ("QuizQuantity", "STANDARD", "standard"),
    }
    enum_name, member, fallback = mapping[name]
    return _enum_or_str(enum_name, member, fallback)


def quiz_difficulty_value(name: str) -> Any:
    mapping = {
        "easy": ("QuizDifficulty", "EASY", "easy"),
        "medium": ("QuizDifficulty", "MEDIUM", "medium"),
        "hard": ("QuizDifficulty", "HARD", "hard"),
    }
    enum_name, member, fallback = mapping[name]
    return _enum_or_str(enum_name, member, fallback)


def infographic_orientation_value(name: str) -> Any:
    mapping = {
        "landscape": ("InfographicOrientation", "LANDSCAPE", "landscape"),
        "portrait": ("InfographicOrientation", "PORTRAIT", "portrait"),
        "square": ("InfographicOrientation", "SQUARE", "square"),
    }
    enum_name, member, fallback = mapping[name]
    return _enum_or_str(enum_name, member, fallback)


def infographic_detail_value(name: str) -> Any:
    mapping = {
        "concise": ("InfographicDetail", "CONCISE", "concise"),
        "standard": ("InfographicDetail", "STANDARD", "standard"),
        "detailed": ("InfographicDetail", "DETAILED", "detailed"),
    }
    enum_name, member, fallback = mapping[name]
    return _enum_or_str(enum_name, member, fallback)


def slide_format_value(name: str) -> Any:
    mapping = {
        "detailed-deck": ("SlideDeckFormat", "DETAILED_DECK", "detailed-deck"),
        "presenter-slides": ("SlideDeckFormat", "PRESENTER_SLIDES", "presenter-slides"),
    }
    enum_name, member, fallback = mapping[name]
    return _enum_or_str(enum_name, member, fallback)


def slide_length_value(name: str) -> Any:
    mapping = {
        "default": ("SlideDeckLength", "DEFAULT", "default"),
        "short": ("SlideDeckLength", "SHORT", "short"),
    }
    enum_name, member, fallback = mapping[name]
    return _enum_or_str(enum_name, member, fallback)


def chat_goal_value(name: str) -> Any:
    mapping = {
        "default": ("ChatGoal", "DEFAULT", 1),
        "custom": ("ChatGoal", "CUSTOM", 2),
        "learning-guide": ("ChatGoal", "LEARNING_GUIDE", 3),
    }
    enum_name, member, fallback = mapping[name]
    return _enum_or_str(enum_name, member, fallback)


def chat_response_length_value(name: str) -> Any:
    mapping = {
        "default": ("ChatResponseLength", "DEFAULT", 1),
        "longer": ("ChatResponseLength", "LONGER", 4),
        "shorter": ("ChatResponseLength", "SHORTER", 5),
    }
    enum_name, member, fallback = mapping[name]
    return _enum_or_str(enum_name, member, fallback)


async def _configure_chat_raw_rpc(client: Any, notebook_id: str, custom_prompt: str, response_length: str) -> dict[str, Any]:
    core = getattr(client, "_core", None)
    if core is None or not hasattr(core, "rpc_call"):
        raise Phase5Error("NotebookLM-Client bietet keinen Raw-RPC-Fallback für die Chat-Konfiguration.")

    try:
        from notebooklm.rpc import RPCMethod  # type: ignore
    except Exception:
        try:
            from notebooklm.rpc.types import RPCMethod  # type: ignore
        except Exception as exc:  # noqa: BLE001
            raise Phase5Error(f"RPCMethod konnte nicht importiert werden: {exc}") from exc

    goal_array = [2, custom_prompt]
    length_code = chat_response_length_value(response_length)
    if hasattr(length_code, "value"):
        length_code = length_code.value
    params = [
        notebook_id,
        [[None, None, None, None, None, None, None, [goal_array, [length_code]]]],
    ]
    await core.rpc_call(
        RPCMethod.RENAME_NOTEBOOK,
        params,
        source_path=f"/notebook/{notebook_id}",
        allow_null=True,
    )
    return {
        "applied": True,
        "mode": "raw_rpc",
        "goal": "custom",
        "response_length": response_length,
        "used_kwargs": ["raw_rpc"],
        "raw_rpc_params_preview": [notebook_id, "[[..., chat_settings]]"],
    }


async def configure_notebook_profile(
    client: Any,
    notebook_id: str,
    project_label: str,
    context_profile: str,
    language: str,
    response_length: str,
) -> dict[str, Any]:
    custom_prompt = build_notebook_config_prompt(project_label, context_profile, language)
    chat_api = getattr(client, "chat", None)
    method = getattr(chat_api, "configure", None)

    if callable(method):
        goal_value = chat_goal_value("custom")
        response_value = chat_response_length_value(response_length)
        kwargs: dict[str, Any] = {}
        if _supports_kwarg(method, "goal"):
            kwargs["goal"] = goal_value
        if _supports_kwarg(method, "response_length"):
            kwargs["response_length"] = response_value
        if _supports_kwarg(method, "custom_prompt"):
            kwargs["custom_prompt"] = custom_prompt
        elif _supports_kwarg(method, "prompt"):
            kwargs["prompt"] = custom_prompt

        try:
            await method(notebook_id, **kwargs)
            return {
                "applied": True,
                "mode": "client.chat.configure",
                "goal": "custom",
                "response_length": response_length,
                "used_kwargs": sorted(kwargs.keys()),
            }
        except TypeError:
            pass
        except Exception as exc:  # noqa: BLE001
            console.print(f"[yellow]Warnung:[/yellow] Notebook-Konfiguration via client.chat.configure fehlgeschlagen: {exc}")

    return await _configure_chat_raw_rpc(client, notebook_id, custom_prompt, response_length)


async def wait_for_source_ready(
    client: Any,
    notebook_id: str,
    source_id: str,
    timeout: int = 900,
    poll_interval: int = 5,
) -> None:
    start = asyncio.get_running_loop().time()
    last_error: str | None = None

    while True:
        try:
            guide = await client.sources.get_guide(notebook_id, source_id)
            if isinstance(guide, dict) and guide:
                return
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)

        if asyncio.get_running_loop().time() - start > timeout:
            raise Phase5Error(
                f"Quelle {source_id} wurde nicht rechtzeitig bereit. Letzter Fehler: {last_error or 'unbekannt'}"
            )
        await asyncio.sleep(poll_interval)


async def upload_sources(
    client: Any,
    notebook_id: str,
    inputs: Phase5Inputs,
    source_timeout: int,
    source_poll_interval: int,
) -> list[UploadedSource]:
    uploaded: list[UploadedSource] = []
    path = inputs.primary_source
    console.print(f"[cyan]Upload:[/cyan] {path}")
    source = await client.sources.add_file(notebook_id, path)
    src_id = getattr(source, "id", None)
    src_title = getattr(source, "title", None)
    if not src_id:
        raise Phase5Error(f"Upload lieferte keine Source-ID für {path}")
    await wait_for_source_ready(
        client,
        notebook_id,
        src_id,
        timeout=source_timeout,
        poll_interval=source_poll_interval,
    )
    uploaded.append(UploadedSource(source_id=src_id, title=src_title, path=path))
    await asyncio.sleep(2)
    return uploaded


async def _wait_complete(client: Any, notebook_id: str, task_id: str, timeout: int, poll_interval: int) -> Any:
    task_id = str(task_id or "").strip()
    if not task_id:
        raise Phase5Error("Artefakt-Generierung lieferte keine task_id.")

    final = await client.artifacts.wait_for_completion(
        notebook_id,
        task_id,
        timeout=timeout,
        poll_interval=poll_interval,
    )
    if not getattr(final, "is_complete", False):
        raise Phase5Error(f"Artefakt-Generierung fehlgeschlagen oder Timeout: {getattr(final, 'status', 'unknown')}")
    return final


ARTIFACT_TYPE_CODES: dict[str, int] = {
    "audio": 1,
    "report": 2,
    "video": 3,
    "quiz": 4,
    "flashcards": 4,
    "mind-map": 5,
    "infographic": 7,
    "slide-deck": 8,
    "data-table": 9,
}


ARTIFACT_LIST_METHODS: dict[str, str] = {
    "audio": "list_audio",
    "report": "list_reports",
    "video": "list_video",
    "quiz": "list_quizzes",
    "flashcards": "list_flashcards",
    "infographic": "list_infographics",
    "slide-deck": "list_slide_decks",
    "data-table": "list_data_tables",
}


def _artifact_id_of(item: Any) -> str | None:
    if isinstance(item, dict):
        return item.get("id") or item.get("artifact_id") or item.get("artifactId")
    return getattr(item, "id", None) or getattr(item, "artifact_id", None) or getattr(item, "artifactId", None)


def _artifact_status_code_of(item: Any) -> Any:
    if isinstance(item, dict):
        return item.get("status")
    return getattr(item, "status", None)


def _artifact_title_of(item: Any) -> str | None:
    if isinstance(item, dict):
        return item.get("title") or item.get("name")
    return getattr(item, "title", None) or getattr(item, "name", None)


def _artifact_is_complete(item: Any) -> bool:
    status = _artifact_status_code_of(item)
    if isinstance(status, bool):
        return bool(status)
    if isinstance(status, int):
        return status == 3
    text = str(status or "").strip().lower()
    return text in {"3", "complete", "completed", "artifact_status_completed"}


def _artifact_sort_key(item: Any) -> tuple[int, int, str]:
    status = _artifact_status_code_of(item)
    if isinstance(status, int):
        score = status
    else:
        txt = str(status or "").strip().lower()
        score = 3 if txt in {"complete", "completed", "artifact_status_completed"} else 0
    updated = 0
    for key in ("updated_at", "update_time", "create_time", "created_at", "timestamp"):
        value = item.get(key) if isinstance(item, dict) else getattr(item, key, None)
        if isinstance(value, (int, float)):
            updated = max(updated, int(value))
    return (score, updated, str(_artifact_id_of(item) or ""))


def _new_artifacts(before: Sequence[Any], after: Sequence[Any]) -> list[Any]:
    before_ids = {_artifact_id_of(x) for x in before}
    return [item for item in after if _artifact_id_of(item) and _artifact_id_of(item) not in before_ids]


async def _wait_for_new_artifact(
    client: Any,
    notebook_id: str,
    artifact_name: str,
    before_items: Sequence[Any],
    timeout: int,
    poll_interval: int,
) -> Any:
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        items = await _list_existing_artifacts(client, notebook_id, artifact_name)
        new_items = _new_artifacts(before_items, items)
        if new_items:
            return sorted(new_items, key=_artifact_sort_key, reverse=True)[0]
        await asyncio.sleep(max(1, poll_interval))
    raise Phase5Error(f"Kein neues Artefakt vom Typ '{artifact_name}' innerhalb von {timeout}s gefunden.")


async def _wait_artifact_complete_by_id(
    client: Any,
    notebook_id: str,
    artifact_name: str,
    artifact_id: str,
    timeout: int,
    poll_interval: int,
) -> Any:
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        items = await _list_existing_artifacts(client, notebook_id, artifact_name)
        for item in items:
            if _artifact_id_of(item) == artifact_id:
                if _artifact_is_complete(item):
                    return item
                break
        await asyncio.sleep(max(1, poll_interval))
    raise TimeoutError(f"Artifact {artifact_id} ({artifact_name}) timed out after {timeout}s")


async def _list_existing_artifacts(client: Any, notebook_id: str, artifact_name: str) -> list[Any]:
    method_name = ARTIFACT_LIST_METHODS.get(artifact_name)
    if method_name:
        method = getattr(client.artifacts, method_name, None)
        if callable(method):
            return list(await method(notebook_id) or [])

    generic = getattr(client.artifacts, "list", None)
    if callable(generic):
        code = ARTIFACT_TYPE_CODES.get(artifact_name)
        if code is not None and _supports_kwarg(generic, "type"):
            try:
                return list(await generic(notebook_id, type=code) or [])
            except TypeError:
                pass
        try:
            items = list(await generic(notebook_id) or [])
            if code is None:
                return items
            filtered: list[Any] = []
            for item in items:
                item_type = item.get("type") if isinstance(item, dict) else getattr(item, "type", None)
                if item_type == code:
                    filtered.append(item)
            return filtered
        except Exception:
            return []

    return []


async def _cleanup_artifacts_for_retry(client: Any, notebook_id: str, artifact_name: str) -> dict[str, Any]:
    delete_method = getattr(client.artifacts, "delete", None)
    if not callable(delete_method):
        return {"supported": False, "deleted_ids": [], "error": None}

    items = await _list_existing_artifacts(client, notebook_id, artifact_name)
    deleted_ids: list[str] = []
    errors: list[str] = []
    for item in items:
        artifact_id = _artifact_id_of(item)
        if not artifact_id:
            continue
        try:
            await delete_method(notebook_id, artifact_id)
            deleted_ids.append(str(artifact_id))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{artifact_id}: {exc}")

    return {
        "supported": True,
        "deleted_ids": deleted_ids,
        "error": " | ".join(errors) if errors else None,
    }


def _failure_log_path(out_dir: Path, artifact_name: str) -> Path:
    return out_dir / f"{artifact_name.replace('-', '_')}.error.txt"


def _write_failure_log(path: Path, artifact_name: str, attempts: list[dict[str, Any]]) -> None:
    lines = [f"Artifact: {artifact_name}", "", "Attempts:"]
    for attempt in attempts:
        lines.append(f"- Attempt {attempt['attempt']}: {attempt['error_type']}: {attempt['error']}")
        if attempt.get("wait_before_retry_seconds") is not None:
            lines.append(f"  wait_before_retry_seconds: {attempt['wait_before_retry_seconds']}")
        if attempt.get("cleanup") is not None:
            lines.append(f"  cleanup: {json.dumps(attempt['cleanup'], ensure_ascii=False)}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


async def _run_artifact_with_retries(
    *,
    client: Any,
    notebook_id: str,
    artifact_name: str,
    out_dir: Path,
    retry_waits: Sequence[int],
    generator: Any,
) -> ArtifactResult:
    attempts: list[dict[str, Any]] = []
    waits = [int(x) for x in retry_waits if int(x) >= 0]
    total_attempts = len(waits) + 1

    for idx in range(total_attempts):
        if idx > 0:
            wait_seconds = waits[idx - 1]
            console.print(
                f"[yellow]{artifact_name} fehlgeschlagen.[/yellow] Neuer Versuch {idx + 1}/{total_attempts} in {wait_seconds} s..."
            )
            await asyncio.sleep(wait_seconds)
            cleanup = await _cleanup_artifacts_for_retry(client, notebook_id, artifact_name)
            if cleanup.get("deleted_ids"):
                console.print(f"[yellow]Bereinigt:[/yellow] {artifact_name}: {cleanup['deleted_ids']}")
        else:
            cleanup = None

        try:
            result = await generator()
            meta = dict(result.meta or {})
            meta["attempts"] = attempts + [{
                "attempt": idx + 1,
                "status": "success",
                "wait_before_retry_seconds": waits[idx - 1] if idx > 0 else 0,
                "cleanup": cleanup,
            }]
            meta["retry_waits_seconds"] = waits
            result.meta = meta
            return result
        except Exception as exc:  # noqa: BLE001
            error_info = {
                "attempt": idx + 1,
                "status": "failed",
                "error_type": type(exc).__name__,
                "error": str(exc),
                "wait_before_retry_seconds": waits[idx - 1] if idx > 0 else 0,
                "cleanup": cleanup,
                "traceback": "".join(traceback.format_exception_only(type(exc), exc)).strip(),
            }
            attempts.append(error_info)
            console.print(f"[yellow]Warnung:[/yellow] {artifact_name} Versuch {idx + 1}/{total_attempts} fehlgeschlagen: {exc}")

    error_path = _failure_log_path(out_dir, artifact_name)
    _write_failure_log(error_path, artifact_name, attempts)
    return ArtifactResult(
        name=artifact_name,
        task_id="",
        output_path=error_path,
        status="failed",
        url=None,
        meta={
            "attempts": attempts,
            "retry_waits_seconds": waits,
            "failure_log": str(error_path),
        },
    )


async def generate_audio(
    client: Any,
    notebook_id: str,
    source_ids: Sequence[str],
    project_label: str,
    context_profile: str,
    language: str,
    audio_format: str,
    audio_length: str,
    out_dir: Path,
    timeout: int,
    poll_interval: int,
) -> ArtifactResult:
    method = _artifact_method(client, "generate_audio")
    instructions = build_audio_instructions(project_label, context_profile, language)
    prompt_file = _save_prompt_text(out_dir, "audio_prompt.txt", instructions)
    kwargs, fallback_lines = _common_kwargs(method, source_ids, language)
    _add_option_or_fallback(method, kwargs, fallback_lines, "audio format", audio_format_value(audio_format), ["audio_format", "format"])
    _add_option_or_fallback(method, kwargs, fallback_lines, "audio length", audio_length_value(audio_length), ["audio_length", "length"])
    text = _augment_text(instructions, fallback_lines)
    candidates = _build_text_candidates(method, text, kwargs)
    status, used_kwargs = await _invoke_compat(method, notebook_id, candidates, "generate_audio")
    final = await _wait_complete(client, notebook_id, status.task_id, timeout, poll_interval)
    audio_path = out_dir / "audio_overview.m4a"
    artifact_id = _artifact_id_of(final) or _artifact_id_of(status)
    await _download_with_optional_format(client.artifacts.download_audio, notebook_id, audio_path, artifact_id=artifact_id)
    return _artifact_result("audio", status, final, audio_path, {
        "used_kwargs": used_kwargs,
        "prompt_file": str(prompt_file),
        "prompt_preview": _prompt_preview(instructions),
        "prompt_strategy": "artifact_customization",
    })


async def generate_report(
    client: Any,
    notebook_id: str,
    source_ids: Sequence[str],
    project_label: str,
    context_profile: str,
    language: str,
    report_format: str,
    report_append: str | None,
    out_dir: Path,
    timeout: int,
    poll_interval: int,
) -> ArtifactResult:
    method = _artifact_method(client, "generate_report")
    title = build_report_title(project_label, language)
    description = build_report_description(project_label, context_profile, language)
    append_text = report_append.strip() if report_append else build_report_append(project_label, context_profile, language)
    custom_prompt = build_report_custom_prompt(project_label, context_profile, language, report_format, report_append)

    prompt_strategy = "custom_template" if (context_profile or "").strip() else "built_in_template"
    prompt_text = custom_prompt if prompt_strategy == "custom_template" else _augment_text(description, [append_text])
    prompt_file = _save_prompt_text(out_dir, "report_prompt.txt", prompt_text)

    used_transport = "raw_rpc"
    used_kwargs: list[str] = []
    status_obj: Any | None = None
    final: Any | None = None
    artifact_id: str | None = None
    rpc_preview = {
        "title": title,
        "description_preview": _prompt_preview(description),
        "prompt_preview": _prompt_preview(prompt_text),
        "language": language,
        "source_count": len(source_ids),
    }

    before_reports = await _list_existing_artifacts(client, notebook_id, "report")
    try:
        merged_description = description if prompt_strategy == "custom_template" else _augment_text(description, [append_text])
        raw_result = await _generate_report_raw_rpc(
            client,
            notebook_id,
            source_ids,
            title,
            merged_description,
            language,
            prompt_text,
        )
        rpc_preview["raw_result_preview"] = _prompt_preview(repr(raw_result), 400)
        try:
            status_obj = _artifact_status_from_result(raw_result)
        except Exception as parse_exc:  # noqa: BLE001
            rpc_preview["task_id_parse_error"] = str(parse_exc)
            status_obj = type("_Status", (), {"task_id": "", "artifact_id": ""})()

        # Always resolve the concrete artifact ID and use it for completion + download.
        new_report = await _wait_for_new_artifact(client, notebook_id, "report", before_reports, timeout=min(timeout, 120), poll_interval=max(2, min(poll_interval, 10)))
        artifact_id = _artifact_id_of(new_report)
        if not artifact_id:
            raise Phase5Error("Raw-RPC report generation created no identifiable artifact_id.")
        final = await _wait_artifact_complete_by_id(client, notebook_id, "report", artifact_id, timeout, poll_interval)
    except Exception as rpc_exc:  # noqa: BLE001
        # Fallback only if raw RPC clearly failed before we could identify a concrete report artifact.
        used_transport = "client_api_fallback"
        common_kwargs, fallback_lines = _common_kwargs(method, source_ids, language)
        effective_format = "custom" if prompt_strategy == "custom_template" else report_format
        format_value = report_format_value(effective_format)
        format_key = _pick_supported_key(method, ["format", "report_type", "report_format"])
        append_key = _pick_supported_key(method, ["append"])
        title_supported = _supports_kwarg(method, "title")
        description_supported = _supports_kwarg(method, "description")
        prompt_key = _pick_supported_key(method, ["prompt", "instructions"])

        if format_key:
            common_kwargs[format_key] = format_value
        else:
            fallback_lines.append(_format_pref_line("report format", effective_format))

        candidates: list[dict[str, Any]] = []
        if title_supported and description_supported:
            base = {**common_kwargs, "title": title, "description": description}
            if prompt_key:
                candidates.append({**base, prompt_key: prompt_text})
            if prompt_strategy == "built_in_template" and append_key:
                candidates.append({**base, append_key: append_text})
            candidates.append({**base, "description": _augment_text(description, [append_text] if prompt_strategy == "built_in_template" else fallback_lines)})
        if not candidates:
            candidates = _build_text_candidates(method, _augment_text(prompt_text, fallback_lines), common_kwargs)

        status_obj, used_kwargs = await _invoke_compat(method, notebook_id, candidates, "generate_report")
        rpc_preview["fallback_error"] = str(rpc_exc)
        final = await _wait_complete(client, notebook_id, status_obj.task_id, timeout, poll_interval)
        artifact_id = _artifact_id_of(final) or _artifact_id_of(status_obj)

    if final is None:
        raise Phase5Error("Report generation finished without a final artifact object.")

    report_path = out_dir / "report.md"
    download_used = await _download_with_optional_format(client.artifacts.download_report, notebook_id, report_path, artifact_id=artifact_id)
    meta = {
        "used_kwargs": used_kwargs,
        "download_kwargs": download_used,
        "prompt_file": str(prompt_file),
        "prompt_preview": _prompt_preview(prompt_text),
        "prompt_strategy": prompt_strategy,
        "requested_report_format": report_format,
        "effective_report_format": ("custom" if prompt_strategy == "custom_template" else report_format),
        "prompt_transport": used_transport,
        "rpc_payload_preview": rpc_preview,
        "artifact_id": artifact_id,
        "artifact_title": _artifact_title_of(final),
        "ui_note": "For reports, V8 resolves the concrete report artifact_id and downloads exactly that artifact, avoiding accidental download of the first completed report in the notebook.",
    }
    return _artifact_result("report", status_obj or type("_Status", (), {"task_id": "", "artifact_id": artifact_id or ""})(), final, report_path, meta)


async def generate_video(
    client: Any,
    notebook_id: str,
    source_ids: Sequence[str],
    project_label: str,
    context_profile: str,
    language: str,
    video_format: str,
    video_style: str,
    out_dir: Path,
    timeout: int,
    poll_interval: int,
) -> ArtifactResult:
    method = _artifact_method(client, "generate_video")
    instructions = build_video_instructions(project_label, context_profile, language)
    prompt_file = _save_prompt_text(out_dir, "video_prompt.txt", instructions)
    kwargs, fallback_lines = _common_kwargs(method, source_ids, language)
    _add_option_or_fallback(method, kwargs, fallback_lines, "video format", video_format_value(video_format), ["video_format", "format"])
    _add_option_or_fallback(method, kwargs, fallback_lines, "video style", video_style_value(video_style), ["style", "video_style"])
    text = _augment_text(instructions, fallback_lines)
    candidates = _build_text_candidates(method, text, kwargs)
    status, used_kwargs = await _invoke_compat(method, notebook_id, candidates, "generate_video")
    final = await _wait_complete(client, notebook_id, status.task_id, timeout, poll_interval)
    out_path = out_dir / "video_overview.mp4"
    artifact_id = _artifact_id_of(final) or _artifact_id_of(status)
    download_used = await _download_with_optional_format(client.artifacts.download_video, notebook_id, out_path, artifact_id=artifact_id)
    return _artifact_result("video", status, final, out_path, {
        "download_kwargs": download_used,
        "used_kwargs": used_kwargs,
        "prompt_file": str(prompt_file),
        "prompt_preview": _prompt_preview(instructions),
        "prompt_strategy": "artifact_customization",
    })


async def generate_quiz(
    client: Any,
    notebook_id: str,
    source_ids: Sequence[str],
    project_label: str,
    context_profile: str,
    language: str,
    quiz_quantity: str,
    quiz_difficulty: str,
    quiz_output_format: str,
    out_dir: Path,
    timeout: int,
    poll_interval: int,
) -> ArtifactResult:
    method = _artifact_method(client, "generate_quiz")
    instructions = build_quiz_instructions(project_label, context_profile, language)
    prompt_file = _save_prompt_text(out_dir, "quiz_prompt.txt", instructions)
    kwargs, fallback_lines = _common_kwargs(method, source_ids, language)
    _add_option_or_fallback(method, kwargs, fallback_lines, "quiz quantity", quiz_quantity_value(quiz_quantity), ["quantity"])
    _add_option_or_fallback(method, kwargs, fallback_lines, "quiz difficulty", quiz_difficulty_value(quiz_difficulty), ["difficulty"])
    text = _augment_text(instructions, fallback_lines)
    candidates = _build_text_candidates(method, text, kwargs)
    status, used_kwargs = await _invoke_compat(method, notebook_id, candidates, "generate_quiz")
    final = await _wait_complete(client, notebook_id, status.task_id, timeout, poll_interval)
    ext = {"json": "json", "markdown": "md", "html": "html"}[quiz_output_format]
    out_path = out_dir / f"quiz.{ext}"
    artifact_id = _artifact_id_of(final) or _artifact_id_of(status)
    download_used = await _download_with_optional_format(client.artifacts.download_quiz, notebook_id, out_path, quiz_output_format, artifact_id=artifact_id)
    return _artifact_result("quiz", status, final, out_path, {
        "used_kwargs": used_kwargs,
        "download_kwargs": download_used,
        "prompt_file": str(prompt_file),
        "prompt_preview": _prompt_preview(instructions),
        "prompt_strategy": "artifact_customization",
    })


async def generate_flashcards(
    client: Any,
    notebook_id: str,
    source_ids: Sequence[str],
    project_label: str,
    context_profile: str,
    language: str,
    flashcards_quantity: str,
    flashcards_difficulty: str,
    flashcards_output_format: str,
    out_dir: Path,
    timeout: int,
    poll_interval: int,
) -> ArtifactResult:
    method = _artifact_method(client, "generate_flashcards")
    instructions = build_flashcards_instructions(project_label, context_profile, language)
    prompt_file = _save_prompt_text(out_dir, "flashcards_prompt.txt", instructions)
    kwargs, fallback_lines = _common_kwargs(method, source_ids, language)
    _add_option_or_fallback(method, kwargs, fallback_lines, "flashcards quantity", quiz_quantity_value(flashcards_quantity), ["quantity"])
    _add_option_or_fallback(method, kwargs, fallback_lines, "flashcards difficulty", quiz_difficulty_value(flashcards_difficulty), ["difficulty"])
    text = _augment_text(instructions, fallback_lines)
    candidates = _build_text_candidates(method, text, kwargs)
    status, used_kwargs = await _invoke_compat(method, notebook_id, candidates, "generate_flashcards")
    final = await _wait_complete(client, notebook_id, status.task_id, timeout, poll_interval)
    ext = {"json": "json", "markdown": "md", "html": "html"}[flashcards_output_format]
    out_path = out_dir / f"flashcards.{ext}"
    artifact_id = _artifact_id_of(final) or _artifact_id_of(status)
    download_used = await _download_with_optional_format(client.artifacts.download_flashcards, notebook_id, out_path, flashcards_output_format, artifact_id=artifact_id)
    return _artifact_result("flashcards", status, final, out_path, {
        "used_kwargs": used_kwargs,
        "download_kwargs": download_used,
        "prompt_file": str(prompt_file),
        "prompt_preview": _prompt_preview(instructions),
        "prompt_strategy": "artifact_customization",
    })


async def generate_infographic(
    client: Any,
    notebook_id: str,
    source_ids: Sequence[str],
    project_label: str,
    context_profile: str,
    language: str,
    infographic_orientation: str,
    infographic_detail: str,
    out_dir: Path,
    timeout: int,
    poll_interval: int,
) -> ArtifactResult:
    method = _artifact_method(client, "generate_infographic")
    instructions = build_infographic_instructions(project_label, context_profile, language)
    prompt_file = _save_prompt_text(out_dir, "infographic_prompt.txt", instructions)
    kwargs, fallback_lines = _common_kwargs(method, source_ids, language)
    _add_option_or_fallback(method, kwargs, fallback_lines, "infographic orientation", infographic_orientation_value(infographic_orientation), ["orientation"])
    _add_option_or_fallback(method, kwargs, fallback_lines, "infographic detail", infographic_detail_value(infographic_detail), ["detail"])
    text = _augment_text(instructions, fallback_lines)
    candidates = _build_text_candidates(method, text, kwargs)
    status, used_kwargs = await _invoke_compat(method, notebook_id, candidates, "generate_infographic")
    final = await _wait_complete(client, notebook_id, status.task_id, timeout, poll_interval)
    out_path = out_dir / "infographic.png"
    artifact_id = _artifact_id_of(final) or _artifact_id_of(status)
    download_used = await _download_with_optional_format(client.artifacts.download_infographic, notebook_id, out_path, artifact_id=artifact_id)
    return _artifact_result("infographic", status, final, out_path, {
        "download_kwargs": download_used,
        "used_kwargs": used_kwargs,
        "prompt_file": str(prompt_file),
        "prompt_preview": _prompt_preview(instructions),
        "prompt_strategy": "artifact_customization",
    })


async def generate_slide_deck(
    client: Any,
    notebook_id: str,
    source_ids: Sequence[str],
    project_label: str,
    context_profile: str,
    language: str,
    slide_format: str,
    slide_length: str,
    slide_download_format: str,
    out_dir: Path,
    timeout: int,
    poll_interval: int,
) -> ArtifactResult:
    method = _artifact_method(client, "generate_slide_deck")
    instructions = build_slide_instructions(project_label, context_profile, language)
    prompt_file = _save_prompt_text(out_dir, "slide_deck_prompt.txt", instructions)
    kwargs, fallback_lines = _common_kwargs(method, source_ids, language)
    _add_option_or_fallback(method, kwargs, fallback_lines, "slide deck format", slide_format_value(slide_format), ["format", "slide_format"])
    _add_option_or_fallback(method, kwargs, fallback_lines, "slide deck length", slide_length_value(slide_length), ["length", "slide_length"])
    text = _augment_text(instructions, fallback_lines)
    candidates = _build_text_candidates(method, text, kwargs)
    status, used_kwargs = await _invoke_compat(method, notebook_id, candidates, "generate_slide_deck")
    final = await _wait_complete(client, notebook_id, status.task_id, timeout, poll_interval)
    if slide_download_format == "pptx":
        out_path = out_dir / "slide_deck.pptx"
        artifact_id = _artifact_id_of(final) or _artifact_id_of(status)
        download_used = await _download_with_optional_format(client.artifacts.download_slide_deck, notebook_id, out_path, "pptx", artifact_id=artifact_id)
    else:
        out_path = out_dir / "slide_deck.pdf"
        artifact_id = _artifact_id_of(final) or _artifact_id_of(status)
        download_used = await _download_with_optional_format(client.artifacts.download_slide_deck, notebook_id, out_path, None, artifact_id=artifact_id)
    return _artifact_result("slide-deck", status, final, out_path, {
        "used_kwargs": used_kwargs,
        "download_kwargs": download_used,
        "prompt_file": str(prompt_file),
        "prompt_preview": _prompt_preview(instructions),
        "prompt_strategy": "artifact_customization",
    })


async def generate_data_table(
    client: Any,
    notebook_id: str,
    source_ids: Sequence[str],
    project_label: str,
    context_profile: str,
    language: str,
    data_table_instructions: str | None,
    out_dir: Path,
    timeout: int,
    poll_interval: int,
) -> ArtifactResult:
    method = _artifact_method(client, "generate_data_table")
    instructions = data_table_instructions.strip() if data_table_instructions else build_data_table_instructions(project_label, context_profile, language)
    prompt_file = _save_prompt_text(out_dir, "data_table_prompt.txt", instructions)
    kwargs, fallback_lines = _common_kwargs(method, source_ids, language)
    text = _augment_text(instructions, fallback_lines)
    candidates = _build_text_candidates(method, text, kwargs)
    status, used_kwargs = await _invoke_compat(method, notebook_id, candidates, "generate_data_table")
    final = await _wait_complete(client, notebook_id, status.task_id, timeout, poll_interval)
    out_path = out_dir / "data_table.csv"
    artifact_id = _artifact_id_of(final) or _artifact_id_of(status)
    download_used = await _download_with_optional_format(client.artifacts.download_data_table, notebook_id, out_path, artifact_id=artifact_id)
    return _artifact_result("data-table", status, final, out_path, {
        "download_kwargs": download_used,
        "used_kwargs": used_kwargs,
        "prompt_file": str(prompt_file),
        "prompt_preview": _prompt_preview(instructions),
        "prompt_strategy": "artifact_customization",
    })


async def generate_mind_map(
    client: Any,
    notebook_id: str,
    source_ids: Sequence[str],
    out_dir: Path,
    timeout: int,
    poll_interval: int,
) -> ArtifactResult:
    method = _artifact_method(client, "generate_mind_map")
    candidates = []
    if _supports_kwarg(method, "source_ids"):
        candidates.append({"source_ids": list(source_ids)})
    candidates.append({})
    result, used_kwargs = await _invoke_compat(method, notebook_id, candidates, "generate_mind_map")
    task_id = result.get("task_id") if isinstance(result, dict) else getattr(result, "task_id", None)
    if not task_id:
        raise Phase5Error(f"Mind-Map-Generierung lieferte keine task_id: {result!r}")
    final = await _wait_complete(client, notebook_id, task_id, timeout, poll_interval)
    out_path = out_dir / "mind_map.json"
    artifact_id = _artifact_id_of(final)
    download_used = await _download_with_optional_format(client.artifacts.download_mind_map, notebook_id, out_path, artifact_id=artifact_id)
    status_proxy = type("_Status", (), {"task_id": task_id, "artifact_id": artifact_id or ""})()
    return _artifact_result("mind-map", status_proxy, final, out_path, {"used_kwargs": used_kwargs, "download_kwargs": download_used})


async def maybe_delete_notebook(client: Any, notebook_id: str, delete_after: bool) -> None:
    if delete_after:
        await client.notebooks.delete(notebook_id)


async def run_phase5_job(
    *,
    inputs: Phase5Inputs,
    out_dir: Path,
    auth_storage: Path | None,
    notebook_title: str,
    audio_format: str,
    audio_length: str,
    report_format: str,
    report_append: str | None,
    video_format: str,
    video_style: str,
    quiz_quantity: str,
    quiz_difficulty: str,
    quiz_output_format: str,
    flashcards_quantity: str,
    flashcards_difficulty: str,
    flashcards_output_format: str,
    infographic_orientation: str,
    infographic_detail: str,
    slide_format: str,
    slide_length: str,
    slide_download_format: str,
    data_table_instructions: str | None,
    profile_delivery: str,
    chat_response_length: str,
    profile_normalization_model: str,
    profile_normalization_effort: str,
    profile_normalization_verbosity: str,
    openai_api_key: str,
    artifacts: Sequence[str],
    source_timeout: int,
    source_poll_interval: int,
    artifact_timeout: int,
    artifact_poll_interval: int,
    artifact_retry_waits: Sequence[int],
    delete_notebook: bool,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "phase5_manifest.json"
    raw_context_profile_text = load_context_profile(inputs.context_profile)
    prompt_audit_dir = _prompt_dir(out_dir)
    normalized_profile = normalize_profile_for_phase5(
        profile_path=inputs.context_profile,
        project_label=inputs.project_label,
        output_dir=prompt_audit_dir,
        api_key=openai_api_key,
        model=profile_normalization_model,
        effort=profile_normalization_effort,
        verbosity=profile_normalization_verbosity,
    )
    context_profile_text = normalized_profile.markdown_text
    normalized_profile_file = prompt_audit_dir / "normalized_control_profile_en.md"
    normalized_profile_file.write_text(context_profile_text, encoding="utf-8")
    prompt_audit: dict[str, Any] = {
        "prompt_audit_dir": str(prompt_audit_dir),
        "context_profile_file": str(inputs.context_profile),
        "context_profile_preview": _prompt_preview(raw_context_profile_text),
        "normalized_context_profile_file": str(normalized_profile_file),
        "normalized_context_profile_preview": _prompt_preview(context_profile_text),
        "profile_normalization": {
            "method": normalized_profile.method,
            "model": normalized_profile.model,
            "source_path": normalized_profile.source_path,
        },
        "profile_delivery_mode": profile_delivery,
    }

    async with await create_client(auth_storage) as client:
        notebook = await client.notebooks.create(notebook_title)
        notebook_id = getattr(notebook, "id", None)
        if not notebook_id:
            raise Phase5Error("Notebook-Erstellung lieferte keine Notebook-ID.")

        uploaded_sources = await upload_sources(
            client,
            notebook_id,
            inputs,
            source_timeout=source_timeout,
            source_poll_interval=source_poll_interval,
        )
        source_ids = [src.source_id for src in uploaded_sources]

        profile_config: dict[str, Any] | None = None
        inline_profile_text = context_profile_text if profile_delivery in {"inline", "artifacts", "both"} else ""
        if profile_delivery in {"configure", "both"}:
            notebook_config_prompt = build_notebook_config_prompt(inputs.project_label, context_profile_text, inputs.language)
            notebook_config_prompt_file = _save_prompt_text(out_dir, "notebook_config_prompt.txt", notebook_config_prompt)
            prompt_audit["notebook_config_prompt_file"] = str(notebook_config_prompt_file)
            prompt_audit["notebook_config_prompt_preview"] = _prompt_preview(notebook_config_prompt)
            try:
                profile_config = await configure_notebook_profile(
                    client,
                    notebook_id,
                    inputs.project_label,
                    context_profile_text,
                    inputs.language,
                    chat_response_length,
                )
                profile_config["prompt_file"] = str(notebook_config_prompt_file)
                profile_config["prompt_preview"] = _prompt_preview(notebook_config_prompt)
                profile_config["note"] = "Notebook chat configuration is advisory only. Artifact-specific prompts remain the primary and experiment-critical steering channel for generated media."
                profile_config["verified"] = False
                profile_config["verification_note"] = "The current notebooklm-py wrapper does not provide a reliable round-trip read API for the custom chat prompt as shown in the web UI. Prompt audit files are the authoritative local record."
            except Exception as exc:  # noqa: BLE001
                if profile_delivery == "configure":
                    raise
                profile_config = {
                    "applied": False,
                    "mode": "client.chat.configure",
                    "error": str(exc),
                    "prompt_file": str(notebook_config_prompt_file),
                    "prompt_preview": _prompt_preview(notebook_config_prompt),
                }
                console.print(f"[yellow]Warnung:[/yellow] Notebook-Konfiguration nicht gesetzt; Inline-Fallback bleibt aktiv: {exc}")

        if inline_profile_text:
            inline_profile_file = _save_prompt_text(out_dir, "inline_profile_context.txt", inline_profile_text)
            prompt_audit["inline_profile_file"] = str(inline_profile_file)
            prompt_audit["inline_profile_preview"] = _prompt_preview(inline_profile_text)
            prompt_audit["steering_channel_note"] = "Artifact-specific prompts are the authoritative steering channel. Notebook chat configuration is best-effort only."

        results: list[ArtifactResult] = []
        generation_signature = {
            "generate_report": _signature_of(getattr(client.artifacts, "generate_report", None)),
            "generate_audio": _signature_of(getattr(client.artifacts, "generate_audio", None)),
            "generate_video": _signature_of(getattr(client.artifacts, "generate_video", None)),
            "generate_quiz": _signature_of(getattr(client.artifacts, "generate_quiz", None)),
            "generate_flashcards": _signature_of(getattr(client.artifacts, "generate_flashcards", None)),
            "generate_infographic": _signature_of(getattr(client.artifacts, "generate_infographic", None)),
            "generate_slide_deck": _signature_of(getattr(client.artifacts, "generate_slide_deck", None)),
            "generate_data_table": _signature_of(getattr(client.artifacts, "generate_data_table", None)),
            "generate_mind_map": _signature_of(getattr(client.artifacts, "generate_mind_map", None)),
            "download_quiz": _signature_of(getattr(client.artifacts, "download_quiz", None)),
            "download_flashcards": _signature_of(getattr(client.artifacts, "download_flashcards", None)),
            "download_slide_deck": _signature_of(getattr(client.artifacts, "download_slide_deck", None)),
        }

        retry_waits = [int(x) for x in artifact_retry_waits if int(x) >= 0]

        for art in artifacts:
            console.print(f"[green]Generiere {art}...[/green]")
            if art == "audio":
                generator = lambda: generate_audio(client, notebook_id, source_ids, inputs.project_label, inline_profile_text, inputs.language, audio_format, audio_length, out_dir, artifact_timeout, artifact_poll_interval)
            elif art == "report":
                generator = lambda: generate_report(client, notebook_id, source_ids, inputs.project_label, inline_profile_text, inputs.language, report_format, report_append, out_dir, artifact_timeout, artifact_poll_interval)
            elif art == "video":
                generator = lambda: generate_video(client, notebook_id, source_ids, inputs.project_label, inline_profile_text, inputs.language, video_format, video_style, out_dir, artifact_timeout, artifact_poll_interval)
            elif art == "quiz":
                generator = lambda: generate_quiz(client, notebook_id, source_ids, inputs.project_label, inline_profile_text, inputs.language, quiz_quantity, quiz_difficulty, quiz_output_format, out_dir, artifact_timeout, artifact_poll_interval)
            elif art == "flashcards":
                generator = lambda: generate_flashcards(client, notebook_id, source_ids, inputs.project_label, inline_profile_text, inputs.language, flashcards_quantity, flashcards_difficulty, flashcards_output_format, out_dir, artifact_timeout, artifact_poll_interval)
            elif art == "infographic":
                generator = lambda: generate_infographic(client, notebook_id, source_ids, inputs.project_label, inline_profile_text, inputs.language, infographic_orientation, infographic_detail, out_dir, artifact_timeout, artifact_poll_interval)
            elif art == "slide-deck":
                generator = lambda: generate_slide_deck(client, notebook_id, source_ids, inputs.project_label, inline_profile_text, inputs.language, slide_format, slide_length, slide_download_format, out_dir, artifact_timeout, artifact_poll_interval)
            elif art == "data-table":
                generator = lambda: generate_data_table(client, notebook_id, source_ids, inputs.project_label, inline_profile_text, inputs.language, data_table_instructions, out_dir, artifact_timeout, artifact_poll_interval)
            elif art == "mind-map":
                generator = lambda: generate_mind_map(client, notebook_id, source_ids, out_dir, artifact_timeout, artifact_poll_interval)
            else:
                raise Phase5Error(f"Unbekannter Artefakttyp: {art}")

            results.append(
                await _run_artifact_with_retries(
                    client=client,
                    notebook_id=notebook_id,
                    artifact_name=art,
                    out_dir=out_dir,
                    retry_waits=retry_waits,
                    generator=generator,
                )
            )
            await asyncio.sleep(5)

        failed_artifacts = [res.name for res in results if _normalized_artifact_status(res.status) != "completed"]
        successful_artifacts = [res.name for res in results if _normalized_artifact_status(res.status) == "completed"]

        manifest = {
            "project_label": inputs.project_label,
        "project_slug": inputs.project_slug,
        "profile_id": inputs.profile_id,
        "experiment_id": inputs.experiment_id,
            "group": inputs.group,
            "language": inputs.language,
            "notebook_id": notebook_id,
            "notebook_title": notebook_title,
            "primary_source": str(inputs.primary_source),
            "context_profile": str(inputs.context_profile),
            "normalized_context_profile_file": str(normalized_profile_file),
            "context_profile_delivery": profile_delivery,
            "context_profile_uploaded_as_source": False,
            "profile_normalization": prompt_audit.get("profile_normalization"),
            "notebook_profile_config": profile_config,
            "prompt_audit": prompt_audit,
            "uploaded_sources": [src.to_dict() for src in uploaded_sources],
            "artifacts": [res.to_dict() for res in results],
            "requested_artifacts": list(artifacts),
            "successful_artifacts": successful_artifacts,
            "failed_artifacts": failed_artifacts,
            "all_artifacts_succeeded": not failed_artifacts,
            "artifact_retry_waits_seconds": retry_waits,
            "delete_notebook": delete_notebook,
            "notebooklm_meta": installed_notebooklm_meta(),
            "api_signatures": generation_signature,
        }
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        await maybe_delete_notebook(client, notebook_id, delete_notebook)
        return manifest
