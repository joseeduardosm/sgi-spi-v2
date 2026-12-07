# Endpoints do contrato (`/api/contratos`)

Tag no OpenAPI: **Contratos**. Implementação: `backend/app/api/routes/contratos/contratos.py`, `backend/app/services/contratos/servico_contratos.py` e os cálculos em `backend/app/services/contratos/calculos.py`.

## Finalidade

Carteira de contratos, cadastro e edição (dados, processos SEI, equipe e itens financeiros), detalhe com vigências e saldos, documentos importantes e histórico de alterações por campo.

## Regras gerais

- **Autorização:**
  - **Leitura:** ACL `contratos` ≥ `LEITURA`.
  - **Cadastro:** ACL `contratos` ≥ `MODIFICACAO`. Quem cadastra vira o **criador**.
  - **Alteração e anexos (pode editar):** ser SuperRoot, ter **controle total** em Contratos (qualquer contrato; faz tudo sobre o contrato, como um SuperRoot do módulo: itens com execução gerada, previsão selada, desfazer prorrogação, reabrir competência, propor/cancelar correção de itens e **registrar ciência** em qualquer etapa, com o papel `administrador` mesmo sem ser da equipe), o criador ou integrante **vigente** da equipe. Sem esse vínculo: `403 acesso_negado`. Os seis papéis da equipe têm os mesmos poderes.
  - **Mesmos poderes:** equipe vigente, criador, controle total e SuperRoot têm os **mesmos poderes sobre o contrato**, sem exigir nível de ACL além do acesso ao módulo (ACL `contratos` ≥ `LEITURA`; quem está na equipe não precisa de `MODIFICACAO`), em tudo: itens com execução gerada, previsão selada, desfazer prorrogação, reabrir etapa, zerar competência, correção de itens (propor, votar e cancelar; o autor não vota, a correção só é aplicada com o voto de **toda a equipe vigente** ou de quem tem controle total, e uma reprovação a cancela) e ciência (`administrador` para quem não tem papel na equipe). `permissoes.pode_administrar` é verdadeiro para todos eles.
  - **Exclusão:** controle total em Contratos (qualquer contrato) ou o **criador** e o **integrante da equipe vigente** do contrato, sem exigir `MODIFICACAO` (qualquer um dos seis papéis; `403 acesso_negado` nos demais). `permissoes.pode_excluir` diz se o botão aparece; `permissoes.pode_administrar` é SuperRoot/controle total.
- **Número:** formato livre (ex.: `012/2026`, `CT-45/2025`, `20214514`), até 60 caracteres, sem espaços nas pontas.
  - É **único** sem diferenciar maiúsculas. No padrão `NNN/AAAA`, `1/2026` e `001/2026` também contam como o mesmo número (`409`).
  - `sequencial` e `ano` são preenchidos só quando o número segue `NNN/AAAA` (nulos nos demais). Servem para a ordenação da carteira e para `GET /proximo-numero`, que sugere o maior sequencial do ano + 1.
  - Nos nomes de arquivo (`DFD_SPI_…`, `ITENS_SPI_…`, memórias), o número entra com os caracteres que não são letra ou dígito trocados por `_` (`012/2026` → `012_2026`).
- **Datas:** `data_fim` = `data_inicio` + vigência inicial − 1 dia (ex.: 01/01/2026 + 12 meses = 31/12/2026). Depois de uma prorrogação, a data inicial e a vigência inicial ficam bloqueadas.
- **Vigência máxima** ≥ vigência inicial e ≥ soma das vigências já registradas.
- **Situação** (calculada, não gravada): `encerrado` depois do fim da vigência atual; `a_vencer` a até 90 dias do fim; senão `ativo`. `situacao_forcada` (ex.: `suspenso`) prevalece.
- **Valores** (calculados, não gravados):
  - `subtotal_mensal` do item = quantidade mensal × valor unitário;
  - `base_mensal` = soma dos subtotais dos itens **contínuos**;
  - `valor_global` = valor da **vigência atual**, somado **mês a mês**: contínuos = quantidade do mês × preço do mês × fator 30/360 (quando o item calcula pró-rata; o "Sempre integral" paga o mês cheio) ou, no mês parcial, a quantidade definida em "Configurar meses parciais" (`/meses-parciais`), a mesma regra da medição; sob demanda = apontamentos × preço do mês + limite ainda não apontado × preço do último mês. Assim, reajustes e aditamentos/supressões só alteram os meses a partir do seu efeito, e o valor global sobe exatamente o impacto do aditamento (CT-2, decisão de 2026-12-07). O formulário de edição mostra só uma estimativa (preço atual × meses).
- **Itens:**
  - contínuo exige `quantidade_mensal > 0`; sob demanda exige `quantidade_total > 0`;
  - os quatro códigos orçamentários (classe, ND, SIAFÍSICO e CATMAT/CATSER) são obrigatórios;
  - um item salvo pode mudar a `descricao` (e os demais campos) direto; `tipo` e `calcula_pro_rata` só mudam pela **correção de itens**, aprovada pela equipe (`400` se vierem diferentes no `PUT`);
  - item com quantidade executada não pode ser excluído;
  - a ordem da lista enviada é a ordem dos itens;
  - depois de geradas as competências de execução, itens e ordem são alterados por quem edita o contrato (equipe vigente, criador, controle total ou SuperRoot, todos com os mesmos poderes).
- **Equipe:** um usuário ativo por papel (`gestor`, `gestor_suplente`, `fiscal_administrativo`, `fiscal_administrativo_suplente`, `fiscal_tecnico`, `fiscal_tecnico_suplente`). Trocar o designado encerra a designação anterior, que fica no histórico.
- **Concorrência:** o `PUT` exige a `versao` lida no detalhe. Se outra pessoa salvou antes: `409 conflito`.
- **Valores decimais** são enviados e recebidos como **texto** (`"1234.50"`): dinheiro com 2 casas, **preço unitário dos itens com até 4** (sai com 4, ex.: `"0.0750"`) e quantidades com 4.
- **Auditoria:** `contrato.criar`, `contrato.alterar` (campos "de → para"), `contrato.equipe.alterar`, `contrato.itens.alterar`, `contrato.documento.enviar` e `contrato.excluir`, com `alvo_tipo = contrato`.

## Schemas

### `GravacaoContrato` (requisição)

| Campo | Tipo | Obrigatório | Regras |
|---|---|---|---|
| `numero` | string | sim | Formato livre, 1 a 60 caracteres; único (ver regras acima) |
| `empresa_id` | uuid | sim | Empresa ativa (um contrato existente pode manter uma empresa já inativada) |
| `apelido` | string | não | Até 200 |
| `autoridade_despacho_id` | inteiro | não | Usuário ativo que autoriza o pagamento no despacho do consolidado (`400` se inexistente ou inativo); sai em `DetalheContrato.autoridade_despacho` (`{id, nome, cargo, departamento}`) |
| `objeto` | string | sim | 1 a 4000 |
| `data_inicio` | date | sim | |
| `vigencia_inicial_meses` | integer | sim | 1 a 600 |
| `vigencia_maxima_meses` | integer | sim | ≥ vigência inicial |
| `periodicidade_meses` | integer | sim | 1, 2, 3, 6 ou 12 |
| `mes_reajuste` | integer | sim | 1 a 12 |
| `liberar_todas_competencias` | boolean | não (padrão `false`) | Quando `true`, a medição de uma competência pode ser feita antes do fim do período (sem a trava do 1º dia do mês seguinte); aparece também no detalhe do contrato e no histórico de alterações. Migração `2183de7ec74a` |
| `permite_medicao_adicional` | boolean | não (padrão `false`) | Quando `true`, qualquer competência do contrato pode receber **medições adicionais** (outra medição e outro pagamento no mesmo mês; ver [contratos-execucao.md](contratos-execucao.md)); aparece também no detalhe do contrato e no histórico de alterações. Migração `d8e2f6b0a4c5` |
| `alertas_a_partir_de` | date | não | **Desconsiderar alertas a partir de**: competências anteriores a esta data não geram alertas, pendências nem avisos de atraso. Vale a **maior** entre ela e o corte global de 09/2026; nula = só o corte global. Migração `b2e6a0d4f8c1` |
| `sei_gestao_numero`, `sei_execucao_numero` | string | sim | Até 100 |
| `sei_gestao_link`, `sei_execucao_link` | string | sim | `http(s)://…`, até 1000 |
| `situacao_forcada` | string \| null | não | `ativo`, `a_vencer`, `encerrado`, `suspenso` |
| `equipe` | `GravacaoEquipe` | não | Um id de usuário (ou nulo) por papel. No **cadastro** define a equipe inicial; na **alteração** (`PUT`), **ninguém** a troca, nem o SuperRoot: a equipe enviada precisa ser igual à vigente (`400` "A equipe do contrato só muda por portaria…"), pois a equipe muda só por [portaria de designação](contratos-portarias.md). A tela de edição nem mostra os campos da equipe |
| `itens` | `GravacaoItem[]` | não | Lista completa, na ordem de exibição |
| `versao` | integer | no `PUT` | Versão lida no detalhe |

`GravacaoItem`: `id` (nulo = novo), `descricao` (1 a 1000), `tipo` (`continuo`/`sob_demanda`), `calcula_pro_rata` (`true` = com pró-rata, `false` = sempre integral), `unidade_fornecimento` (Unidade de Fornecimento - UF, opcional, até 50), `codigo_classe`, `codigo_natureza_despesa`, `codigo_siafisico`, `codigo_catmat_catser` (obrigatórios, até 80), `quantidade_mensal`, `quantidade_total` (até 4 casas), `valor_unitario` (até **9 casas** e 9 dígitos inteiros, ex.: `0.075` ou `0.000075`; 10 casas ou mais → `422`). O preço é devolvido com as 9 casas (`"0.075000000"`) e usado sem arredondar no reajuste, na repactuação e nas competências; os totais (subtotal, base mensal, valor global, medição, valor a pagar) continuam arredondados em centavos.

### Respostas

- `ResumoContrato`: `id`, `numero`, `apelido`, `empresa_razao_social`, `objeto`, `data_inicio`, `data_fim`, `situacao`, `base_mensal`, `valor_global`, `criador_id`, `competencia_atual`, `competencias_em_andamento`, `sem_competencias` e `obs_para_conferir`.
  - **`obs_para_conferir`** (marcador amarelo **"OB para conferir"**): competências esperando a OB em que a conferência do SIGEO achou uma OB mas não pôde juntá-la sozinha (`ob_sigeo_pendencia` preenchida; ver [integracao-sigeo.md](integracao-sigeo.md)). Lista de `{identificador, rotulo}`. Na tela, o chip vai na linha da competência; se ela não tem linha (anterior ao corte dos marcadores), ganha uma linha própria. Leva à execução da competência.
  - **Filtro `ob_para_conferir=true`** (caixa "OB para conferir" ao lado de "Meus contratos"): só os contratos com ao menos uma competência nessa situação. Vale também na exportação e no anterior/próximo.
  - **`competencias_em_andamento`** (marcadores da coluna **Competência** da carteira): **todas** as competências já iniciadas (medição iniciada ou etapa além da medição; `situacao = em_andamento`), regulares ou de diferença de reajuste, de **agosto/2026 em diante** (as anteriores não têm marcador), da mais antiga à mais nova. Cada uma é uma **linha** de marcador `(MM/AAAA · etapa)` (etapas abertas juntas, como retenção e checklist, na mesma linha, separadas por "+"), mais "Atrasada" quando for o caso. Mesma forma de `competencia_atual`. Lista vazia quando nenhuma foi iniciada.
  - **`competencia_atual`**: a competência **regular ou de diferença de reajuste mais antiga ainda não concluída**, a partir do corte dos marcadores (parâmetro `corte_marcadores_a_partir_de`, 01/08/2026 de início; é um corte só dos marcadores, diferente do de pendências/alertas `corte_alertas_a_partir_de`; ver [contratos-parametros.md](contratos-parametros.md)) e sem as medições adicionais. Usada só quando não há competência em andamento ("08/2026 · Medição · Disponível"). Traz `identificador` (rota `/contratos/{id}/execucao/{identificador}`), `rotulo`, `situacao` (`pendente`: o período não terminou; `disponivel`: liberada sem medição iniciada; `em_andamento`), `etapas` (etapas abertas agora, até três depois da nota fiscal) e `atrasada` (medição não concluída há mais de `dias_atraso` (30) dias do fim do período, o critério dos alertas). `null` quando não há competência em aberto ("Em dia"); `sem_competencias = true` quando a execução ainda não foi gerada. Os campos vêm das competências já carregadas na página, sem consulta extra por contrato; `DetalheContrato` os herda.
- `PaginaContratos`: `itens`, `total`, `pagina`, `tamanho_pagina`.
- `DetalheContrato` = `ResumoContrato` +
  - `sequencial`, `ano` e `empresa` (`OpcaoEmpresa`);
  - `data_fim_prazo_inicial`, `data_limite_maxima`, `vigencia_inicial_meses`, `vigencia_maxima_meses`, `periodicidade_meses`, `mes_reajuste`;
  - os quatro campos SEI e `situacao_forcada`;
  - `vigencias` (`[{sequencia, inicio, fim, meses}]`);
  - `itens` (`LeituraItem`: dados do item + `quantidade_total` da vigência atual, `quantidade_original` (teto inicial do item sob demanda), `quantidade_executada`, `quantidade_disponivel`, `subtotal_mensal`, `vigencia_meses`);
  - `equipe` (`[{papel, usuario_id, nome, login, desde}]`, só as designações vigentes);
  - `criador_nome`, `permissoes` (`{pode_editar, pode_excluir, pode_administrar, pode_gerir_autoridades, pode_editar_processo_financeiro}`; `pode_administrar` é **só** SuperRoot ou controle total em Contratos, e é o que mostra a aba **Eventos**, cuja rota também exige controle total; estar na equipe ou ter criado o contrato não basta), `versao`, `criado_em`, `atualizado_em`.
- `LeituraDocumento`: `codigo`, `numero` (`"012"`), `titulo`, `anexado`, `nome_arquivo`, `tamanho`, `enviado_em`, `enviado_por_nome`.
- `AlteracaoCampo`: `campo`, `de`, `para`, `autor`, `ocorrido_em`.

---

## `GET /api/contratos`

`PaginaContratos`, com os mais recentes primeiro. **Só traz os contratos que o usuário criou ou em que integra a equipe vigente**; o administrador de Contratos (controle total) e o SuperRoot veem a carteira inteira (o mesmo escopo vale para `/vizinhos`). Parâmetros: `busca` (número `012/2026`, empresa, apelido ou objeto), `pagina` e `tamanho_pagina` (padrão 25, máximo 100) e `meus=true` (só os contratos em que o usuário integra a equipe vigente; a tela lembra a escolha da caixa "Meus contratos").
- **Pedido ao DOF:** `POST /api/contratos/{id}/processo-financeiro/pedido` avisa o Financeiro (e-mail e sino) e grava no contrato `processo_financeiro_pedido_por` e `processo_financeiro_pedido_em` (migração `a7c1e5b9d3f6`); o formulário mostra "Pedido feito em dd/mm/aaaa hh:mm por Fulano" sob o campo, para quem edita e para o DOF.
- **Origem da contratação e garantia** (migração `e2a6c0d4f8b1`; todos opcionais): `modalidade_contratacao` (`""` não informada, `licitacao`, `dispensa`, `inexigibilidade`: define a Declaração de Atendimento da prorrogação, Anexo II para licitação e Anexo III para contratação direta), `exige_garantia`, `garantia_modalidade` (`caucao_dinheiro`, `titulos_divida_publica`, `fianca_bancaria`, `seguro_garantia`, `titulo_capitalizacao`, ou vazio), `garantia_percentual` (0 a 100), `garantia_valor`, `garantia_emissor` (seguradora ou instituição financeira), `garantia_cnpj_emissor` (só dígitos são gravados), `garantia_apolice`. Valor fora da lista: `422`. Auditados no histórico. A tela de edição tem o bloco **Contratação e garantia**.
- **Processo Financeiro** (`processo_financeiro`, opcional, até 60): o `COD_PROCESSO` das ordens bancárias no SIGEO. Com ele a conferência diária conclui sozinha a etapa da OB ([integracao-sigeo.md](integracao-sigeo.md)). Auditado no histórico; aceito na importação XLSX pela linha "Processo Financeiro" (opcional).
- **Exportar:** `GET /api/contratos/exportar?formato=pdf|xlsx` com os mesmos `busca`, `meus`, `ob_para_conferir`, `ordenar_por` e `direcao` da carteira e o mesmo escopo do usuário: nº do contrato, apelido, empresa, base mensal, início e fim da vigência, com o total da base mensal. Na tela, botões "Exportar PDF" e "Exportar XLSX" ao lado da busca.
- **Anterior/próximo:** `GET /api/contratos/{contrato_id}/vizinhos` com os mesmos `busca`, `meus`, `ob_para_conferir`, `ordenar_por` e `direcao` da carteira devolve `{anterior_id, proximo_id, posicao, total}` (`VizinhosContrato`), para os botões ‹ › do detalhe. Fora da lista, `posicao` vem nula. ACL `contratos` ≥ LEITURA.
- **Ordenação:** `ordenar_por` (`numero` — padrão —, `empresa`, `data_inicio`, `data_fim`, `situacao`, `base_mensal` ou `valor_global`) e `direcao` (`desc` — padrão — ou `asc`); valor fora da lista → `422`. A ordem padrão (`numero` decrescente: ano e sequencial, do mais recente ao mais antigo) é feita no banco. Qualquer outra carrega os contratos da busca, ordena pelos valores já calculados (a situação, pelo rótulo: ativo, a vencer, encerrado, suspenso; a empresa, sem diferenciar maiúsculas) e só então pagina; os empates seguem a ordem padrão. Na tela, os títulos das colunas da carteira são botões (clicar ordena; clicar de novo inverte) e o apelido aparece em **caixa alta** abaixo do número.

## `GET /api/contratos/proximo-numero?ano=2026`

```json
{ "numero": "013/2026", "sequencial": 13, "ano": 2026 }
```

## `GET /api/contratos/opcoes-usuarios`

`OpcaoUsuario[]` com os usuários ativos do portal, para os papéis da equipe. Parâmetros `busca` e `limite` (padrão 20). Exige ACL `contratos` ≥ `MODIFICACAO`. Não exige acesso ao módulo Usuários.

## `GET /api/contratos/{contrato_id}`

`DetalheContrato`. `404 nao_encontrado`.

## `POST /api/contratos`

Resposta **`201`**: `DetalheContrato`.

```json
{
  "numero": "013/2026",
  "empresa_id": "5d1c…",
  "apelido": "Limpeza sede",
  "objeto": "Serviços contínuos de limpeza predial",
  "data_inicio": "2026-01-01",
  "vigencia_inicial_meses": 12,
  "vigencia_maxima_meses": 60,
  "periodicidade_meses": 1,
  "mes_reajuste": 1,
  "sei_gestao_numero": "SPI-PRC-2026/00001",
  "sei_gestao_link": "https://sei.sp.gov.br/…",
  "sei_execucao_numero": "SPI-PRC-2026/00002",
  "sei_execucao_link": "https://sei.sp.gov.br/…",
  "equipe": { "gestor": 12, "fiscal_tecnico": 31 },
  "itens": [
    { "descricao": "Posto de limpeza", "tipo": "continuo", "calcula_pro_rata": true, "codigo_classe": "01",
      "codigo_natureza_despesa": "339039", "codigo_siafisico": "123", "codigo_catmat_catser": "456",
      "quantidade_mensal": "2", "valor_unitario": "1000.00" }
  ]
}
```

Erros: `409 conflito` (número já usado); `400 invalido` (empresa inativa ou inexistente, usuário da equipe inexistente ou inativo); `422` (formato, vigências, quantidades do item).

## `PUT /api/contratos/{contrato_id}`

Mesmo corpo, com `versao` e o `id` de cada item existente. Resposta `200`: `DetalheContrato` com a nova `versao`. Erros:
- `404`;
- `403 acesso_negado`: sem vínculo com o contrato;
- `409 conflito`: número já usado, ou `O contrato foi alterado por outra pessoa depois que você o abriu…`;
- `400 invalido`: item mudou nome, tipo ou faturamento; item com execução excluído; datas bloqueadas pela prorrogação; itens bloqueados pela execução;
- `422`.

## `DELETE /api/contratos/{contrato_id}`

Resposta **`204`**. Exige ACL ≥ `MODIFICACAO`; excluir contrato de outra pessoa exige controle total (`403`). Remove o contrato e seus dependentes; **todos** os PDFs e arquivos gerados ligados ao contrato (documentos, execução, reajuste, prorrogação, alterações) passam a excluídos (exclusão lógica). Erro: `404`.

## `GET /api/contratos/{contrato_id}/historico`

`AlteracaoCampo[]`, do mais recente para o mais antigo. A tela filtra por `campo` para montar o ícone de histórico de cada campo. Os campos de equipe aparecem como `equipe.<papel>`, com os nomes.

## `GET /api/contratos/{contrato_id}/pagamentos`

Pagamentos do contrato em **Documentos Importantes**, do mais recente ao mais antigo: um item **"Pagamento MM/AAAA"** por competência com OB/PD juntada na última etapa da execução, reunindo o **documento consolidado** (`consolidado`, nulo em competências antigas sem consolidado) e a **OB/PD** (`ob`), nessa ordem com a data em que a OB foi juntada (`juntado_em`). Os arquivos baixam por `GET /api/contratos/{contrato_id}/competencias/{competencia_id}/arquivos/{anexo_id}`. Exige ACL ≥ `LEITURA`. Erro: `404`.

## `GET /api/contratos/{contrato_id}/documentos`

`LeituraDocumento[]`: os 23 tipos do catálogo (001 DFD … 023 Termos de Recebimento), anexados ou não, e os termos aditivos de prorrogação (024 em diante). A aba é só um repositório: nenhuma etapa depende dela.

## `POST /api/contratos/{contrato_id}/documentos/{codigo}`

`multipart/form-data` com o PDF no campo `arquivo`. Aceita os códigos 1 a 23 e substitui o anexo anterior. Resposta `200`: `LeituraDocumento[]` atualizada. Erros:
- `400 invalido`: arquivo recusado (não é PDF, vazio, acima do limite) ou código fora do catálogo;
- `403`;
- `404`.

## `DELETE /api/contratos/{contrato_id}/documentos/{codigo}`

Limpa o documento: retira o PDF anexado e o documento volta a "Não anexado" na lista. O arquivo não é apagado do disco (o anexo é descartado logicamente), e a auditoria registra `contrato.documento.limpar` com o nome e o hash do arquivo. Aceita os códigos 1 a 23: os termos aditivos (024+) só saem desfazendo a prorrogação. Mesma autorização do envio (pode editar o contrato). Resposta `200`: `LeituraDocumento[]` atualizada. Erros:
- `400 invalido`: código fora do catálogo;
- `403`;
- `404`: contrato inexistente ou documento sem anexo.

Na tela, o botão **Limpar** fica ao lado de **Substituir** na aba "Documentos Importantes" e pede confirmação.

## `GET /api/contratos/{contrato_id}/documentos/{codigo}/arquivo`

O PDF, com o nome `PREFIXO_SPI_NNN_AAAA.pdf` (ex.: `CONTRATO_ASSINADO_SPI_012_2026.pdf`). `404` se não houver anexo.

## Consumo no Angular

- Serviço: `ContratosApiService` (`frontend/src/app/features/contratos/compartilhado/contratos-api.service.ts`).
- Telas: `/contratos` (carteira), `/contratos/novo` e `/contratos/:id/editar` (cadastro), e `/contratos/:id` (detalhe com abas).

## `GET /api/contratos/{contrato_id}/itens/pdf`

Relatório em PDF da aba **Itens** (A4 paisagem, gerado na hora, nada é gravado). Nome do arquivo: `ITENS_SPI_NNN_AAAA.pdf`.

- **Autorização:** ACL `contratos` ≥ LEITURA (senão `403 acl_negado`). Contrato inexistente: `404 nao_encontrado`.
- **Conteúdo:**
  - identificação: contrato, situação, contratada com CNPJ, vigência atual, periodicidade, processo SEI de execução e objeto;
  - totais da vigência atual: base mensal, valor global, aditamentos e supressões acumulados;
  - tabela dos itens com os mesmos números de `GET /api/contratos/{contrato_id}` (`itens[]`): nº, descrição, UF, tipo e faturamento, códigos (Classe · ND · SIAFÍSICO · CATMAT/CATSER), quantidade total, mensal, executada e disponível, valor unitário vigente, subtotal mensal (só contínuos) e meses da vigência.
- **Resposta `200 OK`:** `application/pdf` com `Content-Disposition: attachment`.
- **Angular:** botão **Relatório PDF** no cabeçalho da aba Itens (`/contratos/:id?aba=itens`), desabilitado sem itens.

## Grupo sistêmico "Equipes de contratos"

Ao cadastrar, alterar a equipe ou excluir um contrato, o sistema recalcula o setor sistêmico **Equipes de contratos** (ver [setores.md](setores.md)): quem integra a equipe de algum contrato entra; quem não integra mais nenhuma sai.
