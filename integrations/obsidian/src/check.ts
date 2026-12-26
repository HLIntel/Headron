import { FileSystemAdapter, normalizePath, Platform, type DataAdapter } from "obsidian";
import { verifyBundle, type BundleAnswer, type BundleReader } from "./verify/bundle";
import { folderReader } from "./verify/folder";
import { verifyHead, type HeadAnswer } from "./verify/head";
import { verifyReceipt, type ReceiptAnswer } from "./verify/receipt";

export type Checked =
  | { kind: "receipt"; answer: ReceiptAnswer }
  | { kind: "bundle"; answer: BundleAnswer }
  | { kind: "head"; answer: HeadAnswer }
  /** Nothing is known about the file: it could not be read. */
  | { kind: "unreadable"; reason: string };

export function isBundlePath(path: string): boolean {
  return path.endsWith(".ron");
}

export function isHeadPath(path: string): boolean {
  return path.endsWith(".head");
}

/** Phones and tablets have no Node, and their adapter does not say when an entry is a symlink. */
function adapterReader(adapter: DataAdapter, root: string): BundleReader {
  const at = (path: string): string => normalizePath(`${root}/${path}`);
  const name = (path: string): string => path.slice(path.lastIndexOf("/") + 1);
  return {
    async list(folder) {
      const { files, folders } = await adapter.list(at(folder));
      return [
        ...files.map((path) => ({ name: name(path), kind: "file" as const })),
        ...folders.map((path) => ({ name: name(path), kind: "folder" as const })),
      ];
    },
    read: async (path) => new Uint8Array(await adapter.readBinary(at(path))),
  };
}

async function checkBundle(adapter: DataAdapter, path: string): Promise<BundleAnswer> {
  const notBundle: BundleAnswer = { findings: [`${path} is not a bundle folder`], summary: null };
  if (Platform.isDesktop && adapter instanceof FileSystemAdapter) {
    const fs = await import("node:fs/promises");
    const root = adapter.getFullPath(path);
    return (await fs.lstat(root)).isDirectory() ? verifyBundle(folderReader(fs, root)) : notBundle;
  }
  const stat = await adapter.stat(path);
  if (stat === null) throw new Error(`${path} was not found`);
  return stat.type === "folder" ? verifyBundle(adapterReader(adapter, path)) : notBundle;
}

/** Reads a vault path from storage, never from the vault index, which leaves out hidden files. */
export async function check(adapter: DataAdapter, path: string): Promise<Checked> {
  try {
    if (isBundlePath(path)) return { kind: "bundle", answer: await checkBundle(adapter, path) };
    const data = new Uint8Array(await adapter.readBinary(path));
    if (isHeadPath(path)) return { kind: "head", answer: await verifyHead(data) };
    return { kind: "receipt", answer: await verifyReceipt(data) };
  } catch (error) {
    return { kind: "unreadable", reason: error instanceof Error ? error.message : String(error) };
  }
}
