import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import * as fs from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { plain } from "../src/ui/text";
import { verifyBundle, type BundleReader, type Entry } from "../src/verify/bundle";
import { folderReader } from "../src/verify/folder";
import { verifyHead } from "../src/verify/head";
import { verifyReceipt } from "../src/verify/receipt";

interface ReceiptCase { name: string; expect: string; data: string }
interface BundleCase { name: string; expect: string; standing: string; marks: string[]; files: Record<string, string> }

/** Written by Core's scripts/obsidian_conformance_test.py --write, with file contents in base64. A new digest here means the format moved. */
const PINS = {
  receipts: "d0acad6dc976e472",
  bundles: "2e43f5031d086aab",
  heads: "6ab9253164f49087",
  designs: "fba962853588df7d",
};

async function vectors<T>(name: keyof typeof PINS): Promise<T[]> {
  const data = await fs.readFile(`test/vectors/${name}.json`);
  assert.equal(createHash("sha256").update(data).digest("hex").slice(0, 16), PINS[name], `${name}.json changed`);
  return JSON.parse(data.toString()) as T[];
}

function memoryReader(files: Record<string, string>): BundleReader {
  return {
    list: async (folder) => {
      const prefix = folder === "" ? "" : `${folder}/`;
      const found = new Map<string, Entry>();
      for (const path of Object.keys(files).filter((one) => one.startsWith(prefix))) {
        const [name = "", ...rest] = path.slice(prefix.length).split("/");
        found.set(name, { name, kind: rest.length > 0 ? "folder" : "file" });
      }
      return [...found.values()];
    },
    read: async (path) => new Uint8Array(Buffer.from(files[path] ?? "", "base64")),
  };
}

async function goodCase(): Promise<BundleCase> {
  const found = (await vectors<BundleCase>("bundles")).find((one) => one.expect === "intact" && one.standing === "proven");
  assert.ok(found);
  return found;
}

async function onDisk(files: Record<string, string>, use: (root: string) => Promise<void>): Promise<void> {
  const root = await fs.mkdtemp(join(tmpdir(), "headron-"));
  try {
    for (const [path, data] of Object.entries(files)) {
      await fs.mkdir(dirname(join(root, path)), { recursive: true });
      await fs.writeFile(join(root, path), Buffer.from(data, "base64"));
    }
    await use(root);
  } finally {
    await fs.rm(root, { recursive: true });
  }
}

test("receipt vectors", async () => {
  const cases = await vectors<ReceiptCase>("receipts");
  assert.equal(cases.length, 74);
  for (const { name, expect, data } of cases) {
    const { findings } = await verifyReceipt(Buffer.from(data, "base64"));
    assert.equal(findings.length === 0, expect === "intact", `${name}: ${findings.join("; ")}`);
  }
});

test("design receipt vectors", async () => {
  const cases = await vectors<ReceiptCase & { findings: string[] }>("designs");
  assert.ok(cases.some((one) => one.findings.length === 0));
  for (const { name, findings, data } of cases) {
    const answer = await verifyReceipt(Buffer.from(data, "base64"));
    assert.deepEqual(answer.findings, findings, name);
    assert.equal(answer.summary?.design, findings.length === 0 ? true : undefined, name);
  }
});

test("head vectors", async () => {
  const cases = await vectors<ReceiptCase>("heads");
  assert.equal(cases.filter((one) => one.expect === "intact").length, 5);
  for (const { name, expect, data } of cases) {
    const { findings, summary } = await verifyHead(Buffer.from(data, "base64"));
    assert.equal(findings.length === 0, expect === "intact", `${name}: ${findings.join("; ")}`);
    if (!summary) continue;
    const owes = name === "invariants to keep" ? [[], ["change.callers_follow"]] : [["unit_tests"], []];
    assert.deepEqual([summary.task, summary.gates, summary.keeps, summary.reads], ["example", ...owes, ["a.py"]]);
  }
});

test("bundle vectors", async () => {
  const cases = await vectors<BundleCase>("bundles");
  assert.equal(cases.length, 106);
  for (const { name, expect, standing, marks, files } of cases) {
    const { findings, summary } = await verifyBundle(memoryReader(files));
    if (expect === "intact") {
      assert.deepEqual(findings, [], name);
      assert.equal(summary?.obligations.some((one) => one.open !== null) ? "open" : "proven", standing, name);
    } else {
      assert.equal(findings.length, 1, `${name}: ${findings.join("; ")}`);
      assert.ok(marks.some((mark) => findings[0]?.includes(mark)), `${name}: ${findings[0]}`);
    }
  }
});

test("entries on disk that a bundle may not hold", async () => {
  const { files } = await goodCase();
  const plants: [string, (root: string) => Promise<unknown>][] = [
    [".DS_Store is not in manifest.json", (root) => fs.writeFile(join(root, ".DS_Store"), "x")],
    ["link is a symlink", (root) => fs.symlink(join(root, "contract.json"), join(root, "link"))],
    ["contract.json is listed but missing", (root) => fs.rm(join(root, "contract.json"))],
    ["contract.json does not match its digest", (root) => fs.appendFile(join(root, "contract.json"), " ")],
  ];
  await onDisk(files, async (root) => assert.deepEqual((await verifyBundle(folderReader(fs, root))).findings, []));
  for (const [finding, plant] of plants) {
    await onDisk(files, async (root) => {
      await plant(root);
      const { findings } = await verifyBundle(folderReader(fs, root));
      assert.equal(findings.length, 1, findings.join("; "));
      assert.ok(findings[0]?.startsWith(finding), findings[0]);
    });
  }
});

test("a file that cannot be read is an error, never an answer", async () => {
  const { files } = await goodCase();
  const reader: BundleReader = { ...memoryReader(files), read: async () => Promise.reject(new Error("EACCES")) };
  await assert.rejects(verifyBundle(reader), /EACCES/);
});

test("receipt text cannot hide or reorder itself", () => {
  assert.equal(plain("a\u202Eb\u0000c\nd"), "a\uFFFDb\uFFFDc d");
  assert.equal(plain("x".repeat(5000)).length, 601);
});
