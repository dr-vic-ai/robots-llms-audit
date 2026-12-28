"""robots-llms-audit: offline audit, generation and resolution of AI access policies.

The package is deliberately dependency-light and never touches the network.
Public SDK surface::

    from robots_llms_audit import audit_paths, generate, resolve

    report = audit_paths(["site/robots.txt", "site/llms.txt"])
    written = generate("rules.yaml", ["site"])
    decision = resolve("MyBot/1.0", "/docs/api", ["site/robots.txt"])
"""

from __future__ import annotations

from .generator import (
    AgentPolicy,
    PolicyError,
    PolicyManifest,
    generate,
    load_manifest,
    render_llms,
    render_robots,
)
from .parser import (
    CrawlDelayDirective,
    Document,
    DocumentKind,
    ParseIssue,
    Rule,
    RuleGroup,
    SitemapDirective,
    infer_kind,
    parse_file,
    parse_text,
)
from .resolver import Resolution, resolve, resolve_files
from .validator import (
    AuditReport,
    Issue,
    Severity,
    audit_paths,
    audit_text,
    validate_document,
)

__version__ = "0.1.0"

__all__ = [
    "AgentPolicy",
    "AuditReport",
    "CrawlDelayDirective",
    "Document",
    "DocumentKind",
    "Issue",
    "ParseIssue",
    "PolicyError",
    "PolicyManifest",
    "Resolution",
    "Rule",
    "RuleGroup",
    "Severity",
    "SitemapDirective",
    "audit_paths",
    "audit_text",
    "generate",
    "infer_kind",
    "load_manifest",
    "parse_file",
    "parse_text",
    "render_llms",
    "render_robots",
    "resolve",
    "resolve_files",
    "validate_document",
    "__version__",
]
