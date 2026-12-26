# Asset provenance

Every asset that ships from this repository carries one of three statuses: **own**, **verified**, or **rights-unverified**. Nothing is marked verified without evidence on file. A self-declared license note is recorded as a claim, not as verification. Policy: [`contracts/asset-sources.v1.json`](../contracts/asset-sources.v1.json) (local-first, license review and attribution metadata required, no unvetted stock in the production set).

## Current set

| File | Status | Rights basis |
|---|---|---|
| `assets/backgrounds/headronist-flow-network.svg` | own | Hand-authored project artwork. Manifest: `sourceType: original`, `license: project-original`. |
| `assets/backgrounds/headronist-trust-network.svg` | own | Hand-authored project artwork. Manifest: `sourceType: original`, `license: project-original`. |
| `assets/primitives/workflow-nodes.svg` | own | Hand-authored project artwork. Manifest: `sourceType: original`, `license: project-original`. |

Byte sizes live in [`assets/manifest.v1.json`](../assets/manifest.v1.json). `tests/test_asset_inventory.py` fails if an asset ships without a manifest entry carrying `sourceType` and `license`, or without a row here.

## Removed assets

Raster backgrounds of unverified provenance were removed from the served set. None of them ship from this repository. A removed asset returns only through the production-status path in [ASSET-SOURCING.md](ASSET-SOURCING.md) with evidence on file, never by restoring an old copy.
