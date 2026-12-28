"""Tests for the robots-llms-audit CLI and Python SDK.

Every test builds its own fixture files inside ``tmp_path`` so the tests stay
independent of the checked-in ``tests/fixtures`` directory.
"""

from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner

from cli import main
from robots_llms_audit import audit_paths, generate, parse_file, resolve_files

VALID_ROBOTS = "User-agent: *\nAllow: /public\nDisallow: /private\n"
CONFLICTING_ROBOTS = "User-agent: *\nAllow: /public\nDisallow: /public\n"
VALID_LLMS = (
    "User-agent: *\nAllow: /content\nSitemap: https://example.com/sitemap.xml\n"
)
INVALID_LLMS = "User-agent: *\nAllow: /docs\nSitemap: invalid-url\n"
RESOLVE_DISALLOW_ALL = "User-agent: *\nDisallow: /\n"
RESOLVE_BADBOT = "User-agent: BadBot\nDisallow: /\n"
RESOLVE_ALLOW_ALL = "User-agent: *\nAllow: /\n"
POLICY_YAML = """agents:
  - name: "BotA"
    allow:
      - "/data"
    deny:
      - "/secret"
"""


def _write(tmp_path: Path, name: str, content: str) -> Path:
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


def _run(args: list[str]):
    return CliRunner().invoke(main, args)


def test_01_valid_robots_no_warnings(tmp_path: Path) -> None:
    """Spec test 1: valid robots.txt audits clean with no warnings."""
    path = _write(tmp_path, "robots.txt", VALID_ROBOTS)

    result = _run(["audit", str(path)])

    assert result.exit_code == 0, result.output
    report = audit_paths([str(path)])
    assert report.errors == ()
    assert report.warnings == ()
    assert report.ok is True


def test_02_conflicting_robots_reports_match(tmp_path: Path) -> None:
    """Spec test 2: Allow/Disallow on the same path is an error."""
    path = _write(tmp_path, "conflicting_robots.txt", CONFLICTING_ROBOTS)

    result = _run(["audit", str(path)])

    assert result.exit_code == 1, result.output
    assert "Allow and Disallow match for /public" in result.output
    report = audit_paths([str(path)])
    assert any("Allow and Disallow match for /public" in i.message for i in report.errors)


def test_03_valid_llms_sitemap_url(tmp_path: Path) -> None:
    """Spec test 3: valid llms.txt audits clean and the Sitemap URL is validated."""
    path = _write(tmp_path, "llms.txt", VALID_LLMS)

    result = _run(["audit", str(path)])

    assert result.exit_code == 0, result.output
    report = audit_paths([str(path)])
    assert report.errors == ()
    assert report.warnings == ()
    assert report.documents[0].kind == "llms"

    document = parse_file(path)
    assert len(document.sitemaps) == 1
    assert document.sitemaps[0].url == "https://example.com/sitemap.xml"


def test_04_generate_from_policy_manifest(tmp_path: Path) -> None:
    """Spec test 4: generate writes <output_path>/robots.txt from the manifest."""
    manifest = _write(tmp_path, "policy.yaml", POLICY_YAML)
    output_dir = tmp_path / "site"

    result = _run(["generate", "--manifest", str(manifest), "--output", str(output_dir)])

    assert result.exit_code == 0, result.output
    robots = output_dir / "robots.txt"
    assert robots.exists()
    assert robots.read_text(encoding="utf-8").splitlines() == [
        "User-agent: BotA",
        "Allow: /data",
        "Disallow: /secret",
    ]

    written = generate(manifest, [str(output_dir)])
    assert robots in written


def test_05_resolve_disallow_all_denies(tmp_path: Path) -> None:
    """Spec test 5: 'Disallow: /' denies any agent and path."""
    path = _write(tmp_path, "resolve_test_robots.txt", RESOLVE_DISALLOW_ALL)

    result = _run(
        ["resolve", "--config", str(path), "--agent", "TestBot/1.0", "--path", "/index.html"],
    )

    assert "allowed=False" in result.output
    assert result.exit_code == 1, result.output
    assert resolve_files("TestBot/1.0", "/index.html", [str(path)]).allowed is False


def test_06_resolve_named_agent_denies(tmp_path: Path) -> None:
    """Spec test 6: a named User-agent group matches by prefix."""
    path = _write(tmp_path, "resolve_test_robots.txt", RESOLVE_BADBOT)

    result = _run(
        ["resolve", "--config", str(path), "--agent", "BadBot/1.0", "--path", "/page"],
    )

    assert "allowed=False" in result.output
    assert result.exit_code == 1, result.output
    resolution = resolve_files("BadBot/1.0", "/page", [str(path)])
    assert resolution.allowed is False
    assert resolution.matched_user_agent == "BadBot"


def test_07_resolve_allow_all_permits(tmp_path: Path) -> None:
    """Spec test 7: 'Allow: /' permits any agent and path."""
    path = _write(tmp_path, "resolve_test_robots.txt", RESOLVE_ALLOW_ALL)

    result = _run(
        ["resolve", "--config", str(path), "--agent", "AnyBot/1.0", "--path", "/anything"],
    )

    assert "allowed=True" in result.output
    assert result.exit_code == 0, result.output
    assert resolve_files("AnyBot/1.0", "/anything", [str(path)]).allowed is True


def test_08_invalid_llms_sitemap_url(tmp_path: Path) -> None:
    """Spec test 8: a non-URL Sitemap value is an error."""
    path = _write(tmp_path, "invalid_llms.txt", INVALID_LLMS)

    result = _run(["audit", str(path)])

    assert result.exit_code == 1, result.output
    assert "Invalid Sitemap URL format" in result.output
    report = audit_paths([str(path)])
    assert any("Invalid Sitemap URL format" in i.message for i in report.errors)
