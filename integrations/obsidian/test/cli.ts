// The verifier behind headron-verify's --json and --batch, so Core's differential can drive this port.

import * as fs from "node:fs/promises";
import { createInterface } from "node:readline";
import { buffer } from "node:stream/consumers";
import { verifyBundle } from "../src/verify/bundle";
import { folderReader } from "../src/verify/folder";
import { verifyReceipt } from "../src/verify/receipt";

type Answer = Record<string, unknown>;
const SCOPE = "integrity only; signatures are not checked";

async function receiptAnswer(data: Uint8Array): Promise<Answer> {
  const { findings, summary } = await verifyReceipt(data);
  const answer: Answer = { kind: "receipt", intact: summary !== null, findings, scope: SCOPE };
  if (!summary) return answer;
  return {
    ...answer,
    receipt_id: summary.id,
    ...(summary.verdict === null ? {} : { verdict: summary.verdict }),
    ...(summary.computation ? { status: summary.computation.status } : {}),
  };
}

async function bundleAnswer(path: string): Promise<Answer> {
  const answer: Answer = { kind: "ron", intact: false, scope: SCOPE };
  if (!(await fs.lstat(path)).isDirectory()) return { ...answer, findings: [`${path} is not a bundle directory`] };
  const { findings, summary } = await verifyBundle(folderReader(fs, path));
  if (!summary) return { ...answer, findings };
  const open = summary.obligations.filter((one) => one.open !== null);
  const unbound = summary.obligations.filter((one) => one.unbound !== null).map((one) => [one.id, one.unbound]);
  return {
    ...answer, intact: true, findings, tree: summary.tree, signed: summary.signed,
    standing: open.length > 0 ? "open" : "proven",
    proven: summary.obligations.length - open.length, total: summary.obligations.length,
    unbound: Object.fromEntries(unbound),
    ...(open[0] ? { next: open[0].id } : {}),
  };
}

async function check(path: string): Promise<Answer> {
  if (path === "-") return receiptAnswer(await buffer(process.stdin));
  const clean = path.replace(/(?<=.)(\/\.?)+$/, "");
  const link = await fs.lstat(clean);
  const target = await fs.stat(clean).catch(() => link);
  return clean.endsWith(".ron") || target.isDirectory() ? bundleAnswer(clean) : receiptAnswer(await fs.readFile(path));
}

const args = process.argv.slice(2);
if (args[0] === "--batch") {
  for await (const line of createInterface({ input: process.stdin })) {
    const { data, path } = JSON.parse(line) as { data?: string; path?: string };
    const answer = await (path ? check(path) : receiptAnswer(Buffer.from(data ?? "", "base64")))
      .catch((error: unknown): Answer => ({ error: String(error) }));
    console.log(JSON.stringify(answer));
  }
} else {
  const [path] = args.filter((arg) => arg !== "--json");
  if (path === undefined || args.length > 2) process.exit(2);
  try {
    const answer = await check(path);
    console.log(JSON.stringify(answer));
    process.exitCode = answer["intact"] !== true ? 1 : answer["next"] === undefined ? 0 : 3;
  } catch (error) {
    console.error("cannot read input:", error);
    process.exitCode = 2;
  }
}
