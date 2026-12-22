package receiptverify

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func seal(body object) []byte {
	body = withoutKey(body, "receipt_id")
	body["receipt_id"] = digest(body)
	return canonical(body)
}

func execution(state string) object {
	input, policy := strings.Repeat("a", 64), strings.Repeat("b", 64)
	check := object{"id": "lint", "state": state}
	check["evidence_digest"] = evidenceDigest(check, 0, input, policy)
	counts := object{}
	for _, name := range states {
		counts[name] = integer("0")
	}
	counts[state] = integer("1")
	return object{"schema": integer("2"), "kind": kind, "base_commit": strings.Repeat("c", 40),
		"policy": object{"source": "base", "digest": policy}, "input_digest": input, "checks": []any{check},
		"counts": counts, "verdict": verdictOf([]string{state})}
}

func expect(t *testing.T, name string, data []byte, phrases ...string) {
	t.Helper()
	found := VerifyReceipt(data)
	if len(found) != len(phrases) {
		t.Fatalf("%s: got %q, want %q", name, found, phrases)
	}
	for i, phrase := range phrases {
		if !strings.Contains(found[i], phrase) {
			t.Errorf("%s: %q does not say %q", name, found[i], phrase)
		}
	}
}

func TestReceiptRules(t *testing.T) {
	good := seal(execution("PASS"))
	expect(t, "intact", good)
	expect(t, "failed is still intact", seal(execution("FAIL")))
	expect(t, "edited", []byte(strings.Replace(string(good), strings.Repeat("c", 40), strings.Repeat("d", 40), 1)),
		"receipt_id does not")
	expect(t, "size", append(good, []byte(strings.Repeat(" ", MaxReceiptBytes))...), "exceeds")
	expect(t, "not json", []byte("{"), "not a JSON receipt")
	expect(t, "not an object", []byte("[]"), "must be an object")

	change := func(name string, edit func(object), phrases ...string) {
		body := execution("PASS")
		edit(body)
		expect(t, name, seal(body), phrases...)
	}
	change("float schema is 2", func(b object) { b["schema"] = 2.0 })
	change("boolean schema", func(b object) { b["schema"] = true }, "schema 1 or 2")
	change("counts", func(b object) { b["counts"].(object)["SKIP"] = integer("1") }, "counts disagree")
	change("verdict", func(b object) { b["verdict"] = "FAIL" }, "is not what the checks")
	change("evidence", func(b object) { b["checks"].([]any)[0].(object)["why"] = "x" }, "evidence_digest does not")
	change("unpinned", func(b object) { b["base_commit"] = nil }, "PASS without a base")
	change("unknown field", func(b object) { b["x"] = nil }, "receipt fields")
}

func TestComputationRules(t *testing.T) {
	receiptAt := func(version, status string) []byte {
		return seal(object{"schema": integer("2"), "kind": computationKind, "program": "p", "version": version,
			"status": status, "input_digest": digest(integer("1")), "output_digest": digest(integer("2")), "provenance": "fresh",
			"evidence_refs": []any{}, "verification": object{"verdict": "PASS",
				"checks": []any{object{"id": "c", "state": "PASS"}}}})
	}
	expect(t, "intact", receiptAt("1", "ok"))
	// Python's str.strip also removes U+001C to U+001F.
	expect(t, "blank version", receiptAt("\x1c\x1f ", "ok"), "version is not")
	expect(t, "status", receiptAt("1", "refused"), "contradicts the checks")
}

func write(t *testing.T, dir string, files map[string]string) {
	t.Helper()
	for rel, data := range files {
		path := filepath.Join(dir, filepath.FromSlash(rel))
		if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte(data), 0o600); err != nil {
			t.Fatal(err)
		}
	}
}

func packed(t *testing.T, evidence string) string {
	t.Helper()
	row := object{"id": "o1", "statement": "s", "check": "c", "state": "proven", "tree": "t1", "evidence": evidence}
	contract := string(canonical(object{"task": "k", "tree": "t1", "obligations": []any{row}}))
	manifest := object{"schema": integer("1"), "kind": ronKind, "task": "k", "tree": "t1",
		"files": object{contractName: sha([]byte(contract)), "evidence/log": sha([]byte("ok\n"))}}
	manifest["bundle_id"] = digest(manifest)
	dir := filepath.Join(t.TempDir(), "case.ron")
	write(t, dir, map[string]string{contractName: contract, "evidence/log": "ok\n",
		manifestName: string(canonical(manifest))})
	return dir
}

func bundle(t *testing.T, dir string) Bundle {
	t.Helper()
	b, err := VerifyBundle(dir)
	if err != nil {
		t.Fatal(err)
	}
	return b
}

func TestBundleRules(t *testing.T) {
	if b := bundle(t, packed(t, `x\log`)); b.Standing() != "proven" || b.Proven != 1 {
		t.Fatalf("intact: %+v", b)
	}
	if b := bundle(t, packed(t, "absent")); b.Standing() != "open" || b.Open != "o1" || b.Unbound["o1"] == "" {
		t.Fatalf("unbound evidence: %+v", b)
	}
	refused := func(name, phrase string, edit func(dir string)) {
		dir := packed(t, "log")
		edit(dir)
		if b := bundle(t, dir); len(b.Findings) != 1 || !strings.Contains(b.Findings[0], phrase) || b.Standing() != "" {
			t.Errorf("%s: %q", name, b.Findings)
		}
	}
	refused("edited", "does not match its digest", func(d string) { write(t, d, map[string]string{"evidence/log": "no"}) })
	refused("extra", "is not in manifest.json", func(d string) { write(t, d, map[string]string{"extra": ""}) })
	refused("link", "is a symlink", func(d string) {
		if err := os.Symlink(contractName, filepath.Join(d, "link")); err != nil {
			t.Skip(err)
		}
	})
	// A listed name that differs only in case is another file, also on a case-insensitive disk.
	dir := packed(t, "log")
	if err := os.Rename(filepath.Join(dir, "evidence", "log"), filepath.Join(dir, "evidence", "LOG")); err != nil {
		t.Fatal(err)
	}
	if b := bundle(t, dir); len(b.Findings) != 2 {
		t.Errorf("case: %q", b.Findings)
	}
}
