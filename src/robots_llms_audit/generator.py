"""Generate ``robots.txt`` / ``llms.txt`` files from a YAML policy manifest."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Sequence

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .parser import DocumentKind

__all__ = [
    "AgentPolicy",
    "PolicyError",
    "PolicyManifest",
    "generate",
    "load_manifest",
    "render_llms",
    "render_robots",
]


class PolicyError(ValueError):
    """Raised when a manifest cannot be turned into policy files."""


class AgentPolicy(BaseModel):
    """One ``User-agent`` block of the manifest."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1)
    allow: tuple[str, ...] = ()
    deny: tuple[str, ...] = ()
    crawl_delay: float | None = Field(default=None, gt=0)
    comment: str | None = None

    @field_validator("name")
    @classmethod
    def _no_colon(cls, value: str) -> str:
        if ":" in value:
            raise ValueError("agent name must not contain ':'")
        return value.strip()

    @field_validator("allow", "deny")
    @classmethod
    def _paths(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        cleaned: list[str] = []
        for value in values:
            path = value.strip()
            if not path:
                raise ValueError("empty path in policy")
            if not path.startswith("/"):
                raise ValueError(f"path {path!r} must start with '/'")
            cleaned.append(path)
        return tuple(cleaned)

    def conflicts(self) -> tuple[str, ...]:
        """Paths that are both allowed and denied for this agent."""
        return tuple(sorted(set(self.allow) & set(self.deny)))


class PolicyManifest(BaseModel):
    """The whole manifest."""

    model_config = ConfigDict(frozen=True)

    agents: tuple[AgentPolicy, ...] = Field(min_length=1)
    sitemap: str | None = None
    header: str | None = None

    @field_validator("sitemap")
    @classmethod
    def _sitemap(cls, value: str | None) -> str | None:
        if value is None:
            return None
        from .validator import _is_valid_url

        if not _is_valid_url(value):
            raise ValueError(f"Invalid Sitemap URL format: {value!r}")
        return value


def load_manifest(path: str | Path) -> PolicyManifest:
    """Load and validate a YAML policy manifest."""
    manifest_path = Path(path)
    try:
        raw = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:  # pragma: no cover - message depends on PyYAML
        raise PolicyError(f"{manifest_path}: invalid YAML: {exc}") from exc

    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise PolicyError(f"{manifest_path}: manifest must be a mapping")

    try:
        return PolicyManifest.model_validate(raw)
    except ValidationError as exc:
        raise PolicyError(f"{manifest_path}: {exc}") from exc


def _render_agent(agent: AgentPolicy) -> list[str]:
    lines: list[str] = []
    if agent.comment:
        lines.append(f"# {agent.comment}")
    lines.append(f"User-agent: {agent.name}")
    lines.extend(f"Allow: {path}" for path in agent.allow)
    lines.extend(f"Disallow: {path}" for path in agent.deny)
    if agent.crawl_delay is not None:
        delay = agent.crawl_delay
        rendered = f"{delay:g}"
        lines.append(f"Crawl-delay: {rendered}")
    return lines


def render_document(manifest: PolicyManifest, kind: DocumentKind) -> str:
    """Render a manifest as ``robots.txt`` or ``llms.txt`` text."""
    lines: list[str] = []
    if manifest.header:
        lines.extend(manifest.header.splitlines())
    for agent in manifest.agents:
        if lines and not lines[-1].strip():
            pass
        elif lines:
            lines.append("")
        lines.extend(_render_agent(agent))
    if manifest.sitemap:
        if lines:
            lines.append("")
        lines.append(f"Sitemap: {manifest.sitemap}")
    return "\n".join(lines) + "\n"


def render_robots(manifest: PolicyManifest) -> str:
    """Render ``robots.txt`` content."""
    return render_document(manifest, DocumentKind.ROBOTS)


def render_llms(manifest: PolicyManifest) -> str:
    """Render ``llms.txt`` content (same lexical rule set as robots.txt)."""
    return render_document(manifest, DocumentKind.LLMS)


def _targets_for(output: Path) -> list[tuple[DocumentKind, Path]]:
    """Decide which files an ``--output`` argument refers to."""
    if output.is_dir():
        return [
            (DocumentKind.ROBOTS, output / "robots.txt"),
            (DocumentKind.LLMS, output / "llms.txt"),
        ]
    name = output.name.lower()
    if name.endswith((".txt", ".md")):
        kind = DocumentKind.LLMS if "llms" in name else DocumentKind.ROBOTS
        return [(kind, output)]
    # No recognisable extension: treat the argument as a directory to create.
    return [
        (DocumentKind.ROBOTS, output / "robots.txt"),
        (DocumentKind.LLMS, output / "llms.txt"),
    ]


def generate(
    manifest_path: str | Path,
    outputs: Iterable[str | Path],
) -> list[Path]:
    """Write policy files for every ``--output`` target and return their paths."""
    manifest = load_manifest(manifest_path)
    for agent in manifest.agents:
        conflicts = agent.conflicts()
        if conflicts:
            joined = ", ".join(conflicts)
            raise PolicyError(
                f"agent {agent.name!r} allows and denies the same path(s): {joined}",
            )

    written: list[Path] = []
    for raw_output in outputs:
        output = Path(raw_output)
        for kind, target in _targets_for(output):
            text = (
                render_robots(manifest)
                if kind is DocumentKind.ROBOTS
                else render_llms(manifest)
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            written.append(target)
    return written
