// Whether a `.ron` bundle is intact and what it proves, by the rules of scripts/ronbundle.py in HLIntel/Headron.

import { byCodePoint, Integer, isObject, parseJson, textOf, type Json, type JsonObject } from "./json";
import { digest, exactKeys, hasKeys, isHex, oneOf, pyStrip, sha256, show, verifyReceipt } from "./receipt";

const MANIFEST = "manifest.json";
const CONTRACT = "contract.json";
const SIGNATURE = "signatures/manifest.json.sig";
const KIND = "headron.ron";
const UNKNOWN_TREE = "unknown-tree";
const SEGMENT = /^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$/;
const OBLIGATION_STATES = ["pending", "not-run", "unknown", "proven"];

export interface Entry {
  name: string;
  kind: "file" | "folder" | "symlink" | "other";
}

/** A bundle's folder. Paths are relative to it, with "/" between segments and "" for the folder itself. */
export interface BundleReader {
  list(folder: string): Promise<Entry[]>;
  read(path: string): Promise<Uint8Array<ArrayBuffer>>;
}

export interface Obligation {
  id: string;
  statement: string;
  /** Why it is still open, or null when it is proven. */
  open: string | null;
  /** Why the evidence it names does not hold, or null. */
  unbound: string | null;
}

export interface BundleSummary {
  task: string;
  tree: string;
  /** A signature file is there. It is never checked here. */
  signed: boolean;
  obligations: Obligation[];
}

export type BundleAnswer = { findings: string[]; summary: null } | { findings: []; summary: BundleSummary };

function pathProblem(path: string): string | null {
  const parts = path.split("/");
  if (!parts.every((part) => SEGMENT.test(part))) return `${show(path)} is not a plain relative path`;
  const [folder, file = ""] = parts;
  if (path === CONTRACT) return null;
  if (parts.length === 2 && (folder === "evidence" || (folder === "receipts" && file.endsWith(".json")))) return null;
  return `${show(path)} is outside contract.json, receipts/<file>.json and evidence/<file>`;
}

async function walk(reader: BundleReader, folder: string, found: Set<string>, problems: string[]): Promise<void> {
  const entries = await reader.list(folder);
  for (const entry of entries.sort((a, b) => byCodePoint(a.name, b.name))) {
    const path = folder === "" ? entry.name : `${folder}/${entry.name}`;
    if (entry.kind === "file") found.add(path);
    else if (entry.kind === "folder") await walk(reader, path, found, problems);
    else if (entry.kind === "symlink") problems.push(`${path} is a symlink; a bundle holds only regular files`);
    else problems.push(`${path} is not a regular file`);
  }
}

function parseNamed(data: Uint8Array, name: string): { value: Json } | { problem: string } {
  try {
    return { value: parseJson(data) };
  } catch (error) {
    return { problem: `${name} is not JSON: ${error instanceof Error ? error.message : String(error)}` };
  }
}

async function manifestProblems(manifest: Json): Promise<string[]> {
  if (!isObject(manifest) || !exactKeys(manifest, ["schema", "kind", "task", "tree", "files", "bundle_id"])) {
    return [`${MANIFEST} must hold exactly bundle_id, files, kind, schema, task, tree`];
  }
  const schema = manifest.get("schema");
  // Only the integer 1 is the schema: 1.0 and true are not.
  if (!(schema instanceof Integer) || schema.digits !== "1" || manifest.get("kind") !== KIND) {
    return [`${MANIFEST} is not a ${KIND} schema 1 manifest`];
  }
  if (typeof manifest.get("task") !== "string" || typeof manifest.get("tree") !== "string") {
    return [`${MANIFEST} task and tree must be strings`];
  }
  const files = manifest.get("files");
  if (!isObject(files) || !hasKeys(files, [CONTRACT])) {
    return [`${MANIFEST} files must map paths to digests and name ${CONTRACT}`];
  }
  const paths = [...files.keys()].sort(byCodePoint);
  const problems = paths.map(pathProblem).filter((problem) => problem !== null);
  for (const path of paths) {
    if (!isHex(files.get(path), 64)) problems.push(`${path}: its digest is not a sha256`);
  }
  if (problems.length > 0) return problems;
  const body: JsonObject = new Map([...manifest].filter(([key]) => key !== "bundle_id"));
  return manifest.get("bundle_id") === (await digest(body))
    ? []
    : [`bundle_id does not recompute from ${MANIFEST}; it was edited after packing`];
}

function contractProblems(contract: Json, manifest: JsonObject): string[] {
  if (!isObject(contract) || !exactKeys(contract, ["task", "tree", "obligations"])) {
    return [`${CONTRACT} must hold exactly task, tree and obligations`];
  }
  if (contract.get("task") !== manifest.get("task") || contract.get("tree") !== manifest.get("tree")) {
    return [`${CONTRACT} names another task or tree than ${MANIFEST}`];
  }
  const rows = contract.get("obligations");
  if (!Array.isArray(rows) || rows.length === 0) return [`${CONTRACT} lists no obligations`];
  const problems: string[] = [];
  for (const row of rows) {
    if (!isObject(row) || !["id", "statement", "check", "state"].every((key) => isText(row.get(key)))) {
      problems.push(`${CONTRACT}: an obligation lacks one of id, statement, check, state`);
    } else if (!oneOf(row.get("state"), OBLIGATION_STATES)) {
      problems.push(`${CONTRACT}: ${show(row.get("id"))} has state ${show(row.get("state"))}, ` +
        `outside ${OBLIGATION_STATES.join(", ")}`);
    }
  }
  return problems;
}

function isText(value: Json | undefined): boolean {
  return typeof value === "string" && value !== "";
}

/** Answers for a bundle. It throws when something could not be read, which is not an answer about the bundle. */
export async function verifyBundle(reader: BundleReader): Promise<BundleAnswer> {
  const present = new Set<string>();
  const findings: string[] = [];
  const refused = (...more: string[]): BundleAnswer => ({ findings: [...findings, ...more], summary: null });
  await walk(reader, "", present, findings);
  if (!present.has(MANIFEST)) return refused(`${MANIFEST} is missing`);

  const parsed = parseNamed(await reader.read(MANIFEST), MANIFEST);
  if ("problem" in parsed) return refused(parsed.problem);
  findings.push(...(await manifestProblems(parsed.value)));
  if (findings.length > 0) return refused();
  const manifest = parsed.value as JsonObject;
  const files = manifest.get("files") as JsonObject;

  const paths = [...files.keys()].sort(byCodePoint);
  for (const path of [...present].sort(byCodePoint)) {
    if (!files.has(path) && path !== MANIFEST && path !== SIGNATURE) findings.push(`${path} is not in ${MANIFEST}`);
  }
  findings.push(...paths.filter((path) => !present.has(path)).map((path) => `${path} is listed but missing`));

  const answers = new Map<string, string>();
  let contractData = new Uint8Array();
  for (const path of paths.filter((one) => present.has(one))) {
    const data = await reader.read(path);
    if ((await sha256(data)) !== files.get(path)) {
      findings.push(`${path} does not match its digest; it was edited after packing`);
    } else if (path.startsWith("receipts/")) {
      const { findings: found, summary } = await verifyReceipt(data);
      findings.push(...found.map((finding) => `${path}: ${finding}`));
      const status = summary?.computation?.status;
      if (summary) answers.set(path, status === undefined ? String(summary.verdict) : status === "ok" ? "PASS" : status);
    } else if (path === CONTRACT) {
      contractData = data;
    }
  }
  if (findings.length > 0) return refused();

  const contract = parseNamed(contractData, CONTRACT);
  if ("problem" in contract) return refused(contract.problem);
  findings.push(...contractProblems(contract.value, manifest));
  if (findings.length > 0) return refused();
  const rows = (contract.value as JsonObject).get("obligations") as JsonObject[];
  const tree = textOf(manifest, "tree");
  return {
    findings: [],
    summary: {
      task: textOf(manifest, "task"),
      tree,
      signed: present.has(SIGNATURE),
      obligations: standing(rows, tree, files, answers),
    },
  };
}

/** PurePosixPath(ref).name: the last segment that is neither empty nor ".". */
function baseName(ref: string): string {
  return ref.replaceAll("\\", "/").split("/").filter((part) => part !== "" && part !== ".").pop() ?? "";
}

function evidenceProblem(row: JsonObject, files: JsonObject, answers: Map<string, string>): string | null {
  const named = row.get("evidence");
  const ref = pyStrip(typeof named === "string" ? named : "");
  const name = baseName(ref);
  const candidates = [`receipts/${name}`, `evidence/${name}`].filter((path) => files.has(path));
  const hits = candidates.includes(ref) ? [ref] : ref === CONTRACT ? [] : candidates;
  const [hit] = hits;
  if (ref === "" || hit === undefined) return `evidence ${show(ref)} is not in the bundle`;
  if (hits.length > 1) return `evidence ${show(ref)} is ambiguous: ${hits.join(", ")}`;
  if (!hit.startsWith("receipts/") || answers.get(hit) === "PASS") return null;
  return `${hit} answers ${show(answers.get(hit))}, not PASS`;
}

/** An obligation is proven only while its evidence holds and covers the bundle's own tree. */
function standing(rows: JsonObject[], tree: string, files: JsonObject, answers: Map<string, string>): Obligation[] {
  const covered = tree !== UNKNOWN_TREE && !tree.endsWith("+dirty");
  // As in the reference, a problem is held by id: rows that share an id share it.
  const unbound = new Map<string, string>();
  for (const row of rows.filter((one) => one.get("state") === "proven")) {
    const problem = evidenceProblem(row, files, answers);
    if (problem !== null) unbound.set(textOf(row, "id"), problem);
  }
  return rows.map((row) => {
    const id = textOf(row, "id");
    const state = textOf(row, "state");
    const problem = unbound.get(id) ?? null;
    let open: string | null = null;
    if (state !== "proven") open = `state is ${state}`;
    else if (problem !== null) open = problem;
    else if (!covered) open = "the packed tree is unknown or had uncommitted changes, so nothing covers it";
    else if (row.get("tree") !== tree) open = "its evidence covers another tree";
    return { id, statement: textOf(row, "statement"), open, unbound: problem };
  });
}
