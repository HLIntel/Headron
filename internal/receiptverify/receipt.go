// Package receiptverify answers whether a Headron receipt or `.ron` bundle is intact, as scripts/receipt.py and
// scripts/ronbundle.py do. It proves integrity, never who wrote or signed the bytes. Standard library only.
package receiptverify

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"slices"
	"strings"
)

// MaxReceiptBytes is the largest receipt read; a caller reads one byte more so oversize stays visible.
const MaxReceiptBytes = 4 << 20

const (
	kind            = "headron.receipt"
	computationKind = "headron.computation_receipt"
)

var (
	states              = []string{"PASS", "FAIL", "NOT RUN", "SKIP"}
	computationStatuses = []string{"ok", "unknown", "refused", "error"}
	required            = []string{"receipt_id", "base_commit", "policy", "input_digest", "checks", "counts", "verdict"}
	optional            = []string{"repo", "branch", "head_commit", "files_touched", "diff_summary", "failure_ids"}
	allowed             = slices.Concat(required, []string{"schema", "kind"}, optional)
	checkKeys           = []string{"id", "name", "state", "why", "duration_ms"}
	checkKeysV2         = slices.Concat(checkKeys, []string{"evidence_digest"})
	fileTouchedKeys     = []string{"path", "change_class", "lines_added", "lines_removed"}
	computationRequired = []string{"schema", "kind", "receipt_id", "program", "version", "status", "input_digest",
		"output_digest", "verification", "evidence_refs"}
)

type object = map[string]any

func digest(value any) string { return sha(canonical(value)) }

func sha(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

func isHex(value any, length int) bool {
	s, ok := value.(string)
	return ok && len(s) == length && strings.Trim(s, "0123456789abcdef") == ""
}

func isCommit(value any) bool { return isHex(value, 40) || isHex(value, 64) }

func isString(value any) bool {
	_, ok := value.(string)
	return ok
}

func oneOf(value any, set []string) bool {
	s, ok := value.(string)
	return ok && slices.Contains(set, s)
}

// onlyKeys reports whether every member of m is in set.
func onlyKeys(m object, set []string) bool {
	for key := range m {
		if !slices.Contains(set, key) {
			return false
		}
	}
	return true
}

func hasKeys(m object, keys []string) bool {
	for _, key := range keys {
		if _, ok := m[key]; !ok {
			return false
		}
	}
	return true
}

func exactKeys(m object, keys ...string) bool { return len(m) == len(keys) && hasKeys(m, keys) }

// equalsInt is Python's ==, where 1.0 equals 1. A boolean is refused by every caller.
func equalsInt(value any, n int) bool {
	switch v := value.(type) {
	case integer:
		return string(v) == fmt.Sprint(n)
	case float64:
		return v == float64(n)
	}
	return false
}

func nonNegativeInteger(value any) bool {
	v, ok := value.(integer)
	return ok && !strings.HasPrefix(string(v), "-")
}

// pySpace is Python's str.isspace, which also counts U+001C to U+001F.
func pySpace(r rune) bool {
	return (r >= '\t' && r <= '\r') || (r >= 0x1c && r <= ' ') || r == 0x85 || r == 0xa0 || r == 0x1680 ||
		(r >= 0x2000 && r <= 0x200a) || r == 0x2028 || r == 0x2029 || r == 0x202f || r == 0x205f || r == 0x3000
}

func pyStrip(s string) string { return strings.TrimFunc(s, pySpace) }

// show writes a value inside a finding.
func show(value any) string {
	text := string(canonical(value))
	if len(text) > 200 {
		return text[:200] + "..."
	}
	return text
}

func optionalFieldsError(r object) string {
	if head, ok := r["head_commit"]; ok && head != nil && !isCommit(head) {
		return "head_commit is not a commit hash or null"
	}
	for _, field := range []string{"repo", "branch"} {
		if v, ok := r[field]; ok && v != nil && !isString(v) {
			return field + " is not a string or null"
		}
	}
	if v, ok := r["diff_summary"]; ok && !isString(v) {
		return "diff_summary is not a string"
	}
	if v, ok := r["failure_ids"]; ok && !isStrings(v) {
		return "failure_ids is not an array of strings"
	}
	if v, ok := r["files_touched"]; ok {
		files, ok := v.([]any)
		if !ok {
			return "files_touched is not an array"
		}
		for _, entry := range files {
			if !isFileTouched(entry) {
				return "files_touched item is invalid"
			}
		}
	}
	return ""
}

func isStrings(value any) bool {
	items, ok := value.([]any)
	return ok && !slices.ContainsFunc(items, func(item any) bool { return !isString(item) })
}

func isFileTouched(entry any) bool {
	item, ok := entry.(object)
	if !ok || !onlyKeys(item, fileTouchedKeys) {
		return false
	}
	if path, ok := item["path"].(string); !ok || path == "" {
		return false
	}
	if v, ok := item["change_class"]; ok && !isString(v) {
		return false
	}
	for _, field := range []string{"lines_added", "lines_removed"} {
		if v, ok := item[field]; ok && !nonNegativeInteger(v) {
			return false
		}
	}
	return true
}

func checkError(entry any, keys []string) string {
	check, ok := entry.(object)
	if !ok || !hasKeys(check, []string{"id", "state"}) || !onlyKeys(check, keys) {
		return "check fields are invalid"
	}
	if id, ok := check["id"].(string); !ok || id == "" || !oneOf(check["state"], states) {
		return "check id or state is invalid"
	}
	if v, ok := check["why"]; ok && !isString(v) {
		return "check why is not a string"
	}
	if v, ok := check["name"]; ok && !isString(v) {
		return "check name is not a string"
	}
	if v, ok := check["duration_ms"]; ok && !nonNegativeInteger(v) {
		return "check duration_ms must be a nonnegative integer"
	}
	return ""
}

// shapeError checks schema 1 or 2 once kind, schema and the required fields are settled.
func shapeError(r object, v2 bool) string {
	if !onlyKeys(r, allowed) {
		return fmt.Sprintf("receipt fields do not match schema %s", show(r["schema"]))
	}
	keys := checkKeys
	if v2 {
		keys = checkKeysV2
	}
	if !isHex(r["receipt_id"], 64) || !isHex(r["input_digest"], 64) {
		return "receipt_id or input_digest is not a sha256 digest"
	}
	if base := r["base_commit"]; base != nil && !isCommit(base) {
		return "base_commit is not a commit hash or null"
	}
	if problem := optionalFieldsError(r); problem != "" {
		return problem
	}
	policy, ok := r["policy"].(object)
	if !ok || !exactKeys(policy, "source", "digest") || policy["source"] != "base" {
		return "policy fields or source are invalid"
	}
	if d := policy["digest"]; d != nil && !isHex(d, 64) {
		return "policy digest is not a sha256 digest or null"
	}
	checks, ok := r["checks"].([]any)
	if !ok {
		return "checks is not an array"
	}
	for _, entry := range checks {
		if problem := checkError(entry, keys); problem != "" {
			return problem
		}
		if check := entry.(object); v2 && !isHex(check["evidence_digest"], 64) {
			return fmt.Sprintf("check %s has no evidence_digest: schema 2 binds every check to its evidence",
				show(check["id"]))
		}
	}
	counts, ok := r["counts"].(object)
	if !ok || !exactKeys(counts, states...) {
		return "counts fields are invalid"
	}
	for _, value := range counts {
		switch v := value.(type) {
		case integer:
			if nonNegativeInteger(v) {
				continue
			}
		case float64:
			// Finite by the parser; every float this large is integral.
			if v >= 0 && (v >= 1<<53 || v == float64(int64(v))) {
				continue
			}
		}
		return "counts must be nonnegative integers"
	}
	if !oneOf(r["verdict"], states) {
		return "verdict is invalid"
	}
	return ""
}

func verdictOf(seen []string) string {
	if slices.Contains(seen, "FAIL") {
		return "FAIL"
	}
	if slices.Contains(seen, "NOT RUN") || slices.Contains(seen, "SKIP") || !slices.Contains(seen, "PASS") {
		return "NOT RUN"
	}
	return "PASS"
}

func evidenceDigest(check object, position int, inputDigest, policyDigest any) string {
	evidence := object{}
	for key, value := range check {
		if key != "duration_ms" && key != "evidence_digest" {
			evidence[key] = value
		}
	}
	return digest(object{"position": position, "input_digest": inputDigest, "policy_digest": policyDigest,
		"check": evidence})
}

func withoutKey(m object, gone string) object {
	out := object{}
	for key, value := range m {
		if key != gone {
			out[key] = value
		}
	}
	return out
}

func computationShapeError(r object) string {
	const invalid = "computation receipt schema or kind is invalid"
	switch schema := r["schema"]; {
	case equalsInt(schema, 2):
		if !exactKeys(r, slices.Concat(computationRequired, []string{"provenance"})...) {
			return "computation receipt fields do not match schema 2"
		}
		if !oneOf(r["provenance"], []string{"fresh", "reused"}) {
			return "computation receipt provenance is invalid: it must say fresh or reused"
		}
	case equalsInt(schema, 1):
		if !exactKeys(r, computationRequired...) {
			return "computation receipt fields do not match schema 1"
		}
	default:
		return invalid
	}
	if !isHex(r["receipt_id"], 64) || !isHex(r["input_digest"], 64) {
		return "receipt_id or input_digest is not a sha256 digest"
	}
	if d := r["output_digest"]; d != nil && !isHex(d, 64) {
		return "output_digest must be a sha256 digest or null"
	}
	for _, field := range []string{"program", "version"} {
		if s, ok := r[field].(string); !ok || pyStrip(s) == "" {
			return field + " is not a non-empty string"
		}
	}
	if !oneOf(r["status"], computationStatuses) {
		return "status is outside " + strings.Join(computationStatuses, ", ")
	}
	if r["status"] == "ok" && r["output_digest"] == nil {
		return "status is ok but output_digest is null"
	}
	if _, ok := r["verification"].(object); !ok {
		return "verification must be an object"
	}
	if !isStrings(r["evidence_refs"]) {
		return "evidence_refs must be a list of strings"
	}
	return ""
}

func computationVerdictFindings(r object) []string {
	verification := r["verification"].(object)
	if !exactKeys(verification, "verdict", "checks") {
		return []string{"verification fields are invalid: schema 2 carries verdict and checks"}
	}
	checks, ok := verification["checks"].([]any)
	if !ok || len(checks) == 0 {
		return []string{"verification checks is not a non-empty array"}
	}
	var seen []string
	for _, entry := range checks {
		if problem := checkError(entry, checkKeys); problem != "" {
			return []string{problem}
		}
		seen = append(seen, entry.(object)["state"].(string))
	}
	derived := verdictOf(seen)
	var findings []string
	if verification["verdict"] != derived {
		findings = append(findings, fmt.Sprintf("verification verdict %s is not what the checks give (%q)",
			show(verification["verdict"]), derived))
	}
	if (r["status"] == "ok") != (derived == "PASS") {
		findings = append(findings, fmt.Sprintf("status %s contradicts the checks' verdict %q", show(r["status"]),
			derived))
	}
	return findings
}

func verifyComputation(r object) []string {
	if problem := computationShapeError(r); problem != "" {
		return []string{problem}
	}
	var findings []string
	if r["receipt_id"] != digest(withoutKey(r, "receipt_id")) {
		findings = append(findings, "receipt_id does not match the computation's contents: edited or mis-copied")
	}
	if equalsInt(r["schema"], 2) {
		findings = append(findings, computationVerdictFindings(r)...)
	}
	return findings
}

// Receipt is what a verified receipt says about itself.
type Receipt struct {
	ID, Verdict, Kind, Program, Version, Status string
	Checks                                      int
}

// VerifyReceipt returns each finding against a receipt's own bytes; no findings means intact.
func VerifyReceipt(data []byte) []string {
	findings, _ := verifyReceipt(data)
	return findings
}

// Summary verifies data and, when it is intact, says what it records.
func Summary(data []byte) ([]string, Receipt) {
	findings, r := verifyReceipt(data)
	if len(findings) > 0 {
		return findings, Receipt{}
	}
	text := func(v any) string { s, _ := v.(string); return s }
	out := Receipt{ID: text(r["receipt_id"]), Kind: text(r["kind"])}
	verification := r
	if out.Kind == computationKind {
		verification = r["verification"].(object)
		out.Program, out.Version, out.Status = text(r["program"]), text(r["version"]), text(r["status"])
	}
	out.Verdict = text(verification["verdict"])
	checks, _ := verification["checks"].([]any)
	out.Checks = len(checks)
	return nil, out
}

func verifyReceipt(data []byte) ([]string, object) {
	if len(data) > MaxReceiptBytes {
		return []string{fmt.Sprintf("receipt exceeds %d bytes", MaxReceiptBytes)}, nil
	}
	value, err := parseJSON(data)
	if err != nil {
		return []string{"not a JSON receipt: " + err.Error()}, nil
	}
	r, ok := value.(object)
	if !ok {
		return []string{"receipt must be an object"}, nil
	}
	if r["kind"] == computationKind {
		return verifyComputation(r), r
	}
	v2 := equalsInt(r["schema"], 2)
	if !(v2 || equalsInt(r["schema"], 1)) || r["kind"] != kind {
		return []string{"not a " + kind + " schema 1 or 2 record"}, nil
	}
	var missing []string
	for _, field := range required {
		if _, ok := r[field]; !ok {
			missing = append(missing, field)
		}
	}
	if len(missing) > 0 {
		return []string{"missing field(s): " + strings.Join(missing, ", ")}, nil
	}
	if problem := shapeError(r, v2); problem != "" {
		return []string{problem}, nil
	}
	checks := r["checks"].([]any)
	seen := make([]string, len(checks))
	for i, entry := range checks {
		seen[i] = entry.(object)["state"].(string)
	}
	var findings []string
	if r["receipt_id"] != digest(withoutKey(r, "receipt_id")) {
		findings = append(findings, "receipt_id does not match the receipt's contents: edited or mis-copied")
	}
	counts := r["counts"].(object)
	for _, state := range states {
		n := 0
		for _, s := range seen {
			if s == state {
				n++
			}
		}
		if !equalsInt(counts[state], n) {
			findings = append(findings, "counts disagree with the checks")
			break
		}
	}
	derived := verdictOf(seen)
	if r["verdict"] != derived {
		findings = append(findings, fmt.Sprintf("verdict %s is not what the checks give (%q)", show(r["verdict"]), derived))
	}
	policy := r["policy"].(object)
	if v2 {
		for position, entry := range checks {
			check := entry.(object)
			if check["evidence_digest"] != evidenceDigest(check, position, r["input_digest"], policy["digest"]) {
				findings = append(findings, fmt.Sprintf("check %d %s: evidence_digest does not match its evidence "+
					"(edited, moved, or copied from another receipt)", position, show(check["id"])))
			}
		}
	}
	if r["verdict"] == "PASS" && policy["digest"] == nil {
		findings = append(findings, "PASS without a pinned policy digest: nothing says which policy it was judged against")
	}
	if r["verdict"] == "PASS" && r["base_commit"] == nil {
		findings = append(findings, "PASS without a base commit: nothing identifies where the policy was pinned")
	}
	return findings, r
}
