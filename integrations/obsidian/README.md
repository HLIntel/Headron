# Headron Receipts

Verify [Headron](https://github.com/HLIntel/Headron) tasks, receipts, design receipts and `.ron` bundles inside Obsidian.

A `.head` file is a task as it was opened: what it is for, the commit it starts from, the checks it owes and what to read first. A receipt is a JSON file that records what a check ran and what it answered. A design receipt is the same kind of record from Headron's design module. A `.ron` bundle is a folder that carries a task's obligations together with the receipts and evidence behind them. This plugin tells you whether any of them has changed since it was made, what is proven and what is still open.

## Use

- Run **Verify a task, receipt or bundle** from the command palette and choose a file.
- Or right-click a `.ron` folder, a `.head` file or a `.json` file and choose **Verify bundle**, **Verify task** or **Verify receipt**.
- **Verify again** in the report's header checks the same file once more.

| Result | Meaning |
| --- | --- |
| Intact and proven | Every file matches its digest and every obligation has evidence that holds. |
| Intact, a task to do | The `.head` matches its digest. It says what is owed, not that any of it is done. |
| Intact, still open | Every file matches its digest, but some obligations are not proven. The report says why. |
| Not intact | A file was edited, removed or added, or the format is wrong. The report names each problem. |
| Could not verify | A file could not be read, so there is no answer either way. |

## What it does not tell you

- **Who made it.** Anyone can make an intact receipt or bundle. A signature is reported as present, but it is not checked. Use `headron` to check who signed.
- **Whether a bundle answers its task.** A `.ron` can carry the `.head` it was opened from. This plugin checks each one alone and does not compare them.
- **Symlinks on phones and tablets.** On desktop a symlink inside a bundle is a finding. Obsidian's mobile storage does not report symlinks, so there it is read as an ordinary file.

The plugin only reads the file you choose. It writes nothing to your vault and makes no network requests.

## Install by hand

Copy `main.js`, `manifest.json` and `styles.css` from a release into `<vault>/.obsidian/plugins/headron-receipts/`, then turn the plugin on under **Settings → Community plugins**.

## Develop

```sh
npm ci
npm run check
```

`check` typechecks with every strict option on, builds `main.js` and runs the tests. The cases in `test/vectors/` come from Headron's own test vectors and are pinned by digest, so this verifier and Headron's answer the same inputs the same way.

Inside the Headron tree this folder is a `git subtree` of the plugin's own repository, so its history came with it. Three things differ there:

- `python scripts/obsidian_conformance_test.py`, run from the top of the tree, compares this verifier with Headron's own on thousands of altered receipts, design receipts and bundles. Add `--write` after a format change to refresh `test/vectors/`.
- ESLint and Obsidian's lint rules are left out, with the packages they bring. Run them in the plugin's own repository before a release.
- The plugin's own workflow is left out: GitHub reads workflows only from the top of a repository, so it would never run here.

To release from the plugin's own repository, set the same version in `manifest.json`, `package.json` and `versions.json`, then push a tag with exactly that version, such as `0.1.0`.

## License

MIT
