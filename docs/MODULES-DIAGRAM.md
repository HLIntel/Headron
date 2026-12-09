# Module imports

[Modules](MODULES.md) · [Leaves](MODULES-LEAVES.md).

<!-- BEGIN generated: module-diagram (python scripts/atlas.py index --write) -->
`atlascore` is left out of the diagram, because 118 modules use it. An arrow is an import and the number is how many modules use that hub. The shared-module rows are in [MODULES.md](MODULES.md).

```mermaid
flowchart LR
  m_agentpolicy["agentpolicy (32)"]
  m_atlas["atlas (11)"]
  m_atomicfile["atomicfile (15)"]
  m_commands["commands (8)"]
  m_contextcost["contextcost (8)"]
  m_dirscope["dirscope (16)"]
  m_headronlang["headronlang (8)"]
  m_knowledge["knowledge (15)"]
  m_packmanifest["packmanifest (8)"]
  m_receipt["receipt (10)"]
  m_resilience["resilience (10)"]
  m_safeedit["safeedit (9)"]
  m_verify["verify (9)"]
  m_agentpolicy --> m_dirscope
  m_agentpolicy --> m_headronlang
  m_agentpolicy --> m_packmanifest
  m_atlas --> m_agentpolicy
  m_atlas --> m_commands
  m_atlas --> m_contextcost
  m_atlas --> m_dirscope
  m_atlas --> m_headronlang
  m_atlas --> m_knowledge
  m_atlas --> m_packmanifest
  m_atlas --> m_safeedit
  m_atlas --> m_verify
  m_atomicfile --> m_resilience
  m_dirscope --> m_knowledge
  m_headronlang --> m_agentpolicy
  m_headronlang --> m_dirscope
  m_headronlang --> m_knowledge
  m_packmanifest --> m_agentpolicy
  m_receipt --> m_safeedit
  m_verify --> m_agentpolicy
  m_verify --> m_atlas
  m_verify --> m_atomicfile
  m_verify --> m_dirscope
  m_verify --> m_receipt
  m_verify --> m_resilience
  m_verify --> m_safeedit
```
<!-- END generated: module-diagram -->
