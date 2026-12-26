import type * as Fs from "node:fs/promises";
import type { BundleReader, Entry } from "./bundle";

/** Reads a bundle from disk without following links, so a symlink is reported instead of read through. */
export function folderReader(fs: Pick<typeof Fs, "readdir" | "readFile">, root: string): BundleReader {
  const at = (path: string): string => (path === "" ? root : `${root}/${path}`);
  return {
    async list(folder) {
      const entries = await fs.readdir(at(folder), { withFileTypes: true });
      return entries.map((entry): Entry => ({
        name: entry.name,
        kind: entry.isSymbolicLink() ? "symlink"
          : entry.isDirectory() ? "folder"
          : entry.isFile() ? "file"
          : "other",
      }));
    },
    read: async (path) => new Uint8Array(await fs.readFile(at(path))),
  };
}
