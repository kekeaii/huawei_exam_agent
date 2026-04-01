#!/usr/bin/env python3
import json
import subprocess
import tempfile
from pathlib import Path


def _normalize_output(text: str) -> str:
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


def _compile_cpp(source_path: Path, base_dir: Path) -> Path:
    build_dir = base_dir / "user_data" / "build"
    build_dir.mkdir(parents=True, exist_ok=True)
    binary_path = build_dir / f"{source_path.stem}.out"
    cmd = ["c++", "-std=c++17", "-O2", str(source_path), "-o", str(binary_path)]
    completed = subprocess.run(cmd, capture_output=True, text=True)
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or "C++ compilation failed")
    return binary_path


def _run_command(command, stdin_data: str, timeout_s: float):
    return subprocess.run(
        command,
        input=stdin_data,
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )


def load_test_cases(base_dir: Path, problem_id: str):
    payload = json.loads((base_dir / "data" / "testcases.json").read_text(encoding="utf-8"))
    cases = payload.get(problem_id)
    if not cases:
        raise ValueError(f"No local tests configured for {problem_id}")
    return cases


def check_submission(base_dir: Path, source_path: Path, language: str, problem: dict):
    if not source_path.exists():
        return {
            "status": "RE",
            "summary": f"Source file not found: {source_path}",
        }

    try:
        cases = load_test_cases(base_dir, problem["id"])
    except ValueError as exc:
        return {
            "status": "RE",
            "summary": str(exc),
        }

    timeout_s = float(problem.get("time_limit_seconds", 2.0))
    binary_path = None

    try:
        if language == "python":
            command = ["python3", str(source_path)]
        elif language == "cpp":
            binary_path = _compile_cpp(source_path, base_dir)
            command = [str(binary_path)]
        else:
            return {"status": "RE", "summary": f"Unsupported language: {language}"}
    except RuntimeError as exc:
        return {
            "status": "CE",
            "summary": "Compilation failed",
            "details": str(exc),
        }

    for index, case in enumerate(cases, start=1):
        try:
            completed = _run_command(command, case["input"], timeout_s)
        except subprocess.TimeoutExpired:
            return {
                "status": "TLE",
                "summary": f"Time limit exceeded on case {index}",
                "details": case["hint"],
            }

        if completed.returncode != 0:
            stderr = completed.stderr.strip()
            return {
                "status": "RE",
                "summary": f"Runtime error on case {index}",
                "details": stderr or case["hint"],
            }

        expected = _normalize_output(case["expected"])
        actual = _normalize_output(completed.stdout)
        if actual != expected:
            return {
                "status": "WA",
                "summary": f"Wrong answer on case {index}",
                "details": (
                    f"expected: {expected}\n"
                    f"actual: {actual}\n"
                    f"hint: {case['hint']}"
                ),
            }

    return {
        "status": "AC",
        "summary": f"Accepted on {len(cases)} local cases for {problem['id']}",
    }
