"""Lexical parsing of ``robots.txt`` and ``llms.txt`` documents.

The parser is intentionally forgiving about layout and strict about recording
what it saw: every line that cannot be understood is reported as a parse issue
instead of raising, so the validator can turn them into audit findings.

Comments (``#``) are stripped when they start a line or follow whitespace, so
URL fragments such as ``https://example.com/sitemap#top`` survive intact.
"""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Iterable, Sequence

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "CrawlDelayDirective",
    "Document",
    "DocumentKind",
    "ParseIssue",
    "Rule",
    "RuleGroup",
    "SitemapDirective",
    "infer_kind",
    "parse_file",
    "parse_text",
]


class DocumentKind(str, Enum):
    """Which dialect a document was parsed as."""

    ROBOTS = "robots"
    LLMS = "llms"


class ParseIssue(BaseModel):
    """A problem spotted while tokenising a single line."""

    model_config = ConfigDict(frozen=True)

    severity: str = Field(description="'error' or 'warning'")
    message: str
    line: int | None = None


class Rule(BaseModel):
    """One ``Allow``/``Disallow`` line belonging to a user-agent group."""

    model_config = ConfigDict(frozen=True)

    user_agent: str = Field(description="First user-agent token of the owning group")
    field: str = Field(description="'Allow' or 'Disallow' as written in the file")
    path: str
    line: int

    @property
    def is_allow(self) -> bool:
        return self.field.strip().lower() == "allow"


class SitemapDirective(BaseModel):
    """A ``Sitemap`` line. The URL is validated later by :mod:`validator`."""

    model_config = ConfigDict(frozen=True)

    url: str
    line: int


class CrawlDelayDirective(BaseModel):
    """A ``Crawl-delay`` line."""

    model_config = ConfigDict(frozen=True)

    user_agent: str
    value: float
    line: int


class RuleGroup(BaseModel):
    """A run of ``User-agent`` lines plus the rules that follow them."""

    model_config = ConfigDict(frozen=True)

    user_agents: tuple[str, ...]
    rules: tuple[Rule, ...]

    def matches_agent(self, agent: str) -> str | None:
        """Return the most specific matching user-agent token, or ``None``."""
        best: str | None = None
        for token in self.user_agents:
            if _agent_matches(token, agent):
                if best is None or len(token) > len(best):
                    best = token
        return best


class Document(BaseModel):
    """A fully parsed document."""

    kind: DocumentKind
    source: str
    groups: tuple[RuleGroup, ...] = ()
    sitemaps: tuple[SitemapDirective, ...] = ()
    crawl_delays: tuple[CrawlDelayDirective, ...] = ()
    issues: tuple[ParseIssue, ...] = ()

    @property
    def rules(self) -> tuple[Rule, ...]:
        return tuple(rule for group in self.groups for rule in group.rules)


def _agent_matches(token: str, agent: str) -> bool:
    """RFC 9309 style user-agent matching: ``*`` or case-insensitive prefix."""
    token = token.strip()
    agent = agent.strip()
    if not token:
        return False
    if token == "*":
        return True
    return agent.lower().startswith(token.lower())


def _strip_comment(line: str) -> str:
    """Remove a trailing ``#`` comment, keeping URL fragments intact."""
    for index, char in enumerate(line):
        if char != "#":
            continue
        if index == 0 or line[index - 1].isspace():
            return line[:index]
    return line


def infer_kind(path: str | Path) -> DocumentKind:
    """Guess the dialect from a file name (``llms`` vs ``robots``)."""
    name = Path(path).name.lower()
    return DocumentKind.LLMS if "llms" in name else DocumentKind.ROBOTS


def parse_text(
    text: str,
    kind: DocumentKind = DocumentKind.ROBOTS,
    source: str = "<string>",
) -> Document:
    """Parse ``text`` into a :class:`Document`."""
    groups: list[RuleGroup] = []
    agents: list[str] = []
    rules: list[Rule] = []
    sitemaps: list[SitemapDirective] = []
    delays: list[CrawlDelayDirective] = []
    issues: list[ParseIssue] = []

    def flush() -> None:
        nonlocal agents, rules
        if agents:
            groups.append(
                RuleGroup(user_agents=tuple(agents), rules=tuple(rules)),
            )
        agents = []
        rules = []

    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = _strip_comment(raw).strip()
        if not line:
            continue
        if ":" not in line:
            issues.append(
                ParseIssue(
                    severity="error",
                    message=f"Line is missing the ':' separator: {raw.strip()!r}",
                    line=lineno,
                ),
            )
            continue

        raw_key, _, raw_value = line.partition(":")
        key = raw_key.strip().lower()
        value = raw_value.strip()

        if key == "user-agent":
            if not value:
                issues.append(
                    ParseIssue(
                        severity="error",
                        message="User-agent field has an empty value",
                        line=lineno,
                    ),
                )
                continue
            if rules:
                flush()
            agents.append(value)
            continue

        if key in {"allow", "disallow"}:
            if not agents:
                issues.append(
                    ParseIssue(
                        severity="error",
                        message=(
                            f"{raw_key.strip()} appears before any User-agent line"
                        ),
                        line=lineno,
                    ),
                )
                continue
            if not value:
                if key == "allow":
                    issues.append(
                        ParseIssue(
                            severity="warning",
                            message="Allow field has an empty path",
                            line=lineno,
                        ),
                    )
                rules.append(
                    Rule(
                        user_agent=agents[0],
                        field="Allow" if key == "allow" else "Disallow",
                        path="",
                        line=lineno,
                    ),
                )
                continue
            rules.append(
                Rule(
                    user_agent=agents[0],
                    field="Allow" if key == "allow" else "Disallow",
                    path=value,
                    line=lineno,
                ),
            )
            continue

        if key == "sitemap":
            if not value:
                issues.append(
                    ParseIssue(
                        severity="error",
                        message="Sitemap field has an empty URL",
                        line=lineno,
                    ),
                )
                continue
            sitemaps.append(SitemapDirective(url=value, line=lineno))
            continue

        if key == "crawl-delay":
            try:
                delay = float(value)
            except ValueError:
                issues.append(
                    ParseIssue(
                        severity="error",
                        message=f"Crawl-delay is not a number: {value!r}",
                        line=lineno,
                    ),
                )
                continue
            if delay < 0:
                issues.append(
                    ParseIssue(
                        severity="error",
                        message=f"Crawl-delay must not be negative: {delay}",
                        line=lineno,
                    ),
                )
                continue
            delays.append(
                CrawlDelayDirective(
                    user_agent=agents[0] if agents else "*",
                    value=delay,
                    line=lineno,
                ),
            )
            continue

        issues.append(
            ParseIssue(
                severity="warning",
                message=f"Unknown field {raw_key.strip()!r} (ignored)",
                line=lineno,
            ),
        )

    flush()

    return Document(
        kind=kind,
        source=source,
        groups=tuple(groups),
        sitemaps=tuple(sitemaps),
        crawl_delays=tuple(delays),
        issues=tuple(issues),
    )


def parse_file(path: str | Path) -> Document:
    """Read and parse a file, inferring the dialect from its name."""
    file_path = Path(path)
    text = file_path.read_text(encoding="utf-8")
    return parse_text(text, kind=infer_kind(file_path), source=str(file_path))


def parse_documents(paths: Iterable[str | Path]) -> list[Document]:
    """Parse several files in the order given."""
    return [parse_file(path) for path in paths]


def first_agent(document: Document) -> Sequence[str]:
    """Convenience helper: user-agent tokens of the first group."""
    if not document.groups:
        return ()
    return document.groups[0].user_agents
