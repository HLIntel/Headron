# Headron as a pre-commit hook

For a repository that uses [pre-commit](https://pre-commit.com). `rev` is a release tag that contains
`.pre-commit-hooks.yaml`; releases up to 3.70.0 do not:

```yaml
repos:
  - repo: https://github.com/HLIntel/Headron
    rev: <release tag>
    hooks:
      - id: headron-check
```

Each committed file goes through its own toolchain's syntax or type check, and a failure refuses the commit.
SKIP lines name the files no installed toolchain could judge: they are not passes. The first run downloads the
release's rules, checks their `.sha256` and caches them.

Other ways in: [CONSUMING.md](CONSUMING.md).
