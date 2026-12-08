# Endpoints de releases (`/api/releases` e `/api/aprovacoes/releases`)

Tags no OpenAPI: **Releases** e **Aprovação de releases**. Implementação: `backend/app/api/routes/releases.py`,
`backend/app/api/routes/aprovacoes_release.py` e `backend/app/services/releases/aprovacao.py`.

A esteira (dev 0.252 → homologação 0.253 → produção 0.254) é operada pela tela de Releases do dev. As rotas
`/api/releases` são **só da conta root**; as de `/api/aprovacoes/releases` são dos **aprovadores**.

---

## Aprovação (decisão de 2026-12-07)

- **Envio para a homologação:** o root escolhe 1 ou N aprovadores, descreve o que testar (texto rico) e o prazo
  (data e hora). Cada envio abre uma **rodada**; as respostas pendentes da rodada anterior ficam `encerrado`.
- **Convites:** só quando a atualização da homologação termina **com sucesso**, cada aprovador recebe um e-mail com o
  link da homologação (`URL_HOMOLOGACAO`, padrão `http://10.23.0.253`), o que validar, o prazo e o link da tela de
  aprovação no dev (`URL_PUBLICA` + `/aprovacoes/<id>`). Se a atualização falhar, ninguém é avisado. Esses e-mails
  saem de verdade mesmo com o dev em `MODO_HOMOLOGACAO` (`Mensagem.envio_real`); os demais e-mails do dev seguem simulados.
- **Respostas:** "Aprovado" (um clique) ou "Reprovar" (justificativa obrigatória, 5 a 2.000 caracteres).
  - A release fica `aprovada` só quando **todos** os aprovadores da rodada aprovam.
  - **Uma reprovação reprova a rodada na hora:** a release fica `reprovada` (`comentario` = justificativa), as
    respostas pendentes ficam `encerrado` e quem criou a release recebe e-mail. O dev corrige e envia de novo (nova rodada).
- **Prazo:** véspera (24 h antes) e no prazo, quem está pendente recebe lembrete por e-mail (uma vez cada; agendador
  a cada 15 min, só com `AMBIENTE=desenvolvimento`). Vencido o prazo, o root pode cobrar, trocar o aprovador ou
  aprovar no lugar dele (com justificativa).
- **Histórico:** tudo vai para `releases_historico` (e para a auditoria, `release.aprovacao.*`).
- **Dev fechado para quem não é root:** com `AMBIENTE=desenvolvimento`, quem não é a conta root (nem está sendo
  personificado por ela) só alcança `/api/autenticacao/*` e `/api/aprovacoes/releases*`; o resto responde
  `403 somente_aprovacao_release`. A sessão traz `somente_aprovacao_release: true`, e a tela leva direto a `/aprovacoes`,
  sem o layout do SGI.

---

## Rotas do root (`/api/releases`)

| Rota | O que faz |
|---|---|
| `GET /api/releases`, `GET /api/releases/{id}` | Lista e detalhe. A release traz `rodada`, `instrucoes_teste`, `prazo_teste` e `aprovadores_atuais[]` (`id`, `usuario`, `situacao`, `justificativa`, `respondido_em`, `respondido_por`, `email_enviado_em`, `lembrete_vespera_em`, `lembrete_prazo_em`) |
| `POST /api/releases` | Cria a release e o branch no GitHub |
| `POST /api/releases/{id}/provisionar-holog` | Corpo `EntradaEnvioHolog`: `aprovadores_ids` (1 ou mais), `instrucoes` (HTML, limpo no servidor), `prazo` (data e hora futura; sem fuso, São Paulo). Abre a rodada e atualiza a holog (SSE com o log). `400` sem aprovador, sem o que testar ou com prazo no passado; `422` sem o corpo |
| `GET /api/releases/{id}/historico` | Eventos de todas as rodadas: `enviada`, `convites_enviados`, `holog_falhou`, `aprovado`, `reprovado`, `aprovado_em_nome`, `release_aprovada`, `cobranca`, `lembrete`, `aprovador_trocado` |
| `POST /api/releases/{id}/aprovadores/{aprovador_id}/cobrar` | Reenvia o convite ao aprovador pendente |
| `POST /api/releases/{id}/aprovadores/{aprovador_id}/trocar` | `{ "usuario_id": N }`: troca o aprovador pendente; o novo é convidado na hora se a holog já está no ar |
| `POST /api/releases/{id}/aprovadores/{aprovador_id}/aprovar-em-nome` | `{ "justificativa": "..." }`: só depois do prazo (`409 prazo_em_curso` antes) |
| `POST /api/releases/{id}/deploy-prod` | Deploy em produção: só `aprovada` (ou `falha_producao`) e com os testes da homologação aprovados |
| `POST /api/releases/{id}/producao-direta` | **Exceção (decisão de 2026-12-08):** sobe para a produção o **topo do branch** no GitHub, sem homologação, aprovação nem testes, com o mesmo script do deploy (backup + rollback). Corpo `{justificativa (10+ caracteres), nome_confirmado}` (igual ao nome da release, senão `400 confirmacao_invalida`; justificativa curta `400 justificativa_curta`). Qualquer estado antes da produção (`409 estado_invalido` em `em_producao`/`concluida`); `502 github_indisponivel` se o branch não for lido. Encerra a rodada aberta sem aviso (aprovadores pendentes → `encerrado`), grava `producao_direta` no histórico; sucesso → `concluida` e a branch base avança. SSE com o log (operação `prod_direta`) |
| `POST /api/releases/{id}/commit-push`, `GET …/acompanhar/{operacao}`, `GET …/log/{operacao}`, `GET /api/releases/operacao-em-andamento` | Commit & Push no dev e acompanhamento dos logs |

As antigas `POST /api/releases/{id}/aprovar` e `/reprovar` (do root) saíram: a aprovação é dos aprovadores.

## Rotas do aprovador (`/api/aprovacoes/releases`)

Funcionam mesmo com o perfil institucional pendente. Resposta `SaidaAprovacao`: `release_id`, `nome`, `descricao`,
`estado`, `rodada`, `instrucoes_teste`, `prazo_teste`, `prazo_vencido`, `link_homologacao`, `minha_situacao`,
`minha_justificativa`, `pode_responder` (holog no ar e resposta pendente) e `aprovadores[]` (`nome`, `situacao`).

| Rota | O que faz |
|---|---|
| `GET /api/aprovacoes/releases` | Releases em que o usuário é aprovador na rodada atual (as que aguardam resposta primeiro) |
| `GET /api/aprovacoes/releases/{id}` | Uma delas (`404` para quem não é aprovador da rodada atual) |
| `POST /api/aprovacoes/releases/{id}/aprovar` | "Aprovado". `403` se não é aprovador; `409` se já respondeu, se a rodada não aguarda resposta ou se a holog está sendo atualizada |
| `POST /api/aprovacoes/releases/{id}/reprovar` | `{ "justificativa": "..." }` (5 a 2.000): reprova a rodada |
