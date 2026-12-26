// Whether a Headron receipt is intact, by the rules of the reference verifier (scripts/receipt.py in HLIntel/Headron).
// It proves integrity, never who wrote the bytes.

import { canonical, Integer, isObject, parseJson, type Json, type JsonObject } from "./json";

export const MAX_RECEIPT_BYTES = 4 * 1024 * 1024;

const KIND = "headron.receipt";
const COMPUTATION_KIND = "headron.computation_receipt";
const DESIGN_KIND = "headronist.receipt";
const STATES = ["PASS", "FAIL", "NOT RUN", "SKIP"];
const COMPUTATION_STATUSES = ["ok", "unknown", "refused", "error"];
const REQUIRED = ["receipt_id", "base_commit", "policy", "input_digest", "checks", "counts", "verdict"];
const OPTIONAL = ["repo", "branch", "head_commit", "files_touched", "diff_summary", "failure_ids"];
const ALLOWED = [...REQUIRED, "schema", "kind", ...OPTIONAL];
const CHECK_KEYS = ["id", "name", "state", "why", "duration_ms"];
const CHECK_KEYS_V2 = [...CHECK_KEYS, "evidence_digest"];
const FILE_TOUCHED_KEYS = ["path", "change_class", "lines_added", "lines_removed"];
const DESIGN_REQUIRED = ["receipt_id", "input_digest", "policy_digest", "checks", "counts", "verdict"];
const COMPUTATION_REQUIRED = [
  "schema", "kind", "receipt_id", "program", "version", "status", "input_digest", "output_digest", "verification",
  "evidence_refs",
];

export async function sha256(data: Uint8Array<ArrayBuffer>): Promise<string> {
  const sum = new Uint8Array(await crypto.subtle.digest("SHA-256", data));
  return Array.from(sum, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

export function digest(value: Json): Promise<string> {
  return sha256(new TextEncoder().encode(canonical(value)));
}

export function isHex(value: Json | undefined, length: number): boolean {
  return typeof value === "string" && value.length === length && /^[0-9a-f]*$/.test(value);
}

function isCommit(value: Json | undefined): boolean {
  return isHex(value, 40) || isHex(value, 64);
}

export function oneOf(value: Json | undefined, set: string[]): value is string {
  return typeof value === "string" && set.includes(value);
}

function onlyKeys(map: JsonObject, set: string[]): boolean {
  return [...map.keys()].every((key) => set.includes(key));
}

export function hasKeys(map: JsonObject, keys: string[]): boolean {
  return keys.every((key) => map.has(key));
}

export function exactKeys(map: JsonObject, keys: string[]): boolean {
  return map.size === keys.length && hasKeys(map, keys);
}

/** Python's ==, where 1.0 equals 1. */
function equalsInt(value: Json | undefined, n: number): boolean {
  return value instanceof Integer ? value.digits === String(n) : value === n;
}

function isNonNegativeInteger(value: Json | undefined): boolean {
  return value instanceof Integer && !value.digits.startsWith("-");
}

/** Python's str.strip, which counts U+001C to U+001F and U+0085 as space, and not U+FEFF. */
export function pyStrip(text: string): string {
  const space = "[\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]";
  const start = new RegExp(`^${space}+`).exec(text)?.[0].length ?? 0;
  let end = text.length;
  const one = new RegExp(space);
  while (end > start && one.test(text.charAt(end - 1))) end--;
  return text.slice(start, end);
}

/** A value as it is written inside a finding. */
export function show(value: Json | undefined): string {
  const text = canonical(value ?? null);
  return text.length > 200 ? `${text.slice(0, 200)}...` : text;
}

function isStrings(value: Json | undefined): boolean {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

function isFileTouched(entry: Json): boolean {
  if (!isObject(entry) || !onlyKeys(entry, FILE_TOUCHED_KEYS)) return false;
  const path = entry.get("path");
  if (typeof path !== "string" || path === "") return false;
  if (entry.has("change_class") && typeof entry.get("change_class") !== "string") return false;
  return ["lines_added", "lines_removed"].every((key) => !entry.has(key) || isNonNegativeInteger(entry.get(key)));
}

function optionalFieldsError(receipt: JsonObject): string | null {
  const head = receipt.get("head_commit") ?? null;
  if (head !== null && !isCommit(head)) return "head_commit is not a commit hash or null";
  for (const field of ["repo", "branch"]) {
    const value = receipt.get(field) ?? null;
    if (value !== null && typeof value !== "string") return `${field} is not a string or null`;
  }
  if (receipt.has("diff_summary") && typeof receipt.get("diff_summary") !== "string") {
    return "diff_summary is not a string";
  }
  if (receipt.has("failure_ids") && !isStrings(receipt.get("failure_ids"))) {
    return "failure_ids is not an array of strings";
  }
  if (receipt.has("files_touched")) {
    const files = receipt.get("files_touched");
    if (!Array.isArray(files)) return "files_touched is not an array";
    if (!files.every(isFileTouched)) return "files_touched item is invalid";
  }
  return null;
}

function checkError(check: Json, keys: string[]): string | null {
  if (!isObject(check) || !hasKeys(check, ["id", "state"]) || !onlyKeys(check, keys)) {
    return "check fields are invalid";
  }
  const id = check.get("id");
  if (typeof id !== "string" || id === "" || !oneOf(check.get("state"), STATES)) {
    return "check id or state is invalid";
  }
  if (check.has("why") && typeof check.get("why") !== "string") return "check why is not a string";
  if (check.has("name") && typeof check.get("name") !== "string") return "check name is not a string";
  if (check.has("duration_ms") && !isNonNegativeInteger(check.get("duration_ms"))) {
    return "check duration_ms must be a nonnegative integer";
  }
  return null;
}

function isCount(value: Json): boolean {
  return isNonNegativeInteger(value) || (typeof value === "number" && value >= 0 && Number.isInteger(value));
}

/** Schema 1 or 2, once kind, schema and the required fields are settled. */
function shapeError(receipt: JsonObject, v2: boolean): string | null {
  if (!onlyKeys(receipt, ALLOWED)) return `receipt fields do not match schema ${show(receipt.get("schema"))}`;
  if (!isHex(receipt.get("receipt_id"), 64) || !isHex(receipt.get("input_digest"), 64)) {
    return "receipt_id or input_digest is not a sha256 digest";
  }
  const base = receipt.get("base_commit");
  if (base !== null && !isCommit(base)) return "base_commit is not a commit hash or null";
  const problem = optionalFieldsError(receipt);
  if (problem !== null) return problem;
  const policy = receipt.get("policy");
  if (!isObject(policy) || !exactKeys(policy, ["source", "digest"]) || policy.get("source") !== "base") {
    return "policy fields or source are invalid";
  }
  if (policy.get("digest") !== null && !isHex(policy.get("digest"), 64)) {
    return "policy digest is not a sha256 digest or null";
  }
  const checks = receipt.get("checks");
  if (!Array.isArray(checks)) return "checks is not an array";
  for (const check of checks) {
    const wrong = checkError(check, v2 ? CHECK_KEYS_V2 : CHECK_KEYS);
    if (wrong !== null) return wrong;
    if (v2 && isObject(check) && !isHex(check.get("evidence_digest"), 64)) {
      return `check ${show(check.get("id"))} has no evidence_digest: schema 2 binds every check to its evidence`;
    }
  }
  const counts = receipt.get("counts");
  if (!isObject(counts) || !exactKeys(counts, STATES)) return "counts fields are invalid";
  if (![...counts.values()].every(isCount)) return "counts must be nonnegative integers";
  return oneOf(receipt.get("verdict"), STATES) ? null : "verdict is invalid";
}

function statesOf(checks: Json[]): string[] {
  return checks.map((check) => {
    const state = isObject(check) ? check.get("state") : undefined;
    return typeof state === "string" ? state : "";
  });
}

function verdictOf(seen: string[]): string {
  if (seen.includes("FAIL")) return "FAIL";
  return seen.includes("NOT RUN") || seen.includes("SKIP") || !seen.includes("PASS") ? "NOT RUN" : "PASS";
}

function without(map: JsonObject, ...gone: string[]): JsonObject {
  return new Map([...map].filter(([key]) => !gone.includes(key)));
}

function evidenceDigest(check: JsonObject, position: number, input: Json, policy: Json): Promise<string> {
  return digest(new Map<string, Json>([
    ["position", new Integer(String(position))],
    ["input_digest", input],
    ["policy_digest", policy],
    ["check", without(check, "duration_ms", "evidence_digest")],
  ]));
}

function computationShapeError(receipt: JsonObject): string | null {
  const schema = receipt.get("schema");
  if (equalsInt(schema, 2)) {
    if (!exactKeys(receipt, [...COMPUTATION_REQUIRED, "provenance"])) {
      return "computation receipt fields do not match schema 2";
    }
    if (!oneOf(receipt.get("provenance"), ["fresh", "reused"])) {
      return "computation receipt provenance is invalid: it must say fresh or reused";
    }
  } else if (!equalsInt(schema, 1)) {
    return "computation receipt schema or kind is invalid";
  } else if (!exactKeys(receipt, COMPUTATION_REQUIRED)) {
    return "computation receipt fields do not match schema 1";
  }
  if (!isHex(receipt.get("receipt_id"), 64) || !isHex(receipt.get("input_digest"), 64)) {
    return "receipt_id or input_digest is not a sha256 digest";
  }
  const output = receipt.get("output_digest");
  if (output !== null && !isHex(output, 64)) return "output_digest must be a sha256 digest or null";
  for (const field of ["program", "version"]) {
    const value = receipt.get(field);
    if (typeof value !== "string" || pyStrip(value) === "") return `${field} is not a non-empty string`;
  }
  if (!oneOf(receipt.get("status"), COMPUTATION_STATUSES)) {
    return `status is outside ${COMPUTATION_STATUSES.join(", ")}`;
  }
  if (receipt.get("status") === "ok" && output === null) return "status is ok but output_digest is null";
  if (!isObject(receipt.get("verification"))) return "verification must be an object";
  return isStrings(receipt.get("evidence_refs")) ? null : "evidence_refs must be a list of strings";
}

function computationVerdictFindings(receipt: JsonObject, verification: JsonObject): string[] {
  if (!exactKeys(verification, ["verdict", "checks"])) {
    return ["verification fields are invalid: schema 2 carries verdict and checks"];
  }
  const checks = verification.get("checks");
  if (!Array.isArray(checks) || checks.length === 0) return ["verification checks is not a non-empty array"];
  for (const check of checks) {
    const problem = checkError(check, CHECK_KEYS);
    if (problem !== null) return [problem];
  }
  const derived = verdictOf(statesOf(checks));
  const findings: string[] = [];
  if (verification.get("verdict") !== derived) {
    findings.push(
      `verification verdict ${show(verification.get("verdict"))} is not what the checks give ("${derived}")`);
  }
  if ((receipt.get("status") === "ok") !== (derived === "PASS")) {
    findings.push(`status ${show(receipt.get("status"))} contradicts the checks' verdict "${derived}"`);
  }
  return findings;
}

async function computationFindings(receipt: JsonObject): Promise<string[]> {
  const problem = computationShapeError(receipt);
  if (problem !== null) return [problem];
  const findings: string[] = [];
  if (receipt.get("receipt_id") !== (await digest(without(receipt, "receipt_id")))) {
    findings.push("receipt_id does not match the computation's contents: edited or mis-copied");
  }
  const verification = receipt.get("verification");
  if (equalsInt(receipt.get("schema"), 2) && isObject(verification)) {
    findings.push(...computationVerdictFindings(receipt, verification));
  }
  return findings;
}

/** A design receipt, by the design module's own rules (integrations/headronist/headronist/receipt.py). */
async function designFindings(receipt: JsonObject): Promise<string[]> {
  const findings = ["schema", "kind", ...DESIGN_REQUIRED].filter((field) => !receipt.has(field))
    .map((field) => `missing required field: ${field}`);
  const schema = receipt.get("schema");
  const id = receipt.get("receipt_id");
  const input = receipt.has("input_digest") ? (receipt.get("input_digest") ?? null) : "";
  const policy = receipt.get("policy_digest") ?? null;
  if (!(schema instanceof Integer && schema.digits === "1")) findings.push("unsupported receipt schema");
  if (!isHex(id, 64)) findings.push("invalid receipt_id");
  if (!isHex(input, 64)) findings.push("invalid input_digest");
  if (policy !== null && !isHex(policy, 64)) findings.push("invalid policy_digest");
  const listed = receipt.get("checks");
  const checks = Array.isArray(listed) ? listed : [];
  if (checks.length === 0) findings.push("checks must be a non-empty list");
  const seen: string[] = [];
  for (const [position, check] of checks.entries()) {
    const state = isObject(check) ? check.get("state") : undefined;
    const name = isObject(check) ? check.get("id") : undefined;
    if (!isObject(check) || typeof name !== "string" || name === "" || !oneOf(state, STATES)) {
      findings.push(`checks[${position}] malformed`);
      continue;
    }
    seen.push(state);
    if (check.get("evidence_digest") !== (await evidenceDigest(check, position, input, policy))) {
      findings.push(`checks[${position}] evidence_digest mismatch`);
    }
  }
  const counts = receipt.get("counts");
  const counted = (state: string): boolean => {
    const value = isObject(counts) ? counts.get(state) : undefined;
    return value instanceof Integer && equalsInt(value, seen.filter((one) => one === state).length);
  };
  if (!isObject(counts) || !exactKeys(counts, STATES) || !STATES.every(counted)) findings.push("counts mismatch");
  const derived = verdictOf(seen);
  if (receipt.get("verdict") !== (derived === "PASS" && policy === null ? "NOT RUN" : derived)) {
    findings.push("verdict mismatch");
  }
  if (typeof id === "string" && id !== (await digest(without(receipt, "receipt_id")))) {
    findings.push("receipt_id mismatch");
  }
  return findings;
}

async function checkedFindings(receipt: JsonObject, v2: boolean): Promise<string[]> {
  const checks = receipt.get("checks") as JsonObject[];
  const counts = receipt.get("counts") as JsonObject;
  const policy = receipt.get("policy") as JsonObject;
  const verdict = receipt.get("verdict");
  const pinned = policy.get("digest") ?? null;
  const seen = statesOf(checks);
  const findings: string[] = [];
  if (receipt.get("receipt_id") !== (await digest(without(receipt, "receipt_id")))) {
    findings.push("receipt_id does not match the receipt's contents: edited or mis-copied");
  }
  if (!STATES.every((state) => equalsInt(counts.get(state), seen.filter((one) => one === state).length))) {
    findings.push("counts disagree with the checks");
  }
  const derived = verdictOf(seen);
  if (verdict !== derived) findings.push(`verdict ${show(verdict)} is not what the checks give ("${derived}")`);
  for (const [position, check] of v2 ? checks.entries() : []) {
    const expected = await evidenceDigest(check, position, receipt.get("input_digest") ?? null, pinned);
    if (check.get("evidence_digest") !== expected) {
      findings.push(`check ${position} ${show(check.get("id"))}: evidence_digest does not match its evidence ` +
        "(edited, moved, or copied from another receipt)");
    }
  }
  if (verdict === "PASS" && pinned === null) {
    findings.push("PASS without a pinned policy digest: nothing says which policy it was judged against");
  }
  if (verdict === "PASS" && receipt.get("base_commit") === null) {
    findings.push("PASS without a base commit: nothing identifies where the policy was pinned");
  }
  return findings;
}

/** What an intact receipt says about itself. A computation receipt has a program, and may have no verdict. */
export interface ReceiptSummary {
  id: string;
  verdict: string | null;
  checks: number;
  design: boolean;
  computation: { program: string; version: string; status: string } | null;
}

export type ReceiptAnswer =
  | { findings: string[]; summary: null }
  | { findings: []; summary: ReceiptSummary };

export async function verifyReceipt(data: Uint8Array): Promise<ReceiptAnswer> {
  const refused = (...findings: string[]): ReceiptAnswer => ({ findings, summary: null });
  if (data.length > MAX_RECEIPT_BYTES) return refused(`receipt exceeds ${MAX_RECEIPT_BYTES} bytes`);
  let receipt: Json;
  try {
    receipt = parseJson(data);
  } catch (error) {
    return refused(`not a JSON receipt: ${error instanceof Error ? error.message : String(error)}`);
  }
  if (!isObject(receipt)) return refused("receipt must be an object");
  const kind = receipt.get("kind");
  if (kind === COMPUTATION_KIND || kind === DESIGN_KIND) {
    const findings = await (kind === DESIGN_KIND ? designFindings : computationFindings)(receipt);
    return findings.length > 0 ? refused(...findings) : { findings: [], summary: summaryOf(receipt) };
  }
  const v2 = equalsInt(receipt.get("schema"), 2);
  if (!(v2 || equalsInt(receipt.get("schema"), 1)) || receipt.get("kind") !== KIND) {
    return refused(`not a ${KIND} schema 1 or 2 record`);
  }
  const held = receipt;
  const missing = REQUIRED.filter((field) => !held.has(field));
  if (missing.length > 0) return refused(`missing field(s): ${missing.join(", ")}`);
  const problem = shapeError(receipt, v2);
  if (problem !== null) return refused(problem);
  const findings = await checkedFindings(receipt, v2);
  return findings.length > 0 ? refused(...findings) : { findings: [], summary: summaryOf(receipt) };
}

function summaryOf(receipt: JsonObject): ReceiptSummary {
  const text = (value: Json | undefined): string => (typeof value === "string" ? value : "");
  const verification = receipt.get("verification");
  const isComputation = receipt.get("kind") === COMPUTATION_KIND;
  const judged = isComputation && isObject(verification) ? verification : receipt;
  const checks = judged.get("checks");
  return {
    id: text(receipt.get("receipt_id")),
    verdict: text(judged.get("verdict")) || null,
    checks: Array.isArray(checks) ? checks.length : 0,
    design: receipt.get("kind") === DESIGN_KIND,
    computation: isComputation
      ? { program: text(receipt.get("program")), version: text(receipt.get("version")), status: text(receipt.get("status")) }
      : null,
  };
}
