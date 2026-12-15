"""Four-layer, checkpointed user-story generation pipeline."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import threading
import time
from array import array
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from scanner import ScanConfig, SourceFile, read_prefix, scan_repository


DEFAULT_LAYER_MODELS = {
    "2": "qwen2.5-coder:14b",
    "3": "gemma4:12b",
    "4": "qwen2.5-coder:7b",
}
DEFAULT_LAYER_PROMPTS = {
    "2": (
        'You are a Senior Software Architect analyzing the '
        '"{{radical}}" module ({{roles}}).\n'
        'Files: {{files}} | Chunk {{chunk_index}}/{{chunk_count}} | '
        'Messages: {{messages}}\n\n'
        '1. Define "dominio_funcional" in English.\n'
        '2. Map "inventario_logico" with the validations, conditions, HTTP status codes '
        'and numeric limits identified in the source.\n'
        '3. Create atomic rules with nome_da_feature, especificacao_tecnica and '
        'evidencia_codigo copied literally from the code.\n'
        'Return only the requested JSON. Do not invent rules or evidence.\n\n'
        'Code:\n{{code}}'
    ),
    "3": (
        'You are a senior Product Owner writing clear technical requirements in {{language_name}}.\n'
        'Use the locale "{{language}}" for all prose.\n'
        'Convert each of the {{batch_size}} items into a User Story '
        'followed by two '
        'short sentences describing the rules.\n\n'

        'Copy exactly every number, HTTP code, identifier, endpoint and other '
        'text enclosed in single quotes. Preserve the quotes and capitalization. '
        'Preserve each received id_lote and return a JSON object '
        'with a "resultados" list containing id_lote and user_story_base.\n\n'
        'Items to convert:\n{{items}}'
    ),
    "4": (
        'You are a senior Product Owner and QA engineer writing natural agile specifications in {{language_name}}.\n'
        'Use the locale "{{language}}" for all prose.\n'
        'Rewrite the Base User Story as three distinct variations using short, '
        'well-punctuated sentences.\n\n'
        'Copy exactly every number, HTTP code and text enclosed in single '
        "quotes. Do not combine different rules in the same sentence.\n"
        'Feature: {{feature}} (Module: {{module}})\n'
        'Base User Story: "{{base_story}}"\n\n'
        'Return variacao_po_agil, variacao_qa_borda and variacao_po_subjetivo.\n'
        'Agile PO: write directly and objectively; do not use "The system must", '
        '"The application must" or "It is required that".\n'
        'Technical QA: state the validation condition and the interface reaction.\n'
        'Subjective PO: preserve the rule and add a final subjective aesthetic '
        'phrase such as fast, intuitive, modern or friendly.'
    ),
}
LAYER_PROMPT_REQUIRED_PLACEHOLDERS = {
    "2": {"code"},
    "3": {"items"},
    "4": {"base_story"},
}
_PROMPT_PLACEHOLDER_PATTERN = re.compile(r"\{\{([a-z_]+)\}\}")
LAYER_NAMES = {
    1: "Structural analysis and front/back correlation",
    2: "Technical reverse engineering",
    3: "Natural User Story writing",
    4: "Multi-persona expansion and export",
}
LAYER_FILES = {
    1: "camada1_modulos.json",
    2: "camada2_regras.csv",
    3: "camada3_user_stories.csv",
    4: "camada4_personas.csv",
}
RULE_FIELDS = [
    "radical_origem", "modulo", "papel_arquitetural", "arquivo_origem",
    "nome_da_feature", "especificacao_tecnica", "evidencia_codigo",
]
STORY_FIELDS = [
    "source_rule_index", "modulo", "papel_arquitetural", "arquivo_origem",
    "nome_da_feature", "especificacao_tecnica", "evidencia_codigo", "action", "language",
]
PERSONA_FIELDS = [
    "us_base_ref", "modulo", "arquivo_origem", "origem_dado",
    "nome_da_feature", "action", "language",
]
OUTPUT_FIELDS = [
    "id", "modulo", "arquivo_origem", "origem_dado",
    "nome_da_feature", "action", "language", "registro_padrao",
]

_CONDITION_PATTERN = re.compile(
    r"\b(if|else if|elif|switch|case|catch|throw|raise|assert)\b", re.IGNORECASE
)
_ROUTE_PATTERN = re.compile(
    r"(router\.|app\.|@(Get|Post|Put|Delete|Patch)|RequestMapping|Route\(|"
    r"def\s+\w+\(|async\s+\w+\()", re.IGNORECASE
)
_VALIDATION_PATTERN = re.compile(
    r"(status\(\d{3}\)|HttpStatus|validate|validator|schema|error|exception|"
    r"forbidden|unauthorized|required|min|max|regex)", re.IGNORECASE
)
_MESSAGE_PATTERN = re.compile(r"""['"]([A-Za-zÀ-ÿ0-9\s.,!?_-]{6,80})['"]""")
_WORD_PATTERN = re.compile(r"[a-z0-9_]{2,}", re.IGNORECASE)
_NUMBER_PATTERN = re.compile(r"\b\d+(?:[.,]\d+)?\b")
_QUOTED_PATTERN = re.compile(r"(?<!\w)'([^'\n]+)'(?!\w)")
_SUBJECTIVE_TERMS = (
    "fast", "quick", "intuitive", "modern", "beautiful",
    "friendly", "light", "pleasant",
)

_PT_BR_SUBJECTIVE_TERMS = (
    "rápido", "rápida", "intuitivo", "intuitiva", "moderno", "moderna",
    "bonito", "bonita", "amigável", "leve", "agradável",
)


def _active_story_languages(story_language: str) -> list[str]:
    if story_language == "both":
        return ["en", "pt-BR"]
    if story_language in {"en", "pt-BR"}:
        return [story_language]
    return ["en"]


def _story_language_name(language: str) -> str:
    return "English" if language == "en" else "Brazilian Portuguese"


class LayerPipelineError(Exception):
    """A layer could not complete its work safely."""


class InvalidModelJSONError(LayerPipelineError):
    """A model response was not valid JSON."""


def validate_layer_prompt(layer: int, prompt: object) -> str:
    if layer not in (2, 3, 4):
        raise ValueError(f"Layer {layer} does not accept an Ollama prompt.")
    if not isinstance(prompt, str):
        raise ValueError(f"The Layer {layer} prompt must be a string.")
    prompt = prompt.strip()
    if not prompt:
        raise ValueError(f"The Layer {layer} prompt cannot be empty.")
    if len(prompt) > 16000:
        raise ValueError(f"The Layer {layer} prompt must contain at most 16000 characters.")
    allowed = {
        "2": {"radical", "roles", "files", "chunk_index", "chunk_count", "messages", "code"},
        "3": {"batch_size", "items", "language", "language_name"},
        "4": {"feature", "module", "base_story", "language", "language_name"},
    }[str(layer)]
    placeholders = set(_PROMPT_PLACEHOLDER_PATTERN.findall(prompt))
    unknown = placeholders - allowed
    missing = LAYER_PROMPT_REQUIRED_PLACEHOLDERS[str(layer)] - placeholders
    if unknown:
        raise ValueError(
            f"The Layer {layer} prompt contains unrecognized variables: "
            + ", ".join(sorted(unknown))
            + "."
        )
    if missing:
        raise ValueError(
            f"The Layer {layer} prompt must contain: "
            + ", ".join(f"{{{{{name}}}}}" for name in sorted(missing))
            + "."
        )
    return prompt


def _render_layer_prompt(layer: int, prompt: str, values: dict[str, str]) -> str:
    validate_layer_prompt(layer, prompt)
    return _PROMPT_PLACEHOLDER_PATTERN.sub(
        lambda match: values[match.group(1)],
        prompt,
    )


def repository_workspace(root: Path, output_dir: Path) -> Path:
    safe_name = re.sub(r"[^\w.-]+", "_", root.name, flags=re.UNICODE).strip("._-")
    if not safe_name:
        safe_name = "repositorio"
    identity = hashlib.sha256(
        os.path.normcase(str(root.resolve())).encode("utf-8")
    ).hexdigest()[:12]
    return output_dir / safe_name / identity


def _repository_slug(workspace: Path) -> str:
    return workspace.parent.name


def state_path_for(root: Path, output_dir: Path) -> Path:
    return repository_workspace(root, output_dir) / "checkpoints" / "pipeline_state.json"


def validate_layer_prerequisites(state: dict[str, object], layer: int) -> None:
    layers = state.get("layers")
    if not isinstance(layers, dict):
        raise LayerPipelineError("The pipeline state is invalid.")
    output_count_keys = {
        1: "modules_correlated",
        2: "rules_approved",
        3: "base_stories",
    }
    for previous in range(1, layer):
        previous_state = layers.get(str(previous))
        if not isinstance(previous_state, dict) or previous_state.get("status") != "completed":
            raise LayerPipelineError(f"Complete Layer {previous} before continuing.")
        report = previous_state.get("report")
        try:
            output_count = int(report.get(output_count_keys[previous], 0)) if isinstance(report, dict) else 0
        except (TypeError, ValueError) as error:
            raise LayerPipelineError(f"The Layer {previous} report is invalid.") from error
        if output_count == 0:
            raise LayerPipelineError(
                f"Layer {previous} did not produce data for the next stage. "
                "Review it and run it again."
            )


def load_pipeline_state(path: Path, root: Path) -> dict[str, object]:
    if not path.exists():
        return {
            "root": str(root),
            "layers": {
                str(index): {
                    "status": "pending",
                    "progress": 0,
                    "total": 0,
                    "report": None,
                    "error": None,
                }
                for index in range(1, 5)
            },
            "running_layer": None,
            "final_output": None,
            "final_outputs": [],
        }
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise LayerPipelineError(f"Could not read the pipeline state: {error}") from error
    if not isinstance(state, dict) or state.get("root") != str(root):
        raise LayerPipelineError("The checkpoint does not match the selected repository.")
    layers = state.get("layers")
    if not isinstance(layers, dict):
        raise LayerPipelineError("The pipeline checkpoint has an invalid format.")
    for index in range(1, 5):
        layer = layers.get(str(index))
        if not isinstance(layer, dict):
            layers[str(index)] = {
                "status": "pending", "progress": 0, "total": 0,
                "report": None, "error": None,
            }
        elif layer.get("status") == "running":
            layer["status"] = "paused"
    state["running_layer"] = None
    return state


def save_pipeline_state(path: Path, state: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _read_json(path: Path, fallback: object) -> object:
    if not path.exists():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise LayerPipelineError(f"Invalid checkpoint in {path.name}: {error}") from error


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _read_csv(path: Path, fields: list[str]) -> list[dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open(encoding="utf-8", newline="") as source:
            return list(csv.DictReader(source))
    except (OSError, UnicodeDecodeError, csv.Error) as error:
        raise LayerPipelineError(f"Could not read checkpoint {path.name}: {error}") from error


def _write_csv(path: Path, fields: list[str], rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        temporary.replace(path)
    except OSError as error:
        raise LayerPipelineError(f"Could not save checkpoint {path.name}: {error}") from error


def _checkpoint_path(workspace: Path, layer: int) -> Path:
    return workspace / "checkpoints" / f"{_repository_slug(workspace)}_cp_{LAYER_FILES[layer]}"


def _metadata_path(workspace: Path, layer: int) -> Path:
    return workspace / "checkpoints" / f"{_repository_slug(workspace)}_cp_camada{layer}_state.json"


def _prune_noise(source: str) -> str:
    text = re.sub(r"/\*[\s\S]*?\*/", "", source)
    text = re.sub(r"^\s*#.*$", "", text, flags=re.MULTILINE)
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(
            ("//", "import ", "from ", "require(", "using ", "package ",
             "console.log", "console.debug", "logger.debug")
        ):
            continue
        lines.append(line)
    return "\n".join(lines)


def _domain_radical(path: str) -> str:
    stem = Path(path).stem.lower()
    for suffix in (
        ".component", ".service", ".controller", ".routes", ".route",
        ".handler", ".model", "controller", "service", "routes", "route",
    ):
        stem = stem.replace(suffix, "")
    radical = re.sub(r"[^a-z0-9]", "", stem)
    return radical if len(radical) >= 3 else Path(path).stem.lower()


def _architecture_role(path: str) -> str:
    lowered = path.lower()
    if any(token in lowered for token in ("route", "controller", "endpoint", "api", "handler")):
        return "Back-End (API)"
    if any(token in lowered for token in ("component", "page", "view", "screen", "frontend", "ui")):
        return "Front-End (UI)"
    return "Business Rule"


def _business_score(code: str) -> int:
    return (
        2 * len(_CONDITION_PATTERN.findall(code))
        + 2 * len(_VALIDATION_PATTERN.findall(code))
        + len(_ROUTE_PATTERN.findall(code))
    )


def _tfidf_similarities(
    texts: list[str],
    ngram_range: tuple[int, int] = (1, 1),
    max_features: int | None = None,
) -> array:
    tokenized = []
    for text in texts:
        words = [token.lower() for token in _WORD_PATTERN.findall(text)]
        terms = list(words)
        if ngram_range[1] > 1:
            terms.extend(
                f"{words[index]} {words[index + 1]}"
                for index in range(len(words) - 1)
            )
        tokenized.append(Counter(terms))
    if max_features is not None:
        vocabulary = {
            term for term, _ in Counter(
                term for tokens in tokenized for term, count in tokens.items()
                for _ in range(count)
            ).most_common(max_features)
        }
        tokenized = [
            Counter({term: count for term, count in tokens.items() if term in vocabulary})
            for tokens in tokenized
        ]
    document_frequency: Counter[str] = Counter()
    for tokens in tokenized:
        document_frequency.update(tokens.keys())
    total = max(len(texts), 1)
    vectors: list[dict[str, float]] = []
    for tokens in tokenized:
        vector = {
            word: count * (math.log((1 + total) / (1 + document_frequency[word])) + 1)
            for word, count in tokens.items()
        }
        norm = math.sqrt(sum(weight * weight for weight in vector.values()))
        vectors.append({word: weight / norm for word, weight in vector.items()} if norm else {})
    size = len(texts)
    similarities = array("d", [0.0]) * (size * size)
    for left in range(len(texts)):
        for right in range(left + 1, len(texts)):
            smaller, larger = (
                (vectors[left], vectors[right])
                if len(vectors[left]) <= len(vectors[right])
                else (vectors[right], vectors[left])
            )
            score = sum(weight * larger.get(word, 0.0) for word, weight in smaller.items())
            similarities[left * size + right] = score
            similarities[right * size + left] = score
    return similarities


def _layer_one(
    root: Path,
    config: ScanConfig,
    workspace: Path,
    update: Callable[[dict[str, object]], None],
    cancelled: threading.Event,
) -> tuple[dict[str, object], bool]:
    checkpoint = _checkpoint_path(workspace, 1)
    partial_path = _metadata_path(workspace, 1)
    partial = _read_json(partial_path, {"processed": [], "candidates": [], "metrics": {}})
    if not isinstance(partial, dict):
        raise LayerPipelineError("Partial Layer 1 checkpoint is invalid.")
    processed = set(partial.get("processed", []))
    candidates = list(partial.get("candidates", []))
    source_files = scan_repository(root, config)
    total = len(source_files)
    progress_total = total + 1
    skipped_markers = (
        ".spec.", ".test.", ".d.ts", "config.", "constants.",
        "enum.", "module.", "routing.",
    )
    metrics = partial.get("metrics", {})
    chars_pruned = int(metrics.get("chars_pruned", 0)) if isinstance(metrics, dict) else 0
    update({
        "status": "running",
        "progress": len(processed),
        "total": progress_total,
        "detail": f"{len(processed)}/{total} source files processed",
    })

    ignored_dirs = {"test", "tests", "spec", "migrations", "assets", "i18n"}
    code_ext = {
        ".ts", ".js", ".py", ".java", ".cs", ".go", ".php",
        ".rb", ".kt", ".vue", ".tsx", ".jsx",
    }

    def process_file(source_file: SourceFile) -> tuple[dict[str, object] | None, int]:
        path_parts = Path(source_file.path).parts
        if (
            source_file.extension not in code_ext
            or any(marker in source_file.path.lower() for marker in skipped_markers)
            or any(part.lower() in ignored_dirs for part in path_parts[:-1])
        ):
            return None, 0
        try:
            original = read_prefix(root, source_file.path, config.max_file_bytes)
        except (OSError, ValueError, FileNotFoundError) as error:
            raise LayerPipelineError(
                f"Could not read {source_file.path}: {error}"
            ) from error
        cleaned = _prune_noise(original)
        if len([line for line in cleaned.splitlines() if line.strip()]) < 12:
            return None, 0
        score = _business_score(cleaned)
        if score < 6:
            return None, 0
        return {
            "arquivo": source_file.path,
            "linguagem": source_file.extension[1:].upper(),
            "papel": _architecture_role(source_file.path),
            "radical": _domain_radical(source_file.path),
            "codigo": cleaned,
            "codigo_original": original,
            "economia_chars": max(len(original) - len(cleaned), 0),
            "score_c1": score,
            "mensagens_literais": list(dict.fromkeys(_MESSAGE_PATTERN.findall(cleaned)))[:8],
        }, max(len(original) - len(cleaned), 0)

    pending_files = [source_file for source_file in source_files if source_file.path not in processed]
    batch_size = 16
    for batch_start in range(0, len(pending_files), batch_size):
        if cancelled.is_set():
            partial.update({
                "processed": sorted(processed), "candidates": candidates,
                "metrics": {"chars_pruned": chars_pruned},
            })
            _write_json(partial_path, partial)
            return {
                "status": "paused", "progress": len(processed), "total": progress_total,
                "report": {
                    "files_scanned": total,
                    "files_processed": len(processed),
                    "files_with_business_logic": len(candidates),
                    "noise_files_removed": max(len(processed) - len(candidates), 0),
                    "chars_pruned": chars_pruned,
                },
            }, True
        batch = pending_files[batch_start:batch_start + batch_size]
        with ThreadPoolExecutor(max_workers=min(16, len(batch))) as executor:
            results = list(executor.map(process_file, batch))
        for source_file, (candidate, pruned_chars) in zip(batch, results):
            processed.add(source_file.path)
            chars_pruned += pruned_chars
            if candidate is not None:
                candidates.append(candidate)
        partial.update({
            "processed": sorted(processed), "candidates": candidates,
            "metrics": {"chars_pruned": chars_pruned},
        })
        _write_json(partial_path, partial)
        update({
            "progress": len(processed),
            "total": progress_total,
            "status": "running",
            "detail": f"{len(processed)}/{total} source files processed",
        })
        if cancelled.is_set():
            return {
                "status": "paused", "progress": len(processed), "total": progress_total,
                "report": {
                    "files_scanned": total,
                    "files_processed": len(processed),
                    "files_with_business_logic": len(candidates),
                    "noise_files_removed": max(len(processed) - len(candidates), 0),
                    "chars_pruned": chars_pruned,
                },
            }, True

    if cancelled.is_set():
        partial.update({
            "processed": sorted(processed), "candidates": candidates,
            "metrics": {"chars_pruned": chars_pruned},
        })
        _write_json(partial_path, partial)
        return {
            "status": "paused", "progress": len(processed), "total": progress_total,
            "report": {
                "files_scanned": total,
                "files_processed": len(processed),
                "files_with_business_logic": len(candidates),
                "noise_files_removed": max(len(processed) - len(candidates), 0),
                "chars_pruned": chars_pruned,
            },
        }, True

    update({
        "status": "running",
        "progress": len(processed),
        "total": progress_total,
        "detail": "Finalizing duplicate removal and module correlation...",
    })
    candidates.sort(key=lambda item: int(item["score_c1"]), reverse=True)
    duplicates = 0
    if len(candidates) > 1:
        similarities = _tfidf_similarities(
            [str(item["codigo"]) for item in candidates], max_features=1000
        )
        size = len(candidates)
        retained = []
        discarded: set[int] = set()
        for index, candidate in enumerate(candidates):
            if index % 25 == 0 and cancelled.is_set():
                return {
                    "status": "paused", "progress": total, "total": progress_total,
                    "report": {
                        "files_scanned": total,
                        "files_processed": len(processed),
                        "files_with_business_logic": len(partial.get("candidates", [])),
                        "noise_files_removed": max(
                            len(processed) - len(partial.get("candidates", [])), 0
                        ),
                        "unique_files": len(retained),
                        "duplicate_files_removed": len(discarded),
                        "chars_pruned": chars_pruned,
                    },
                }, True
            if index in discarded:
                continue
            retained.append(candidate)
            discarded.update(
                other for other in range(index + 1, len(candidates))
                if similarities[index * size + other] > 0.85
            )
        duplicates = len(discarded)
        candidates = retained

    groups: dict[str, list[dict[str, object]]] = defaultdict(list)
    for item in candidates:
        groups[str(item["radical"])].append(item)
    modules = []
    for radical, items in groups.items():
        modules.append({
            "radical": radical.capitalize(),
            "arquivos_grupo": " + ".join(str(item["arquivo"]) for item in items),
            "papeis": " & ".join(sorted({str(item["papel"]) for item in items})),
            "codigo_completo": "\n\n".join(
                f"// === [{item['papel']}] FILE: {item['arquivo']} "
                f"({item['linguagem']}) ===\n{item['codigo']}"
                for item in items
            ),
            "codigo_original": "\n\n".join(str(item["codigo_original"]) for item in items),
            "mensagens_literais": list(dict.fromkeys(
                message for item in items for message in item["mensagens_literais"]
            ))[:12],
            "score_total": sum(int(item["score_c1"]) for item in items),
        })
    modules.sort(key=lambda item: int(item["score_total"]), reverse=True)
    _write_json(checkpoint, modules)
    report = {
        "files_scanned": total,
        "files_processed": len(processed),
        "files_with_business_logic": len(partial.get("candidates", [])),
        "noise_files_removed": max(
            len(processed) - len(partial.get("candidates", [])), 0
        ),
        "unique_files": len(candidates),
        "duplicate_files_removed": duplicates,
        "modules_correlated": len(modules),
        "chars_pruned": chars_pruned,
        "elapsed_seconds": None,
    }
    partial_path.unlink(missing_ok=True)
    return {
        "status": "completed", "progress": progress_total, "total": progress_total,
        "report": report, "checkpoint": str(checkpoint),
    }, False


def _request_model(
    base_url: str,
    model: str,
    prompt: str,
    schema: dict[str, object],
    timeout: int = 300,
    temperature: float = 0.2,
) -> object:
    request_data = json.dumps({
        "model": model,
        "prompt": prompt,
        "format": schema,
        "stream": False,
        "options": {"temperature": temperature},
    }, ensure_ascii=False).encode("utf-8")
    request = Request(
        f"{base_url.rstrip('/')}/api/generate",
        data=request_data,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            outer = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise LayerPipelineError(f"Ollama responded with HTTP {error.code}: {error.reason}.") from error
    except (URLError, TimeoutError, OSError) as error:
        raise LayerPipelineError(f"Ollama is not accessible at {base_url}: {error}") from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise LayerPipelineError("Ollama returned an invalid JSON response.") from error
    if not isinstance(outer, dict) or not isinstance(outer.get("response"), str):
        raise LayerPipelineError(f"Invalid response from model '{model}'.")
    raw = outer["response"]
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    # Model ignored schema enforcement — try to extract the first JSON object or array
    candidate = raw
    match = re.search(r"```(?:json)?\s*([\s\S]+?)```", candidate)
    if match:
        candidate = match.group(1).strip()
    else:
        for char in "[{":
            pos = candidate.find(char)
            if pos != -1:
                candidate = candidate[pos:]
                break
    # Try the full candidate, then progressively trim trailing characters
    # to recover truncated JSON (model cut off mid-stream)
    for end in range(len(candidate), max(len(candidate) - 512, 0), -1):
        try:
            return json.loads(candidate[:end])
        except json.JSONDecodeError:
            continue
    raise InvalidModelJSONError(f"Model '{model}' returned invalid JSON.")


def _request_layer_three_model(
    base_url: str,
    model: str,
    prompt: str,
    schema: dict[str, object],
    timeout: int,
    temperature: float,
) -> object:
    try:
        return _request_model(
            base_url, model, prompt, schema, timeout=timeout, temperature=temperature
        )
    except InvalidModelJSONError:
        corrective_prompt = (
            "Return only a valid JSON object that matches this schema exactly. "
            "No markdown, no explanation, no surrounding text.\n"
            f"Schema: {json.dumps(schema, ensure_ascii=False)}\n\n"
            f"Original task:\n{prompt}"
        )
        try:
            return _request_model(
                base_url, model, corrective_prompt,
                schema, timeout=timeout, temperature=0.1,
            )
        except InvalidModelJSONError as error:
            raise InvalidModelJSONError(
                f"{error} A single corrective retry also returned invalid JSON."
            ) from error


def _layer_two(
    workspace: Path,
    base_url: str,
    model: str,
    prompt_template: str,
    update: Callable[[dict[str, object]], None],
    cancelled: threading.Event,
) -> tuple[dict[str, object], bool]:
    modules_path = _checkpoint_path(workspace, 1)
    if not modules_path.exists():
        raise LayerPipelineError("Run Layer 1 before Layer 2.")
    modules = _read_json(modules_path, [])
    if not isinstance(modules, list):
        raise LayerPipelineError("The Layer 1 checkpoint is invalid.")
    checkpoint = _checkpoint_path(workspace, 2)
    metadata_path = _metadata_path(workspace, 2)
    metadata = _read_json(metadata_path, {
        "completed": [], "rejected": 0, "duplicates": 0,
        "chunks_processed": 0, "inventory_by_module": {},
    })
    if not isinstance(metadata, dict):
        raise LayerPipelineError("The partial Layer 2 checkpoint is invalid.")
    completed = set(metadata.get("completed", []))
    rejected = int(metadata.get("rejected", 0))
    duplicate_rules = int(metadata.get("duplicates", 0))
    chunks_processed = int(metadata.get("chunks_processed", 0))
    inventory_by_module = metadata.get("inventory_by_module", {})
    if not isinstance(inventory_by_module, dict):
        raise LayerPipelineError("The partial Layer 2 inventory is invalid.")
    rows = _read_csv(checkpoint, RULE_FIELDS)
    total = len(modules)

    def report() -> dict[str, object]:
        inventory_samples = [
            {"module": radical, "item": item}
            for radical, items in inventory_by_module.items()
            for item in items
        ][:5]
        return {
            "rules_approved": len(rows),
            "rules_extracted": len(rows) + rejected + duplicate_rules,
            "hallucinations_rejected": rejected,
            "evidence_validation_rejections": rejected,
            "duplicate_rules_removed": duplicate_rules,
            "modules_processed": len(completed),
            "modules_total": total,
            "modules_without_rules": max(
                len(completed) - len({row["radical_origem"] for row in rows}), 0
            ),
            "chunks_processed": chunks_processed,
            "logical_inventory_items": sum(len(items) for items in inventory_by_module.values()),
            "inventory_samples": inventory_samples,
            "samples": [
                {
                    "feature": row["nome_da_feature"],
                    "rule": row["especificacao_tecnica"],
                    "evidence": row["evidencia_codigo"],
                }
                for row in rows[:3]
            ],
            "model": model,
        }

    update({
        "status": "running", "progress": len(completed), "total": total,
        "detail": f"{len(completed)}/{total} modules processed",
    })
    schema = {
        "type": "object",
        "properties": {
            "dominio_funcional": {"type": "string"},
            "inventario_logico": {"type": "array", "items": {"type": "string"}},
            "regras_extraidas": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "nome_da_feature": {"type": "string"},
                        "especificacao_tecnica": {"type": "string"},
                        "evidencia_codigo": {"type": "string"},
                    },
                    "required": ["nome_da_feature", "especificacao_tecnica", "evidencia_codigo"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["dominio_funcional", "inventario_logico", "regras_extraidas"],
        "additionalProperties": False,
    }
    for index, module in enumerate(modules, start=1):
        radical = str(module["radical"]).strip()
        if radical in completed:
            continue
        if cancelled.is_set():
            return {
                "status": "paused", "progress": len(completed), "total": total,
                "report": report(),
            }, True
        code = str(module["codigo_completo"])
        chunks = [
            code[offset:offset + 8500]
            for offset in range(0, max(len(code), 1), 8000)
        ]
        module_rows = []
        module_rejected = 0
        module_inventory = []
        domain = radical
        for chunk_index, chunk in enumerate(chunks, start=1):
            prompt = _render_layer_prompt(2, prompt_template, {
                "radical": radical,
                "roles": str(module["papeis"]),
                "files": str(module["arquivos_grupo"]),
                "chunk_index": str(chunk_index),
                "chunk_count": str(len(chunks)),
                "messages": ", ".join(module.get("mensagens_literais", [])),
                "code": chunk,
            })
            result = _request_model(base_url, model, prompt, schema, timeout=180, temperature=0.3)
            if not isinstance(result, dict) or not isinstance(result.get("regras_extraidas"), list):
                raise LayerPipelineError(f"Invalid structured response for module '{radical}'.")
            inventory = result.get("inventario_logico", [])
            if isinstance(inventory, list):
                module_inventory.extend(
                    item.strip() for item in inventory
                    if isinstance(item, str) and item.strip()
                )
            domain_value = result.get("dominio_funcional")
            if isinstance(domain_value, str) and domain_value.strip():
                domain = domain_value.strip()
            original = str(module.get("codigo_original", ""))
            for rule in result["regras_extraidas"]:
                if not isinstance(rule, dict):
                    module_rejected += 1
                    continue
                name = rule.get("nome_da_feature")
                spec = rule.get("especificacao_tecnica")
                evidence = rule.get("evidencia_codigo")
                if not all(isinstance(value, str) and value.strip() for value in (name, spec, evidence)):
                    module_rejected += 1
                    continue
                if evidence.strip() not in original:
                    module_rejected += 1
                    continue
                module_rows.append({
                    "radical_origem": radical,
                    "modulo": domain,
                    "papel_arquitetural": str(module["papeis"]),
                    "arquivo_origem": str(module["arquivos_grupo"]),
                    "nome_da_feature": name.strip(),
                    "especificacao_tecnica": spec.strip(),
                    "evidencia_codigo": evidence.strip(),
                })
        inventory_by_module[radical] = list(dict.fromkeys(module_inventory))
        previous_count = len(rows) + len(module_rows)
        rows.extend(module_rows)
        deduplicated = {}
        for row in rows:
            deduplicated.setdefault(row["especificacao_tecnica"], row)
        rows = list(deduplicated.values())
        duplicate_rules += previous_count - len(rows)
        rejected += module_rejected
        chunks_processed += len(chunks)
        completed.add(radical)
        metadata.update({
            "completed": sorted(completed),
            "rejected": rejected,
            "duplicates": duplicate_rules,
            "chunks_processed": chunks_processed,
            "inventory_by_module": inventory_by_module,
        })
        _write_csv(checkpoint, RULE_FIELDS, rows)
        _write_json(metadata_path, metadata)
        update({
            "status": "running", "progress": len(completed), "total": total,
            "detail": f"Module {index}/{total}: {radical}",
        })
        if cancelled.is_set():
            return {
                "status": "paused", "progress": len(completed), "total": total,
                "report": report(),
            }, True
    final_report = report()
    metadata_path.unlink(missing_ok=True)
    return {
        "status": "completed", "progress": total, "total": total,
        "report": final_report, "checkpoint": str(checkpoint),
    }, False


def _numbers_and_quotes_preserved(original: str, generated: str) -> bool:
    original_numbers = set(_NUMBER_PATTERN.findall(original))
    generated_numbers = set(_NUMBER_PATTERN.findall(generated))
    original_quotes = set(_QUOTED_PATTERN.findall(original))
    generated_quotes = set(_QUOTED_PATTERN.findall(generated))
    return original_numbers.issubset(generated_numbers) and original_quotes.issubset(generated_quotes)


def _required_story_details(original: str) -> list[str]:
    return list(dict.fromkeys(
        _NUMBER_PATTERN.findall(original)
        + [f"'{value}'" for value in _QUOTED_PATTERN.findall(original)]
    ))


def _layer_three(
    workspace: Path,
    base_url: str,
    model: str,
    prompt_template: str,
    update: Callable[[dict[str, object]], None],
    cancelled: threading.Event,
    story_language: str = "en",
) -> tuple[dict[str, object], bool]:
    rules_path = _checkpoint_path(workspace, 2)
    if not rules_path.exists():
        raise LayerPipelineError("Run Layer 2 before Layer 3.")
    rules = _read_csv(rules_path, RULE_FIELDS)
    if not rules:
        raise LayerPipelineError(
            "Layer 2 did not approve any rules. Rerun it with evidence or review Layer 1."
        )
    checkpoint = _checkpoint_path(workspace, 3)
    metadata_path = _metadata_path(workspace, 3)
    metadata = _read_json(metadata_path, {
        "completed": [], "fallback_calls": 0, "batches_completed": 0,
    })
    if not isinstance(metadata, dict):
        raise LayerPipelineError("The partial Layer 3 checkpoint is invalid.")
    completed = {int(index) for index in metadata.get("completed", [])}
    fallback_calls = int(metadata.get("fallback_calls", 0))
    batches_completed = int(metadata.get("batches_completed", 0))
    rows = _read_csv(checkpoint, STORY_FIELDS)
    for row in rows:
        row.setdefault("language", "en")
    batch_size = 5
    total = len(rules)

    def report() -> dict[str, object]:
        return {
            "base_stories": len(rows),
            "language_counts": {
                language: sum(1 for row in rows if row.get("language", "en") == language)
                for language in ("en", "pt-BR")
            },
            "rules_processed": total,
            "rules_completed": len(completed),
            "batch_size": batch_size,
            "micro_batches": batches_completed,
            "fallback_calls": fallback_calls,
            "model": model,
            "samples": [
                {
                    "feature": row["nome_da_feature"],
                    "story": row["action"],
                    "module": row["modulo"],
                    "source_file": row["arquivo_origem"],
                }
                for row in rows[:3]
            ],
        }

    update({
        "status": "running", "progress": len(completed), "total": total,
        "detail": f"{len(completed)}/{total} rules processed",
    })
    schema = {
        "type": "object",
        "properties": {
            "resultados": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id_lote": {"type": "integer"},
                        "user_story_base": {"type": "string"},
                    },
                    "required": ["id_lote", "user_story_base"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["resultados"],
        "additionalProperties": False,
    }
    for start in range(0, total, batch_size):
        batch_indexes = [
            index for index in range(start, min(start + batch_size, total))
            if index not in completed
        ]
        if not batch_indexes:
            continue
        if cancelled.is_set():
            return {
                "status": "paused", "progress": len(completed), "total": total,
                "report": report(),
            }, True
        batch_rules = [rules[index] for index in batch_indexes]

        def request_batch(
            selected_rules: list[dict[str, str]],
            batch_offset: int,
            language: str,
        ) -> dict[int, str]:
            prompt_items = "\n".join(
                f"- id_lote: {position} | Module: {rule['modulo']} | "
                f"Feature: {rule['nome_da_feature']} | "
                f"Rule: {rule['especificacao_tecnica']}"
                for position, rule in enumerate(selected_rules, start=1)
            )
            prompt = _render_layer_prompt(3, prompt_template, {
                "batch_size": str(len(selected_rules)),
                "items": prompt_items,
                "language": language,
                "language_name": _story_language_name(language),
            })
            try:
                result = _request_layer_three_model(
                    base_url, model, prompt, schema, timeout=180, temperature=0.3
                )
            except InvalidModelJSONError:
                if len(selected_rules) == 1:
                    return {}
                midpoint = len(selected_rules) // 2
                return {
                    **request_batch(
                        selected_rules[:midpoint], batch_offset, language
                    ),
                    **request_batch(
                        selected_rules[midpoint:], batch_offset + midpoint, language
                    ),
                }

            generated: dict[int, str] = {}
            if isinstance(result, dict) and isinstance(result.get("resultados"), list):
                for item in result["resultados"]:
                    if (
                        isinstance(item, dict)
                        and type(item.get("id_lote")) is int
                        and 1 <= item["id_lote"] <= len(selected_rules)
                        and isinstance(item.get("user_story_base"), str)
                    ):
                        generated[batch_offset + item["id_lote"]] = (
                            item["user_story_base"].strip()
                        )
            return generated

        batch_rows = []
        for language in _active_story_languages(story_language):
            generated_by_id = request_batch(batch_rules, 0, language)
            for position, (rule_index, rule) in enumerate(zip(batch_indexes, batch_rules), start=1):
                story = generated_by_id.get(position, "")
                if not story or not _numbers_and_quotes_preserved(rule["especificacao_tecnica"], story):
                    fallback_calls += 1
                    fallback_items = (
                        f"- id_lote: 1 | Module: {rule['modulo']} | "
                        f"Feature: {rule['nome_da_feature']} | "
                        f"Rule: {rule['especificacao_tecnica']}"
                    )
                    fallback_prompt = _render_layer_prompt(3, prompt_template, {
                        "batch_size": "1",
                        "items": fallback_items,
                        "language": language,
                        "language_name": _story_language_name(language),
                    })
                    required_details = _required_story_details(
                        rule["especificacao_tecnica"]
                    )
                    if required_details:
                        fallback_prompt += (
                            "\n\nMandatory verbatim details for this rule: "
                            f"{'; '.join(required_details)}. "
                            "Include each detail exactly as shown in the user story."
                        )
                    try:
                        fallback = _request_layer_three_model(
                            base_url, model, fallback_prompt, schema,
                            timeout=120, temperature=0.3,
                        )
                    except InvalidModelJSONError:
                        fallback = {}
                    fallback_results = fallback.get("resultados", []) if isinstance(fallback, dict) else []
                    story = (
                        fallback_results[0].get("user_story_base", "").strip()
                        if fallback_results and isinstance(fallback_results[0], dict)
                        and isinstance(fallback_results[0].get("user_story_base"), str)
                        else ""
                    )
                if not story or not _numbers_and_quotes_preserved(rule["especificacao_tecnica"], story):
                    # Rule could not be converted after all retries — skip it
                    fallback_calls += 1
                    continue
                batch_rows.append({
                    "source_rule_index": rule_index,
                    "modulo": rule["modulo"],
                    "papel_arquitetural": rule["papel_arquitetural"],
                    "arquivo_origem": rule["arquivo_origem"],
                    "nome_da_feature": rule["nome_da_feature"],
                    "especificacao_tecnica": rule["especificacao_tecnica"],
                    "evidencia_codigo": rule["evidencia_codigo"],
                    "action": story,
                    "language": language,
                })
        rows.extend(batch_rows)
        completed.update(batch_indexes)
        batches_completed += 1
        _write_csv(checkpoint, STORY_FIELDS, rows)
        _write_json(metadata_path, {
            "completed": sorted(completed),
            "fallback_calls": fallback_calls,
            "batches_completed": batches_completed,
        })
        update({
            "status": "running", "progress": len(completed), "total": total,
            "detail": f"Batch complete: {len(completed)}/{total} rules",
        })
    rows = list({
        (row.get("language", "en"), row["action"]): row
        for row in rows
    }.values())
    _write_csv(checkpoint, STORY_FIELDS, rows)
    final_report = report()
    metadata_path.unlink(missing_ok=True)
    return {
        "status": "completed", "progress": total, "total": total,
        "report": final_report, "checkpoint": str(checkpoint),
    }, False


def _layer_four(
    workspace: Path,
    output_dir: Path,
    base_url: str,
    model: str,
    prompt_template: str,
    update: Callable[[dict[str, object]], None],
    cancelled: threading.Event,
    story_language: str,
) -> tuple[dict[str, object], bool]:
    stories_path = _checkpoint_path(workspace, 3)
    if not stories_path.exists():
        raise LayerPipelineError("Run Layer 3 before Layer 4.")
    stories = _read_csv(stories_path, STORY_FIELDS)
    if not stories:
        raise LayerPipelineError(
            "Layer 3 did not generate base stories. Rerun it before expanding personas."
        )
    checkpoint = _checkpoint_path(workspace, 4)
    metadata_path = _metadata_path(workspace, 4)
    metadata = _read_json(metadata_path, {
        "completed": [], "rejected": 0, "rejected_by_persona": {},
    })
    if not isinstance(metadata, dict):
        raise LayerPipelineError("The partial Layer 4 checkpoint is invalid.")
    completed = set(metadata.get("completed", []))
    rejected = int(metadata.get("rejected", 0))
    rejected_by_persona = metadata.get("rejected_by_persona", {})
    if not isinstance(rejected_by_persona, dict):
        raise LayerPipelineError("The partial Layer 4 audit is invalid.")
    rows = _read_csv(checkpoint, PERSONA_FIELDS)
    for row in rows:
        row.setdefault("language", "en")
    for story in stories:
        story.setdefault("language", "en")
    total = len(stories)
    progress_total = total + 1

    def report() -> dict[str, object]:
        persona_audit = {
            key: {
                "accepted": sum(
                    1 for row in rows
                    if row["origem_dado"] == label
                ),
                "rejected": int(rejected_by_persona.get(key, 0)),
            }
            for key, label in (
                ("po_agil", "Layer 4 • Agile PO"),
                ("qa_tecnico", "Layer 4 • Technical QA"),
                ("po_subjetivo", "Layer 4 • Subjective PO"),
            )
        }
        return {
            "base_stories": len(stories),
            "stories_processed": len(completed),
            "variations_approved": sum(item["accepted"] for item in persona_audit.values()),
            "variations_rejected": rejected,
            "persona_audit": persona_audit,
            "near_duplicates_removed": 0,
            "model": model,
        }

    update({
        "status": "running", "progress": len(completed), "total": progress_total,
        "detail": f"{len(completed)}/{total} user stories expanded",
    })
    schema = {
        "type": "object",
        "properties": {
            "variacao_po_agil": {"type": "string"},
            "variacao_qa_borda": {"type": "string"},
            "variacao_po_subjetivo": {"type": "string"},
        },
        "required": ["variacao_po_agil", "variacao_qa_borda", "variacao_po_subjetivo"],
        "additionalProperties": False,
    }
    for index, story in enumerate(stories, start=1):
        base = story["action"].strip()
        language = story.get("language", "en")
        completion_key = f"{language}:{base}"
        if base in completed or completion_key in completed:
            continue
        if cancelled.is_set():
            return {
                "status": "paused", "progress": len(completed), "total": progress_total,
                "report": report(),
            }, True
        prompt = _render_layer_prompt(4, prompt_template, {
            "feature": story["nome_da_feature"],
            "module": story["modulo"],
            "base_story": base,
            "language": language,
            "language_name": _story_language_name(language),
        })
        result = _request_model(base_url, model, prompt, schema, timeout=120, temperature=0.45)
        if not isinstance(result, dict):
            raise LayerPipelineError(f"Invalid structured response for '{story['nome_da_feature']}'.")
        personas = (
            ("po_agil", "Layer 4 • Agile PO", result.get("variacao_po_agil", "")),
            ("qa_tecnico", "Layer 4 • Technical QA", result.get("variacao_qa_borda", "")),
            ("po_subjetivo", "Layer 4 • Subjective PO", result.get("variacao_po_subjetivo", "")),
        )
        current_rows = [{
            "us_base_ref": base,
            "modulo": story["modulo"],
            "arquivo_origem": story["arquivo_origem"],
            "origem_dado": "Layer 3 • Base User Story",
            "nome_da_feature": story["nome_da_feature"],
            "action": base,
            "language": language,
        }]
        for persona_key, persona, variation in personas:
            if not isinstance(variation, str) or not variation.strip() or variation.strip() == base:
                rejected += 1
                rejected_by_persona[persona_key] = int(
                    rejected_by_persona.get(persona_key, 0)
                ) + 1
                continue
            text = variation.strip()
            valid = _numbers_and_quotes_preserved(base, text)
            if persona.endswith("Agile PO") and any(
                phrase in text.lower()
                for phrase in ("the system must", "the application must", "it is required that")
            ):
                valid = False
            if language == "pt-BR" and persona.endswith("Agile PO") and any(
                phrase in text.lower()
                for phrase in ("o sistema deve", "a aplicação deve", "é necessário que")
            ):
                valid = False
            subjective_terms = (
                _PT_BR_SUBJECTIVE_TERMS if language == "pt-BR"
                else _SUBJECTIVE_TERMS
            )
            if persona.endswith("Subjective PO") and not any(
                term in text.lower() for term in subjective_terms
            ):
                valid = False
            if valid:
                current_rows.append({
                    "us_base_ref": base,
                    "modulo": story["modulo"],
                    "arquivo_origem": story["arquivo_origem"],
                    "origem_dado": persona,
                    "nome_da_feature": story["nome_da_feature"],
                    "action": text,
                    "language": language,
                })
            else:
                rejected += 1
                rejected_by_persona[persona_key] = int(
                    rejected_by_persona.get(persona_key, 0)
                ) + 1
        rows.extend(current_rows)
        completed.add(completion_key)
        metadata.update({
            "completed": sorted(completed),
            "rejected": rejected,
            "rejected_by_persona": rejected_by_persona,
        })
        _write_csv(checkpoint, PERSONA_FIELDS, rows)
        _write_json(metadata_path, metadata)
        update({
            "status": "running", "progress": len(completed), "total": progress_total,
            "detail": f"User Story {index}/{total}: {story['nome_da_feature']}",
        })

    update({
        "status": "running",
        "progress": total,
        "total": progress_total,
        "detail": "Finalizing duplicate audit and CSV export...",
    })
    unique_actions = {}
    for row in rows:
        unique_actions.setdefault((row.get("language", "en"), row["action"]), row)
    candidates = list(unique_actions.values())
    near_duplicates = 0
    retained_candidates = []
    for language in ("en", "pt-BR"):
        locale_candidates = [
            row for row in candidates
            if row.get("language", "en") == language
        ]
        if len(locale_candidates) > 1:
            similarities = _tfidf_similarities(
                [row["action"] for row in locale_candidates], ngram_range=(1, 2)
            )
            size = len(locale_candidates)
            discarded: set[int] = set()
            for index, row in enumerate(locale_candidates):
                if index % 100 == 0 and cancelled.is_set():
                    return {
                        "status": "paused", "progress": total, "total": progress_total,
                        "report": report(),
                    }, True
                if index in discarded:
                    continue
                retained_candidates.append(row)
                discarded.update(
                    other for other in range(index + 1, len(locale_candidates))
                    if similarities[index * size + other] > 0.92
                    and row["nome_da_feature"] == locale_candidates[other]["nome_da_feature"]
                )
            near_duplicates += len(discarded)
        else:
            retained_candidates.extend(locale_candidates)
    candidates = retained_candidates
    final_rows = []
    for row in candidates:
        final_rows.append({
            "id": len(final_rows) + 1,
            "modulo": row["modulo"],
            "arquivo_origem": row["arquivo_origem"],
            "origem_dado": row["origem_dado"],
            "nome_da_feature": row["nome_da_feature"],
            "action": row["action"],
            "language": row.get("language", "en"),
            "registro_padrao": (
                f'nome da feature: {row["nome_da_feature"]} Action:"{row["action"]}"'
            ),
        })
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    repository_slug = _repository_slug(workspace)
    export_languages = ["en", "pt-BR"] if story_language == "both" else [story_language]
    language_rows = {
        language: [
            {**row, "id": index}
            for index, row in enumerate(
                (record for record in final_rows if record["language"] == language),
                start=1,
            )
        ]
        for language in export_languages
    }
    if any(not rows_for_language for rows_for_language in language_rows.values()):
        raise LayerPipelineError(
            "Layer 4 could not create a non-empty dataset for every selected language."
        )

    collision_suffix = 1
    while True:
        collision = "" if collision_suffix == 1 else f"_{collision_suffix}"
        output_paths = {
            language: output_dir / (
                f"{repository_slug}_{timestamp}"
                f"{'_' + language.upper() if story_language == 'both' else ''}"
                f"{collision}.csv"
            )
            for language in export_languages
        }
        if not any(path.exists() for path in output_paths.values()):
            break
        collision_suffix += 1

    created_paths = []
    try:
        for language, output_path in output_paths.items():
            _write_csv(output_path, OUTPUT_FIELDS, language_rows[language])
            created_paths.append(output_path)
    except LayerPipelineError as error:
        cleanup_errors = []
        for output_path in created_paths:
            try:
                output_path.unlink()
            except OSError as cleanup_error:
                cleanup_errors.append(f"{output_path.name}: {cleanup_error}")
        if cleanup_errors:
            raise LayerPipelineError(
                f"{error} Could not remove partial exports: {'; '.join(cleanup_errors)}"
            ) from error
        raise

    outputs = [
        {
            "language": language,
            "file_name": output_paths[language].name,
            "output_path": str(output_paths[language]),
            "final_stories": len(language_rows[language]),
            "file_size_bytes": output_paths[language].stat().st_size,
        }
        for language in export_languages
    ]
    output_path = output_paths[export_languages[0]]
    total_file_size = sum(int(output["file_size_bytes"]) for output in outputs)
    final_report = report()
    final_report.update({
        "base_stories": len(stories),
        "final_stories": len(final_rows),
        "variations_approved": max(len(rows) - len(stories), 0),
        "variations_rejected": rejected,
        "near_duplicates_removed": near_duplicates,
        "expansion_factor": round(len(final_rows) / max(len(stories), 1), 2),
        "file_name": "; ".join(output["file_name"] for output in outputs),
        "output_path": str(output_path),
        "outputs": outputs,
        "output_paths": [output["output_path"] for output in outputs],
        "file_names": [output["file_name"] for output in outputs],
        "file_size_bytes": total_file_size,
        "file_size_mb": round(total_file_size / (1024 * 1024), 3),
        "language_counts": {
            language: len(language_rows.get(language, []))
            for language in ("en", "pt-BR")
        },
        "model": model,
        "samples": [
            {
                "feature": story["nome_da_feature"],
                "base_story": story["action"],
                "language": story.get("language", "en"),
                "po_agil": next(
                    (
                        row["action"] for row in candidates
                        if row["us_base_ref"] == story["action"]
                        and row["origem_dado"] == "Layer 4 • Agile PO"
                        and row.get("language", "en") == story.get("language", "en")
                    ),
                    "",
                ),
                "qa_tecnico": next(
                    (
                        row["action"] for row in candidates
                        if row["us_base_ref"] == story["action"]
                        and row["origem_dado"] == "Layer 4 • Technical QA"
                        and row.get("language", "en") == story.get("language", "en")
                    ),
                    "",
                ),
                "po_subjetivo": next(
                    (
                        row["action"] for row in candidates
                        if row["us_base_ref"] == story["action"]
                        and row["origem_dado"] == "Layer 4 • Subjective PO"
                        and row.get("language", "en") == story.get("language", "en")
                    ),
                    "",
                ),
            }
            for story in stories[:3]
        ],
    })
    metadata_path.unlink(missing_ok=True)
    return {
        "status": "completed", "progress": progress_total, "total": progress_total,
        "report": final_report, "checkpoint": str(checkpoint),
        "final_output": str(output_path),
        "final_outputs": [output["output_path"] for output in outputs],
    }, False


def execute_layer(
    layer: int,
    root: Path,
    output_dir: Path,
    scan_config: ScanConfig,
    base_url: str,
    model: str,
    prompt: str,
    state: dict[str, object],
    update_state: Callable[[dict[str, object]], None],
    cancelled: threading.Event,
    story_language: str = "en",
) -> dict[str, object]:
    if layer not in LAYER_NAMES:
        raise LayerPipelineError("The requested layer must be between 1 and 4.")
    workspace = repository_workspace(root, output_dir)
    workspace.mkdir(parents=True, exist_ok=True)
    validate_layer_prerequisites(state, layer)
    layers = state["layers"]

    current = layers[str(layer)]
    resume = bool(current.pop("_resume_checkpoint", False)) or current.get("status") in {
        "paused", "error",
    }
    previous_story_language = current.get("story_language", "en")
    if story_language not in {"en", "pt-BR", "both"}:
        raise LayerPipelineError("The story language must be 'en', 'pt-BR' or 'both'.")
    if resume and previous_story_language != story_language:
        resume = False
    if not resume:
        for affected in range(layer, 5):
            layers[str(affected)] = {
                "status": "pending", "progress": 0, "total": 0,
                "report": None, "error": None,
            }
            checkpoint = _checkpoint_path(workspace, affected)
            metadata = _metadata_path(workspace, affected)
            checkpoint.unlink(missing_ok=True)
            metadata.unlink(missing_ok=True)
        state["final_output"] = None
        state["final_outputs"] = []
        state.pop("history_warning", None)

    current = layers[str(layer)]
    progress_at_start = max(int(current.get("progress", 0)), 0)
    previous_report = current.get("report")
    previous_elapsed = (
        float(previous_report.get("elapsed_seconds", 0))
        if isinstance(previous_report, dict)
        else 0.0
    )
    started = time.perf_counter()
    model_runs = current.get("model_runs", [])
    if not isinstance(model_runs, list):
        raise LayerPipelineError(f"The configuration history for Layer {layer} is invalid.")
    prompt_revision = (
        hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:12]
        if prompt
        else None
    )
    model_runs = [*model_runs, {
        "model": model or "CPU",
        "prompt_revision": prompt_revision,
        "units_completed_at_start": int(current.get("progress", 0)),
        "started_at": datetime.now().isoformat(timespec="seconds"),
    }]
    current["model_runs"] = model_runs
    current.update({
        "status": "running",
        "error": None,
        "model": model or "CPU",
        "story_language": story_language,
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "progress_at_start": progress_at_start,
    })
    state["running_layer"] = layer
    update_state(state)

    def update_progress(changes: dict[str, object]) -> None:
        current.update(changes)
        update_state(state)

    try:
        if layer == 1:
            result, paused = _layer_one(root, scan_config, workspace, update_progress, cancelled)
        elif layer == 2:
            result, paused = _layer_two(
                workspace, base_url, model, prompt, update_progress, cancelled
            )
        elif layer == 3:
            result, paused = _layer_three(
                workspace, base_url, model, prompt, update_progress, cancelled, story_language
            )
        else:
            result, paused = _layer_four(
                workspace, workspace.parent, base_url, model, prompt,
                update_progress, cancelled, story_language
            )
        report = result.get("report")
        if isinstance(report, dict):
            report["elapsed_seconds"] = round(
                previous_elapsed + time.perf_counter() - started, 2
            )
            unique_models = list(dict.fromkeys(run["model"] for run in model_runs))
            report["model_runs"] = list(model_runs)
            report["models_used"] = unique_models
            report["prompt_revisions"] = list(dict.fromkeys(
                run["prompt_revision"] for run in model_runs if run["prompt_revision"]
            ))
            report["model"] = unique_models[0] if len(unique_models) == 1 else "Multiple models"
            if layer == 3:
                report["seconds_per_story"] = round(
                    report["elapsed_seconds"] / max(int(report.get("base_stories", 0)), 1),
                    2,
                )
            if layer == 4:
                layer_reports = []
                total_elapsed = 0.0
                for index in range(1, 5):
                    layer_report = (
                        report if index == 4
                        else layers[str(index)].get("report")
                    )
                    layer_report = layer_report if isinstance(layer_report, dict) else {}
                    elapsed = float(layer_report.get("elapsed_seconds", 0))
                    total_elapsed += elapsed
                    layer_reports.append({
                        "layer": index,
                        "models": layer_report.get("models_used", ["CPU"] if index == 1 else []),
                        "volume": (
                            layer_report.get("modules_correlated") if index == 1
                            else layer_report.get("rules_approved") if index == 2
                            else layer_report.get("base_stories") if index == 3
                            else layer_report.get("final_stories")
                        ),
                        "elapsed_seconds": elapsed,
                    })
                final_story_count = int(report.get("final_stories", 0))
                report["pipeline_performance"] = {
                    "layers": layer_reports,
                    "total_elapsed_seconds": round(total_elapsed, 2),
                    "expansion_factor": report.get("expansion_factor", 0),
                    "seconds_per_final_story": round(
                        total_elapsed / max(final_story_count, 1), 2
                    ),
                }
                report["seconds_per_final_story"] = report["pipeline_performance"][
                    "seconds_per_final_story"
                ]
        current.update(result)
        current["status"] = "paused" if paused else "completed"
        current["finished_at"] = datetime.now().isoformat(timespec="seconds")
        if not paused and layer == 4:
            state["final_output"] = result.get("final_output")
            state["final_outputs"] = result.get("final_outputs", [])
        state["running_layer"] = None
        update_state(state)
        return result
    except Exception as error:
        current.update({
            "status": "error",
            "error": str(error),
            "finished_at": datetime.now().isoformat(timespec="seconds"),
        })
        if isinstance(current.get("report"), dict):
            current["report"]["elapsed_seconds"] = round(
                previous_elapsed + time.perf_counter() - started, 2
            )
        state["running_layer"] = None
        update_state(state)
        if isinstance(error, LayerPipelineError):
            raise
        raise LayerPipelineError(f"Failure in Layer {layer}: {error}") from error
