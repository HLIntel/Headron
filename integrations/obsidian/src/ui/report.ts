import type { Checked } from "../check";
import type { BundleSummary, Obligation } from "../verify/bundle";
import type { HeadSummary } from "../verify/head";
import type { ReceiptSummary } from "../verify/receipt";
import { plain } from "./text";

const LONGEST_LIST = 200;
const SCOPE = "Intact means the contents match their own digests. It does not show who made them.";

type Tone = "good" | "bad" | "open";

export function renderReport(parent: HTMLElement, checked: Checked): void {
  if (checked.kind === "unreadable") {
    headline(parent, "open", "Could not verify", "The file could not be read, so nothing is known about it.");
    list(parent, "Reason", [checked.reason], (item, reason) => item.setText(plain(reason)));
    return;
  }
  const { findings, summary } = checked.answer;
  if (summary === null) {
    headline(parent, "bad", "Not intact", "It failed the checks below, so do not rely on it.");
    list(parent, "Findings", findings, (item, finding) => item.setText(plain(finding)));
  } else if (checked.kind === "bundle") {
    bundle(parent, summary as BundleSummary);
  } else if (checked.kind === "head") {
    head(parent, summary as HeadSummary);
  } else {
    receipt(parent, summary as ReceiptSummary);
  }
  parent.createEl("p", { cls: "headron-scope", text: SCOPE });
}

function headline(parent: HTMLElement, tone: Tone, title: string, detail: string): void {
  const box = parent.createDiv({ cls: "headron-headline", attr: { "data-tone": tone } });
  box.createEl("h2", { text: title });
  box.createEl("p", { text: detail });
}

function facts(parent: HTMLElement, rows: [string, string][]): void {
  const table = parent.createEl("dl", { cls: "headron-facts" });
  for (const [name, value] of rows) {
    table.createEl("dt", { text: name });
    table.createEl("dd", { text: plain(value) });
  }
}

function list<T>(parent: HTMLElement, title: string, rows: T[], render: (item: HTMLElement, row: T) => void): void {
  parent.createEl("h3", { text: title });
  const items = parent.createEl("ul", { cls: "headron-list" });
  for (const row of rows.slice(0, LONGEST_LIST)) render(items.createEl("li"), row);
  if (rows.length > LONGEST_LIST) {
    parent.createEl("p", { cls: "headron-scope", text: `${rows.length - LONGEST_LIST} more not shown.` });
  }
}

function bundle(parent: HTMLElement, summary: BundleSummary): void {
  const { obligations } = summary;
  const proven = obligations.filter((one) => one.open === null).length;
  const done = proven === obligations.length;
  headline(
    parent,
    done ? "good" : "open",
    done ? "Intact and proven" : "Intact, still open",
    `${proven} of ${obligations.length} obligations proven.`,
  );
  facts(parent, [
    ["Task", summary.task],
    ["Tree", summary.tree],
    ["Signature", summary.signed ? "Present, not checked" : "None"],
  ]);
  const openFirst = [...obligations].sort((a, b) => Number(a.open === null) - Number(b.open === null));
  list(parent, "Obligations", openFirst, obligation);
}

function head(parent: HTMLElement, { id, task, objective, start, gates, checks, keeps, reads }: HeadSummary): void {
  headline(parent, "open", "Intact, a task to do", objective === "" ? "It states no objective." : plain(objective));
  facts(parent, [["Task", task], ["Starts from", start === "" ? "No commit" : start], ["Head", id]]);
  const text = (item: HTMLElement, name: string): void => item.setText(plain(name));
  list(parent, "Checks it owes", [...gates, ...checks], text);
  if (keeps.length > 0) list(parent, "What it must keep", keeps, text);
  list(parent, "Read first", reads, text);
}

function obligation(item: HTMLElement, { id, statement, open }: Obligation): void {
  item.dataset["tone"] = open === null ? "good" : "open";
  item.createDiv({ text: plain(statement) });
  item.createDiv({ cls: "headron-detail", text: plain(`${open === null ? "Proven" : "Open"} · ${id}`) });
  if (open !== null) item.createDiv({ cls: "headron-detail", text: plain(open) });
}

function receipt(parent: HTMLElement, { id, verdict, checks, design, computation }: ReceiptSummary): void {
  const answer = computation?.status ?? verdict ?? "none";
  const passed = answer === "PASS" || answer === "ok";
  headline(parent, passed ? "good" : "open", "Intact", `The receipt records the answer ${plain(answer)}.`);
  facts(parent, [
    ["Receipt", id],
    ...(design ? ([["Covers", "Design checks, not the code change"]] as [string, string][]) : []),
    ...(computation
      ? ([["Program", `${computation.program} ${computation.version}`]] as [string, string][])
      : ([["Checks", String(checks)]] as [string, string][])),
  ]);
}
