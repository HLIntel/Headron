import { Plugin, TFile } from "obsidian";
import { isBundlePath, isHeadPath } from "./check";
import { Picker } from "./ui/picker";
import { ReportView, VIEW_TYPE } from "./ui/view";

export default class HeadronReceiptsPlugin extends Plugin {
  override onload(): void {
    this.registerView(VIEW_TYPE, (leaf) => new ReportView(leaf));
    this.addCommand({
      id: "verify",
      name: "Verify a task, receipt or bundle",
      callback: () => new Picker(this.app, (path) => void this.open(path)).open(),
    });
    this.registerEvent(
      this.app.workspace.on("file-menu", (menu, file) => {
        const bundle = !(file instanceof TFile) && isBundlePath(file.path);
        const head = file instanceof TFile && isHeadPath(file.path);
        if (!bundle && !head && !(file instanceof TFile && file.extension === "json")) return;
        menu.addItem((item) => item
          .setTitle(bundle ? "Verify bundle" : head ? "Verify task" : "Verify receipt")
          .setIcon("shield-check")
          .onClick(() => void this.open(file.path)));
      }),
    );
  }

  private async open(path: string): Promise<void> {
    const { workspace } = this.app;
    const shown = workspace.getLeavesOfType(VIEW_TYPE)
      .find((leaf) => leaf.getViewState().state?.["path"] === path);
    const leaf = shown ?? workspace.getLeaf("tab");
    await leaf.setViewState({ type: VIEW_TYPE, active: true, state: { path } });
    await workspace.revealLeaf(leaf);
  }
}
