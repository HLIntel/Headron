import { ItemView, type ViewStateResult, type WorkspaceLeaf } from "obsidian";
import { check } from "../check";
import { renderReport } from "./report";
import { plain } from "./text";

export const VIEW_TYPE = "headron-receipts-report";

export class ReportView extends ItemView {
  override icon = "shield-check";
  private path = "";
  private latest = 0;

  constructor(leaf: WorkspaceLeaf) {
    super(leaf);
    this.navigation = true;
    this.addAction("refresh-cw", "Verify again", () => void this.verify());
  }

  getViewType(): string {
    return VIEW_TYPE;
  }

  getDisplayText(): string {
    return this.path === "" ? "Headron report" : plain(this.path.slice(this.path.lastIndexOf("/") + 1));
  }

  override getState(): Record<string, unknown> {
    return { path: this.path };
  }

  override async setState(state: unknown, result: ViewStateResult): Promise<void> {
    const path = (state as { path?: unknown } | null)?.path;
    this.path = typeof path === "string" ? path : "";
    await super.setState(state, result);
    await this.verify();
  }

  async verify(): Promise<void> {
    const run = ++this.latest;
    const { contentEl, path } = this;
    contentEl.empty();
    contentEl.addClass("headron-report");
    if (path === "") {
      contentEl.createEl("p", { text: "No task, receipt or bundle is open." });
      return;
    }
    contentEl.createEl("p", { text: "Verifying…" });
    const checked = await check(this.app.vault.adapter, path);
    // A newer run owns the pane now.
    if (run !== this.latest) return;
    contentEl.empty();
    contentEl.createEl("p", { cls: "headron-path", text: plain(path) });
    renderReport(contentEl, checked);
    const time = new Date().toLocaleTimeString();
    contentEl.createEl("p", { cls: "headron-scope", text: `Checked at ${time}. Later changes are not shown.` });
  }
}
