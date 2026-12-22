package main

import (
	"bytes"
	"encoding/base64"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestExitCodesAndScope(t *testing.T) {
	dir := t.TempDir()
	bad := filepath.Join(dir, "bad.json")
	if err := os.WriteFile(bad, []byte("{"), 0o600); err != nil {
		t.Fatal(err)
	}
	plain := filepath.Join(dir, "plain.ron")
	if err := os.WriteFile(plain, []byte("{}"), 0o600); err != nil {
		t.Fatal(err)
	}
	cases := []struct {
		args  []string
		stdin string
		code  int
		says  string
	}{
		{[]string{bad}, "", 1, "not a JSON receipt"},
		{[]string{"--json", bad}, "", 1, `"intact":false`},
		{[]string{"-"}, "[]", 1, "must be an object"},
		{[]string{plain}, "", 1, "is not a bundle directory"},
		{[]string{dir}, "", 1, "manifest.json is missing"},
		{[]string{filepath.Join(dir, "absent")}, "", 2, "cannot read"},
		{[]string{filepath.Join(dir, "absent.ron")}, "", 2, "cannot read"},
		{nil, "", 2, "usage"},
		{[]string{bad, bad}, "", 2, "usage"},
		{[]string{"--nope"}, "", 2, "usage"},
		{[]string{"--", bad}, "", 1, "not a JSON receipt"},
		{[]string{"--help"}, "", 0, "not who signed"},
		{[]string{"--version"}, "", 0, "headron-verify"},
	}
	for _, c := range cases {
		var out, errs bytes.Buffer
		code := run(c.args, strings.NewReader(c.stdin), &out, &errs)
		if code != c.code || !strings.Contains(out.String()+errs.String(), c.says) {
			t.Errorf("%q: exit %d, said %q %q", c.args, code, out.String(), errs.String())
		}
	}
}

func TestFindingsCannotWriteControlBytes(t *testing.T) {
	if got := printable("a\x1b[31m\n\u2028b é"); got != "a?[31m??b é" {
		t.Errorf("got %q", got)
	}
}

func TestBatchAnswersEveryLine(t *testing.T) {
	line := `{"data":"` + base64.StdEncoding.EncodeToString([]byte("[]")) + `"}`
	var out bytes.Buffer
	if code := run([]string{"--batch"}, strings.NewReader(line+"\nnot json\n"+line), &out, &out); code != 0 {
		t.Fatal(code)
	}
	lines := strings.Split(strings.TrimSpace(out.String()), "\n")
	if len(lines) != 3 || !strings.Contains(lines[1], `"error"`) || lines[0] != lines[2] {
		t.Errorf("%q", lines)
	}
}
