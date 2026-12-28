"""Command line interface for robots-llms-audit."""

from __future__ import annotations

import sys

import click

from robots_llms_audit import __version__
from robots_llms_audit.generator import PolicyError, generate
from robots_llms_audit.resolver import resolve_files
from robots_llms_audit.validator import audit_paths

__all__ = ["main"]


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="robots-llms-audit")
def main() -> None:
    """Audit, generate and resolve robots.txt / llms.txt policies offline."""


@main.command("audit")
@click.argument(
    "paths",
    nargs=-1,
    required=True,
    type=click.Path(exists=True, dir_okay=False, readable=True),
)
def audit_command(paths: tuple[str, ...]) -> None:
    """Validate syntax and report conflicts in PATHS."""
    report = audit_paths(paths)
    click.echo(report.render())
    click.echo(
        f"{len(report.documents)} file(s) audited, "
        f"{len(report.errors)} error(s), {len(report.warnings)} warning(s)",
    )
    raise SystemExit(report.exit_code)


@main.command("generate")
@click.option(
    "--manifest",
    required=True,
    type=click.Path(exists=True, dir_okay=False, readable=True),
    help="YAML policy manifest.",
)
@click.option(
    "--output",
    "-o",
    "outputs",
    multiple=True,
    required=True,
    type=click.Path(),
    help="Directory or file to write; repeatable.",
)
def generate_command(manifest: str, outputs: tuple[str, ...]) -> None:
    """Create config files from a policy MANIFEST."""
    try:
        written = generate(manifest, outputs)
    except PolicyError as exc:
        raise SystemExit(f"error: {exc}") from exc
    for path in written:
        click.echo(f"wrote {path}")


@main.command("resolve")
@click.option(
    "--config",
    "-c",
    "configs",
    multiple=True,
    required=True,
    type=click.Path(exists=True, dir_okay=False, readable=True),
    help="Config file to evaluate; repeatable, evaluated in order.",
)
@click.option("--agent", required=True, help="User-agent string, e.g. 'MyBot/1.0'.")
@click.option("--path", "path", required=True, help="Request path, e.g. '/docs/api'.")
@click.option("--verbose", is_flag=True, help="Also print the matching rule.")
def resolve_command(
    configs: tuple[str, ...],
    agent: str,
    path: str,
    verbose: bool,
) -> None:
    """Report allowed=True or allowed=False for AGENT and PATH."""
    resolution = resolve_files(agent, path, configs)
    click.echo(f"allowed={resolution.allowed}")
    if verbose:
        click.echo(f"reason: {resolution.reason}")
    raise SystemExit(0 if resolution.allowed else 1)


if __name__ == "__main__":  # pragma: no cover
    main()
