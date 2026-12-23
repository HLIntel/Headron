# Module imports

[Modules](MODULES.md) · [Leaves](MODULES-LEAVES.md).

<!-- BEGIN generated: module-diagram (python scripts/atlas.py index --write) -->
`atlascore` is left out of the diagram, because 126 modules use it. An arrow is an import and the number is how many modules use that hub. The shared-module rows are in [MODULES.md](MODULES.md).

```mermaid
flowchart LR
  m_agentpolicy["agentpolicy (33)"]
  m_atomicfile["atomicfile (21)"]
  m_commands["commands (10)"]
  m_contextcost["contextcost (9)"]
  m_dirscope["dirscope (16)"]
  m_gateplace["gateplace (11)"]
  m_headronlang["headronlang (8)"]
  m_knowledge["knowledge (15)"]
  m_packmanifest["packmanifest (8)"]
  m_receipt["receipt (14)"]
  m_resilience["resilience (12)"]
  m_safeedit["safeedit (8)"]
  m_verifyinputs["verifyinputs (8)"]
  m_agentpolicy --> m_dirscope
  m_agentpolicy --> m_headronlang
  m_agentpolicy --> m_packmanifest
  m_atomicfile --> m_resilience
  m_dirscope --> m_knowledge
  m_gateplace --> m_agentpolicy
  m_headronlang --> m_agentpolicy
  m_headronlang --> m_dirscope
  m_headronlang --> m_knowledge
  m_packmanifest --> m_agentpolicy
  m_receipt --> m_safeedit
  m_verifyinputs --> m_atomicfile
```
<!-- END generated: module-diagram -->
