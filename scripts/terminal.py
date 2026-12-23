"""Shell completion, generated from the command table so a new command completes without an edit here."""

from __future__ import annotations

from commands import command_table, instruments_on_path


def _rows() -> dict[str, tuple[str, list[str]]]:
    """Command or instrument -> (its help line, the words that may follow it)."""
    rows = {}
    for name, spec in command_table().items():
        words = [flag for action in spec["arguments"] for flag in action.option_strings]
        words += [str(choice) for action in spec["arguments"] for choice in action.choices or ()]
        rows[name] = (spec["help"], [*dict.fromkeys(words), "--help"])
    for name, proves in instruments_on_path().items():
        rows.setdefault(name, (proves, ["--help"]))
    return rows


def _said(text: str) -> str:
    """A help line as one single-quoted shell word: no quote, colon, backslash or line break survives."""
    return " ".join("".join(" " if c in "':\\" else c for c in text).split())[:72]


def _bash(rows: dict[str, tuple[str, list[str]]]) -> str:
    cases = "\n".join(f"    {name}) words='{' '.join(words)}' ;;" for name, (_, words) in rows.items())
    return f"""_headron() {{
  local cur="${{COMP_WORDS[COMP_CWORD]}}" words=''
  COMPREPLY=()
  if [ "$COMP_CWORD" -eq 1 ]; then
    COMPREPLY=($(compgen -W '{" ".join([*rows, "help", "--help", "--version"])}' -- "$cur"))
    return
  fi
  case "${{COMP_WORDS[1]}}" in
{cases}
    help) words='{" ".join(rows)}' ;;
  esac
  COMPREPLY=($(compgen -W "$words" -- "$cur") $(compgen -f -- "$cur"))
}}
complete -o filenames -F _headron headron
"""


def _zsh(rows: dict[str, tuple[str, list[str]]]) -> str:
    named = "\n".join(f"    '{name}:{_said(text)}'" for name, (text, _) in rows.items())
    cases = "\n".join(f"    {name}) compadd -- {' '.join(words)} ;;" for name, (_, words) in rows.items())
    return f"""#compdef headron
_headron() {{
  local -a commands
  commands=(
{named}
  )
  if (( CURRENT == 2 )); then
    _describe 'headron command' commands
    return
  fi
  case "${{words[2]}}" in
{cases}
    help) _describe 'headron command' commands; return ;;
  esac
  _files
}}
compdef _headron headron
"""


def _fish(rows: dict[str, tuple[str, list[str]]]) -> str:
    lines = []
    for name, (text, words) in rows.items():
        lines.append(f"complete -c headron -n __fish_use_subcommand -f -a {name} -d '{_said(text)}'")
        lines.append(f"complete -c headron -n '__fish_seen_subcommand_from {name}' -a '{' '.join(words)}'")
    return "\n".join(lines) + "\n"


SHELLS = {"bash": _bash, "zsh": _zsh, "fish": _fish}


def completion(shell: str) -> int:
    print(SHELLS[shell](_rows()), end="")
    return 0
