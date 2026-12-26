# Module imports

[Modules](MODULES.md) · [Leaves](MODULES-LEAVES.md).

<!-- BEGIN generated: module-diagram (python scripts/atlas.py index --write) -->
`atlascore` is left out of the diagram, because 140 modules use it. An arrow is an import and the number is how many modules use that hub. The shared-module rows are in [MODULES.md](MODULES.md).

```mermaid
flowchart LR
  m_agentpolicy["agentpolicy (34)"]
  m_atomicfile["atomicfile (24)"]
  m_commands["commands (11)"]
  m_contentcache["contentcache (8)"]
  m_contextcost["contextcost (9)"]
  m_dirscope["dirscope (19)"]
  m_extension["extension (11)"]
  m_gateplace["gateplace (12)"]
  m_headronlang["headronlang (8)"]
  m_knowledge["knowledge (16)"]
  m_microresult["microresult (9)"]
  m_packmanifest["packmanifest (11)"]
  m_receipt["receipt (17)"]
  m_resilience["resilience (12)"]
  m_safeedit["safeedit (8)"]
  m_syntaxfacts["syntaxfacts (9)"]
  m_verifyinputs["verifyinputs (8)"]
  m_agentpolicy --> m_dirscope
  m_agentpolicy --> m_headronlang
  m_agentpolicy --> m_packmanifest
  m_atomicfile --> m_resilience
  m_commands --> m_extension
  m_contentcache --> m_atomicfile
  m_contextcost --> m_syntaxfacts
  m_dirscope --> m_knowledge
  m_gateplace --> m_agentpolicy
  m_headronlang --> m_agentpolicy
  m_headronlang --> m_contentcache
  m_headronlang --> m_dirscope
  m_headronlang --> m_extension
  m_headronlang --> m_knowledge
  m_knowledge --> m_contentcache
  m_packmanifest --> m_agentpolicy
  m_receipt --> m_safeedit
  m_syntaxfacts --> m_contentcache
  m_verifyinputs --> m_atomicfile
  m_verifyinputs --> m_contentcache
```
<!-- END generated: module-diagram -->
