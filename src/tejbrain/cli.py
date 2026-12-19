"""`tejbrain` command line."""

from __future__ import annotations

import argparse
import json
import sys

from tejbrain.client import TejBrain, TejBrainError


def _print(data, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, indent=2, default=str))
        return
    if isinstance(data, list):
        for item in data:
            if "content" in item:
                score = f"{item['similarity']:.2f} " if "similarity" in item else ""
                print(f"{score}[{item.get('dataset', '')}] {item['content']}  ({item.get('id')})")
            else:
                print(json.dumps(item, default=str))
    elif isinstance(data, dict) and "prompt" in data:
        print(data["prompt"] or "(no context found)")
    else:
        print(json.dumps(data, indent=2, default=str))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tejbrain", description="TejBrain memory and context.")
    p.add_argument("--json", action="store_true", help="print raw JSON")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("remember", help="store text (or stdin with '-') as memory")
    s.add_argument("text")
    s.add_argument("-d", "--dataset")
    s.add_argument("-m", "--meta", help="JSON metadata", default=None)

    s = sub.add_parser("recall", help="search memory")
    s.add_argument("query")
    s.add_argument("-d", "--dataset")
    s.add_argument("-k", "--top-k", type=int, default=8)
    s.add_argument("--min-similarity", type=float)

    s = sub.add_parser("forget", help="delete memory by id, source or dataset")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--id")
    g.add_argument("--source-id")
    g.add_argument("--dataset")

    s = sub.add_parser("list", help="list recent memories")
    s.add_argument("-d", "--dataset")
    s.add_argument("-n", "--limit", type=int, default=20)

    sub.add_parser("datasets", help="list datasets")
    sub.add_parser("sessions", help="list context sessions")

    s = sub.add_parser("note", help="append a message to a session's context")
    s.add_argument("session_id")
    s.add_argument("text")
    s.add_argument("-r", "--role", default="user")

    s = sub.add_parser("history", help="show a session's messages")
    s.add_argument("session_id")
    s.add_argument("-n", "--limit", type=int, default=50)

    s = sub.add_parser("clear", help="delete a session's messages")
    s.add_argument("session_id")

    s = sub.add_parser("context", help="memories + session history for a query")
    s.add_argument("query")
    s.add_argument("-s", "--session-id")
    s.add_argument("-d", "--dataset")
    s.add_argument("-k", "--top-k", type=int, default=6)

    sub.add_parser("health", help="check the API is reachable")
    return p


def run(args: argparse.Namespace, brain: TejBrain):
    if args.cmd == "remember":
        text = sys.stdin.read() if args.text == "-" else args.text
        return brain.remember(text, args.dataset, json.loads(args.meta) if args.meta else None)
    if args.cmd == "recall":
        return brain.recall(args.query, args.dataset, args.top_k, args.min_similarity)
    if args.cmd == "forget":
        return {"deleted": brain.forget(args.id, args.source_id, args.dataset)}
    if args.cmd == "list":
        return brain.memories(args.dataset, args.limit)["memories"]
    if args.cmd == "datasets":
        return brain.datasets()
    if args.cmd == "sessions":
        return brain.sessions()
    if args.cmd == "note":
        return brain.add_message(args.session_id, args.text, args.role)
    if args.cmd == "history":
        return brain.messages(args.session_id, args.limit)
    if args.cmd == "clear":
        return {"deleted": brain.clear_session(args.session_id)}
    if args.cmd == "context":
        return brain.context(args.query, args.session_id, args.dataset, args.top_k)
    if args.cmd == "health":
        return brain.health()
    raise SystemExit(f"unknown command {args.cmd}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        with TejBrain() as brain:
            _print(run(args, brain), args.json)
    except (TejBrainError, ValueError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
