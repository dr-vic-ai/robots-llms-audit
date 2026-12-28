"""Deterministic, offline policy resolution for ``User-agent`` + ``Path``.

Evaluation order (v0.1):

1. Config files are evaluated in the order they are given on the command line.
2. Inside a document, the group whose user-agent token is the longest match wins
   (``*`` matches everything, otherwise a case-insensitive prefix match).
3. Inside a group, the longest matching path prefix wins; on a tie ``Allow``
   wins. An empty ``Disallow`` never matches.
4. The first document that produces a decision decides the outcome. If no
   document matches, the request is allowed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Sequence

from pydantic import BaseModel, ConfigDict

from .parser import Document, Rule, parse_file, parse_text

__all__ = ["Resolution", "resolve", "resolve_files"]


class Resolution(BaseModel):
    """Outcome of evaluating one agent/path pair."""

    model_config = ConfigDict(frozen=True)

    allowed: bool
    agent: str
    path: str
    source: str | None = None
    matched_user_agent: str | None = None
    matched_rule: Rule | None = None
    reason: str


def _normalise_path(path: str) -> str:
    path = path.strip()
    if not path:
        return "/"
    if not path.startswith("/"):
        return "/" + path
    return path


def _matches(rule_path: str, request_path: str) -> bool:
    if not rule_path:
        return False
    if rule_path == "*":
        return True
    if rule_path.endswith("*"):
        return request_path.startswith(rule_path[:-1])
    return request_path.startswith(rule_path)


def _decide_in_group(group_rules: Sequence[Rule], request_path: str) -> Rule | None:
    candidates = [rule for rule in group_rules if _matches(rule.path, request_path)]
    if not candidates:
        return None
    longest = max(len(rule.path) for rule in candidates)
    top = [rule for rule in candidates if len(rule.path) == longest]
    if len(top) == 1:
        return top[0]
    for rule in top:
        if rule.is_allow:
            return rule
    return top[0]


def resolve(
    agent: str,
    path: str,
    documents: Iterable[Document],
) -> Resolution:
    """Resolve ``agent``/``path`` against already parsed documents."""
    request_path = _normalise_path(path)
    for document in documents:
        best_token: str | None = None
        best_group = None
        for group in document.groups:
            token = group.matches_agent(agent)
            if token is None:
                continue
            if best_token is None or len(token) > len(best_token):
                best_token = token
                best_group = group
        if best_group is None:
            continue

        rule = _decide_in_group(best_group.rules, request_path)
        if rule is None:
            return Resolution(
                allowed=True,
                agent=agent,
                path=request_path,
                source=document.source,
                matched_user_agent=best_token,
                reason=(
                    f"user-agent {best_token!r} matched but no rule covers "
                    f"{request_path!r}"
                ),
            )
        return Resolution(
            allowed=rule.is_allow,
            agent=agent,
            path=request_path,
            source=document.source,
            matched_user_agent=best_token,
            matched_rule=rule,
            reason=(
                f"{rule.field} {rule.path!r} (line {rule.line}) matched "
                f"{request_path!r} for user-agent {best_token!r}"
            ),
        )

    return Resolution(
        allowed=True,
        agent=agent,
        path=request_path,
        reason="no matching User-agent group in any config file",
    )


def resolve_files(agent: str, path: str, configs: Iterable[str | Path]) -> Resolution:
    """Parse the given config files (in order) and resolve against them."""
    documents = [parse_file(config) for config in configs]
    return resolve(agent, path, documents)


def resolve_text(agent: str, path: str, text: str, source: str = "<string>") -> Resolution:
    """Resolve against a single in-memory document."""
    return resolve(agent, path, [parse_text(text, source=source)])
