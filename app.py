#!/usr/bin/env python3
import argparse
import json
import os
import random
import sys
from datetime import datetime
from pathlib import Path

from checker import check_submission
from llm_client import LLMConfigError, review_submission_with_llm


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
USER_DATA_DIR = BASE_DIR / "user_data"
SESSIONS_DIR = USER_DATA_DIR / "sessions"
SUBMISSIONS_DIR = USER_DATA_DIR / "submissions"

SOURCE_INDEX_PATH = DATA_DIR / "sources.json"
PROBLEM_BANK_PATH = DATA_DIR / "problems.json"
TOPIC_SUMMARY_PATH = DATA_DIR / "topic_summary.json"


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
    for path in (USER_DATA_DIR, SESSIONS_DIR, SUBMISSIONS_DIR):
        path.mkdir(parents=True, exist_ok=True)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_sources():
    return load_json(SOURCE_INDEX_PATH)


def load_problems():
    return load_json(PROBLEM_BANK_PATH)


def load_topic_summary():
    return load_json(TOPIC_SUMMARY_PATH)


def filter_problems(problems, topics=None, difficulty=None, tested_only=False):
    result = []
    for problem in problems:
        if topics:
            if not set(topics).intersection(problem["topics"]):
                continue
        if difficulty and problem["difficulty"] != difficulty:
            continue
        if tested_only and not problem.get("local_tests_available"):
            continue
        result.append(problem)
    return result


def print_sources():
    payload = load_sources()
    print("Public source index for Huawei written-test practice:\n")
    for item in payload["sources"]:
        print(f"- {item['id']}: {item['name']}")
        print(f"  trust: {item['trust_tier']}")
        print(f"  url: {item['url']}")
        print(f"  notes: {item['notes']}")
        print()


def print_topics(topic_name=None):
    payload = load_topic_summary()
    topics = payload["topics"]

    if topic_name:
        topic = topics.get(topic_name)
        if not topic:
            print(f"Unknown topic: {topic_name}", file=sys.stderr)
            sys.exit(1)
        render_topic(topic_name, topic)
        return

    for name, topic in topics.items():
        print(f"- {name}: {topic['short']}")


def render_topic(name, topic):
    print(f"{name}")
    print(f"Summary: {topic['short']}")
    print("When to use:")
    for item in topic["when_to_use"]:
        print(f"- {item}")
    print("Common mistakes:")
    for item in topic["mistakes"]:
        print(f"- {item}")
    print("Huawei-written-test focus:")
    for item in topic["focus"]:
        print(f"- {item}")


def build_challenge(duration, count, topics=None, difficulty=None, tested_only=True):
    problems = filter_problems(
        load_problems()["problems"],
        topics=topics,
        difficulty=difficulty,
        tested_only=tested_only,
    )
    if len(problems) < count:
        print("Not enough matching problems in the current seed bank.", file=sys.stderr)
        sys.exit(1)

    picks = random.sample(problems, count)
    started_at = datetime.now().isoformat(timespec="seconds")
    challenge_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    payload = {
        "challenge_id": challenge_id,
        "started_at": started_at,
        "duration_minutes": duration,
        "topics_filter": topics or [],
        "difficulty_filter": difficulty,
        "problem_ids": [item["id"] for item in picks],
    }
    session_path = SESSIONS_DIR / f"{challenge_id}.json"
    session_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Challenge {challenge_id}")
    print(f"Duration: {duration} minutes")
    print(f"Session file: {session_path}")
    print()
    for index, problem in enumerate(picks, start=1):
        print(f"{index}. {problem['id']} {problem['title']}")
        print(f"   difficulty: {problem['difficulty']}")
        print(f"   topics: {', '.join(problem['topics'])}")
        print(f"   source: {problem['source_url']}")
        print(f"   tested locally: {problem['local_tests_available']}")
        print(f"   note: {problem['note']}")
        print()


def handle_check(args):
    problems = {item["id"]: item for item in load_problems()["problems"]}
    problem = problems.get(args.problem_id)
    if not problem:
        print(f"Unknown problem id: {args.problem_id}", file=sys.stderr)
        sys.exit(1)

    result = check_submission(
        base_dir=BASE_DIR,
        source_path=Path(args.source).resolve(),
        language=args.language,
        problem=problem,
    )

    record = {
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "problem_id": args.problem_id,
        "language": args.language,
        "source": str(Path(args.source).resolve()),
        "status": result["status"],
        "summary": result["summary"],
    }
    record_path = SUBMISSIONS_DIR / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}_{args.problem_id}.json"
    record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Status: {result['status']}")
    print(result["summary"])
    if result.get("details"):
        print(result["details"])
    print(f"Record: {record_path}")


def handle_submit(args):
    problems = {item["id"]: item for item in load_problems()["problems"]}
    topic_summary = load_topic_summary()["topics"]
    problem = problems.get(args.problem_id)
    if not problem:
        print(f"Unknown problem id: {args.problem_id}", file=sys.stderr)
        sys.exit(1)

    source_path = Path(args.source).resolve()
    result = check_submission(
        base_dir=BASE_DIR,
        source_path=source_path,
        language=args.language,
        problem=problem,
    )

    print(f"Judge status: {result['status']}")
    print(result["summary"])
    if result.get("details"):
        print(result["details"])
    print()

    try:
        review = review_submission_with_llm(
            source_path=source_path,
            language=args.language,
            problem=problem,
            judge_result=result,
            topic_summary=topic_summary,
            user_goal=args.goal,
        )
    except LLMConfigError as exc:
        print(f"LLM review skipped: {exc}", file=sys.stderr)
        sys.exit(2)
    except RuntimeError as exc:
        print(f"LLM review failed: {exc}", file=sys.stderr)
        sys.exit(3)

    review_record = {
        "reviewed_at": datetime.now().isoformat(timespec="seconds"),
        "problem_id": args.problem_id,
        "language": args.language,
        "source": str(source_path),
        "judge_result": result,
        "review": review,
    }
    review_path = SUBMISSIONS_DIR / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}_{args.problem_id}_review.json"
    review_path.write_text(json.dumps(review_record, ensure_ascii=False, indent=2), encoding="utf-8")

    print("LLM review")
    print(review["text"])
    print(f"Review record: {review_path}")


def make_parser():
    parser = argparse.ArgumentParser(
        description="Huawei written-test training backend MVP",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("sources", help="List public source indexes")

    topics = sub.add_parser("topics", help="Show high-frequency topic summaries")
    topics.add_argument("--topic", dest="topic_name")

    challenge = sub.add_parser("challenge", help="Generate a timed challenge")
    challenge.add_argument("--duration", type=int, default=90)
    challenge.add_argument("--count", type=int, default=3)
    challenge.add_argument("--difficulty", choices=["easy", "medium", "hard"])
    challenge.add_argument("--topics", nargs="*")
    challenge.add_argument("--include-untested", action="store_true")

    check = sub.add_parser("check", help="Run local judging for a supported problem")
    check.add_argument("--problem-id", required=True)
    check.add_argument("--language", choices=["python", "cpp"], required=True)
    check.add_argument("--source", required=True)

    submit = sub.add_parser("submit", help="Judge locally, then ask the LLM to review the code")
    submit.add_argument("--problem-id", required=True)
    submit.add_argument("--language", choices=["python", "cpp"], required=True)
    submit.add_argument("--source", required=True)
    submit.add_argument("--goal", default="Improve Huawei written-test stability under time pressure")

    return parser


def main():
    load_local_env()
    ensure_dirs()
    parser = make_parser()
    args = parser.parse_args()

    if args.command == "sources":
        print_sources()
        return

    if args.command == "topics":
        print_topics(args.topic_name)
        return

    if args.command == "challenge":
        build_challenge(
            duration=args.duration,
            count=args.count,
            topics=args.topics,
            difficulty=args.difficulty,
            tested_only=not args.include_untested,
        )
        return

    if args.command == "check":
        handle_check(args)
        return

    if args.command == "submit":
        handle_submit(args)
        return

    parser.print_help()


if __name__ == "__main__":
    main()
