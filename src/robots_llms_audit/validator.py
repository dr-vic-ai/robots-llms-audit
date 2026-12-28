"""Syntax and rule-conflict validation for parsed policy documents."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Sequence
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from .parser import Document, DocumentKind, Rule, parse_file

__all__ = [
    "AuditReport",
    "Issue",
    "Severity",
    "audit_paths",
    "audit_text",
    "validate_document",
]


class Severity(str):
    """Severity labels used by :class:`Issue`."""

    ERROR = "error"
    WARNING = "warning"


class Issue(BaseModel):
    """A single audit finding."""

    model_config = ConfigDict(frozen=True)

    severity: str
    message: str
    source: str
    line: int | None = None

    def render(self) -> str:
        where = self.source if self.line is None else f"{self.source}:{self.line}"
        return f"{self.severity.upper()} {where}: {self.message}"


class DocumentReport(BaseModel):
    """Findings for one document."""

    source: str
    kind: str
    errors: tuple[Issue, ...] = ()
    warnings: tuple[Issue, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.errors


class AuditReport(BaseModel):
    """Aggregate result of auditing one or more documents."""

    documents: tuple[DocumentReport, ...] = ()

    @property
    def errors(self) -> tuple[Issue, ...]:
        return tuple(issue for doc in self.documents for issue in doc.errors)

    @property
    def warnings(self) -> tuple[Issue, ...]:
        return tuple(issue for doc in self.documents for issue in doc.warnings)

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def exit_code(self) -> int:
        return 0 if self.ok else 1

    def render(self) -> str:
        lines: list[str] = []
        for doc in self.documents:
            status = "OK" if doc.ok else f"{len(doc.errors)} error(s)"
            if doc.warnings:
                status += f", {len(doc.warnings)} warning(s)"
            lines.append(f"{doc.source} [{doc.kind}]: {status}")
            for issue in (*doc.errors, *doc.warnings):
                lines.append(f"  {issue.render()}")
        return "\n".join(lines)


def _is_valid_url(value: str) -> bool:
    """Absolute http(s) URL with a host, no whitespace."""
    if not value or any(char.isspace() for char in value):
        return False
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return parts.scheme in {"http", "https"} and bool(parts.netloc)


def _conflict_message(path: str) -> str:
    return f"Allow and Disallow match for {path or '(empty path)'}"


def validate_document(document: Document) -> tuple[Issue, ...]:
    """Return every finding for a parsed document, in document order."""
    issues: list[Issue] = []

    def add(severity: str, message: str, line: int | None = None) -> None:
        issues.append(
            Issue(
                severity=severity,
                message=message,
                source=document.source,
                line=line,
            ),
        )

    for issue in document.issues:
        add(issue.severity, issue.message, issue.line)

    for sitemap in document.sitemaps:
        if not _is_valid_url(sitemap.url):
            add(
                Severity.ERROR,
                f"Invalid Sitemap URL format: {sitemap.url!r}",
                sitemap.line,
            )

    for group in document.groups:
        seen: dict[tuple[str, str], int] = {}
        for rule in group.rules:
            key = (rule.field.lower(), rule.path)
            if key in seen:
                add(
                    Severity.WARNING,
                    f"Duplicate {rule.field} rule for {rule.path!r} "
                    f"(first seen on line {seen[key]})",
                    rule.line,
                )
            else:
                seen[key] = rule.line
            if rule.path and not rule.path.startswith(("/", "*")):
                add(
                    Severity.WARNING,
                    f"{rule.field} path {rule.path!r} does not start with '/'",
                    rule.line,
                )

        allowed = {rule.path for rule in group.rules if rule.is_allow and rule.path}
        disallowed = {
            rule.path for rule in group.rules if not rule.is_allow and rule.path
        }
        for path in sorted(allowed & disallowed):
            line = next(
                (
                    rule.line
                    for rule in group.rules
                    if rule.path == path and not rule.is_allow
                ),
                None,
            )
            add(Severity.ERROR, _conflict_message(path), line)

    return tuple(issues)


def audit_paths(paths: Iterable[str | Path]) -> AuditReport:
    """Parse and validate every path, preserving the given order."""
    reports: list[DocumentReport] = []
    for path in paths:
        document = parse_file(path)
        issues = validate_document(document)
        reports.append(
            DocumentReport(
                source=document.source,
                kind=document.kind.value,
                errors=tuple(i for i in issues if i.severity == Severity.ERROR),
                warnings=tuple(i for i in issues if i.severity == Severity.WARNING),
            ),
        )
    return AuditReport(documents=tuple(reports))


def audit_text(
    text: str,
    kind: DocumentKind = DocumentKind.ROBOTS,
    source: str = "<string>",
) -> AuditReport:
    """Validate an in-memory document (used by tests and the SDK)."""
    from .parser import parse_text

    document = parse_text(text, kind=kind, source=source)
    issues = validate_document(document)
    return AuditReport(
        documents=(
            DocumentReport(
                source=document.source,
                kind=document.kind.value,
                errors=tuple(i for i in issues if i.severity == Severity.ERROR),
                warnings=tuple(i for i in issues if i.severity == Severity.WARNING),
            ),
        ),
    )
