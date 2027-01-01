# The `.headron` specification

What a second reader or runner has to agree on. The words themselves are listed in
[HEADRON-LANGUAGE.md](HEADRON-LANGUAGE.md), printed from the reader's own tables.

## The grammar

A program is read line by line. Blank lines mean nothing, and `#` starts a comment anywhere outside a string.

```ebnf
program   = header , { statement } , "}" ;                (* one task; nothing may follow it *)
header    = "task" , word , "{" ;
statement = scalar , value | block ;
block     = name , "{" , { line } , "}" ;                 (* blocks do not nest; a repeated block adds lines *)
line      = verb , value | key , value | word ;           (* which one is the block's own kind, in the word list *)
value     = word | number | string ;
word      = one or more characters, no space, not starting with a quote ;
number    = digit , { digit } ;                           (* ASCII digits only *)
string    = a JSON string ;                               (* only where the word list says quoted *)
```

**One form, short or spaced.** Indentation and alignment mean nothing, so an agent may write each line bare and a
person may lay it out; both are the same program. That is where the length is: symbols in place of `allow` and
`forbid` were measured and saved almost nothing, so there is no second spelling to learn.

**Types** come from [the contract schema](../tools/agent-task.schema.json), never from the reader: a field is a number
because the schema says integer. The schema then holds paths, names and limits to their shape, and the atlas holds
every route, profile, change class, gate and effect to a name it declares.

**Errors.** The reader stops at the first line it cannot take and names it. It never repairs a line, picks between two
values, or fills one in. A program cut short is refused at the end, so a lost `forbid` cannot read as permission.

**Compatibility.** A new word is a new optional field, so a program that does not use it compiles to the same fields as
before. A word is never given a second meaning. An unknown word is refused, so a program that needs a newer Headron
stops on an older one instead of losing a rule. A change that breaks this raises the contract's `schema` number.

## Languages are extensions

Headron names obligations, not tools. `prove` asks for a gate such as `unit_tests`; the pack that `uses` names, under
[languages/](../languages/ATLAS.md), says which command answers it for Python, Go or any other language. A new
language is a new pack: no word is added, no reader changes, and a program about two languages reads like a program
about one. `commands` is the one place a tool appears, because permission has to be exact.

## Conditions measure, they do not assert

```text
ensure {
  bench/out.json:p95_ms <= 250
  bench/out.json:rows = bench/base.json:rows
}
```

One line is one condition: what was measured, `<`, `<=`, `=`, `>=` or `>`, and its limit. A side is a number or a
`file.json:key.key` measurement. Any tool in any language takes part by writing JSON, so no word here belongs to one. Conditions are read after the gates.

- **A number has to come from somewhere.** The file must be written during the run, or be committed and untouched by the
  change, such as a baseline. A file left by an earlier run, or edited by the change, is no answer. Write reports to a
  git-ignored path: a gate that changes the tree cancels its own evidence.
- **Three answers.** It holds, it does not (`fail`), or the number could not be read (`incomplete`).
- **Limits combine.** Every line must hold, so two that no number satisfies together are refused before anything runs,
  as is a line where every number was typed by hand.
- **No measurement, no proof.** `headron ron` refuses to close a task whose conditions its run did not measure.
