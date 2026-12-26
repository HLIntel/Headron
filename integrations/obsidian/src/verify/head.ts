// Whether a `.head`, an opened Headron task, is intact, by the stored vectors in test/vectors/heads.json.

import { isObject, parseJson, textOf, type Json, type JsonObject } from "./json";
import { digest, exactKeys, hasKeys, isHex, MAX_RECEIPT_BYTES } from "./receipt";

const SCHEMA = "headron-head/1";
const KEYS = ["schema", "task", "tree", "contract", "owes", "context", "lessons", "mind", "head_id"];
const OPTIONAL = ["policy", "graph"]; // a .head from before they were recorded has neither
const GRAPH_KEYS = ["schema", "contract", "steps", "open", "digest", "refusals"];
const GRAPH_OPTIONAL = ["domains"]; // a plan from before a program could name one has none
const EDITED = "head_id does not match the contents: edited or mis-copied";

export interface HeadSummary {
  id: string;
  task: string;
  objective: string;
  /** The commit the task started from. */
  start: string;
  gates: string[];
  checks: string[];
  /** The change invariants it must keep. */
  keeps: string[];
  /** The files to read first. */
  reads: string[];
}

export type HeadAnswer = { findings: string[]; summary: null } | { findings: []; summary: HeadSummary };

function strings(value: Json | undefined): string[] | null {
  return Array.isArray(value) && value.every((one) => typeof one === "string") ? value : null;
}

function field(value: Json | undefined, key: string): Json | undefined {
  return isObject(value) ? value.get(key) : undefined;
}

/** The compiled plan's shape: its digest is null, with refusals, while the file it is for does not exist. */
function isPlan(graph: Json | undefined): boolean {
  if (!isObject(graph) || !exactKeys(graph, [...GRAPH_KEYS, ...GRAPH_OPTIONAL.filter((key) => graph.has(key))]) || graph.get("schema") !== "headron.plan/1") return false;
  const named = isHex(graph.get("contract"), 64) && (graph.get("digest") === null || isHex(graph.get("digest"), 64));
  return named && Array.isArray(graph.get("steps")) && Array.isArray(graph.get("refusals")) && strings(graph.get("open")) !== null;
}

function summarize(head: JsonObject): HeadSummary | null {
  const [contract, context] = [head.get("contract"), head.get("context")];
  const [gates, checks] = [strings(field(head.get("owes"), "gates")), strings(field(head.get("owes"), "checks"))];
  const owed = field(head.get("owes"), "invariants");
  const keeps = owed === undefined ? [] : strings(owed);
  const reads = Array.isArray(context) ? strings(context.map((row) => field(row, "path") ?? null)) : null;
  if (!isObject(contract) || !hasKeys(contract, ["task_id"]) || !gates || !checks || !keeps || !reads) return null;
  if (typeof head.get("task") !== "string" || typeof head.get("tree") !== "string") return null;
  const said = (key: string): string => (typeof contract.get(key) === "string" ? textOf(contract, key) : "");
  return {
    id: textOf(head, "head_id"), task: textOf(head, "task"), gates, checks, keeps, reads,
    objective: said("objective"), start: said("base_commit"),
  };
}

export async function verifyHead(data: Uint8Array): Promise<HeadAnswer> {
  const refused = (finding: string): HeadAnswer => ({ findings: [finding], summary: null });
  if (data.length > MAX_RECEIPT_BYTES) return refused(`the file exceeds ${MAX_RECEIPT_BYTES} bytes`);
  let head: Json;
  try {
    head = parseJson(data);
  } catch (error) {
    return refused(`not JSON: ${error instanceof Error ? error.message : String(error)}`);
  }
  if (!isObject(head) || !exactKeys(head, [...KEYS, ...OPTIONAL.filter((key) => head.has(key))]) || head.get("schema") !== SCHEMA || !isHex(head.get("head_id"), 64)) {
    return refused(`not a ${SCHEMA} record`);
  }
  if (head.has("policy") && !isHex(head.get("policy"), 64)) return refused(`not a ${SCHEMA} record: policy is no digest`);
  if (head.has("graph") && !isPlan(head.get("graph"))) return refused(`not a ${SCHEMA} record: graph is no plan`);
  const summary = summarize(head);
  if (summary === null) return refused(`not a ${SCHEMA} record: a field has the wrong shape`);
  const body: JsonObject = new Map([...head].filter(([key]) => key !== "head_id"));
  return summary.id === (await digest(body)) ? { findings: [], summary } : refused(EDITED);
}
