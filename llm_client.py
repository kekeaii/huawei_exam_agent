#!/usr/bin/env python3
import json
import os
import urllib.error
import urllib.request
from pathlib import Path


class LLMConfigError(RuntimeError):
    pass


def _read_code(source_path: Path) -> str:
    return source_path.read_text(encoding="utf-8")


def _extract_topic_notes(problem: dict, topic_summary: dict) -> str:
    sections = []
    for topic in problem.get("topics", []):
        if topic not in topic_summary:
            continue
        item = topic_summary[topic]
        sections.append(
            f"- {topic}: when={'; '.join(item['when_to_use'])}; "
            f"mistakes={'; '.join(item['mistakes'])}; "
            f"focus={'; '.join(item['focus'])}"
        )
    return "\n".join(sections) if sections else "- no extra topic notes"


def _post_json(url: str, headers: dict, payload: dict, timeout: int = 60) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={**headers, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error: {exc.reason}") from exc


def _call_minimax_chat(system: str, user: str, max_tokens: int = 1200) -> dict:
    api_key = os.getenv("MINIMAX_API_KEY")
    base_url = os.getenv("MINIMAX_BASE_URL", "https://api.minimax.io/v1")
    model = os.getenv("MINIMAX_MODEL", "MiniMax-M2.5")
    if not api_key:
        raise LLMConfigError("MINIMAX_API_KEY is not set")

    url = f"{base_url.rstrip('/')}/chat/completions"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.2,
        "max_tokens": max_tokens,
    }
    response = _post_json(
        url,
        headers={"Authorization": f"Bearer {api_key}"},
        payload=payload,
    )
    text = response["choices"][0]["message"]["content"]
    return {
        "provider": "minimax",
        "model": model,
        "text": text.strip(),
        "raw": response,
    }


def _call_anthropic_messages(system: str, user: str, max_tokens: int = 1200) -> dict:
    api_key = os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN")
    base_url = os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com")
    model = os.getenv("MODEL_ID")
    if not api_key:
        raise LLMConfigError("ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN is not set")
    if not model:
        raise LLMConfigError("MODEL_ID is not set")

    url = f"{base_url.rstrip('/')}/v1/messages"
    payload = {
        "model": model,
        "system": system,
        "max_tokens": max_tokens,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": user,
                    }
                ],
            }
        ],
    }
    response = _post_json(
        url,
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
        payload=payload,
    )
    text_parts = []
    for item in response.get("content", []):
        if item.get("type") == "text":
            text_parts.append(item.get("text", ""))
    return {
        "provider": "anthropic",
        "model": model,
        "text": "\n".join(text_parts).strip(),
        "raw": response,
    }


def _call_siliconflow_chat(system: str, user: str, max_tokens: int = 1200) -> dict:
    api_key = os.getenv("SILICONFLOW_API_KEY")
    base_url = os.getenv("SILICONFLOW_BASE_URL", "https://api.siliconflow.cn/v1")
    model = os.getenv("SILICONFLOW_MODEL", "Qwen/Qwen2.5-72B-Instruct")
    if not api_key:
        raise LLMConfigError("SILICONFLOW_API_KEY is not set")

    url = f"{base_url.rstrip('/')}/chat/completions"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.2,
        "max_tokens": max_tokens,
        "stream": False,
    }
    response = _post_json(
        url,
        headers={"Authorization": f"Bearer {api_key}"},
        payload=payload,
    )
    message = response["choices"][0]["message"]
    text = message.get("content", "") or message.get("reasoning_content", "")
    return {
        "provider": "siliconflow",
        "model": model,
        "text": text.strip(),
        "raw": response,
    }


def call_llm_text(system: str, user: str, max_tokens: int = 1200) -> dict:
    provider = os.getenv("LLM_PROVIDER", "siliconflow").strip().lower()
    if provider == "siliconflow":
        return _call_siliconflow_chat(system, user, max_tokens=max_tokens)
    if provider == "minimax":
        return _call_minimax_chat(system, user, max_tokens=max_tokens)
    if provider == "anthropic":
        return _call_anthropic_messages(system, user, max_tokens=max_tokens)
    raise LLMConfigError("LLM_PROVIDER must be 'siliconflow', 'minimax', or 'anthropic'")


def _build_review_messages(source_code: str, language: str, problem: dict, judge_result: dict, topic_summary: dict, user_goal: str):
    system = (
        "You are a Huawei written-test coding coach. "
        "You are not the judge. The local judge result is the source of truth. "
        "Your task is to review the submitted code and improve the candidate's stability under timed ACM conditions.\n"
        "Rules:\n"
        "- Keep feedback concrete and terse.\n"
        "- Do not provide a full rewritten solution unless the user explicitly asks.\n"
        "- Explain why the current code passed or failed.\n"
        "- Focus on input/output discipline, edge cases, algorithm fit, time complexity, and coding stability.\n"
        "- End with a short prioritized improvement list."
    )
    user = (
        f"User goal: {user_goal}\n\n"
        f"Problem id: {problem['id']}\n"
        f"Problem title: {problem['title']}\n"
        f"Difficulty: {problem['difficulty']}\n"
        f"Topics: {', '.join(problem['topics'])}\n"
        f"Source note: {problem['note']}\n\n"
        f"Judge status: {judge_result['status']}\n"
        f"Judge summary: {judge_result['summary']}\n"
        f"Judge details: {judge_result.get('details', '(none)')}\n\n"
        "Topic review notes:\n"
        f"{_extract_topic_notes(problem, topic_summary)}\n\n"
        f"Language: {language}\n"
        "Submitted code:\n"
        f"```{language}\n{source_code}\n```"
    )
    return system, user


def review_submission_with_llm(source_path: Path, language: str, problem: dict, judge_result: dict, topic_summary: dict, user_goal: str):
    code = _read_code(source_path)
    system, user = _build_review_messages(
        source_code=code,
        language=language,
        problem=problem,
        judge_result=judge_result,
        topic_summary=topic_summary,
        user_goal=user_goal,
    )
    return call_llm_text(system, user, max_tokens=1200)


def judge_submission_with_llm(problem: dict, language: str, code: str, hidden_cases: list, topic_summary: dict) -> dict:
    system = (
        "You are an OJ judge agent for Huawei written-test practice. "
        "You must evaluate the submission against the provided cases and return strict JSON only.\n"
        "Verdict must be one of: AC, WA, RE, TLE.\n"
        "Do not explain outside JSON."
    )
    user = (
        f"Problem id: {problem['id']}\n"
        f"Title: {problem['title']}\n"
        f"Difficulty: {problem['difficulty']}\n"
        f"Topics: {', '.join(problem['topics'])}\n"
        f"Prompt summary: {problem.get('prompt', '')}\n"
        f"Input spec: {problem.get('input_format', '')}\n"
        f"Output spec: {problem.get('output_format', '')}\n"
        f"Constraints: {problem.get('constraints', '')}\n"
        "Topic notes:\n"
        f"{_extract_topic_notes(problem, topic_summary)}\n\n"
        f"Language: {language}\n"
        "Submission:\n"
        f"```{language}\n{code}\n```\n\n"
        "Hidden evaluation cases:\n"
        f"{json.dumps(hidden_cases, ensure_ascii=False, indent=2)}\n\n"
        "Return JSON in this schema only:\n"
        "{\"verdict\":\"AC|WA|RE|TLE\",\"summary\":\"...\",\"mistakes\":[\"...\"],\"improvements\":[\"...\"],\"confidence\":0.0}"
    )
    response = call_llm_text(system, user, max_tokens=1400)
    text = response["text"]
    parsed = _extract_json_object(text)
    parsed["provider"] = response["provider"]
    parsed["model"] = response["model"]
    parsed["raw_text"] = text
    return parsed


def chat_with_agent(problem: dict, language: str, code: str, chat_history: list, topic_summary: dict) -> dict:
    system = (
        "You are a Huawei written-test coding coach in a live OJ interface. "
        "Answer questions about the current problem and current code. "
        "Be concise, technical, and focused on helping the candidate improve. "
        "Do not leak a full solution unless the user explicitly asks for one."
    )
    history_lines = []
    for item in chat_history[-10:]:
        role = item.get("role", "user")
        content = item.get("content", "")
        history_lines.append(f"{role}: {content}")
    user = (
        f"Problem id: {problem['id']}\n"
        f"Title: {problem['title']}\n"
        f"Prompt summary: {problem.get('prompt', '')}\n"
        f"Input spec: {problem.get('input_format', '')}\n"
        f"Output spec: {problem.get('output_format', '')}\n"
        f"Topics: {', '.join(problem['topics'])}\n"
        "Topic notes:\n"
        f"{_extract_topic_notes(problem, topic_summary)}\n\n"
        f"Language: {language}\n"
        "Current code:\n"
        f"```{language}\n{code}\n```\n\n"
        "Recent conversation:\n"
        + "\n".join(history_lines)
    )
    return call_llm_text(system, user, max_tokens=1000)


def _extract_json_object(text: str) -> dict:
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise RuntimeError(f"Model did not return JSON: {text}")
    payload = text[start:end + 1]
    try:
        return json.loads(payload)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Model returned invalid JSON: {payload}") from exc
