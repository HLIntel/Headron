// Command headron-verify checks a Headron receipt or `.ron` bundle from its own bytes. It proves integrity, not
// who signed: signatures are not checked.
package main

import (
	"bufio"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"maps"
	"os"
	"runtime/debug"
	"slices"
	"strings"
	"unicode"

	"github.com/HLIntel/Headron/v3/internal/receiptverify"
)

const scope = "integrity only, not who signed: signatures are not checked"

const usage = `usage: headron-verify [--json] FILE          a receipt, or - for standard input
       headron-verify [--json] BUNDLE.ron    a .ron bundle directory
       headron-verify --batch                one request per input line, one JSON answer per line (for testing)
       headron-verify --version | --help

exit 0 intact, and every obligation of a bundle proven; 1 findings; 2 usage or unreadable input;
     3 an intact bundle with an open obligation, as scripts/ronbundle.py exits: read its STANDING line.
It proves integrity, not who signed: signatures are not checked.
`

func main() { os.Exit(run(os.Args[1:], os.Stdin, os.Stdout, os.Stderr)) }

// release is the tag a release build stamps in; empty in any other build, which then names what Go recorded.
var release string

func version() string {
	if release != "" {
		return release
	}
	if info, ok := debug.ReadBuildInfo(); ok && info.Main.Version != "" {
		return info.Main.Version
	}
	return "(devel)"
}

func run(args []string, stdin io.Reader, stdout, stderr io.Writer) int {
	asJSON, operands := false, false
	var paths []string
	for _, arg := range args {
		switch {
		case operands || arg == "-" || !strings.HasPrefix(arg, "-"):
			paths = append(paths, arg)
		case arg == "--":
			operands = true
		case arg == "--json":
			asJSON = true
		case arg == "-h" || arg == "--help":
			fmt.Fprint(stdout, usage)
			return 0
		case arg == "--version":
			fmt.Fprintln(stdout, "headron-verify", version())
			return 0
		case arg == "--batch" && len(args) == 1:
			return batch(stdin, stdout, stderr)
		default:
			fmt.Fprint(stderr, usage)
			return 2
		}
	}
	if len(paths) != 1 {
		fmt.Fprint(stderr, usage)
		return 2
	}
	answer, lines, err := check(paths[0], stdin)
	if err != nil {
		fmt.Fprintln(stderr, "FAIL  cannot read input:", printable(err.Error()))
		return 2
	}
	if asJSON {
		fmt.Fprintf(stdout, "%s\n", receiptverify.Canonical(answer))
	} else {
		for _, line := range lines {
			fmt.Fprintln(stdout, printable(line))
		}
	}
	switch {
	case answer["intact"] != true:
		return 1
	case answer["next"] != nil: // checkBundle names the first open obligation here
		return 3
	}
	return 0
}

// printable keeps a finding, which echoes the input, from writing control sequences to a terminal.
func printable(line string) string {
	return strings.Map(func(r rune) rune {
		if unicode.IsPrint(r) {
			return r
		}
		return '?'
	}, line)
}

// trimSlashes drops a trailing "/" or "/.", which would otherwise follow a symlinked bundle.
func trimSlashes(path string) string {
	for {
		trimmed := strings.TrimSuffix(strings.TrimRight(path, "/"+string(os.PathSeparator)), "/.")
		if trimmed == path || trimmed == "" {
			return path
		}
		path = trimmed
	}
}

// check chooses the verifier as the reference does: a bundle is a directory, anything else is a receipt. A path
// named .ron is judged as a bundle, so a symlink or a plain file by that name is refused.
func check(path string, stdin io.Reader) (map[string]any, []string, error) {
	if path != "-" {
		clean := trimSlashes(path)
		info, err := os.Lstat(clean)
		if err != nil {
			return nil, nil, err
		}
		target, err := os.Stat(clean)
		if strings.HasSuffix(clean, ".ron") || info.IsDir() || (err == nil && target.IsDir()) {
			return checkBundle(clean)
		}
		file, err := os.Open(path)
		if err != nil {
			return nil, nil, err
		}
		defer file.Close()
		stdin = file
	}
	data, err := io.ReadAll(io.LimitReader(stdin, receiptverify.MaxReceiptBytes+1))
	if err != nil {
		return nil, nil, err
	}
	answer, lines := checkReceipt(data)
	return answer, lines, nil
}

func base(kind string, findings []string) (map[string]any, []string) {
	list := []any{}
	var lines []string
	for _, finding := range findings {
		list = append(list, finding)
		lines = append(lines, "FAIL  "+finding)
	}
	return map[string]any{"kind": kind, "intact": len(findings) == 0, "findings": list, "scope": scope}, lines
}

func checkReceipt(data []byte) (map[string]any, []string) {
	findings, r := receiptverify.Summary(data)
	answer, lines := base("receipt", findings)
	if len(findings) > 0 {
		return answer, lines
	}
	answer["receipt_id"] = r.ID
	line := fmt.Sprintf("ok    %s  verdict %s  %d checks", r.ID, r.Verdict, r.Checks)
	if r.Program != "" {
		answer["status"] = r.Status
		line = fmt.Sprintf("ok    %s  computation %s v%s  status %s", r.ID, r.Program, r.Version, r.Status)
	}
	if r.Verdict != "" {
		answer["verdict"] = r.Verdict
	}
	return answer, append(lines, line, "note  "+scope)
}

func checkBundle(path string) (map[string]any, []string, error) {
	b, err := receiptverify.VerifyBundle(path)
	if err != nil {
		return nil, nil, err
	}
	answer, lines := base("ron", b.Findings)
	if len(b.Findings) > 0 {
		return answer, lines, nil
	}
	unbound := map[string]any{}
	signed := "unsigned"
	if b.Signed {
		signed = "signed, not checked"
	}
	answer["standing"], answer["proven"], answer["total"] = b.Standing(), b.Proven, b.Total
	answer["tree"], answer["signed"], answer["unbound"] = b.Tree, b.Signed, unbound
	lines = append(lines, fmt.Sprintf("INTEGRITY ok  %s (%s)", path, signed),
		fmt.Sprintf("STANDING %s  %d/%d proven on the packed tree %s", b.Standing(), b.Proven, b.Total, b.Tree))
	for _, id := range slices.Sorted(maps.Keys(b.Unbound)) {
		unbound[id] = b.Unbound[id]
		lines = append(lines, fmt.Sprintf("OPEN  %s: %s", id, b.Unbound[id]))
	}
	if b.Open != "" {
		answer["next"] = b.Open
		lines = append(lines, fmt.Sprintf("next: prove %s, close it, then pack a new bundle", b.Open))
	}
	return answer, append(lines, "note  "+scope), nil
}

// batch reads {"data": base64} for a receipt or {"path": ...} for anything on disk, one per line.
func batch(stdin io.Reader, stdout, stderr io.Writer) int {
	input := bufio.NewReader(stdin)
	for {
		line, err := input.ReadBytes('\n')
		if len(line) > 0 {
			fmt.Fprintf(stdout, "%s\n", receiptverify.Canonical(answerLine(line)))
		}
		if errors.Is(err, io.EOF) {
			return 0
		}
		if err != nil {
			fmt.Fprintln(stderr, err)
			return 2
		}
	}
}

func answerLine(line []byte) (answer map[string]any) {
	defer func() {
		if failure := recover(); failure != nil {
			answer = map[string]any{"error": fmt.Sprint("panic: ", failure)}
		}
	}()
	var request struct{ Data, Path string }
	if err := json.Unmarshal(line, &request); err != nil {
		return map[string]any{"error": err.Error()}
	}
	if request.Path != "" {
		answer, _, err := check(request.Path, nil)
		if err != nil {
			return map[string]any{"error": err.Error()}
		}
		return answer
	}
	data, err := base64.StdEncoding.DecodeString(request.Data)
	if err != nil {
		return map[string]any{"error": err.Error()}
	}
	answer, _ = checkReceipt(data)
	return answer
}
