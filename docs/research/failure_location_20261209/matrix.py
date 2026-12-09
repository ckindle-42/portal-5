"""One-variable matrix for the compliance holdout oracle packets. One cell, one variable."""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import time
import urllib.error
import urllib.request

SYS = (
    "You are a NERC CIP compliance analyst answering an analyst at a Responsible Entity. "
    "Answer only from the excerpts. Excerpts are NERC standards (binding requirements), "
    "NERC guidance (Guidelines and Technical Basis, Measures, RSAW, technical rationale, "
    "implementation plans: guidance, never obligation), and the entity's own procedures, "
    "policies and notes. Quote the exact words you rely on in double quotes and name the "
    "document and section each quote comes from. Keep the standard's obligation, NERC "
    "guidance and the entity's own documents distinct. If the excerpts do not settle a "
    "point, say what is missing instead of guessing."
)

SAMPLING = {
    "none": {},
    "qwen_instruct": {
        "temperature": 0.7,
        "top_p": 0.8,
        "top_k": 20,
        "min_p": 0.0,
        "presence_penalty": 1.5,
        "repetition_penalty": 1.0,
    },
    "qwen_thinking": {
        "temperature": 1.0,
        "top_p": 0.95,
        "top_k": 20,
        "min_p": 0.0,
        "presence_penalty": 1.5,
        "repetition_penalty": 1.0,
    },
    "inkling": {"temperature": 1.0, "top_p": 0.95},
    "gemma4": {"temperature": 1.0, "top_p": 0.95, "top_k": 64},
    "granite": {"temperature": 0.0},
    "glm": {"temperature": 1.0, "top_p": 0.95},
}


def repo_root() -> pathlib.Path:
    here = pathlib.Path(__file__).resolve()
    for candidate in here.parents:
        if (candidate / "config" / "portal.yaml").is_file():
            return candidate
    raise SystemExit("repo root not found from " + str(here))


def load_cells() -> list[dict[str, object]]:
    raw = json.loads((pathlib.Path(__file__).parent / "matrix_cells.json").read_text())
    cells: list[dict[str, object]] = []
    for row in raw:
        env = str(row.get("model_env") or "")
        row["model"] = os.environ.get(env, row["model_default"]) if env else row["model_default"]
        row["sampling_values"] = dict(SAMPLING[str(row["sampling"])])
        cells.append(row)
    return cells


def packet_user(entry: dict[str, object]) -> str:
    chunks: list[str] = []
    governing = entry.get("governing") if isinstance(entry.get("governing"), list) else []
    operator = (
        entry.get("operator_evidence") if isinstance(entry.get("operator_evidence"), list) else []
    )
    for item in governing:
        if isinstance(item, dict):
            chunks.append(f"[NERC standard | {item.get('ref', '')}]\n{item.get('text', '')}")
    for item in operator:
        if isinstance(item, dict):
            chunks.append(
                f"[Entity document | {item.get('document', '')} {item.get('locator', '')}]\n"
                f"{item.get('text', '')}"
            )
    return f"Question: {entry.get('question', '')}\n\nExcerpts:\n" + "\n\n".join(chunks)


def messages_for(cell: dict[str, object], user: str) -> list[dict[str, str]]:
    if cell.get("system"):
        return [{"role": "system", "content": SYS}, {"role": "user", "content": user}]
    return [{"role": "user", "content": user}]


def post_json(url: str, body: dict[str, object], headers: dict[str, str]) -> dict[str, object]:
    request = urllib.request.Request(
        url, data=json.dumps(body).encode(), headers=headers, method="POST"
    )
    with urllib.request.urlopen(request, timeout=1800) as response:
        payload = json.load(response)
    if not isinstance(payload, dict):
        raise RuntimeError("response was not a JSON object")
    return payload


def openai_answer(payload: dict[str, object]) -> tuple[str, str | None, object]:
    choices = payload.get("choices")
    choice = choices[0] if isinstance(choices, list) and choices else {}
    message = choice.get("message") if isinstance(choice, dict) else {}
    content = message.get("content") if isinstance(message, dict) else ""
    finish = choice.get("finish_reason") if isinstance(choice, dict) else None
    return str(content or ""), finish if isinstance(finish, str) else None, payload.get("usage")


def ollama_answer(payload: dict[str, object]) -> tuple[str, str | None, object]:
    message = payload.get("message") if isinstance(payload.get("message"), dict) else {}
    content = message.get("content") if isinstance(message, dict) else ""
    done = payload.get("done_reason")
    usage = {
        "prompt_tokens": payload.get("prompt_eval_count"),
        "completion_tokens": payload.get("eval_count"),
    }
    return str(content or ""), done if isinstance(done, str) else None, usage


def omlx_body(cell: dict[str, object], user: str) -> dict[str, object]:
    body: dict[str, object] = {
        "model": cell["model"],
        "stream": False,
        "messages": messages_for(cell, user),
        "max_tokens": cell["max_tokens"],
        **cell["sampling_values"],
    }
    template: dict[str, object] = {}
    if cell.get("think") is not None:
        template["enable_thinking"] = bool(cell["think"])
    if cell.get("reasoning_effort"):
        template["reasoning_effort"] = cell["reasoning_effort"]
    if template:
        body["chat_template_kwargs"] = template
    return body


def call_pipeline(cell: dict[str, object], user: str) -> tuple[str, str | None, object]:
    base = os.environ.get("PIPELINE_URL", "http://127.0.0.1:9099").rstrip("/")
    body: dict[str, object] = {
        "model": cell["model"],
        "stream": False,
        "tools": [],
        "tool_choice": "none",
        "messages": messages_for(cell, user),
    }
    if not cell.get("persona"):
        body["portal_client_tools_only"] = True
    body.update(cell["sampling_values"])
    payload = post_json(
        base + "/v1/chat/completions",
        body,
        {
            "Authorization": "Bearer " + os.environ["PIPELINE_API_KEY"],
            "Content-Type": "application/json",
        },
    )
    return openai_answer(payload)


def call_omlx(cell: dict[str, object], user: str) -> tuple[str, str | None, object]:
    base = os.environ.get("OMLX_URL", "http://127.0.0.1:8085").rstrip("/")
    payload = post_json(
        base + "/v1/chat/completions",
        omlx_body(cell, user),
        {
            "Authorization": "Bearer " + os.environ.get("OMLX_API_KEY", ""),
            "Content-Type": "application/json",
        },
    )
    return openai_answer(payload)


def call_ollama(cell: dict[str, object], user: str) -> tuple[str, str | None, object]:
    base = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    options = dict(cell["sampling_values"])
    options["num_predict"] = cell["max_tokens"]
    body: dict[str, object] = {
        "model": cell["model"],
        "stream": False,
        "messages": messages_for(cell, user),
        "options": options,
    }
    if cell.get("think") is not None:
        body["think"] = bool(cell["think"])
    payload = post_json(base + "/api/chat", body, {"Content-Type": "application/json"})
    return ollama_answer(payload)


def call_cell(cell: dict[str, object], user: str) -> tuple[str, str | None, object]:
    engine = cell["engine"]
    if engine == "pipeline":
        return call_pipeline(cell, user)
    if engine == "omlx":
        return call_omlx(cell, user)
    if engine == "ollama":
        return call_ollama(cell, user)
    raise RuntimeError("no engine call for " + str(engine))


def one_row(
    cell: dict[str, object],
    entry: dict[str, object],
    started: float,
    answer: str,
    finish: str | None,
    usage: object,
) -> dict[str, object]:
    return {
        "question_id": entry.get("question_id"),
        "suite": str(entry.get("question_id", "")).split(":", 1)[0],
        "question": entry.get("question"),
        "secs": round(time.time() - started),
        "finish_reason": finish,
        "usage": usage,
        "cell": cell["name"],
        "model": cell["model"],
        "sampling": cell["sampling_values"],
        "think": cell.get("think"),
        "max_tokens": cell.get("max_tokens"),
        "answer": answer,
    }


def run_cell(cell: dict[str, object], out_dir: pathlib.Path) -> pathlib.Path:
    if cell["engine"] == "file":
        path = (
            repo_root() / "docs/research/failure_location_20261209/answers_reference_holdout.json"
        )
        print("reference answers already at", path)
        return path
    packets = json.loads((repo_root() / "coding_task/oracle_packets_holdout.json").read_text())
    if not isinstance(packets, list):
        raise SystemExit("oracle packets are not a list")
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / f"answers_{cell['name']}_holdout.json"
    rows: list[dict[str, object]] = []
    for entry in packets:
        if not isinstance(entry, dict):
            continue
        started = time.time()
        try:
            answer, finish, usage = call_cell(cell, packet_user(entry))
        except (urllib.error.URLError, TimeoutError, RuntimeError, KeyError) as exc:
            answer, finish, usage = f"ERROR {exc}", None, None
        rows.append(one_row(cell, entry, started, answer, finish, usage))
        json.dump(rows, dest.open("w"), indent=1)
        print(
            f"{entry.get('question_id')} {rows[-1]['secs']}s finish={finish} chars={len(answer)}",
            flush=True,
        )
    return dest


def print_list(rows: list[dict[str, object]]) -> None:
    print("Wave A is the hour. Wave B only if A still looks like the model.")
    print("A length finish_reason means the max_tokens cap truncated the answer.")
    for cell in rows:
        print(
            f"{cell['name']:<28} {cell['minutes']:>4} min  [{cell['wave']}] {cell['changes']}"
            f"\n{'':<34}against: {cell['against']}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="print the matrix and exit")
    parser.add_argument("--cell", help="run one cell by name")
    parser.add_argument("--out", type=pathlib.Path, default=None, help="output directory")
    args = parser.parse_args()
    rows = load_cells()
    if args.list or not args.cell:
        print_list(rows)
        if not args.cell:
            return
    match = [cell for cell in rows if cell["name"] == args.cell]
    if not match:
        raise SystemExit("unknown cell " + args.cell)
    out = args.out or (repo_root() / "coding_task/failure_location/out")
    print("wrote", run_cell(match[0], out))


if __name__ == "__main__":
    main()
