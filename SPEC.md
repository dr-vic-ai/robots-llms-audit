# robots-llms-audit

## Problem
Sites increasingly publish `robots.txt` and `llms.txt` to control AI crawler access, but manual configuration leads to syntax errors, conflicting rules, and inconsistent policy enforcement across services.

## Who it is for
Developers and site operators who need to generate, validate, and enforce AI access policies locally without external dependencies or network calls.

## Scope (v0.1)
- Parse and validate `robots.txt` (RFC 9309) and `llms.txt` (community spec) against syntax and rule conflicts.
- Generate compliant configs from a local YAML policy manifest.
- Provide a deterministic local policy resolver that evaluates `User-agent` + `Path` against loaded rules using prefix matching.
- CLI for audit/generate/resolve; Python SDK for programmatic use.
- Dependencies: Python 3.11+, standard library, `click`, `pyyaml`, `pydantic`.

## Non-goals
- Network crawling, sitemap generation, or live site discovery.
- Semantic understanding of content or intent.
- WAF integration, proxy interception, or async execution.
- Runtime network access.

## Interface
CLI commands and flags:
- `audit <path...>`: Validates syntax and reports conflicts.
- `generate --manifest <file> --output <path...>`: Creates configs from a policy manifest.
- `resolve --config <path...> --agent <string> --path <string>`: Returns `allowed=True` or `allowed=False`.

Example invocations:
```bash
audit site/robots.txt site/llms.txt
generate --manifest rules.yaml --output site/robots.txt site/llms.txt
resolve --config site/robots.txt site/llms.txt --agent "MyBot/1.0" --path "/docs/api"
```

## Layout
```
robots_llms_audit/
├── pyproject.toml
├── src/
│   ├── robots_llms_audit/
│   │   ├── __init__.py
│   │   ├── parser.py
│   │   ├── validator.py
│   │   ├── generator.py
│   │   └── resolver.py
│   └── cli.py
├── tests/
│   ├── fixtures/
│   │   ├── valid_robots.txt
│   │   ├── valid_llms.txt
│   │   ├── conflicting_robots.txt
│   │   ├── invalid_llms.txt
│   │   ├── resolve_test_robots.txt
│   │   └── policy.yaml
│   └── test_audit.py
└── README.md
```

## Tests
1. Input: `valid_robots.txt` containing `User-agent: *\nAllow: /public\nDisallow: /private`. Expected: `audit` exits 0, no warnings.
2. Input: `conflicting_robots.txt` containing `User-agent: *\nAllow: /public\nDisallow: /public`. Expected: `audit` exits 1, reports "Allow and Disallow match for /public".
3. Input: `valid_llms.txt` containing `User-agent: *\nAllow: /content\nSitemap: https://example.com/sitemap.xml`. Expected: `audit` exits 0, validates Sitemap URL format.
4. Input: `policy.yaml` with `agents: [{name: "BotA", allow: ["/data"], deny: ["/secret"]}]`. Expected: `generate` outputs `<output_path>/robots.txt` with `User-agent: BotA\nAllow: /data\nDisallow: /secret`.
5. Input: `resolve_test_robots.txt` containing `User-agent: *\nDisallow: /`, agent `"TestBot/1.0"`, path `"/index.html"`. Expected: `resolve` returns `allowed=False`.
6. Input: `resolve_test_robots.txt` containing `User-agent: BadBot\nDisallow: /`, agent `"BadBot/1.0"`, path `"/page"`. Expected: `resolve` returns `allowed=False`.
7. Input: `resolve_test_robots.txt` containing `User-agent: *\nAllow: /`, agent `"AnyBot/1.0"`, path `"/anything"`. Expected: `resolve` returns `allowed=True`.
8. Input: `invalid_llms.txt` containing `User-agent: *\nAllow: /docs\nSitemap: invalid-url`. Expected: `audit` exits 1, reports "Invalid Sitemap URL format".

## Difference from existing projects
- `javaidnaik/llmstxt-kit` generates and validates `llms.txt` and JSON-LD. It does not provide a local policy resolver for runtime enforcement or a unified CLI that audits both `robots.txt` and `llms.txt` together with conflict detection.
- `chrisballam/sitemapper` and `itssaifurrehman/sitemapGenerator` focus on sitemap creation and crawling. They do not handle AI-specific access policies or `llms.txt`.
- `natalia-mikhailova/ai-robots-txt-generator` and `extezzu/webtools` are generator-only or browser-based. This project adds deterministic offline validation, cross-file conflict resolution, and a programmatic resolver API.

## Risks and open questions
- `llms.txt` lacks a formal RFC; rule precedence between `robots.txt` and `llms.txt` is implementation-defined. v0.1 treats them as independent lexical rule sets evaluated in order.
- `policy.yaml` is an invented input format for the generator; real-world adoption depends on user preference.
- No network access at runtime; policy resolution is strictly local file-based.
- Dependencies limited to `click`, `pyyaml`, and `pydantic` to stay within the three-dependency limit.

## License
MIT

## Review notes
- Changed "lexical pattern matching" to "prefix matching" in Scope to accurately reflect RFC 9309 rule evaluation.
- Updated Interface `resolve` return type from "allowed or denied" to "allowed=True or allowed=False" to match test expectations.
- Renamed Test 8 input from `valid_llms.txt` to `invalid_llms.txt` and added `invalid_llms.txt` to the fixtures layout.
- Added `resolve_test_robots.txt` to the fixtures layout and updated Tests 5-7 to reference it explicitly.
- Clarified Test 4 expected output path to `<output_path>/robots.txt` to align with the `--output` CLI flag.
