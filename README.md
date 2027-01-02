# robots-llms-audit

`robots-llms-audit` is a small offline tool that parses, validates and evaluates `robots.txt` and `llms.txt` access policies. It audits files for syntax problems and conflicting `Allow`/`Disallow` rules, generates both files from a local YAML policy manifest, and resolves a `User-agent` + `Path` pair against loaded configs using deterministic prefix matching. Everything runs locally against files on disk: there is no network access, no crawling and no live site discovery.

## How it works

```mermaid
flowchart TD
    A["robots-llms-audit CLI"] --> B{"command"}

    B -->|"audit"| C["parse_file for each PATH"]
    C --> D["validate_document"]
    D --> E["AuditReport: errors + warnings"]
    E --> F["print report, exit 0 or 1"]

    B -->|"generate"| G["load_manifest: YAML -> PolicyManifest"]
    G --> H{"agent allows and denies same path?"}
    H -->|"yes"| I["PolicyError, exit 1"]
    H -->|"no"| J["render_document"]
    J --> K["write robots.txt / llms.txt"]

    B -->|"resolve"| L["parse_file for each --config"]
    L --> M["pick group with longest matching User-agent token"]
    M --> N["pick longest matching path prefix, Allow wins ties"]
    N --> O["Resolution: allowed True/False"]
    O --> P["print allowed=..., exit 0 or 1"]
```

Parsing is forgiving: unknown lines are recorded as findings rather than raising, so the validator can turn them into audit output. Resolution is a pure function over the parsed documents.

| Module | Responsibility |
| --- | --- |
| `src/robots_llms_audit/parser.py` | Lexical parsing into `Document`, `RuleGroup`, `Rule`, `SitemapDirective`, `CrawlDelayDirective`; strips `#` comments (keeping URL fragments), infers `robots` vs `llms` dialect from the file name, records `ParseIssue`s for lines it cannot understand. |
| `src/robots_llms_audit/validator.py` | Turns parse issues plus semantic checks into `Issue`s: `Sitemap` URL shape (`http`/`https` with a host, no whitespace), duplicate rules, paths not starting with `/` or `*`, and `Allow`/`Disallow` collisions inside one group. Aggregates into `AuditReport` with `exit_code`. |
| `src/robots_llms_audit/generator.py` | Loads a YAML manifest into pydantic models (`PolicyManifest`, `AgentPolicy`), rejects agents that allow and deny the same path, and renders `robots.txt` / `llms.txt` text to the requested targets. |
| `src/robots_llms_audit/resolver.py` | Deterministic evaluation: longest matching user-agent token, then longest matching path prefix, `Allow` winning ties, empty `Disallow` never matching. Returns a frozen `Resolution` with the matched rule and a human-readable reason. |
| `src/cli.py` | `click` group exposing `audit`, `generate` and `resolve`, plus `--version` and `-h/--help`. |
| `src/robots_llms_audit/__init__.py` | Public SDK surface: `audit_paths`, `audit_text`, `validate_document`, `parse_file`, `parse_text`, `generate`, `load_manifest`, `render_robots`, `render_llms`, `resolve`, `resolve_files`. |

## Usage

```bash
robots-llms-audit audit site/robots.txt site/llms.txt
robots-llms-audit generate --manifest rules.yaml --output build/site
robots-llms-audit resolve --config site/robots.txt --agent "MyBot/1.0" --path "/docs/api"
robots-llms-audit resolve --config site/robots.txt --agent "MyBot/1.0" --path "/docs/api" --verbose
robots-llms-audit --version
```

`audit` exits `0` when no errors were found and `1` otherwise; warnings never change the exit code. `resolve` exits `0` for `allowed=True` and `1` for `allowed=False`. `generate` exits `1` with an `error: ...` message if the manifest is invalid or an agent both allows and denies a path.

| Command | Option | Required | Description |
| --- | --- | --- | --- |
| `audit` | `PATHS...` | yes | One or more config files; must exist and be regular files. Audited in the order given. |
| `generate` | `--manifest` | yes | YAML policy manifest; must exist and be a file. |
| `generate` | `--output`, `-o` | yes | Repeatable. An existing directory writes both `robots.txt` and `llms.txt` into it; a `.txt`/`.md` file writes a single file (`llms` in the name selects the `llms` dialect, otherwise `robots`); anything else is treated as a directory to create. |
| `resolve` | `--config`, `-c` | yes | Repeatable config file; evaluated in the order given. |
| `resolve` | `--agent` | yes | User-agent string, e.g. `MyBot/1.0`. |
| `resolve` | `--path` | yes | Request path; a leading `/` is added if missing. |
| `resolve` | `--verbose` | no | Also print the matching rule and reason. |
| group | `--version` | no | Print the package version. |
| group | `-h`, `--help` | no | Help for the group or any subcommand. |

Python SDK:

```python
from robots_llms_audit import audit_paths, generate, resolve_files

report = audit_paths(["site/robots.txt", "site/llms.txt"])
print(report.exit_code, report.render())

written = generate("rules.yaml", ["build/site"])

decision = resolve_files("MyBot/1.0", "/docs/api", ["site/robots.txt"])
print(decision.allowed, decision.reason)
```

`resolve()` takes already-parsed `Document` objects; `resolve_files()` takes file paths and parses them for you.

## Example

```
$ robots-llms-audit audit site/robots.txt site/llms.txt
site/robots.txt [robots]: 1 error(s)
  ERROR site/robots.txt:3: Allow and Disallow match for /public
site/llms.txt [llms]: OK
2 file(s) audited, 1 error(s), 0 warning(s)
$ echo $?
1

$ cat rules.yaml
header: "# policy for example.com"
agents:
  - name: "BotA"
    allow: ["/data"]
    deny: ["/secret"]
    comment: "training data only"
sitemap: "https://example.com/sitemap.xml"

$ robots-llms-audit generate --manifest rules.yaml --output build/site
wrote build/site/robots.txt
wrote build/site/llms.txt

$ cat build/site/robots.txt
# policy for example.com

# training data only
User-agent: BotA
Allow: /data
Disallow: /secret

Sitemap: https://example.com/sitemap.xml

$ robots-llms-audit resolve \
    --config build/site/robots.txt \
    --agent "BotA/1.0" --path "/data/index.html" --verbose
allowed=True
reason: Allow '/data' (line 6) matched '/data/index.html' for user-agent 'BotA'

$ robots-llms-audit resolve \
    --config build/site/robots.txt \
    --agent "Other/1.0" --path "/secret" --verbose
allowed=True
reason: no matching User-agent group in any config file
```

## Limitations

- `llms.txt` is parsed with the same lexical rule set as `robots.txt`. The community `llms.txt` format — Markdown headings, `# Title`, `> summary`, bulleted links — is not understood; those lines contain no `:` and are reported as errors.
- There is no cross-file conflict detection. `audit` reports findings per file and never compares `robots.txt` against `llms.txt`; the two files are independent lexical rule sets.
- Conflict detection is exact string equality of paths within a single user-agent group. Overlapping prefixes such as `Allow: /public` together with `Disallow: /public/private` are not flagged.
- Resolution is prefix matching only. A trailing `*` is supported; there are no `$` end anchors, no wildcards in the middle of a pattern and no regex.
- Resolution defaults to allow: if no user-agent group matches in any config file, the result is `allowed=True` with the reason "no matching User-agent group in any config file".
- The first config file that produces a decision decides the outcome; later files are not consulted.
- `Crawl-delay` is parsed and reported but is never used during resolution.
- `Rule.user_agent` records only the first `User-agent` token of its group, which is misleading for groups that list several agents.
- `render_document()` accepts a `kind` argument that it ignores, so the generated `robots.txt` and `llms.txt` are byte-identical.
- `generate` creates missing parent directories and overwrites existing files without prompting. An `--output` value with no recognisable extension is silently treated as a directory rather than rejected.
- The package docstring in `__init__.py` shows `resolve()` being called with file paths; `resolve()` actually expects parsed `Document` objects, so that snippet raises. Use `resolve_files()` for paths.
- `resolve_text()` (resolver) and `parse_documents()` / `first_agent()` (parser) exist but are not exported from the package `__init__`.
- `cli.py` lives at `src/cli.py` as a top-level module rather than inside the package, and the console script points at `cli:main`.
- `Severity` is a plain `str` subclass with class attributes rather than an enum, and `Issue.severity` is an untyped string.
- The manifest format is project-specific YAML, not a standard: agent names may not contain `:`, paths must start with `/`, `crawl_delay` must be greater than zero, and `sitemap` must be an absolute `http`/`https` URL.
- No network access, no crawling, no sitemap generation, no WAF or proxy integration, and no async execution.

## Installation

Needs Python 3.11 or newer. These steps were run in a fresh container before publishing.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install pytest .
```

## Reproducing the results

```bash
python -m pytest -q tests
```

Result before publishing: `8 passed in 0.05s`

## Verification

| Check | Result |
|---|---|
| Tests written from the spec | pass |
| Clean-room re-test, no network | pass |
| Fresh install following this README | pass |
| Secret scan | clean |
| Independent acceptance check | none available |

No independent acceptance check exists for this project. The tests were written by the same model that wrote the code, so passing them is weak evidence.

### Automated code review (another local model; a hint, not a proof)

(Qwen3.6-35B-A3B-oQ8e-mtp; treat as a hint)
VERDICT: PASS
- All spec features (audit, generate, resolve, CLI, SDK) are fully implemented and match the specified interface.
- Tests 1-8 directly map to spec scenarios, verifying exit codes, error messages, and resolution outcomes.
- README accurately documents CLI flags, SDK usage, and explicitly states the same limitations as the spec.
- No network access, unsafe file writes, or unauthorized dependencies; strictly uses `click`, `pyyaml`, `pydantic`.
- Minor spec/README mismatch: Spec SDK example calls `resolve()` with file paths, but code implements `resolve()` for parsed `Document` objects and `resolve_files()` for paths (README correctly uses `resolve_files`).
- `cli.py` lives at `src/cli.py` as a top-level module rather than inside `robots_llms_audit/`; works via pytest `pythonpath` config but is slightly unconventional.
- Generator renders `robots.txt` and `llms.txt` identically, which aligns with the spec's note that they share the same lexical rule set in v0.1.
- No signs of copied code, hidden network calls, or dangerous standard library usage.

## Provenance

The code, tests and README prose were generated by AI models running locally
(Qwen4-35B-A3B-oQ4e-mtp; review by Qwen3.6-35B-A3B-oQ8e-mtp). See BUILD_REPORT.md and SPEC.md.

## Author

Developed and owned by [Waqas Rasheed](https://www.linkedin.com/in/waqasrasheed/). The code was generated with AI models running locally; see Provenance.

## License

MIT, see LICENSE.
