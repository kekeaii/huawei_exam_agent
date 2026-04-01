#!/usr/bin/env python3
import json
import os
import random
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from llm_client import LLMConfigError, chat_with_agent, judge_submission_with_llm


BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
DATA_DIR = BASE_DIR / "data"
USER_DATA_DIR = BASE_DIR / "user_data"


def load_local_env() -> None:
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value


def ensure_dirs() -> None:
    USER_DATA_DIR.mkdir(parents=True, exist_ok=True)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_problems():
    return load_json(DATA_DIR / "problems.json")["problems"]


def load_testcases():
    return load_json(DATA_DIR / "testcases.json")


def load_topics():
    return load_json(DATA_DIR / "topic_summary.json")["topics"]


class OJHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/problems":
            return self._handle_list_problems(parse_qs(parsed.query))
        if parsed.path.startswith("/api/problems/"):
            return self._handle_get_problem(parsed.path.split("/")[-1])
        if parsed.path == "/api/health":
            return self._send_json({"ok": True})
        return super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/challenge":
            return self._handle_challenge()
        if parsed.path == "/api/submit":
            return self._handle_submit()
        if parsed.path == "/api/chat":
            return self._handle_chat()
        self.send_error(HTTPStatus.NOT_FOUND, "Unknown API endpoint")

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode("utf-8"))

    def _send_json(self, payload, status=HTTPStatus.OK):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _problem_public_view(self, problem):
        return {
            "id": problem["id"],
            "title": problem["title"],
            "difficulty": problem["difficulty"],
            "topics": problem["topics"],
            "source_url": problem["source_url"],
            "source_name": problem["source_name"],
            "prompt": problem["prompt"],
            "input_format": problem["input_format"],
            "output_format": problem["output_format"],
            "constraints": problem["constraints"],
            "examples": problem["examples"],
            "starter_code": problem.get("starter_code", {}),
            "note": problem["note"],
        }

    def _handle_list_problems(self, query):
        problems = load_problems()
        difficulty = query.get("difficulty", [None])[0]
        topic = query.get("topic", [None])[0]
        items = []
        for problem in problems:
            if difficulty and problem["difficulty"] != difficulty:
                continue
            if topic and topic not in problem["topics"]:
                continue
            items.append(self._problem_public_view(problem))
        return self._send_json({"problems": items})

    def _handle_get_problem(self, problem_id):
        problems = {item["id"]: item for item in load_problems()}
        problem = problems.get(problem_id)
        if not problem:
            return self._send_json({"error": "problem not found"}, status=HTTPStatus.NOT_FOUND)
        return self._send_json({"problem": self._problem_public_view(problem)})

    def _handle_challenge(self):
        payload = self._read_json()
        count = int(payload.get("count", 3))
        difficulty = payload.get("difficulty")
        topic = payload.get("topic")
        pool = []
        for problem in load_problems():
            if difficulty and problem["difficulty"] != difficulty:
                continue
            if topic and topic not in problem["topics"]:
                continue
            pool.append(problem)
        if len(pool) < count:
            return self._send_json({"error": "not enough problems"}, status=HTTPStatus.BAD_REQUEST)
        picked = random.sample(pool, count)
        return self._send_json({"problems": [self._problem_public_view(item) for item in picked]})

    def _handle_submit(self):
        payload = self._read_json()
        problem_id = payload.get("problem_id")
        code = payload.get("code", "")
        language = payload.get("language", "python")
        problems = {item["id"]: item for item in load_problems()}
        problem = problems.get(problem_id)
        if not problem:
            return self._send_json({"error": "problem not found"}, status=HTTPStatus.NOT_FOUND)
        if not code.strip():
            return self._send_json({"error": "code is required"}, status=HTTPStatus.BAD_REQUEST)
        hidden_cases = load_testcases().get(problem_id, [])
        try:
            result = judge_submission_with_llm(problem, language, code, hidden_cases, load_topics())
        except (LLMConfigError, RuntimeError) as exc:
            return self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_GATEWAY)
        return self._send_json({"result": result})

    def _handle_chat(self):
        payload = self._read_json()
        problem_id = payload.get("problem_id")
        code = payload.get("code", "")
        language = payload.get("language", "python")
        history = payload.get("messages", [])
        problems = {item["id"]: item for item in load_problems()}
        problem = problems.get(problem_id)
        if not problem:
            return self._send_json({"error": "problem not found"}, status=HTTPStatus.NOT_FOUND)
        try:
            result = chat_with_agent(problem, language, code, history, load_topics())
        except (LLMConfigError, RuntimeError) as exc:
            return self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_GATEWAY)
        return self._send_json({"reply": result["text"], "provider": result["provider"], "model": result["model"]})


def main():
    load_local_env()
    ensure_dirs()
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), OJHandler)
    print(f"OJ server running at http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
