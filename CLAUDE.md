## Segundo cérebro (vault)
- Ao editar o vault, siga ~/.claude/skills/claudeplus/CONVENCOES.md
- Notas do SGI em ~/vault/Projetos/SGI/ (SGI.md, Modulos/, Ideias/) e decisões em ~/vault/Decisoes/

### Antes de implementar qualquer coisa não-trivial (obrigatório)
1. Leia a nota do módulo em Modulos/
2. Rode `qmd search` com 2–3 termos do problema para buscar decisões relacionadas
   Exemplo: busca "bem patrimonial chamado" antes de implementar CMDB
3. Se encontrar decisão relevante, leia-a antes de continuar
4. Se não encontrar: isso é sinal de que a decisão que você vai tomar *deve* virar nota

### Quando criar nota em Decisoes/ (threshold)
Sempre que houver escolha entre ≥2 opções não-óbvias, especialmente:
- Modelagem de dados (1:N vs N:N, campo vs tabela, UUID vs serial)
- Fluxo de negócio (bloquear vs avisar, evento vs polling, síncrono vs assíncrono)
- Integração entre módulos (reutilizar vs duplicar, FK vs evento)
- Qualquer "poderia ter feito X, mas fizemos Y porque Z"

### Ao corrigir bug ou implementar algo
- Atualize a nota do módulo: `## Regras de negócio` (adicione/corrija a regra),
  `## Pendências` e `## Histórico` (uma linha, mais recente no topo)
- Se houve decisão (critério acima): crie nota em Decisoes/ e ligue nos dois sentidos
- Se a solução for provisória ou deixar dívida técnica: adicione tag `a-revisar` ao frontmatter

### Commits separados
- Código no ~/projeto, notas no ~/vault
