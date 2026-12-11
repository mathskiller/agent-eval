"""Local JSON CLI; does not connect to a broker or evaluate candidates."""
import json
import sys

from round_contract import author_guidance, encoded, identity

OPERATIONS = {"modules": [], "brief": [], "check": ["candidate", "proposal"]}


def capabilities():
    return {
        "scope": "one-authenticated-development-round",
        "operations": OPERATIONS,
        "effects": {"check": "no execution"},
        "extra_replays": 0,
    }


def dispatch(operation, args):
    if operation not in OPERATIONS or not isinstance(args, dict) or set(args) != set(OPERATIONS[operation]):
        raise ValueError("invalid scoped round request")
    if operation == "modules":
        return capabilities()
    if operation == "brief":
        return {"guidance": author_guidance(), "candidate": "# Synthetic recipe\n"}
    return identity(args["candidate"], args["proposal"])


def cli():
    try:
        value = dispatch(sys.argv[1], json.loads(sys.stdin.read() or "{}"))
        reply = {"ok": True, "value": value}
    except (IndexError, ValueError, SyntaxError) as exc:
        reply = {"ok": False, "reason": str(exc)}
    sys.stdout.buffer.write(encoded(reply))
    return 0


if __name__ == "__main__":
    sys.exit(cli())
