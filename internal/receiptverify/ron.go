// `.ron` bundles: the rules of scripts/ronbundle.py's verify, evidence_problems and standing.

package receiptverify

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
)

const (
	manifestName  = "manifest.json"
	contractName  = "contract.json"
	signatureName = "signatures/manifest.json.sig"
	ronKind       = "headron.ron"
	unknownTree   = "unknown-tree"
)

var (
	segment          = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$`)
	obligationStates = []string{"pending", "not-run", "unknown", "proven"}
)

// Bundle is the answer for one `.ron` directory. Standing is set only when there are no findings.
type Bundle struct {
	Findings []string
	Signed   bool // a signature file is there; it is never checked here
	Tree     string
	Proven   int
	Total    int
	Open     string            // the first open obligation, "" when every one is proven
	Unbound  map[string]string // obligation id to why its evidence does not hold
}

// Standing is "proven", "open", or "" for a bundle that is not intact.
func (b Bundle) Standing() string {
	switch {
	case len(b.Findings) > 0:
		return ""
	case b.Open != "":
		return "open"
	}
	return "proven"
}

func pathProblem(rel string) string {
	parts := strings.Split(rel, "/")
	for _, part := range parts {
		if !segment.MatchString(part) {
			return fmt.Sprintf("%s is not a plain relative path", show(rel))
		}
	}
	if rel == contractName || (len(parts) == 2 && parts[0] == "evidence") ||
		(len(parts) == 2 && parts[0] == "receipts" && strings.HasSuffix(parts[1], ".json")) {
		return ""
	}
	return fmt.Sprintf("%s is outside contract.json, receipts/<file>.json and evidence/<file>", show(rel))
}

// walk lists every regular file under root by its slash path, and reports each entry that is not one. As in the
// reference, a subdirectory that cannot be read contributes nothing.
func walk(root, prefix string, found map[string]bool, problems *[]string) {
	entries, err := os.ReadDir(filepath.Join(root, prefix))
	if err != nil {
		return
	}
	for _, entry := range entries {
		rel := prefix + entry.Name()
		switch mode := entry.Type(); {
		case mode&os.ModeSymlink != 0:
			*problems = append(*problems, rel+" is a symlink; a bundle holds only regular files")
		case mode.IsDir():
			walk(root, rel+"/", found, problems)
		case mode.IsRegular():
			found[rel] = true
		default:
			*problems = append(*problems, rel+" is not a regular file")
		}
	}
}

func parseNamed(data []byte, what string) (any, []string) {
	value, err := parseJSON(data)
	if err != nil {
		return nil, []string{fmt.Sprintf("%s is not JSON: %v", what, err)}
	}
	return value, nil
}

func manifestProblems(value any) []string {
	manifest, ok := value.(object)
	if !ok || !exactKeys(manifest, "schema", "kind", "task", "tree", "files", "bundle_id") {
		return []string{manifestName + " must hold exactly bundle_id, files, kind, schema, task, tree"}
	}
	// Only the integer 1 is the schema: 1.0 and true are not.
	if manifest["schema"] != integer("1") || manifest["kind"] != ronKind {
		return []string{manifestName + " is not a " + ronKind + " schema 1 manifest"}
	}
	if !isString(manifest["task"]) || !isString(manifest["tree"]) {
		return []string{manifestName + " task and tree must be strings"}
	}
	files, ok := manifest["files"].(object)
	if !ok || !hasKeys(files, []string{contractName}) {
		return []string{manifestName + " files must map paths to digests and name " + contractName}
	}
	var found []string
	for _, rel := range sortedKeys(files) {
		if problem := pathProblem(rel); problem != "" {
			found = append(found, problem)
		}
	}
	for _, rel := range sortedKeys(files) {
		if !isHex(files[rel], 64) {
			found = append(found, rel+": its digest is not a sha256")
		}
	}
	if len(found) > 0 {
		return found
	}
	if manifest["bundle_id"] != digest(withoutKey(manifest, "bundle_id")) {
		return []string{"bundle_id does not recompute from " + manifestName + "; it was edited after packing"}
	}
	return nil
}

func contractProblems(value any, manifest object) []string {
	contract, ok := value.(object)
	if !ok || !exactKeys(contract, "task", "tree", "obligations") {
		return []string{contractName + " must hold exactly task, tree and obligations"}
	}
	// The manifest's two are strings by now, so a value of another type differs.
	for _, field := range []string{"task", "tree"} {
		if s, ok := contract[field].(string); !ok || s != manifest[field] {
			return []string{contractName + " names another task or tree than " + manifestName}
		}
	}
	rows, ok := contract["obligations"].([]any)
	if !ok || len(rows) == 0 {
		return []string{contractName + " lists no obligations"}
	}
	var found []string
	fields := []string{"id", "statement", "check", "state"}
	for _, entry := range rows {
		row, ok := entry.(object)
		if !ok || slices.ContainsFunc(fields, func(f string) bool { s, ok := row[f].(string); return !ok || s == "" }) {
			found = append(found, contractName+": an obligation lacks one of id, statement, check, state")
		} else if !oneOf(row["state"], obligationStates) {
			found = append(found, fmt.Sprintf("%s: %s has state %s, outside %s", contractName, show(row["id"]),
				show(row["state"]), strings.Join(obligationStates, ", ")))
		}
	}
	return found
}

// readListed hashes a whole file and keeps its first `keep` bytes, so a large evidence file is not held in memory.
func readListed(path string, keep int) (sum string, head []byte, err error) {
	file, err := os.Open(path)
	if err != nil {
		return "", nil, err
	}
	defer file.Close()
	hash := sha256.New()
	stream := io.TeeReader(file, hash)
	var kept bytes.Buffer
	if _, err = io.Copy(&kept, io.LimitReader(stream, int64(keep))); err != nil {
		return "", nil, err
	}
	if _, err = io.Copy(io.Discard, stream); err != nil {
		return "", nil, err
	}
	return hex.EncodeToString(hash.Sum(nil)), kept.Bytes(), nil
}

// VerifyBundle answers for the directory at path. The error is for input that could not be read at all.
func VerifyBundle(path string) (Bundle, error) {
	refused := func(findings ...string) (Bundle, error) { return Bundle{Findings: findings}, nil }
	info, err := os.Lstat(path)
	if err != nil {
		return Bundle{}, err
	}
	if !info.IsDir() { // a symlink is not one, whatever it points at
		return refused(path + " is not a bundle directory")
	}
	if _, err := os.ReadDir(path); err != nil {
		return Bundle{}, err
	}
	present, findings := map[string]bool{}, []string{}
	walk(path, "", present, &findings)
	at := func(rel string) string { return filepath.Join(path, filepath.FromSlash(rel)) }
	if !present[manifestName] {
		return refused(append(findings, manifestName+" is missing")...)
	}
	data, err := os.ReadFile(at(manifestName))
	if err != nil {
		return Bundle{}, err
	}
	value, problems := parseNamed(data, manifestName)
	if problems == nil {
		problems = manifestProblems(value)
	}
	if findings = append(findings, problems...); len(findings) > 0 {
		return refused(findings...)
	}
	manifest := value.(object)
	files := manifest["files"].(object)
	for _, rel := range sortedKeys(present) {
		if _, listed := files[rel]; !listed && rel != manifestName && rel != signatureName {
			findings = append(findings, rel+" is not in "+manifestName)
		}
	}
	for _, rel := range sortedKeys(files) {
		if !present[rel] {
			findings = append(findings, rel+" is listed but missing")
		}
	}
	verdicts := map[string]any{} // what each intact receipt answers
	for _, rel := range sortedKeys(files) {
		if !present[rel] {
			continue
		}
		isReceipt := strings.HasPrefix(rel, "receipts/")
		keep := 0
		if isReceipt {
			keep = MaxReceiptBytes + 1
		}
		sum, head, err := readListed(at(rel), keep)
		if err != nil {
			return Bundle{}, err
		}
		if sum != files[rel] {
			findings = append(findings, rel+" does not match its digest; it was edited after packing")
		} else if isReceipt {
			found, held := verifyReceipt(head)
			for _, finding := range found {
				findings = append(findings, rel+": "+finding)
			}
			if len(found) == 0 {
				verdicts[rel] = answerOf(held)
			}
		}
	}
	if len(findings) > 0 {
		return refused(findings...)
	}
	if data, err = os.ReadFile(at(contractName)); err != nil {
		return Bundle{}, err
	}
	value, problems = parseNamed(data, contractName)
	if problems == nil {
		problems = contractProblems(value, manifest)
	}
	if len(problems) > 0 {
		return refused(problems...)
	}
	out := standing(value.(object), files, verdicts)
	out.Signed = present[signatureName]
	return out, nil
}

// answerOf is a receipt's verdict, or for a computation receipt its status with "ok" read as PASS.
func answerOf(r object) any {
	if verdict, ok := r["verdict"]; ok {
		return verdict
	}
	if r["status"] == "ok" {
		return "PASS"
	}
	return r["status"]
}

// baseName is PurePosixPath(ref).name: the last segment that is neither empty nor ".".
func baseName(ref string) string {
	parts := strings.Split(ref, "/")
	for i := len(parts) - 1; i >= 0; i-- {
		if parts[i] != "" && parts[i] != "." {
			return parts[i]
		}
	}
	return ""
}

func unboundEvidence(rows []any, files object, verdicts map[string]any) map[string]string {
	found := map[string]string{}
	for _, entry := range rows {
		row := entry.(object)
		if row["state"] != "proven" {
			continue
		}
		id := row["id"].(string)
		heldBy, _ := row["evidence"].(string)
		ref := pyStrip(heldBy)
		name := baseName(strings.ReplaceAll(ref, `\`, "/"))
		var candidates []string
		for _, rel := range []string{"receipts/" + name, "evidence/" + name} {
			if _, ok := files[rel]; ok {
				candidates = append(candidates, rel)
			}
		}
		var hits []string
		if slices.Contains(candidates, ref) {
			hits = []string{ref}
		} else if ref != contractName {
			hits = candidates
		}
		switch {
		case ref == "" || len(hits) == 0:
			found[id] = fmt.Sprintf("evidence %s is not in the bundle", show(ref))
		case len(hits) > 1:
			found[id] = fmt.Sprintf("evidence %s is ambiguous: %s", show(ref), strings.Join(hits, ", "))
		case strings.HasPrefix(hits[0], "receipts/"):
			if said := verdicts[hits[0]]; said != "PASS" {
				found[id] = fmt.Sprintf("%s answers %s, not PASS", hits[0], show(said))
			}
		}
	}
	return found
}

// standing counts a row as proven only while its evidence covers the bundle's tree.
func standing(contract, files object, verdicts map[string]any) Bundle {
	rows := contract["obligations"].([]any)
	now := contract["tree"].(string)
	out := Bundle{Tree: now, Total: len(rows), Unbound: unboundEvidence(rows, files, verdicts)}
	covered := now != unknownTree && !strings.HasSuffix(now, "+dirty")
	for _, entry := range rows {
		row := entry.(object)
		id := row["id"].(string)
		_, unbound := out.Unbound[id]
		if row["state"] == "proven" && covered && row["tree"] == now && !unbound {
			out.Proven++
		} else if out.Open == "" {
			out.Open = id
		}
	}
	return out
}
