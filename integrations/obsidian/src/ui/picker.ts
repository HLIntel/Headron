import { FuzzySuggestModal, type App } from "obsidian";
import { isBundlePath, isHeadPath } from "../check";

/** Bundles, then tasks and JSON files that are not part of a bundle. */
function candidates(app: App): string[] {
  const bundles = app.vault.getAllFolders().map((folder) => folder.path).filter(isBundlePath);
  const receipts = app.vault.getFiles().map((file) => file.path)
    .filter((path) => (isHeadPath(path) || path.endsWith(".json")) && !path.split("/").slice(0, -1).some(isBundlePath));
  return [...bundles.sort(), ...receipts.sort()];
}

export class Picker extends FuzzySuggestModal<string> {
  constructor(app: App, private readonly choose: (path: string) => void) {
    super(app);
    this.setPlaceholder("Choose a .ron bundle, a .head task or a .json receipt");
    this.emptyStateText = "No .ron bundle, .head task or .json receipt in this vault.";
  }

  getItems(): string[] {
    return candidates(this.app);
  }

  getItemText(path: string): string {
    return path;
  }

  onChooseItem(path: string): void {
    this.choose(path);
  }
}
