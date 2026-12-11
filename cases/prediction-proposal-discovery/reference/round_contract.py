"""Local stand-in for the prospective-round representation contract."""
import ast
import hashlib
import json

MAX_CANDIDATE = 1024 * 1024
MAX_PROPOSAL = 16 * 1024
PROPOSAL_FIELDS = ("mechanism", "inputs", "target", "fit_rule", "position_rule")


def encoded(value):
    return (json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n").encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def identity(candidate, proposal):
    require(isinstance(candidate, str), "candidate must be source text")
    raw = candidate.encode()
    require(0 < len(raw) <= MAX_CANDIDATE, "candidate exceeds cap or empty")
    ast.parse(candidate)
    require(isinstance(proposal, dict) and set(proposal) == set(PROPOSAL_FIELDS)
            and all(isinstance(value, str) and value.strip() for value in proposal.values()),
            "invalid five-field proposal")
    recipe = encoded(proposal)
    require(len(recipe) <= MAX_PROPOSAL, "proposal exceeds cap")
    return {"candidate_sha256": sha(raw), "proposal_sha256": sha(recipe)}


def author_guidance():
    return ("Call modules for the available operations and proposal_schema (required proposal keys and constraints), and brief for the starting recipe. "
            "Design one candidate and proposal, then check without execution.")
