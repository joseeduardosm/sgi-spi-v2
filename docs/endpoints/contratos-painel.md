# Painel, relatórios e modelos globais (`/api/contratos/painel`, `/relatorios`, `/modelos`)

Tags no OpenAPI: **Contratos: painel**, **Contratos: relatórios** e **Contratos: modelos globais**.

Implementação:
- rotas: `backend/app/api/routes/contratos/relatorios.py` e `modelos.py`;
- serviços: `servico_painel.py`, `servico_relatorios.py` e `servico_configuracao_execucao.py`.

## `GET /api/contratos/painel`

Exige ACL `contratos` ≥ `LEITURA`. Parâmetros opcionais: `exercicio` (padrão: ano corrente), `empresa_id` e `contrato_id`. Os filtros valem para alertas, execução e números, **não** para as pendências. **Execução orçamentária, números e as opções dos filtros (empresas e contratos) só trazem os contratos que o usuário criou ou em que integra a equipe vigente**; o administrador de Contratos (controle total na ACL) e o SuperRoot veem a carteira inteira.

Resposta `Painel`:
- `hoje`.
- `minhas_pendencias[]`: o que o usuário precisa fazer nos contratos em que é **criador ou integrante vigente da equipe**. **Competências de antes de 09/2026 não geram mais pendência** (medição, ciências, nota fiscal, retenção, CADIN etc.; vale o fim do período, ou a criação, na diferença de reajuste). O corte é o parâmetro `corte_alertas_a_partir_de` (01/09/2026 de início; ver [contratos-parametros.md](contratos-parametros.md)); prorrogação, reajuste, repactuação, aditamento/supressão e a geração da execução não mudam.
  - Campos: `tipo`, `contrato_numero`, `contrato_apelido`, `descricao`, `rota` (tela do Angular) e `desde` (para ordenar por urgência).
  - Tipos:
    - competências liberadas e não concluídas: a etapa atual, `ciencia_medicao` ou `ciencia_ateste` (para os integrantes da equipe, só enquanto ninguém deu ciência; no ateste, depois das notas fechadas. Após a primeira ciência, a pendência volta a ser a etapa);
    - `base_execucao`: competências ainda não geradas;
    - processos em elaboração: `prorrogacao`, `reajuste`, `repactuacao`, `alteracao` e `ciencia_alteracao` (só enquanto a alteração não tem nenhuma ciência).
- `alertas[]` da carteira, **agrupados por contrato** (`AlertasContrato`: `contrato_id`, `contrato_numero`, `contrato_apelido`, `empresa`, `gravidade` — a maior do contrato, `riscos[]`). Só entram **riscos**; tarefas ficam em `minhas_pendencias`. Cada `Risco`: `tipo`, `gravidade` (`alta`/`media`), `descricao`, `rota`, `data`, `valor`. Contratos com risco alto vêm primeiro. Tipos:
  - **Quem vê o quê:** `alertas` e `minhas_pendencias` só trazem contratos em que o usuário é **criador ou integrante vigente da equipe** (com todos os riscos e tarefas deles). O **Financeiro (DOF)** que não integra a equipe **não recebe alertas**: vê somente as **tarefas pendentes de conferir a retenção de tributos**, que aparecem em `minhas_pendencias` (e na caixa de notificações) **a partir do momento em que a competência chega à etapa de retenção** (NF juntada) e saem quando a retenção é conferida, mesmo com CADIN e checklist ainda abertos em paralelo. Se o DOF integrar a equipe de um contrato, vê tudo desse contrato. O painel executivo continua usando a carteira inteira.
  - `a_vencer_sem_prorrogacao`: a até 90 dias do fim e sem rascunho de prorrogação;
  - `vigencia_maxima`: a vencer e sem meses disponíveis (planejar nova contratação);
  - `reajuste_pendente`: mês de reajuste passado, com o contrato já com 12 meses, sem reajuste aberto;
  - `empenho_insuficiente`: o **saldo livre** das NEs não cobre a próxima competência;
  - `pagamento_vencido` / `pagamento_vencendo` (até 5 dias): recebimento da NF + prazo;
  - **Corte de alertas:** o corte global é 09/2026 e o contrato pode empurrá-lo para depois com `alertas_a_partir_de` (vale a maior das duas datas). **Corte em 09/2026:** competências de antes de 09/2026 não entram nos riscos `competencias_atrasadas`, `pagamento_vencido`, `pagamento_vencendo` nem `empenho_insuficiente` (nem em "minhas pendências"). O corte global é o parâmetro `corte_alertas_a_partir_de` (`servico_competencias.corte_global_de_alertas`). Os prazos de vencendo, atraso, vigência a vencer e severidade do calendário também são parâmetros (30, 5, 90, 60, 15/30…).
  - `competencias_atrasadas`: **um** risco por contrato somando as competências com período encerrado há mais de 30 dias sem medição concluída (`alta` acima de 60 dias). Na competência de diferença de reajuste, o prazo conta da sua criação (conclusão do reajuste).
- `execucao`: exercício, 12 `meses` com `previsto`, `medido` e `pago` (débitos das OBs, somados no **mês da competência paga**, e não na data do pagamento: a OB de 08/2026 lançada em setembro entra em agosto; estornos entram como negativos), totais, e `empenhado`, `consumido` e `saldo_empenho`.
- `orcamento` (`OrcamentoCarteira`): soma do orçamento executivo dos contratos **ativos e a vencer** visíveis e filtrados (mesmos campos de [contratos-orcamento.md](contratos-orcamento.md): `remanescente`, `livre`, `necessidade`, `reforco`, `disponivel_cancelar`…), com `precisam_reforco[]` (do prazo mais curto ao mais longo) e `com_sobra[]` (da maior sobra à menor). Cartão "Orçamento do exercício" no painel.
- Gráfico de execução: o **pago** aparece em verde até o previsto do mês e o que passa do previsto vira uma **sobrebarra vermelha** ("Pago acima do previsto") em cima do pago.
- `numeros`: `contratos_ativos`, `contratos_a_vencer`, `contratos_encerrados`, `valor_global_ativos`, `base_mensal_ativos`.
- `empresas[]` e `contratos[]`: opções dos filtros (`id`, `rotulo`).
- `atualizado_em`: instante do cálculo (a tela mostra "Atualizado às HH:MM").
- **Blocos de fluxo** (mesmos filtros e escopo; implementação em `painel_fluxo.py`). Competências de **carga histórica** e **anteriores ao corte de alertas** ficam de fora.
  - **Etapas e prazos de referência:** cada etapa é medida em dias corridos (fuso de São Paulo) do fim da etapa anterior até a sua conclusão:
    - medição: do fim do período (ou da criação, nas diferenças) até a conclusão; referência `dias_atraso`;
    - avaliação: da medição; nota fiscal: da avaliação (ou da medição, sem avaliação);
    - retenção e checklist (em paralelo): da nota fiscal; CADIN: da última entre retenção e checklist;
    - consolidado: do CADIN; Ordem Bancária: do consolidado (ou da etapa anterior que houver, no caminho curto). Na OB, a referência é o **vencimento do pagamento** (NF + prazo) quando há; senão, `prazo_etapa_ob_dias`.
    - Prazos nos [Parâmetros de Contratos](contratos-parametros.md) (`prazo_etapa_*_dias`).
  - `indicadores` (`IndicadoresPainel`): `contratos_ativos`, `valor_global_ativos`, `percentual_pago` (pago ÷ previsto do exercício), `percentual_previsto_ate_hoje` (parte do previsto que vence até o mês atual), `competencias_em_andamento` e `valor_em_andamento` (período encerrado e não concluídas; antes da medição, o valor é o **previsto do mês**), `competencias_atrasadas` (etapa atual além da referência), `atrasadas_criticas` (excesso maior que a própria referência), `contratos_a_vencer`, `obs_para_conferir` (ver [integracao-sigeo.md](integracao-sigeo.md)).
  - `etapas[]` (`EtapaPainel`): `etapa`, `rotulo`, `no_prazo`, `atrasadas`, `valor`. Cada competência conta **uma vez**, na etapa aberta mais atrasada.
  - `gargalos[]` (`GargaloEtapa`): `etapa`, `rotulo`, `dias_medios` (média das competências que **concluíram** a etapa no exercício; nula sem dados), `referencia`, `quantidade`.
  - `atencao[]` (`CompetenciaAtencao`, até 30): competências atrasadas, mais dias além do prazo primeiro. Campos: `contrato_id`, `contrato_numero`, `contrato_apelido`, `empresa`, `competencia`, `etapa`, `etapa_rotulo`, `valor`, `dias_na_etapa`, `referencia`, `excesso`, `gravidade` (`alta` se `excesso > referencia`), `pendencia` (texto para o usuário) e `rota`.

## `GET /api/contratos/painel/lista`

A tabela por trás de cada elemento do painel. Exige ACL `contratos` ≥ `LEITURA`; mesmo escopo e mesmos filtros do painel (`exercicio`, `empresa_id`, `contrato_id`).

| Parâmetro | Obrigatório | Descrição |
|---|---|---|
| `recorte` | sim | `andamento` (competências em andamento), `atrasadas`, `etapa` (em andamento na `etapa`), `gargalo` (concluíram a `etapa` no exercício, com os dias que levaram), `execucao` (previsto, medido e pago por contrato), `a_vencer` (contratos vencendo em 90 dias) |
| `etapa` | em `etapa` e `gargalo` | `medicao`, `avaliacao`, `nota_fiscal`, `retencao`, `checklist`, `cadin`, `consolidado`, `ordem_bancaria` |

Resposta `200` (`ListaPainel`): `recorte`, `titulo`, `descricao`, `tipo` (`competencias` ou `contratos`) e a lista correspondente:
- `competencias[]` (`CompetenciaAtencao`, mesmo formato de `atencao`; `gravidade` também pode ser `no_prazo`; em `gargalo`, `dias_na_etapa` é o tempo que a etapa levou e `pendencia` diz "Concluída em dd/mm/aaaa");
- `contratos[]` (`ContratoPainelLinha`): `contrato_id`, `numero`, `apelido`, `empresa`, `situacao`, `data_fim`, `dias_restantes`, `valor_global`, `previsto`, `medido`, `pago`, `percentual_pago`, `rota`.

Erros: `400` (`invalido`) sem `etapa` nos recortes que a exigem; `422` com `recorte` ou `etapa` fora da lista.

Exemplo: `GET /api/contratos/painel/lista?recorte=etapa&etapa=ordem_bancaria&exercicio=2026`.

## `GET` e `POST /api/contratos/verificar-documento`

Verificação de autenticidade do **documento consolidado** da competência. Só ele leva, no fim, uma **Folha de autenticação** (memória de cálculo, relatório de avaliação e demais emissões intermediárias **não** levam; os registros antigos dessas emissões continuam verificáveis) com o código de verificação (16 caracteres do SHA-256 do conteúdo, em grupos de 4), o SHA-256 completo, quem gerou e quando, e a lista de quem tinha dado ciência. Cada documento é registrado em `contratos_documentos_autenticados` (migração `c5e8a2b6d9f1`) com o SHA-256 do arquivo completo.

- `GET …?codigo=` (ACL `contratos` ≥ LEITURA): mostra o registro (tipo, contrato, competência, quem gerou, quando, ciências). Aceita o código com ou sem hífens e em qualquer caixa. O código sozinho não prova que o arquivo é o original.
- `POST …` (`multipart/form-data`, `arquivo` PDF): válido só se o SHA-256 do arquivo for exatamente o de um documento gerado pelo sistema; arquivo alterado devolve `valido=false`.
- Resposta (`VerificacaoDocumento`): `valido`, `motivo` e `documento` (`tipo`, `contrato_id`, `contrato_numero`, `competencia`, `gerado_por`, `gerado_em`, `codigo`, `sha256`, `ciencias[]`).
- **Não é assinatura digital.** A via assinada pela contratada continua sendo feita fora (gov.br) e enviada de volta na etapa de avaliação, que agora mostra os passos (baixar, assinar, enviar).
- No Angular: tela `/contratos/verificar` e o link "Verificar documento" na etapa de avaliação.

## `GET /api/contratos/calendario`

Calendário de vencimentos: os prazos dos contratos numa lista por data.

- **Acesso:** ACL `contratos` ≥ LEITURA (quem lê vê todos os contratos). Contratos encerrados e suspensos ficam de fora.
- **Parâmetros:** `de` e `ate` (obrigatórios, AAAA-MM-DD, período de até 366 dias, `422` se maior ou invertido); `meus=true` (só contratos em que o usuário é criador ou integrante vigente da equipe); `contrato_id`; `empresa_id`; `tipos` (separados por vírgula; `422` para tipo desconhecido).
- **Resposta (`Calendario`):** `de`, `ate` e `eventos[]` em ordem de data, hora e gravidade. Cada evento: `data`, `hora` (opcional, horário de São Paulo), `tipo`, `contrato_id`, `contrato_numero`, `contrato_apelido`, `rotulo`, `rota` (tela do Angular), `severidade` (`alta`, `media`, `info`), `competencia_id` e `valor` (opcionais).
- **Tipos:** `vigencia_fim` (fim da vigência atual; `alta` em até 30 dias, `media` em 31 a 60, `info` depois); `vigencia_maxima` (limite da vigência máxima, quando não há mais meses prorrogáveis); `reajuste` (cada mês de reajuste, a partir do primeiro aniversário, sem reajuste aberto; `media` se já passou); `pagamento_nf` (data da NF + prazo; `alta` se vencido, `media` em até 5 dias); `prazo_nf_48h` (nome mantido por compatibilidade: fim do prazo de contestação em dias úteis a contar do e-mail único da medição; nas competências enviadas antes dessa regra, conclusão da medição + 48 h; só até a NF ser juntada; com hora); `validade_documento` (`validade_ate` do documento do checklist, o mais distante de cada nome; `alta` em até 15 dias, `media` em até 30); `medicao_atrasada` (30 dias depois do fim do período sem medição concluída); `empenho_insuficiente` (fim do período da próxima competência a medir, com o valor que falta em `valor`); `tarefa_contrato` (prazo das tarefas abertas geradas pelos contratos, **só para quem pode ver a tarefa**, não pela regra aberta de Contratos).
- Competências anteriores ao corte de alertas do contrato não geram eventos. Nada é gravado.
- No Angular: tela `/contratos/calendario` (atalho "Calendário" no cabeçalho do módulo), com filtros "Só meus contratos" e por tipo, visões de mês e semana, e clique abrindo a tela do assunto.

## `GET /api/contratos/painel/vigencias`

Painel de vigências, que alimenta a aba **Vigências**. Traz uma linha do tempo de vigência por contrato vigente.

- **Autorização:** ACL `contratos` ≥ LEITURA (senão `403 acl_negado`).
- **Parâmetro opcional:** `empresa_id` (UUID), que filtra os contratos. As opções de `empresas` continuam todas.
- **Contratos que entram:** só os vigentes, isto é, `ativo` e `a_vencer`. Encerrados e suspensos ficam de fora.
- **Ordem:** do que vence primeiro ao último (`data_fim`, depois `numero`).

### Resposta `200 OK`: `PainelVigencias`

| Campo | Tipo | Descrição |
|---|---|---|
| `hoje` | date | Data de referência dos cálculos |
| `contratos` | `VigenciaContratoPainel[]` | Uma linha por contrato vigente |
| `empresas` | `OpcaoFiltro[]` | Empresas com contrato vigente (filtro) |

`VigenciaContratoPainel`:

| Campo | Descrição |
|---|---|
| `contrato_id`, `numero` | Identificação |
| `rotulo`, `empresa` | Apelido (ou razão social, se não houver apelido) e razão social |
| `situacao` | `ativo` ou `a_vencer` (termina em até 90 dias) |
| `data_inicio`, `data_fim` | Início do contrato e fim da vigência atual: os extremos da linha do tempo |
| `dias_restantes` | Dias corridos de hoje até `data_fim` (0 = vence hoje) |
| `data_limite_maxima`, `meses_prorrogaveis` | Limite pela vigência máxima e quantos meses ainda cabem (0 = no limite) |
| `vigencias[]` | `sequencia`, `inicio` e `fim` da vigência inicial e de cada prorrogação |
| `reajustes[]` | Meses de referência dos reajustes concluídos |

```json
{
  "hoje": "2026-09-28",
  "contratos": [{
    "contrato_id": "…", "numero": "022/2024", "rotulo": "Gerador", "empresa": "Manutesp Ltda.", "situacao": "a_vencer",
    "data_inicio": "2026-03-26", "data_fim": "2026-11-25", "dias_restantes": 58,
    "data_limite_maxima": "2036-03-25", "meses_prorrogaveis": 112,
    "vigencias": [{ "sequencia": 1, "inicio": "2026-03-26", "fim": "2026-11-25" }], "reajustes": []
  }],
  "empresas": [{ "id": "…", "rotulo": "Manutesp Ltda." }]
}
```

## `GET /api/contratos/relatorios/notas-empenho?formato=xlsx|pdf`

Relatório Executivo de Notas de Empenho: todas as NEs de todos os contratos, com valor inicial, consumido e saldo. **SuperRoot.**

## `GET /api/contratos/relatorios/previsao-orcamentaria`

Exportar Previsão Orçamentária consolidada. **SuperRoot.**

Parâmetros:
- `exercicio`;
- `formato` (`xlsx`/`pdf`);
- seções: `resumo_anual`, `detalhamento_mensal`;
- cenários em elaboração somados à previsão: `cenario_reajustes`, `cenario_aditamentos`, `cenario_supressoes`, `cenario_prorrogacoes`.

O resumo anual traz uma linha por contrato: previsto, uma coluna por cenário e o total. O detalhamento traz os 12 meses.

## Modelos globais (`/api/contratos/modelos`)

Checklists e formulários reutilizáveis, que a tela copia para o contrato como uma nova versão inativa. As cópias não mudam quando o modelo muda.

| Método e caminho | Autorização | Descrição |
|---|---|---|
| `GET /api/contratos/modelos?tipo=&somente_ativos=true` | ACL `contratos` ≥ LEITURA | `LeituraModelo[]` (`id`, `tipo`, `nome`, `conteudo`, `ativo`, `atualizado_em`) |
| `GET /api/contratos/modelos/portaria/placeholders` | ACL `contratos` ≥ LEITURA | `[{ nome, descricao, da_anterior }]`: lista fechada de placeholders das máscaras de portaria |
| `POST /api/contratos/modelos` | SuperRoot (checklist e formulário); SuperRoot ou controle total em Contratos (portaria) | `{ "tipo": "portaria", "nome", "variante": "com_anterior"\|"sem_anterior", "html", "ativo" }` (veja [contratos-portarias.md](contratos-portarias.md#máscaras)), `{ "tipo": "checklist", "nome", "itens": [{ "nome", "observacao", "obrigatorio" }] }` ou `{ "tipo": "formulario", "nome", "definicao": {…} }` → `201` |
| `PUT /api/contratos/modelos/{modelo_id}` | idem (por tipo) | Altera (o tipo não muda) |
| `DELETE /api/contratos/modelos/{modelo_id}` | idem (por tipo) | `204` |

`conteudo` do checklist: `{ "itens": [...] }`. Do formulário: a mesma `definicao` do formulário do contrato.

## Consumo no Angular

- **Painel ao vivo** (`/contratos/painel`), **sem rolagem**: o painel ocupa exatamente a altura que sobra na janela (mínimo 560 px). Recarrega sozinho a cada **1 minuto** (pausa com a aba escondida e atualiza ao voltar), mostra relógio e "Atualizado às" (vira "Sem conexão" se uma atualização falhar, mantendo os dados) e tem os botões **Pausar** (carrossel) e **Tela cheia** (Fullscreen API no contêiner do painel: some a barra lateral, os filtros viram texto, a fonte cresce para TV; Esc sai).
  - Fixos no alto: filtros, atalhos "Minhas pendências" e "Alertas de risco" (com a contagem) e os 6 indicadores.
  - Carrossel (`app-carrossel`, o mesmo do Painel Executivo; 20 s por slide, para com o mouse em cima): 1) "Onde estão as competências" como **fluxo em colunas** (uma coluna por etapa, na ordem do processo: quantidade em destaque, barrinha com a **proporção atrasada dentro da etapa**, situação e valor) e, embaixo, "Gargalos" em **% do prazo usado** (dias médios ÷ prazo de referência; uma única linha em 100%, eixo de 25 em 25%, texto "20,8d de 30d"; âmbar acima de 100%), ocupando a altura do slide; 2) execução acumulada (linha previsto × pago) e alertas; 3) "Competências que exigem atenção", em páginas de 6 linhas (um slide por página); 4) orçamento executivo.
  - **Tudo é clicável e leva a uma tabela** (`/contratos/painel/lista`, todas as colunas ordenáveis, a linha inteira abre o detalhe): execução e gráfico → `execucao`; em andamento → `andamento`; atrasadas e "Ver todas" → `atrasadas`; vencendo em 90 dias → `a_vencer`; cada barra de etapa → `etapa`; cada barra de gargalo → `gargalo`. Contratos ativos e OB para conferir abrem a carteira (com o filtro). Alertas e linhas da atenção abrem a competência ou o contrato.
- Gráficos (`app-grafico`, em todos os painéis): linhas de guia sutis também no eixo das categorias.

- `/contratos/painel`: tela do painel e **tela inicial do módulo**. O item Módulos → Contratos da barra lateral abre aqui e continua destacado em todas as telas sob `/contratos`. **Minhas pendências** e **Alertas de risco** aparecem como resumos clicáveis (título e total de `minhas_pendencias` / `alertas`). O clique abre `/contratos/minhas-pendencias` e `/contratos/alertas-de-risco`, com uma ocorrência por cartão.
- `/contratos/vigencias`: aba **Vigências**, ao lado de "Painel" no cabeçalho do módulo.
  - Uma linha por contrato, com um trilho de **mesma largura em todas as linhas**, em escala própria (de `data_inicio` a `data_fim`).
  - Os blocos de vigência (inicial e prorrogações) ficam separados por filete. O preenchimento vai até hoje, e marcas verdes indicam os reajustes.
  - A cor segue `dias_restantes`: vermelho até 90 dias, âmbar até 180 e azul acima disso.
  - Filtro de empresa.
- `/contratos`: botões **Exportar Previsão Orçamentária** e **Relatório Executivo de Notas de Empenho**, só para o SuperRoot.
- `/contratos/modelos`: modelos globais; checklists e formulários só para o SuperRoot, máscaras de portaria também para quem tem controle total em Contratos (a tela mostra só as portarias a esses).
