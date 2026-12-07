# Endpoints da execução do contrato (`/api/contratos/{contrato_id}/…`)

Tag no OpenAPI: **Contratos: execução**. Implementação:
- rotas: `backend/app/api/routes/contratos/execucao.py`;
- serviços: `servico_configuracao_execucao.py` (checklists e formulários), `servico_competencias.py` (competências e etapas) e `documentos_execucao.py` (PDFs), em `backend/app/services/contratos/`.

## Finalidade

Configurar a execução (checklist de documentos mensais e formulário de avaliação), gerar as competências e levar cada uma da medição até a Ordem Bancária.

## Regras gerais

- **Autorização:**
  - **Leitura:** ACL `contratos` ≥ `LEITURA`.
  - **Gravação:** poder editar o contrato. Os seis papéis da equipe têm os mesmos poderes.
  - **Ciências:** integrantes **vigentes** da equipe e, **para efeito de teste**, o SuperRoot em qualquer contrato (a ciência dele fica com o papel `administrador`, exibido como "Administrador (teste)"). Vale para a medição, o ateste da avaliação, as alterações de quantitativos e a prorrogação. O SuperRoot também lança a avaliação inicial e a do gestor. O campo `integra_equipe` da resposta indica se o usuário pode registrar ciência e avaliar.
  - **Retenção de tributos:** além de quem edita o contrato e do SuperRoot, o **Financeiro**: quem tem **Modificação ou mais no recurso de ACL `financeiro`** (por usuário, setor ou perfil; configurável em Controle de acesso). Enquanto o recurso não tiver regras, vale o setor de `SETOR_FINANCEIRO` (padrão "Diretoria de Orçamento e Finanças") e filhos, como antes. A migração `a1c5e9b3d7f4` cria o recurso já com esse setor. Precisam de ACL `contratos` ≥ `LEITURA`.
  - **Reabrir etapa (e estornar pagamento):** o SuperRoot ou o **gestor vigente** do contrato (papel `gestor`, com ACL ≥ MODIFICACAO).
- **Versões de checklist e de formulário:** nascem inativas. Uma versão ativa não é editada nem excluída; para mudar, duplica-se.
  - Ativar o **checklist** não muda as competências já criadas: cada uma copia a versão ativa quando chega à etapa do checklist (documentos já anexados com o mesmo nome e os incluídos durante o processo são mantidos).
  - Ativar uma versão (checklist ou formulário) **só troca a versão ativa** e não toca em nenhuma competência: veja "Itens, formulário e checklist: copiados ao iniciar a etapa" abaixo. (Texto anterior, obsoleto: se já havia notas lançadas (inclusive a avaliação do gestor e as ciências), elas são descartadas, porque pertencem aos itens da versão antiga; a auditoria registra `avaliacoes_reiniciadas`.
- **Formulário:**
  - escala de notas em ordem crescente e sem repetição;
  - faixas de liberação (mínimo ≤ máximo; máximo nulo = sem teto; % do pagamento; `notas_zero` opcional, ver Avaliação);
  - grupos com itens cujos pesos somam 100%.
- **Geração das competências** (idempotente; "Atualizar" cria só as que faltam):
  - uma competência a cada `periodicidade_meses` meses **civis**, a partir do início de cada vigência, recortada pelas datas da vigência;
  - cada competência fotografa os itens (preço vigente no mês; prevista contínua com pró-rata 30/360 quando o item calcula pró-rata; prevista sob demanda = apontamentos da previsão), o checklist ativo e, se houver, o formulário ativo;
  - depois da geração, itens e ordem só mudam pelo SuperRoot;
  - um período que se **sobrepõe** a uma competência existente não é gerado. É o caso das competências migradas do SGI, que seguem o aniversário do contrato (ex.: 15/01 a 14/02; ver [../migracao-sgi.md](../migracao-sgi.md));
  - **mês dividido:** quando uma vigência termina no meio do mês, o mês gera **duas competências** (uma por vigência, cada uma com o seu preço e as suas NEs), identificadas como 1ª e 2ª parte.
- **Pré-requisitos** para gerar:
  - ao menos 1 item e 1 integrante da equipe;
  - previsão salva em cada vigência, se houver item sob demanda;
  - checklist ativo;
  - ao menos 1 NE com saldo.
- **Identificação e tipos:**
  - `identificador` (chave da rota da tela): `AAAA-MM`; `AAAA-MM-1`/`AAAA-MM-2` nas partes de um mês dividido; `AAAA-MM-dif` (ou `AAAA-MM-dif-repactuacao`, diferença de repactuação) na diferença de reajuste; `AAAA-MM-dif-manual` / `AAAA-MM-dif-repactuacao-manual` na diferença retroativa informada manualmente (uma linha só; ver [contratos-alteracoes.md](contratos-alteracoes.md)); `AAAA-MM-adicional-N` nas medições adicionais. Em um mês dividido, `AAAA-MM` abre a 1ª parte;
  - `rotulo` para exibição: `01/2027`, `01/2027 · 1ª parte`, `Diferença de reajuste 01/2026 a 04/2026`;
  - `tipo`: `regular`, `adicional` (ver abaixo) ou `diferenca_reajuste` — competência **complementar** criada ao concluir um reajuste cujo mês de referência alcança competências já medidas. Ela traz, por item, a quantidade já medida desde a referência × (preço reajustado − preço pago). As quantidades não podem ser alteradas; o fluxo é o normal (NEs e ciências, NF, CADIN, checklist, consolidado e OB), sem avaliação, e ela não conta como execução do item.
- **Situação** (não gravada): `pendente` (o período ainda não terminou), `disponivel`, `em_andamento` (medição salva ou etapa posterior) e `concluida`.
- **Etapas:** 1 `medicao` → 2 `avaliacao` (só com formulário) → 3 `nota_fiscal` → 4 `retencao` (retenção de tributos) → 5 `cadin` → 6 `checklist` → 7 `consolidado` → 8 `ordem_bancaria` → `concluida`. Competências que já tinham passado da nota fiscal antes da etapa de retenção existir ficaram com a retenção dada como conferida.
- **Envio de e-mail é opcional (`enviar_email`, padrão `false`).** As etapas que disparam SMTP só enviam quando a caixa "Enviar por e-mail" é marcada (**exceto a medição**, cujo e-mail único à contratada é obrigatório): exportar o PDF da avaliação (`?enviar_email=true` em `POST …/avaliacao/pdf`), salvar a retenção (`enviar_email` no corpo de `PUT …/retencao`). Sem marcar, nada é enviado, e os reenvios manuais (`POST …/reenviar-email-*`) continuam disponíveis, **exceto o da medição**, que virou a reemissão controlada (`POST …/medicao/reemitir`, ver abaixo). **Exceção: juntar a nota fiscal (`POST …/nota-fiscal`) sempre envia o e-mail a todo o Financeiro (DOF), com cópia à equipe; não há campo para desligar nem para escolher destinatários.** O mesmo vale para o registro de ocorrência do diário (`enviar_email` dentro de `dados`).
  - **Quem recebe:** ao marcar, a tela abre a lista de destinatários (todos marcados, com "Selecionar todos"). Prepostos: `GET /prepostos` (ativos com e-mail) e `prepostos_ids` no corpo da conclusão da medição, em `?prepostos_ids=` do PDF da avaliação e em `dados` da ocorrência (`null` = todos os ativos; lista vazia = só a equipe). Financeiro: `GET /financeiro` lista (usuários ativos com e-mail do Financeiro (recurso ACL `financeiro`), agrupados pelo setor de cada um, ex.: `DOF › Contabilidade`; quem não é membro de setor aparece em "Financeiro" com `setor_id` nulo) quem recebe o aviso da nota fiscal, que vai sempre a todos. Os reenvios manuais usam o padrão (todos).
- **Ordem das etapas e CADIN por último:** 1 medição → 2 avaliação (quando houver) → 3 nota fiscal → 4 retenção de tributos e checklist (**abertos ao mesmo tempo**, em qualquer ordem: o Financeiro confere a retenção enquanto a equipe monta o checklist) → 5 **CADIN**, que só abre quando todas as anteriores estão concluídas (antes disso `POST …/cadin` responde `400`) → documento consolidado → Ordem Bancária. `etapas` devolve essa ordem; `etapas_abertas` lista retenção e checklist em paralelo e, depois, só `cadin`. O consolidado exige as cinco concluídas. Competências que estavam paradas em CADIN com retenção ou checklist pendentes foram devolvidas à etapa pendente pela migração `f7b3d5e9c2a4`.
  - Cada ação exige a competência na sua etapa (senão `400`).
  - A medição só é liberada depois do fim do período.
- **Medição:**
  - informa a quantidade medida de todos os itens (até 10 casas) e as NEs em **ordem de consumo**; o **saldo livre** somado dessas NEs deveria cobrir o valor a pagar (saldo livre = saldo − o **comprometido** por outras competências com medição concluída e ainda não pagas). Se não cobre, salvar e concluir seguem; o alerta aparece na **ciência da medição** (ver [Falta de saldo nas NEs](#falta-de-saldo-nas-nes-alerta-na-ciência-da-medição));
  - pode-se medir **qualquer quantidade** (decisão de 2026-12-07). Acima da **base do mês** (saldo líquido), a medição exige a justificativa em duas partes; acima do **total do objeto**, cada ciência precisa assumir (ver [abaixo](#medição-acima-da-base-e-acima-do-objeto));
  - qualquer alteração apaga as ciências;
  - a conclusão exige **ao menos uma ciência de integrante da equipe** (as demais são opcionais) e gera a memória de cálculo em PDF (nova versão só se os dados mudaram);
  - concluir soma o medido na quantidade executada dos itens;
  - **e-mail único da medição** (em segundo plano, pelo [servidor SMTP](smtp.md) ativo): **um só e-mail**, que dá ciência da medição, pede a nota fiscal (PDF e XML) no valor líquido a faturar **dentro do prazo em dias úteis ou a contestação nesse mesmo prazo** ("estando de acordo com a medição…") e, havendo avaliação de qualidade, pede a **assinatura do relatório de avaliação**. Anexos: **só a medição** (memória de cálculo; o PDF das despesas variáveis, se houver, é a outra metade dela) e, com avaliação, o **relatório de avaliação**. Não leva diário de bordo nem documento executivo. Sem avaliação, sai ao concluir a medição; **com avaliação, sai quando a equipe finaliza a avaliação** (`POST …/avaliacao/enviar`), para a contratada receber o valor já com os descontos e as glosas (até lá o detalhe traz `email_medicao_pendente = true`). Vai à equipe vigente e aos prepostos escolhidos; "Responder para" = equipe vigente. O resultado fica em `email_medicao`. O sistema continua gerando, para consulta, o **documento executivo** (PDF com total medido, nota e % da avaliação, desconto de reajuste, itens com glosas e valor líquido a faturar), disponível em `contestacao.documento_executivo`.
  - **Envio obrigatório:** o contrato precisa de `prepostos_ids` (um ou mais prepostos **ativos e com e-mail** da empresa contratada; `422` se vier vazia, `400` se faltar ou algum não for apto, inclusive empresa sem preposto) e de `prazo_contestacao_dias`. **Sem avaliação de qualidade**, eles são exigidos no corpo de `POST …/medicao/concluir` (o e-mail sai logo em seguida). **Com avaliação**, podem ser omitidos na medição e são informados ao finalizá-la, em `POST …/avaliacao/enviar` (`400` se faltarem e ainda não constarem); só então o e-mail sai. Não existe mais `enviar_email` nesse corpo.
  - **Prazo de contestação (dias úteis):** o fiscal informa `prazo_contestacao_dias` (1 a 60; `422` se faltar ou sair da faixa) ao concluir a medição. O prazo conta a partir do e-mail **enviado com sucesso** e termina no fim do último dia útil (segunda a sexta, exceto os feriados cadastrados no RH), no horário de Brasília. O detalhe traz `contestacao` (`prazo_dias`, `inicio_em`, `limite_em`, `situacao` = `aberto`, `vencido` ou `encerrado`, `dias_uteis_decorridos`, `dias_uteis_restantes`, `percentual`, `encerrada_em`, `documento_executivo` e `documento_executivo_versao`), para a barra de progresso. **Juntar a nota fiscal encerra o prazo** (`situacao = encerrado`, `encerrada_em` = conclusão da etapa da NF). Competências enviadas antes dessa regra não têm `contestacao` e seguem com o prazo antigo de 48 h (conclusão da medição + 48 h) no calendário.
  - **Reemissão:** não há mais reenvio livre do e-mail da medição (`reenviar-email-medicao` foi removido). `POST /competencias/{id}/medicao/reemitir` (`{ "prazo_contestacao_dias"?, "prepostos_ids"? }`; a escolha nova de prepostos, ao menos um, passa a valer; quem pode editar o contrato) vale para a contestação aceita ou para repetir um envio que falhou: regenera o documento executivo (nova versão quando o envio anterior deu certo), reenvia o e-mail único e reinicia o prazo. Só com medição e avaliação concluídas, e-mail já tentado e nota fiscal ainda não juntada (`400`); `pode_reemitir_medicao` no detalhe indica quando a ação está disponível. Reabrir a medição e concluí-la de novo, ou concluir a avaliação de novo após uma reconsideração, também gera uma nova comunicação (versão seguinte). O PDF do documento executivo (última versão) baixa por `GET /competencias/{id}/arquivos/{anexo_id}`.

### Medição: saldo, glosas, saldo líquido e saldo acumulado

Cada item da medição traz:

| Coluna | Cálculo |
|---|---|
| **Saldo** | Contínuo: a quantidade **prevista** da competência (com pró-rata). Sob demanda: o que resta do item na vigência (limite − executado nas outras competências). Diferença de reajuste: a quantidade já medida (fixa) |
| **Glosas** | Soma das glosas do [diário de bordo](contratos-diario.md) com **data dentro do período** da competência (diferença de reajuste: nenhuma) |
| **Saldo líquido** | Saldo − glosas (mínimo 0): a **base do mês**. A glosa continua contando: medir acima dela exige justificativa |
| **Saldo acumulado anterior** (`saldo_acumulado_anterior`) | Soma do não medido (previsto − medido, mínimo 0) em competências regulares **concluídas** anteriores a esta, na mesma vigência (`sequencia_vigencia`). Só itens **contínuos**; zero nos demais e nas diferenças de reajuste |

O saldo acumulado anterior é só informativo: não há mais teto.

#### Medição acima da base e acima do objeto

Decisão de 2026-12-07: pode-se medir qualquer quantidade.

- **Impacto no objeto** (`itens[].impacto`, regular e adicional; ausente na diferença de reajuste), na vigência da linha:
  - `total`: contínuo, o previsto da vigência mês a mês (mensal × meses, com pró-rata e alterações); sob demanda, o limite da vigência;
  - `executado`: medições concluídas do item na vigência, fora esta competência;
  - `medicao`: o que esta competência mede do item (como salvo);
  - `previsto_restante`: previsto dos meses ainda não medidos (sob demanda: zero);
  - `falta_estimada` = executado + medição + previsto restante − total (mínimo 0);
  - `acima_da_base` e `acima_do_objeto`.
- **Acima da base do mês** (medido > `saldo_liquido`; na medição adicional, o item contínuo não tem base): `PUT …/medicao` exige `justificativa_excedente` (por que mede a mais) **e** `impacto_excedente` (o que será feito com o impacto no objeto), até 2.000 caracteres cada; sem as duas, `400`. Ficam em `excedente_justificativa`, `excedente_impacto` e `excedente_por_nome`. A conclusão confere de novo: uma glosa registrada depois de salvar pode deixar um item acima da base sem a justificativa (`400`).
- **Acima do total do objeto** (executado + medição > total): salvar e concluir seguem; na **ciência**, cada pessoa precisa assumir com `ciente_acima_do_objeto`, senão `409 medicao_acima_do_objeto` (com `contrato` e `itens[]`: `item`, `total`, `executado`, `medicao`, `excesso`). A ciência assumida vai para a auditoria (`contrato.execucao.medicao.acima_do_objeto.ciente`). Se também faltar saldo nas NEs, o alerta do saldo vem antes. "Corrigir antes" (`POST …/medicao/ciencias/cancelar`) vale para os dois alertas.
- `avisos[]` lista os dois casos, sem bloquear.

A memória de cálculo em PDF mostra as mesmas colunas e, havendo glosas, a seção "Glosas do período".
- **Avaliação:**
  - nota da escala abaixo da máxima exige justificativa (inicial) ou complemento (gestor);
  - **ocorrências do [diário de bordo](contratos-diario.md) que impactam a avaliação**, com data no período da competência, ficam em `avaliacao.ocorrencias[]` (`id`, `data_ocorrencia`, `descricao`, `registrada_por_nome`, `itens[]` = ids dos itens desta avaliação). **Nota máxima em item impactado também exige justificativa** (`400` "O item \"X\" tem ocorrências no diário de bordo no período: justifique a nota máxima."). Ocorrência registrada depois de salva a avaliação gera aviso em `avisos[]`. O PDF traz a seção "Ocorrências do diário de bordo consideradas";
  - **avaliação do gestor só quando alguma nota inicial ficou abaixo da máxima** (`precisa_avaliacao_gestor`). Com todas na máxima, vale a nota inicial, e o `PUT /avaliacao/gestor` responde `400`. Salvar a avaliação inicial toda na máxima descarta uma avaliação do gestor feita antes;
  - nota final = **soma** das notas dos grupos, e em cada grupo Σ nota × peso / 100 (vale a nota do gestor, se houver) — igual à planilha oficial ("Somatório das notas totais dos grupos");
  - % liberado: pela nota, a faixa com mínimo ≤ nota ≤ máximo (entre várias, a de maior mínimo). Faixas com `notas_zero = N` também se aplicam quando algum grupo tem **ao menos N notas mínimas** da escala (a "nota 0" da planilha). Entre as faixas aplicáveis, vale a de **menor** percentual; nenhuma = 0%. Ex. da planilha: ≥ 6,75 → 100%; 5 a 6,74 ou 1 nota 0 num grupo → 90%; < 5 ou 2+ notas 0 num grupo → 75%;
  - fluxo: notas fechadas (inicial e, se preciso, a do gestor) → **ciências da equipe no ateste**, como na medição: qualquer integrante vigente, uma por pessoa, e **uma já libera o PDF** → PDF → via assinada pela contratada (conclui a etapa). Não há indicação de assinantes por papel. Mudar as notas apaga as ciências e o PDF gerado;
  - **e-mail à contratada** (em segundo plano, ao gerar o PDF, pelo [servidor SMTP](smtp.md) ativo): para os **prepostos ativos** da contratada, com **cópia para a equipe** vigente e "Responder para" a equipe; assunto `Contrato NNN/AAAA — avaliação dos serviços MM/AAAA: assinar e devolver`; corpo com nota final e % liberado, pedindo a devolução do relatório **assinado pelo preposto** respondendo ao e-mail; o PDF vai anexo. O resultado fica em `avaliacao.email` (`enviado_em`, `ok`, `destinatarios[]`, `erro`; `enviado_em` nulo enquanto o envio não terminou). Sem preposto com e-mail, a falha fica registrada. `POST /competencias/{id}/reenviar-email-avaliacao` reenvia (exige o PDF gerado; senão `400`);
  - reconsideração: uma vez, antes da nota fiscal, reabre a avaliação.
- **Nota fiscal** (equipe): só os arquivos e as datas.
  - **Uma ou mais notas fiscais** por medição (até 20), cada uma com **PDF obrigatório e XML opcional** (tabela `contratos_competencias_notas_fiscais`, migração `b8e41f6a2c93`: a NF principal virou a nota 1 e a adicional a nota 2). O XML é lido automaticamente (NF-e modelo 55, NFS-e Padrão Nacional ou NFS-e da Prefeitura de São Paulo; ver [Leitura do XML](#leitura-do-xml)): **número, chave e valor bruto vêm do XML**, e as retenções informadas nele ficam como sugestão para a etapa seguinte;
  - data de recebimento e prazo de pagamento: vencimento = recebimento + prazo (dias corridos);
  - a mesma nota (chave) não pode ser juntada em outra competência (`400`); a mesma nota não entra duas vezes na medição;
  - todas as notas são pagas pelas **mesmas NEs** apontadas na medição: a falta de saldo nelas não impede a NF (já foi assumida na ciência da medição);
  - ao concluir, **e-mail ao Financeiro com cópia para a equipe** (Reply-To: equipe): assunto `Contrato NNN/AAAA - MM/AAAA - Nota fiscal anexada no sistema`; corpo "Foi juntada a nota fiscal para conferência de tributação pelo setor competente:" com o link direto para a etapa (`{URL_PUBLICA}/contratos/{id}/execucao/{identificador}?etapa=retencao`). Resultado em `email_nf`; `POST …/reenviar-email-nf` reenvia.
- **Retenção de tributos** (Financeiro, equipe ou SuperRoot):
  - a tela mostra a nota **renderizada a partir do XML** (emitente, tomador, número/série, emissão, competência, código do serviço, itens ou discriminação, totais) e as **conferências automáticas** (`ok` / `alerta` / `info`): emitente = empresa do contrato; tomador = SPI (`TOMADOR_CNPJ`, 96.480.850/0001-03); nota autorizada; valor da NF × valor autorizado da medição; competência da NFS-e × competência da execução; código do serviço (guia de ISS);
  - retenções IR, INSS, ISS, PIS, COFINS e **CSLL**, já preenchidas com os valores do XML: não negativas e com soma ≤ bruto; **líquido = bruto − retenções**;
  - é obrigatório confirmar que a **discriminação dos serviços é compatível** com o objeto;
  - ao salvar: gera o **PDF da retenção** (nota do XML + conferências + retenções + líquido + "conferido por … em …"), conclui a etapa e envia **e-mail à equipe** (assunto `Contrato NNN/AAAA - MM/AAAA - Retenções tributárias conferidas`, com o link da próxima etapa). Resultado em `email_retencao`; `POST …/reenviar-email-retencao` reenvia;
  - **Recusa da nota fiscal** (`POST /competencias/{id}/retencao/recusar`, corpo `{"justificativa"}`, mínimo de 10 caracteres): o Financeiro (ou a equipe e o SuperRoot, com a mesma permissão da retenção) pode **recusar a nota** enquanto a retenção estiver aberta.
    - Guarda a **trilha** (`recusas[]` no detalhe: ordem, justificativa, quem, quando, as notas recusadas com o PDF de cada uma e o **PDF da recusa**, para juntar a um processo) e **reabre a etapa da nota fiscal** (`etapa_atual = nota_fiscal`), onde se junta outra nota (PDF obrigatório, XML opcional). O ciclo **repete sem limite** até o Financeiro conferir a retenção.
    - **O checklist já feito é mantido**: só a retenção é refeita (o CADIN, se já feito, é descartado ao reabrir a retenção, por vir depois). Ao juntar a nova nota, `etapa_atual` volta para a retenção (ou para a etapa paralela que ainda falte).
    - **E-mail obrigatório** à **equipe do contrato e a todos os prepostos ativos da empresa** (quem recusou em cópia), com a justificativa no corpo e o **PDF da recusa anexado**; resultado em `recusas[].email`. `POST /competencias/{id}/recusas/{recusa_id}/reenviar-email` reenvia. Pendência na caixa da equipe até a nova nota ser juntada.
    - Erros: `400` com a retenção fechada (nota ainda não juntada ou já conferida) ou justificativa curta/ausente (`422` pelo schema); `403` sem permissão. Auditoria `contrato.execucao.retencao.recusar`. `pode_recusar` no detalhe diz se o usuário vê o botão.
  - reabrir a nota fiscal (ou a retenção) desfaz a conferência; uma NF nova exige nova conferência.
  - o **Financeiro** vê as retenções a conferir em "Minhas pendências" do painel.
- **CADIN:** com pendência, exige a descrição da pendência (a etapa continua aberta) o sistema **registra uma ocorrência no diário de bordo** (mesma data e hora do registro da consulta, na competência da etapa, sem glosa e sem impacto na avaliação) e **envia o e-mail** da máscara "E-mail de CADIN" (ver abaixo) a **todos os prepostos ativos** da contratada, com a **equipe do contrato em cópia**, em segundo plano; o resultado (`email_enviado_em`, `email_ok`, `email_destinatarios`, `email_erro`) fica na consulta e `POST …/cadin/{consulta_id}/reenviar-email` reenvia (falha por falta de máscara ativa, de preposto com e-mail ou de SMTP). A cópia do e-mail enviado é guardada em PDF (`email`) e vai ao consolidado. Sem pendência, conclui. O PDF do e-mail e o `texto_notificacao`, que antes eram pedidos, **não são mais enviados** (consultas antigas mantêm os seus).
- **Checklist:**
  - um PDF por documento;
  - cada documento é **obrigatório** ou **opcional** (`obrigatorio`, padrão `true`; os documentos anteriores a esta opção são obrigatórios);
  - a etapa conclui sozinha quando todos os documentos estão anexados;
  - com os obrigatórios anexados, `POST …/checklist/concluir` conclui a etapa mesmo com opcionais sem anexo.
  - **Checklist "a partir de…" (documento incluído durante o processo):** o checklist do contrato é o ponto de partida. Com a etapa do checklist aberta, `POST /competencias/{id}/checklist/incluir` (`multipart`: `nome`, `descricao` opcional e `arquivo` PDF) inclui um documento que não estava no modelo, só nesta competência:
    - **nunca é obrigatório** (não trava a conclusão) e não dispara a conclusão automática da etapa;
    - entra no fim da lista e no consolidado, com `incluido_no_processo = true`, `incluido_por_nome` e `incluido_em` em `documentos[]`;
    - `DELETE /competencias/{id}/checklist/{documento_id}` exclui o incluído enquanto a etapa estiver aberta (o arquivo sai com exclusão lógica); os documentos do modelo não saem (`400`);
    - **não muda o checklist do contrato** e não passa para a competência seguinte;
    - quando a etapa volta e o checklist é copiado de novo, o incluído **fica**, renumerado depois dos itens do modelo;
    - `400` sem nome ou com a etapa fechada. Auditoria `contrato.execucao.checklist.incluir` e `.excluir`. Migração `b8d2f4a6c9e1`.
  - **Documento com validade** (`com_validade`, padrão `false`): o envio (`POST …/checklist/{documento_id}`, `multipart`) exige o campo `validade` (data); sem ele, `400` "Informe até quando o documento é válido.". Ao **concluir o checklist** de uma competência (manual ou pela conclusão automática), os documentos com validade dela passam para a **competência regular seguinte** (a de menor início depois do fim desta, ainda sem checklist concluído) quando o documento de mesmo nome dela está **sem anexo** e `validade_ate` é igual ou depois do **último dia do período** da seguinte. O arquivo é o mesmo (e entra no consolidado normalmente), vêm junto `validade_ate` e `reaproveitado_de` (mês da competência de origem), e a etapa **não** conclui sozinha: a pessoa confere e conclui, o que estende a cadeia. Um envio novo substitui o arquivo e limpa `reaproveitado_de`. Na leitura, cada documento traz `com_validade`, `validade_ate` e `reaproveitado_de`; a tela destaca o que vence em até 30 dias. Migração `ab80abb2f10d`.
- **Várias notas fiscais (retenção e consolidado):** com **mais de uma nota**, o PDF da retenção e o **resumo executivo** do consolidado ganham o quadro **"Total das notas"**: uma linha por nota (bruto, IR, INSS, ISS, PIS, COFINS, CSLL, retenções e líquido) e a linha de total. No resumo executivo, uma coluna a mais, **"Páginas"**, diz em que páginas do consolidado está cada nota. Na tela da retenção, cada cartão de nota e cada linha do quadro **"Total das notas"** (que acompanha o que está digitado) têm o botão **"Ver nota"**, que abre o PDF daquela nota em uma nova aba. Com uma só nota, o quadro não aparece.
- **Pedir para enviar:** opção de cada documento do checklist (`pedir_envio`, padrão `false`; coluna "Para enviar" na planilha de importação). Pode ser ligada ou desligada mesmo com o checklist ativo (`PUT /checklists/{id}/itens/{item_id}/pedir-envio`). Ao **concluir a medição**, o e-mail enviado à empresa (o mesmo que pede a nota fiscal) ganha a seção "Solicitamos também o envio dos documentos abaixo", com **documento e observação** de cada item marcado do checklist **ativo naquele momento**. Sem documento marcado, a seção não aparece. Migração `a1d4f8c2e6b9`.
- **Acerto de centavos (por item da medição):** coluna **Acerto (R$)** na etapa Medição (`contratos_competencias_itens.acerto`, migração `c4e8a2f6d1b7`). O usuário lança `+0,01`, `-0,02` etc. em cada item medido para absorver centavos de dízimas e multiplicações; o valor do item vira `arredondar(quantidade × preço) + acerto` e o total medido, `arredondar(Σ quantidade × preço) + Σ acertos`. Limite de R$ 1,00 por item.
- **Despesas variáveis (por competência):** na medição, cada item tem a coluna **Despesas Variáveis** (caixa marcada no `PUT …/medicao`, campo `despesa_variavel` de cada item; vazio mantém a marca). O detalhe da competência traz `despesa_variavel` por item e, no total: `subtotal_medicao` (itens não marcados), `subtotal_despesas_variaveis` (marcados), `total_medido` (= soma dos dois), `tem_despesas_variaveis` e `despesas_variaveis[]` (documentos juntados na etapa da nota fiscal: `id`, `ordem`, `tipo`, `numero`, `rotulo`, `valor`, `arquivo`). Com a medição concluída, a memória de cálculo sai em dois PDFs (`memorias[].arquivo`: itens que não são despesas variáveis; `memorias[].arquivo_despesas`: itens de despesas variáveis), ambos com os subtotais e o total. **Consolidado:** medição (itens que não são despesas variáveis) → avaliação → nota(s) fiscal(is) → medição dos itens de despesas variáveis → nota de débito/recibo/outros → retenção → CADIN → checklist → resumo. O e-mail da medição concluída pede também esses documentos e anexa o segundo PDF. Tabela `contratos_competencias_despesas_variaveis`; colunas `contratos_competencias_itens.despesa_variavel` e `contratos_competencias_memorias.anexo_despesas_id` (migração `a3c6e9b1d4f7`).
- **Documento da empresa (reaproveitamento entre contratos):** item do checklist marcado com `vale_outros_contratos` (não exige `com_validade`; nos modelos globais e na importação XLSX também). Na etapa 5, o documento **sem anexo** ganha `sugestao_outro_contrato` (`origem_id`, `contrato_numero`, `competencia`, `validade_ate`, `arquivo_nome`) quando **outro contrato da mesma empresa** tem o documento de **mesmo nome** (sem diferenciar maiúsculas e espaços), também marcado e anexado, e que **vale para esta competência**: com validade, `validade_ate` igual ou depois do último dia do período (vale o de maior validade); **sem validade**, juntado na **mesma competência (mês)** do outro contrato. `validade_ate` da sugestão é `null` nos documentos sem validade. **Nada é copiado sozinho**: a pessoa confirma por documento ou de uma vez.
  - `POST /competencias/{id}/checklist/{documento_id}/reaproveitar` com `{"origem_id": uuid}`: copia o arquivo e a validade e devolve a competência (`DetalheCompetencia`). `400` se o documento não é da empresa, já tem anexo ou a origem não vale mais; `404` documento inexistente; `403` sem vínculo com o contrato.
  - `POST /competencias/{id}/checklist/reaproveitar-todos`: traz todos os que têm sugestão; `400` se não há nenhum.
  - O documento reaproveitado traz `reaproveitado_contrato` (número do contrato de origem) e `reaproveitado_de` (mês); em cadeia mantém a origem original. A tela mostra "Reaproveitado do contrato X (competência mm/aaaa) · válido até …"; o **consolidado não mostra** o reaproveitamento. Com todos os documentos anexados, a etapa conclui sozinha, como no envio manual.
  - Auditoria `contrato.execucao.checklist.reaproveitar_contrato`. Migração `b8d2f6a4c1e7`.
- **Consolidado:** um PDF só.
  - **Tamanho:** o PDF consolidado (e os demais PDFs gerados pelo sistema) tem limite de **300 MB**, independente do `ANEXOS_TAMANHO_MAXIMO_MB`, que vale só para os arquivos enviados pelos usuários. Antes, o consolidado herdava o limite de 25 MB de um anexo comum e falhava com "O arquivo excede o limite de 25 MB" quando a soma dos anexos da competência passava disso.
  - **Quem gera:** quem pode editar o contrato (SuperRoot, controle total, criador ou integrante vigente da equipe, com ACL ≥ MODIFICACAO) gera e **gera novamente** (substituir o consolidado existente), com os mesmos direitos, inclusive depois da OB, para refazer consolidados antigos. Quem não pode editar recebe `403`. `pode_gerar_consolidado_novamente` diz se o usuário vê o botão.
  - **Índice na primeira página:** o consolidado abre com o índice ("Índice do documento consolidado"), com um documento por linha (nº, etapa, título e páginas). O **título e as páginas de cada documento são hiperlinks**: um clique leva direto à página dele no PDF (nos documentos enviados, à contracapa que o antecede). Os mesmos documentos entram nos **marcadores** do leitor de PDF. Se houver muitos documentos, o índice ocupa mais de uma página, e toda a numeração ("Página X de N") e a tabela "Composição deste documento" já contam as páginas do índice. Vale também para consolidados gerados novamente.
  - **Uma só folha, só no final:** a Folha de autenticação é emitida apenas no consolidado. A memória de cálculo e o relatório de avaliação são gravados **sem folha** (e sem registro de autenticação); versões antigas que a tinham entram no consolidado sem a folha própria. A folha do consolidado lista o SHA-256 de cada arquivo incluído.
  - **Folha de autenticação (antes do resumo executivo):** código de verificação, SHA-256 da composição (lista ordenada do SHA-256 de cada arquivo incluído), o SHA-256 de cada documento incluído, quem gerou, quando e quem deu ciência (medição e ateste). Entra no índice, antes do resumo executivo, e o consolidado fica registrado em `contratos_documentos_autenticados` (tipo `consolidado`), podendo ser verificado em `POST /api/contratos/verificar-documento`. Não é assinatura digital.
  - **Trilha da nota fiscal:** com recusas, as notas aparecem na ordem do ciclo: nota recusada → **recusa nº N** (PDF) → … → nota aprovada → retenção (aprovação), e o resumo executivo traz a tabela "Trilha da nota fiscal" (etapa, detalhe, data e autor).
  - **Ordem de execução:** 1 medição (última memória de cálculo) → 2 avaliação (via assinada; sem ela, o relatório gerado), quando houver → 3 notas fiscais → 4 retenção de tributos (PDF gerado) → 5 CADIN (por consulta: certidão e, se houve pendência, a cópia do e-mail enviado; depois da **última** certidão, o **Memorial do CADIN**, só quando houve alguma pendência) → 6 documentos do checklist → 7 **resumo executivo, por último**, com a tabela "Composição deste documento" (nº, etapa, documento e páginas).
  - **Resumo executivo** é a última página do consolidado e traz só os dados da competência e o histórico do CADIN: as tabelas "Checklist mensal" e "Composição deste documento" foram retiradas, porque o índice da primeira página já lista tudo.
  - **Documentos opcionais não anexados** não aparecem em lugar nenhum do consolidado: o opcional só é citado quando foi anexado.
  - **Contracapa:** cada documento **enviado** (avaliação assinada, NFs, CADIN e checklist) vem precedido de uma página na identidade visual do sistema: "Documento N de M · etapa", nome do documento, arquivo, data de envio com o nome completo de quem enviou e dados da etapa. Um arquivo ausente ou ilegível fica só com a contracapa, que avisa que ele não foi incluído.
  - **Paginação sequencial:** todas as páginas levam "Página X de N". Nas páginas geradas pelo sistema, o número substitui o do rodapé original. Nos documentos enviados, entra num selo pequeno no canto inferior direito, e **o layout e a orientação do arquivo enviado são preservados**.
- **PDFs gerados pelo sistema:** todos em **A4 paisagem** (memórias, avaliação, retenção, parecer de prorrogação, relatórios, contracapas e resumo).
- **Ordem Bancária:** debita nas NEs apontadas, na ordem escolhida, o **valor a pagar** = soma das notas fiscais (valores brutos), e conclui a competência. O lançamento (`pagamento`) registra o autor.
- **Virada de vigência ou de preço = uma medição só (qualquer periodicidade).** Uma prorrogação ou um reajuste no meio do mês **não divide a competência**: os meses de todas as vigências formam uma sequência única agrupada de N em N (periodicidade) e a competência leva a vigência mais recente.
  - **Virada de vigência sem interrupção = mês cheio.** O mês só é parcial no início e no fim **de fato** do contrato. Quando uma vigência termina e a seguinte começa no dia seguinte (prorrogação ou vigência retroativa), a operação não parou: o mês é tratado **cheio, na vigência nova** (ex.: vigência 2 até 05/08 e vigência 3 a partir de 06/08 → agosto inteiro, 01 a 31/08, na vigência 3, com uma linha por item e fator 1; o executado e o limite dos sob demanda contam na vigência 3). Só se houver **intervalo** entre as vigências (dias sem contrato) o mês fica com uma parte de cada uma, pelos seus dias. O valor global de cada vigência e a previsão orçamentária continuam contados dia a dia (é o valor contratual).
  - **Reajuste no meio do mês:** cada item da medição vira **uma linha por trecho** (dias seguidos com o mesmo preço) (`itens[].segmento`, `itens[].periodo_rotulo`, ex.: "20/09 a 30/09/2026 · preço reajustado"), com preço do trecho e quantidade pelos dias. As glosas do diário caem no trecho da data.
  - **Competência gerada antes da mudança de vigências:** ao cadastrar ou desfazer uma vigência retroativa ou uma prorrogação, as competências regulares **ainda sem medição** (nada iniciado, concluído ou medido, fora da carga histórica) cujo período ficou diferente do calendário são **ajustadas sozinhas** (início, fim e vigência), e os itens já copiados saem para serem copiados de novo, pelo período certo, quando a medição começar. Ex.: a 08/2026 de um contrato que começava em 06/08/2026 passa de "06/08 a 31/08" para "01/08 a 31/08" quando a vigência retroativa é cadastrada. As já medidas ficam como estão. A auditoria do cadastro/desfazer registra `competencias_realinhadas`.
- **Itens, formulário e checklist: copiados ao iniciar a etapa.** Gerar competências cria só o período; cada competência copia (e depois mantém congelado) o que estiver vigente quando a etapa começa:

  | Etapa | Quando copia | De onde |
  |---|---|---|
  | Medição | primeiro acesso (`GET` do detalhe, salvar, ciência ou concluir) com o período encerrado (ou "liberar todas") | itens do contrato, com preço e previsão do período |
  | Avaliação | ao concluir a medição | formulário ativo naquele momento (sem formulário ativo, a etapa não existe) |
  | Checklist | ao concluir a nota fiscal | checklist ativo naquele momento; documentos ainda válidos da competência anterior são reaproveitados |

  Antes disso a competência não guarda itens (o previsto, p. ex. no alerta de empenho do painel, é calculado na hora). Para pegar uma versão nova numa competência já copiada, reabra uma etapa anterior (ou zere): o que veio depois é descartado e copiado de novo. Competências geradas antes dessa mudança já têm as cópias e seguem como estavam.
- **Reabrir (equipe do contrato, criador, controle total ou SuperRoot):** volta para uma etapa anterior com justificativa. A etapa escolhida **mantém o preenchimento**; as **posteriores são descartadas** e começam vazias:

  | Etapa posterior | O que é descartado |
  |---|---|
  | Avaliação | apagada (notas, ciências, PDFs, e-mail); copiada de novo do formulário ativo ao concluir a medição |
  | Nota fiscal | notas fiscais juntadas, recebimento, prazo, origem do valor e e-mail |
  | Retenção | conferência, PDF e e-mail |
  | CADIN | consultas |
  | Checklist | cópia apagada (com os anexos); copiada de novo ao concluir a nota fiscal |
  | Consolidado / OB | documento consolidado, OB e conclusão |

  Retenção e checklist são paralelos: reabrir um deles não descarta o outro, mas descarta o CADIN (que vem depois). A **recusa da nota** (acima) é outro caminho: reabre só a nota fiscal e mantém o checklist. Reabrir a nota fiscal ou a medição descarta o histórico de recusas. Reabrir a medição também apaga as ciências. Se a competência estava paga, cada débito ganha um lançamento de **`estorno`** (valor negativo, com autor e justificativa) no extrato da NE; o pagamento original **permanece** no extrato. Anexos e histórico ficam guardados.
- **Créditos de reajuste/repactuação (fundo):** a diferença retroativa negativa de um reajuste ou de uma repactuação (calculada ou informada à mão) vira um
  **crédito no fundo do contrato**. Nenhum crédito é abatido sozinho: na etapa de medição, o quadro "Créditos disponíveis" lista o fundo e o gestor **aplica ou não**
  cada crédito, **inteiro e independente** dos outros (`POST …/creditos/{credito_id}`), e pode retirá-lo enquanto a medição estiver aberta (`DELETE`). O crédito
  aplicado reduz o valor autorizado (medido × % da avaliação − créditos); se passar do valor da medição, abate o que cabe e **a sobra volta ao fundo** (na
  conclusão da medição e de novo na da avaliação); reabrir a medição devolve a sobra ao crédito de origem. Nos documentos (memória da medição, documento executivo,
  retenção e resumo do consolidado) cada crédito sai com a origem ("Crédito de Reajuste (ref. 01/2026)"); o crédito informado à mão leva a **observação** de quem
  informou, quando, os meses e a justificativa (seção "Observações"). Créditos que, antes desta regra, estavam presos a uma medição ainda aberta voltaram ao fundo.
- **Auditoria:** `contrato.execucao.credito.aplicar`/`retirar`, `contrato.checklist.*`, `contrato.formulario.*`, `contrato.execucao.gerar`, `contrato.execucao.medicao.*`, `contrato.execucao.avaliacao.*`, `contrato.execucao.nota_fiscal.concluir`, `contrato.execucao.cadin`, `contrato.execucao.checklist.enviar`, `contrato.execucao.checklist.reaproveitar`, `contrato.execucao.consolidado`, `contrato.execucao.ordem_bancaria`, `contrato.execucao.reabrir` (registra as etapas descartadas) e `contrato.execucao.zerar` e `contrato.execucao.adicional.incluir`/`excluir`.

---

## Falta de saldo nas NEs: alerta na ciência da medição

Decisão de 2026-12-07: a falta de saldo nas Notas de Empenho **não impede nenhuma etapa**. Salvar e concluir a medição, juntar a NF, anexar a OB e juntar a OB do SIGEO seguem direto. O alerta aparece **só ao registrar a ciência da medição**, para cada pessoa.

- **Conta:** o saldo **livre** das NEs escolhidas (saldo − o comprometido por outras competências medidas e não pagas) contra o valor a pagar.
- **Ciência sem assumir a falta** (`POST …/medicao/ciencia` sem `ciente_falta_saldo`): `409` com `codigo = "saldo_ne_insuficiente"` e `contrato`, `notas`, `necessario`, `disponivel`, `falta`, `etapa`. Nada é registrado.
- **Ciência assumindo a falta** (`{ "ciente_falta_saldo": true }`): registra a ciência e a auditoria grava `contrato.execucao.saldo_ne.ciente` (quem, papel, NEs, necessário, disponível e falta).
- **Corrigir antes** (`POST …/medicao/ciencias/cancelar`): alguém da equipe vigente ou com controle total cancela **todas** as ciências da medição (auditoria `contrato.execucao.medicao.ciencias_canceladas`); depois da correção, todos registram de novo. Fora da etapa da medição, `400`; sem papel, `403`.
- **Na tela:** alerta vermelho com três botões: Cancelar, "Corrigir antes (cancela as ciências)" e "Prosseguir e me responsabilizar" (liberado depois de 5 s). O texto traz a regra: todos que registram ciência recebem o aviso, e "Corrigir antes" cancela todas as ciências.
- **OB sem saldo:** o débito esgota as NEs na ordem e lança o que falta na **última**, que fica com saldo negativo até o reforço ser cadastrado (Alterar NE, novo `valor_original`).

## Checklists

| Método e caminho | Descrição |
|---|---|
| `GET /checklists` | Versões (mais recente primeiro), sem as excluídas |
| `POST /checklists` | Cria versão inativa: `{ "nome", "itens": [{ "nome", "observacao", "obrigatorio", "com_validade" }] }` (`obrigatorio` padrão `true`, `com_validade` padrão `false`; os modelos globais de checklist guardam o mesmo campo) |
| `PUT /checklists/{checklist_id}` | Edita versão inativa |
| `PUT /checklists/{checklist_id}/itens/{item_id}/pedir-envio` | `{ "pedir_envio": true\|false }`. Liga ou desliga **"Pedir para enviar"** de um documento, **inclusive no checklist ativo** (é a única opção editável nele). Exige poder editar o contrato; devolve a lista de versões; `404` se o documento não é do checklist. Auditoria `contrato.checklist.pedir_envio` |
| `POST /checklists/{checklist_id}/duplicar` | Nova versão inativa com o mesmo conteúdo |
| `POST /checklists/{checklist_id}/ativar` | Ativa e aplica às competências abertas |
| `DELETE /checklists/{checklist_id}` | Exclusão lógica de versão inativa |

Todas devolvem `LeituraChecklist[]` (`id`, `versao`, `nome`, `ativo`, `itens[]` com `obrigatorio`, `criado_por_nome`, `criado_em`, `ativado_em`).

## Formulários de avaliação

| Método e caminho | Descrição |
|---|---|
| `GET /formularios` | Versões |
| `POST /formularios` | `{ "nome", "definicao": { "escala": [{ "valor", "legenda" }], "faixas": [{ "minimo", "maximo", "percentual" }], "grupos": [{ "nome", "itens": [{ "nome", "descricao", "peso" }] }] } }` |
| `PUT /formularios/{formulario_id}` | Edita versão inativa |
| `POST /formularios/{formulario_id}/duplicar` | Nova versão inativa |
| `POST /formularios/{formulario_id}/ativar` | Ativa e aplica às competências na medição |
| `DELETE /formularios/{formulario_id}` | Exclusão lógica de versão **inativa** (a ativa devolve `400`); devolve a lista. As avaliações que usaram a versão guardam a própria cópia. Migração `8396ea301194` (`excluido_em`) |

A API gera `id` para grupos e itens. As respostas da avaliação referenciam o `id` do item.

## Competências

| Método e caminho | Descrição |
|---|---|
| `GET /execucao` | `PainelExecucao`: `requisitos` (`prontos`, `pendencias[]`), `geradas` e `grupos[]` por vigência com `ResumoCompetencia` (`id`, `competencia`, `tipo`, `parte`, `identificador`, `rotulo`, `periodo_inicio`, `periodo_fim`, `situacao`, `etapa_atual`, `valor_medicao`, `possui_avaliacao`) |
| `POST /execucao/gerar` | Gera/atualiza as competências. Pré-requisito faltando → `400` com os motivos |
| `GET /competencias/identificador/{identificador}` | `DetalheCompetencia` pelo `identificador` (`AAAA-MM`, `AAAA-MM-1`, `AAAA-MM-2`, `AAAA-MM-dif`, `AAAA-MM-adicional-N`). Outro formato → `404` |
| `GET /competencias/{competencia_id}` | `DetalheCompetencia` |
| `GET /competencias/{competencia_id}/arquivos/{anexo_id}` | Download de qualquer PDF da competência |
| `POST /competencias/{id}/adicional` | **Incluir nova medição (medição adicional).** `multipart/form-data`: `justificativa` (obrigatória, `400` sem ela) e `arquivo` (PDF opcional). Exige o contrato com `permite_medicao_adicional` (`409` se não) e permissão de edição da execução (`403`). `201` com o `DetalheCompetencia` da nova medição. Vale a partir de qualquer competência, a qualquer momento |
| `DELETE /competencias/{id}` | **Excluir medição adicional.** Apaga a medição adicional com todo o conteúdo (itens, ciências, avaliação, nota fiscal, retenção, CADIN, checklist) para a equipe refazê-la. Exige permissão de edição da execução (`403`). `409` se a competência não é adicional ou se já foi paga (zere antes, o que estorna a OB). `204` sem corpo. Auditoria `contrato.execucao.adicional.excluir`. O `DetalheCompetencia` traz `pode_excluir_adicional` (botão "Excluir medição adicional") |
| `PUT /competencias/{id}/medicao` | `{ "itens": [{ "id", "quantidade_medida", "acerto"?, "despesa_variavel"? }], "notas_empenho_ids": [...] }`. **`acerto`** (R$, duas casas, de -1,00 a +1,00; vazio mantém o atual): centavos de dízimas e arredondamentos, item a item (ex.: `0.01`, `-0.02`). Soma ao `subtotal` do item e ao `total_medido`/subtotais (sem acertos, o total é o de sempre). Regras: só item **medido** (`400` se a quantidade é zero), não deixa o valor do item negativo, não vale na diferença de reajuste, mais de R$ 1,00 ou de duas casas dá `422`. O acerto entra no hash da memória de cálculo (muda a medição, apaga as ciências) e aparece na coluna **Acerto** da memória em PDF, no e-mail da medição e no consolidado. O detalhe devolve `acerto` em cada item |
| `POST /competencias/{id}/medicao/ciencia` | Minha ciência (uma por pessoa) |
| `POST /competencias/{id}/medicao/concluir` | `{ "notas_empenho_ids": [...], "prepostos_ids": [...], "prazo_contestacao_dias": n }` (NEs iguais à seleção salva; `prepostos_ids` e `prazo_contestacao_dias` são obrigatórios quando o contrato não tem avaliação e opcionais quando tem). O e-mail único sai quando medição e avaliação estiverem concluídas |
| `POST /competencias/{id}/medicao/reemitir` | `{ "prazo_contestacao_dias"?, "prepostos_ids"? }`. Reemite o documento executivo e o e-mail único (contestação aceita ou envio que falhou) e reinicia o prazo. Quem pode editar o contrato; `400` se a NF já foi juntada |
| `PUT /competencias/{id}/avaliacao/inicial` | `{ "respostas": [{ "item_id", "nota", "justificativa" }] }` |
| `PUT /competencias/{id}/avaliacao/gestor` | `{ "respostas": [...], "complemento": "…" }`. Só com nota inicial abaixo da máxima |
| `POST /competencias/{id}/avaliacao/ciencia` | Minha ciência no ateste (integrante vigente da equipe, uma por pessoa, depois das notas fechadas) |
| `POST /competencias/{id}/avaliacao/pdf` | Gera o PDF (exige ao menos uma ciência no ateste). Em segundo plano, envia o relatório aos prepostos (cópia para a equipe) |
| `POST /competencias/{id}/reenviar-email-avaliacao` | Reenvia o relatório de avaliação à contratada (quem pode editar o contrato; exige o PDF gerado) |
| `POST /competencias/{id}/avaliacao/enviar` | `{ "prepostos_ids"?, "prazo_contestacao_dias"? }` (obrigatórios se ainda não constam). **Enviar Medição e Avaliação**: exige ao menos uma ciência no ateste, gera o PDF do relatório (nova versão) e dispara o e-mail único (medição + avaliação) à equipe e aos prepostos, abrindo o prazo de contestação; se o e-mail já saiu, é uma reemissão com novo prazo |
| `POST /competencias/{id}/avaliacao/assinada` | `multipart` `arquivo`: via assinada pela contratada; conclui a etapa. Só depois do envio da Medição e Avaliação (`400`) |
| `POST /competencias/{id}/avaliacao/reconsideracao` | `multipart` `arquivo`: justificativa da contratada; reabre a avaliação (uma vez) |
| `POST /competencias/{id}/nota-fiscal` | `multipart`: `recebida_em`, `prazo_pagamento_dias`, `notas` (JSON com a lista final, na ordem: `[{"id": uuid\|null, "arquivo": posição\|null, "xml": posição\|null, "valor_bruto": decimal\|null, "numero": texto\|null}]`) e as listas de arquivos `arquivos` (PDFs) e `xmls`, referenciados por posição. O PDF é obrigatório em cada nota; o **XML é opcional**: sem ele, cada item de `notas` traz `valor_bruto` (obrigatório) e `numero` (opcional), e a nota fica sem chave, sem dados do XML e sem retenções sugeridas (o Financeiro digita as retenções na etapa seguinte); `id` mantém uma nota já registrada e seus arquivos (correção depois de reabrir); notas fora da lista são removidas; `422` se `notas` não for uma lista JSON válida. **Despesas variáveis:** com item marcado como despesa variável na medição (`tem_despesas_variaveis`), é obrigatório ao menos uma nota fiscal **e** ao menos um documento em `despesas` (JSON com a lista final: `{id, tipo: nota_debito\|recibo\|outros, numero, valor, arquivo}`; `arquivo` é a posição na lista `arquivos_despesas`, PDF obrigatório em cada um) e a soma dos valores precisa ser igual a `subtotal_despesas_variaveis` (`400`); sem item marcado, `despesas` precisa vir vazia (`400`). Só a nota fiscal vai para a retenção (validação do Financeiro); os documentos ficam juntados e entram no consolidado. O débito nas NEs (`valor_a_pagar`) é a soma das notas mais a dos documentos |
| `POST /competencias/{id}/reenviar-email-nf` | Reenvia o e-mail da NF ao Financeiro (quem edita o contrato) |
| `PUT /competencias/{id}/retencao` | `{ "notas": [{"nota_id", "ir","inss","iss","pis","cofins","csll"}, …], "discriminacao_conferida": true }` (uma entrada para cada nota; falta de alguma → `400`) (Financeiro, equipe ou SuperRoot). Outro usuário → `403` |
| `POST /competencias/{id}/reenviar-email-retencao` | Reenvia o e-mail da retenção à equipe |
| `POST /competencias/{id}/retencao/recusar` | Recusa a nota fiscal (justificativa obrigatória; e-mail à equipe e a todos os prepostos com o PDF) e reabre a etapa da nota fiscal |
| `POST /competencias/{id}/recusas/{recusa_id}/reenviar-email` | Reenvia o e-mail de uma recusa |
| `POST /competencias/{id}/cadin` | `multipart`: `possui_pendencia`, `certidao`; com pendência: `pendencia` (obrigatória). Com pendência, dispara o e-mail da máscara aos prepostos (equipe em Cc) |
| `POST /competencias/{id}/cadin/{consulta_id}/reenviar-email` | Reenvia o e-mail de uma consulta **com pendência** (quem pode editar o contrato; `400` sem pendência, `404` consulta inexistente) |
| `POST /competencias/{id}/checklist/{documento_id}` | `multipart` `arquivo` |
| `POST /competencias/{id}/checklist/concluir` | Conclui a etapa com os obrigatórios anexados. Falta de obrigatório → `400` com os nomes |
| `POST /competencias/{id}/consolidado` | Gera o documento consolidado. Gerar novamente: quem pode editar o contrato (mesmo direito da primeira geração; `403` para os demais), também após a OB |
| `POST /competencias/{id}/ordem-bancaria` | `multipart` `arquivo`: debita as NEs e conclui |
| `POST /competencias/{id}/zerar` | Sem corpo. Zera a competência inteira (medição: itens copiados, quantidades medidas, ciências, memórias, NEs escolhidas e e-mail; e todas as etapas seguintes, como na reabertura; estorna a OB se estava paga). **Os arquivos das etapas descartadas (memórias, PDFs da avaliação, notas fiscais e XMLs, notas de débito, retenção, CADIN, checklist, consolidado e OB) também são excluídos** (exclusão lógica: ficam em disco para a auditoria, que lista os nomes em `arquivos_descartados`); documentos do checklist reaproveitados de outra competência não são tocados. equipe vigente, criador, controle total ou SuperRoot; demais → `403`. Na tela, botão vermelho "Zerar competência" ao lado de "Reabrir etapa", com alerta e contagem de 5 s |
| `POST /competencias/{id}/reabrir` | `{ "etapa": "…", "justificativa": "…" }` (equipe vigente, criador, controle total ou SuperRoot; demais → `403`) |
| `POST /competencias/{id}/creditos/{credito_id}` | Aplica, **inteiro**, um crédito do fundo (de `creditos_disponiveis`) nesta medição regular ou adicional ainda aberta. Apaga as ciências. `400` com a medição concluída, em competência de diferença ou com o crédito já aplicado; `404` se o crédito não é do contrato |
| `DELETE /competencias/{id}/creditos/{credito_id}` | Devolve ao fundo um crédito aplicado nesta medição ainda aberta. Apaga as ciências. `400` com a medição concluída; `404` se o crédito não está nela |

O `DetalheCompetencia` traz o `ResumoCompetencia` e mais:
- **Contrato e etapas:** `contrato_numero`, `etapas` (as etapas desta competência), `pode_editar`, `integra_equipe`, `pode_gerar_consolidado_novamente`, `liberada`.
- **Medição:**
  - `itens[]` (preço, fator, prevista, medida, subtotal, `saldo`, `glosas`, `saldo_liquido`), `total_previsto`, `total_medido`;
  - `glosas_periodo[]` (`ocorrencia_id`, `data_ocorrencia`, `descricao_ocorrencia`, `registrada_por_nome`, `item_id`, `descricao_item`, `quantidade`);
  - `email_medicao` (`enviado_em`, `ok`, `destinatarios[]`, `erro`), `email_medicao_pendente`, `prazo_contestacao_dias`, `contestacao` (prazo em dias úteis, ver acima) e `pode_reemitir_medicao`;
  - NEs: `notas_selecionadas`, `notas_disponiveis` (todas as NEs do contrato, inclusive as sem saldo livre), cada uma com `saldo` e `saldo_livre`;
  - `avisos[]` (ex.: item medido acima da base do mês ou acima do total do objeto);
  - ciências: `ciencias`, `ciencias_minimas` (hoje 1);
  - `memorias[]` e `medicao_concluida_em`.
- **Avaliação e pagamento:**
  - `avaliacao`: definição, respostas, `nota_final`, `percentual_liberado`, `precisa_avaliacao_gestor`, `ciencias` (mesmo formato das ciências da medição: `usuario_id`, `nome`, `papel`, `registrada_em`), PDFs e reconsideração;
  - `percentual_autorizado`, `valor_autorizado` (medido × % − desconto de reajuste, nunca negativo; sugestão do valor da NF), `desconto_reajuste` (soma dos créditos de reajuste/repactuação que o gestor aplicou nesta competência; `0.00` quando não há), `descontos_reajuste[]` (os créditos aplicados: `id`, `reajuste_id`, `repactuacao_id`, `mes_referencia`, `rotulo` "Crédito de Reajuste (ref. MM/AAAA)" / "Crédito de Repactuação (CCT MM/AAAA, …)", `manual`, `observacao`, `valor`) e `creditos_disponiveis[]` (mesmo formato: os créditos no fundo do contrato, ainda não aplicados; só vem preenchido com a medição regular ou adicional aberta), `diferenca_manual` (complementar gerada por diferença informada manualmente) e `observacoes_manuais[]` (texto das diferenças manuais citadas: a da complementar e as dos créditos manuais aplicados) e `valor_a_pagar` (o que a OB debita: a soma das NFs; antes da NF, o valor autorizado);
  - `reaberturas_permitidas` (o usuário pode reabrir etapas);
  - `empresa_cnpj` (CNPJ da contratada, só dígitos): a etapa do CADIN mostra o campo com botão **Copiar** e o link para a consulta pública do CADIN estadual (`https://www.fazenda.sp.gov.br/cadin_estadual/pages/publ/cadin.aspx`).
- **Notas fiscais:** `notas_fiscais[]`, em ordem (`id`, `ordem`, número, `arquivo`, `xml`, `dados_xml`, `conferencias[]` com `descricao`/`situacao`/`detalhe`, bruto, retenções — `retencao_ir`, `_inss`, `_iss`, `_pis`, `_cofins`, `_csll` —, líquido), `nf_recebida_em`, `prazo_pagamento_dias`, `vencimento_pagamento`, `nf_concluida_em`, `email_nf`.
- **Retenção:** `retencao` (`concluida_em`, `por_nome`, `discriminacao_conferida`, `pdf`) ou `null`, `pode_conferir_retencao`, `email_retencao`, **`recusas[]`** e `pode_recusar`.
- **Etapas:** `etapas_abertas` (aceitam gravação agora; depois da NF, até três ao mesmo tempo) e `etapas_concluidas`.
- **Demais etapas:** `consultas_cadin[]`, `documentos[]` (checklist mensal, com `obrigatorio`), `consolidado`, `ordem_bancaria`, `concluida_em`.

Os arquivos vêm no formato `{anexo_id, nome, tamanho, enviado_em}`.

Erros comuns: `400 invalido` (etapa errada, período não encerrado, ciências insuficientes, saldo de NE insuficiente, retenções inválidas, arquivo recusado), `403` e `404`.

## Consumo no Angular

`ExecucaoApiService` (`frontend/src/app/features/contratos/compartilhado/execucao-api.service.ts`):
- abas **Checklists**, **Formulários de avaliação** e **Execução** do detalhe;
- tela **`/contratos/:id/execucao/:identificador`** (etapas 1 a 8); `?etapa=retencao` (ou outra) abre direto na etapa — é o link dos e-mails. A lista da aba Execução navega pelo `identificador` e exibe o `rotulo`.

## Leitura do XML

`backend/app/services/contratos/leitor_nota_xml.py` detecta o formato e devolve os mesmos campos para todos
(`dados_xml`): `modelo` (`nfe`, `nfse_nacional`, `nfse_sp`), `modelo_rotulo`, `numero`, `serie`, `chave`,
`emissao`, `competencia`, `autorizada`, `situacao`, `emitente` e `tomador` (`cnpj`, `razao_social`,
`inscricao_municipal`), `valor_bruto`, `valor_liquido`, `codigo_servico`, `discriminacao`, `itens[]`
(`descricao`, `quantidade`, `valor_unitario`, `valor_total`), `retencoes` (`ir`, `inss`, `iss`, `pis`, `cofins`,
`csll`) e `informacoes_complementares`. Campo que o formato não tem vem `null` ("não informado na nota").

| Formato | Origem dos principais campos |
|---|---|
| NF-e (modelo 55, `http://www.portalfiscal.inf.br/nfe`) | `ide/nNF`, `serie`, `dhEmi`; `emit`/`dest`; `ICMSTot/vNF`; itens `det/prod`; retenções `retTrib` (vIRRF, vRetPrev, vRetPIS, vRetCOFINS, vRetCSLL) e `ISSQNtot/vISSRet`; autorização `protNFe/infProt` (cStat 100). Não tem competência; código de serviço só com grupo ISSQN |
| NFS-e Padrão Nacional (`http://www.sped.fazenda.gov.br/nfse`) | `nNFSe`, `DPS/infDPS` (`dhEmi`, `dCompet`, `toma`, `serv/cServ` — `cTribNac`, `xDescServ` —, `vServ`), `tribFed` (IRRF, CP, CSLL, PIS/COFINS retidos) e ISS retido (`tpRetISSQN` 2 ou 3), `vLiq` |
| NFS-e Prefeitura de São Paulo (`http://www.prefeitura.sp.gov.br/nfe`) | `ChaveNFe/NumeroNFe`, `DataEmissaoNFe`, `DataFatoGeradorNFe`, prestador/tomador, `ValorServicos`, `CodigoServico`, `Discriminacao`, `ValorIR/INSS/PIS/COFINS/CSLL`, `ValorISS` quando `ISSRetido` |

Segurança: XML com `DOCTYPE`/entidades é recusado e o limite é 5 MB. XML ilegível ou de outro tipo → `400`.
Configurações: `URL_PUBLICA` (links dos e-mails), `TOMADOR_CNPJ` e `SETOR_FINANCEIRO` (só vale até o recurso ACL `financeiro` ter regras).


## Medição adicional (`tipo = adicional`)

Com `permite_medicao_adicional` ligado no contrato, a equipe pode incluir, no período de uma competência, **outra medição com outro pagamento** (ex.: novos funcionários contratados depois que o mês já foi medido), sem alterar a competência original.

- Nasce na etapa `medicao`, **liberada** (sem esperar o fim do período), com **todos os itens do contrato zerados** e com o preço do início do período. `numero_adicional` (1, 2…) é sequencial por período; `rotulo` = `MM/AAAA · Medição adicional N`; `identificador` = `AAAA-MM-adicional-N`.
- `adicional_justificativa`, `adicional_por_nome` e `adicional_anexo` (PDF opcional) aparecem no `DetalheCompetencia`; `pode_incluir_adicional` indica se o botão "Incluir nova medição" deve aparecer.
- Segue **todo o rito**: ciências, avaliação (com formulário ativo e % de liberação), nota fiscal, retenção, CADIN, checklist, consolidado e OB, de forma independente da competência original.
- Nenhum item tem teto de quantidade: contínuo acima do previsto gera aviso (`avisos`); sob demanda acima do saldo da vigência exige a justificativa e a ciência acima do objeto, como na regular. A quantidade concluída conta como executada.
- **Zerar** uma adicional mantém os itens (só as quantidades voltam a zero): ela não recopia o cadastro como a regular. Para recomeçar do nada, a equipe usa **Excluir medição adicional** e inclui outra (a numeração recomeça).
- Para concluir, ao menos um item precisa de quantidade maior que zero. Não gera alerta de atraso por período. A equipe é avisada pela notificações quando uma medição adicional é incluída.


## Tarefas no Módulo Tarefas

Cada competência regular liberada gera, na equipe **Contratos** do Módulo Tarefas, uma tarefa por etapa (medição, avaliação, nota fiscal, retenção, CADIN, checklist, consolidado, subir no SEI, despachar e juntar a OB), com prazos em dias úteis. Elas são **controladas por este módulo**: andam sozinhas a cada ação de escrita (`_auditar` chama `sincronizar_tarefas`) e na rotina das 07:00, e guardam o histórico de quem fez o quê. Contratos com "Liberar todas as competências" ficam de fora. Regras, prazos, rodadas da nota fiscal e endpoint de sincronização em [tarefas.md](tarefas.md#tarefas-das-competências-de-contratos).

**Tela da etapa Nota fiscal (sem mudança de API):** o aviso de recusa mostra a justificativa, quem recusou e quando; o histórico de recusas fica recolhido (e-mail com a lista de destinatários recolhida); cada nota é um cartão com áreas de **PDF** (obrigatório) e **XML** (opcional) que aceitam clicar, arrastar e soltar ou colar (Ctrl+V); atalhos de prazo (15, 30 e 45 dias) e vencimento calculado em texto; resumo com a soma das notas, o valor autorizado e a diferença; barra de envio fixa com o que ainda falta e, depois de uma recusa, o botão "Enviar nova nota ao Financeiro". Os títulos das etapas deixaram de ter número (a trilha de passos já numera).

## Despacho de pagamento (texto na tela, fora do consolidado)

Máscara global do tipo `despacho` (`POST/PUT/DELETE /api/contratos/modelos`, em **Contratos → Modelos → Despacho de pagamento**), com `html` do editor rico (alinhamento centralizado e negrito valem na tela e na cópia) e `ativo`. Quem edita: SuperRoot ou controle total em Contratos (como a portaria). **Só uma máscara de despacho pode ficar ativa** (outra ativa responde `409`). Ao criar, a tela já traz o texto padrão do despacho.

- **Placeholders** (`GET /api/contratos/modelos/despacho/placeholders`, lista fechada), escritos `#nome`, `#nome#` ou `##nome##`; qualquer outro `#...` responde `400` com a lista dos inválidos:
  - contrato e competência: `nrocontrato`, `razaosocialempresa`, `cnpjempresa`, `objetodocontrato`, `processogestao`, `iniciocompetencia`, `fimcompetencia`, `mescompetencia` (ex.: Agosto/2026), `vencimentodanotafiscal`;
  - por função do contrato (`gestor`, `gestorsuplente`, `fiscaladministrativo`, `fiscaladministrativosuplente`, `fiscaltecnico`, `fiscaltecnicosuplente`): `nome<função>`, `cargo<função>` (cargo do usuário), `funcao<função>` (ex.: "Gestor do Contrato") e `setor<função>` (departamento do usuário);
  - autoridade: `nomeautoridade`, `cargoautoridade`, `setorautoridade`.
  - **Parágrafo com placeholder de pessoa vazio é omitido** (função sem designado, autoridade não cadastrada): o bloco de assinatura inteiro some.
- **Autoridade do despacho:** campo `autoridade_despacho_id` do **contrato** (usuário ativo; `400` se inexistente ou inativo), enviado em `GravacaoContrato` e devolvido em `DetalheContrato.autoridade_despacho` (`{id, nome, cargo, departamento}` ou nulo). Escolhida na edição do contrato (bloco "Gestão e fiscalização") e mostrada na aba Principal. Não faz parte da portaria nem do texto gerado: é cadastro de cada contrato.
- **Onde aparece:** `GET /api/contratos/{contrato_id}/competencias/{competencia_id}/despacho` (`DespachoCompetencia`: `html` formatado e `titulo`; `html` nulo se não há máscara ativa; ACL ≥ LEITURA) devolve o texto preenchido com os dados atuais do contrato e da competência. A etapa **Download** mostra esse texto formatado, com o botão **Copiar** (para colar no SEI). **O documento consolidado não muda**: o despacho não entra nele e nada é gravado.
- **PDFs protegidos:** arquivos enviados com restrição de edição (senha de proprietário) são abertos normalmente na montagem; PDFs que exigem senha para abrir ficam de fora e a contracapa avisa "Arquivo ausente ou ilegível" (antes derrubavam a geração com erro `500`).
- Migração `a8c4e6f1b3d5` (coluna `contratos.autoridade_despacho_id` e o tipo `despacho` em `contratos_modelos`).

## E-mail de pendência no CADIN (máscara) e memorial

Máscara global do tipo `email_cadin` (`POST/PUT/DELETE /api/contratos/modelos`, em **Contratos → Modelos → E-mail de CADIN**), com `assunto` e `html` do editor rico e `ativo`. Quem edita: SuperRoot ou controle total em Contratos (como o despacho). **Só uma máscara pode ficar ativa** (outra ativa responde `409`); `assunto` e `html` são obrigatórios (`422`) e placeholder fora da lista responde `400`. A migração `c1e7a3d9f5b2` semeia uma máscara padrão **ativa** (editável) e cria as colunas de resultado do e-mail em `contratos_competencias_cadin`.

- **Placeholders** (`GET /api/contratos/modelos/email-cadin/placeholders`, lista fechada, escritos `#nome`, `#nome#` ou `##nome##`; valem no assunto e no texto): os do despacho (menos a autoridade e o vencimento da nota fiscal) e os da consulta.
- `#nrocontrato`: Número do contrato (ex.: 018/2024)
- `#razaosocialempresa`: Razão social da contratada
- `#cnpjempresa`: CNPJ da contratada
- `#objetodocontrato`: Objeto do contrato
- `#processogestao`: Número do processo SEI de gestão do contrato
- `#iniciocompetencia`: Primeiro dia do período da competência (dd/mm/aaaa)
- `#fimcompetencia`: Último dia do período da competência (dd/mm/aaaa)
- `#mescompetencia`: Mês e ano da competência (ex.: Agosto/2026)
- `#nomegestor`: Nome do gestor (ponha em negrito no editor)
- `#nomegestorsuplente`: Nome do gestor suplente (ponha em negrito no editor)
- `#nomefiscaladministrativo`: Nome do fiscal administrativo (ponha em negrito no editor)
- `#nomefiscaladministrativosuplente`: Nome do fiscal administrativo suplente (ponha em negrito no editor)
- `#nomefiscaltecnico`: Nome do fiscal técnico (ponha em negrito no editor)
- `#nomefiscaltecnicosuplente`: Nome do fiscal técnico suplente (ponha em negrito no editor)
- `#nome…`, `#cargo…`, `#funcao…` e `#setor…` para cada função da equipe (gestor, gestor suplente, fiscal administrativo, fiscal técnico e os suplentes), como no despacho (parágrafo com pessoa vazia é omitido).
- **Da consulta:** `#pendencia` (descrição digitada), `#dataconsulta` e `#horaconsulta` (horário de São Paulo) e `#usuarioconsulta` (quem registrou).
- **Para quem:** Para = prepostos ativos da empresa; Cc = integrantes vigentes da equipe do contrato; Reply-To = equipe.

**Memorial do CADIN (consolidado).** Quando alguma consulta da competência teve pendência, o consolidado traz, logo depois da última certidão (a sem pendência), o "Memorial do CADIN": uma tabela com **todas** as consultas, da primeira à última, com número, data e hora, resultado ("Com pendência" ou "Sem pendência") e quem inseriu. Só os fatos, sem texto de conclusão. Sem pendência alguma, o consolidado segue como antes (contracapa e certidão). O memorial é gerado a cada geração do consolidado e guardado como anexo (`contrato-execucao-cadin-memorial`).

## Ordem Bancária (OB): `POST /api/contratos/{contrato_id}/competencias/{competencia_id}/ordem-bancaria`

Etapa final da competência. `multipart/form-data` com o campo `arquivo` (**PDF**, até `ANEXOS_TAMANHO_MAXIMO_MB`, 25 MB por padrão). É a **única informação da OB**: o sistema não recebe número, data nem valor.

**Documentos Importantes:** o documento consolidado da competência e a OB/PD juntada aqui aparecem juntos em um único item **"Pagamento MM/AAAA"** do contrato, com a data em que a OB foi juntada (`GET /api/contratos/{contrato_id}/pagamentos`, ver [contratos-cadastro.md](contratos-cadastro.md)); vale também para competências já pagas, e a reabertura da competência retira o item.

- **Quando:** só com `etapa_atual = ordem_bancaria` (todas as etapas anteriores concluídas, inclusive o consolidado). Em outra etapa, `400` com a etapa atual (ou "já foi concluída").
- **O que faz:** anexa o PDF, debita nas NEs escolhidas na medição, na ordem escolhida, o **valor a pagar** (soma das notas fiscais, valores brutos), lança um `pagamento` no extrato de cada NE usada e conclui a competência (`etapa_atual = concluida`). Sem saldo suficiente nas NEs, o que falta é debitado na **última** NE, que fica com saldo negativo até o reforço do empenho ser cadastrado (Alterar NE).
- **Repetir:** depois de aceita, a mesma chamada é recusada (`400`); para corrigir é preciso reabrir a competência (SuperRoot ou gestor), o que estorna os débitos.
- **Quem pode:** quem pode editar o contrato (equipe vigente, criador, controle total ou SuperRoot, com Modificação em Contratos) **ou** quem tem em **algum perfil** a ação própria **"Lançar ordem bancária"** (`LANCAR_OB`, ver [acl.md](acl.md#ações-próprias-de-um-módulo)). A ação própria vale em **qualquer contrato** e **só** para a OB: a conta não altera mais nada no contrato. Para a integração achar o contrato e a competência (`GET /contratos`, `GET /contratos/{id}/execucao`), o perfil também precisa de **Consultar contratos** (`LEITURA`).
- **E-mail de pagamento:** sai em segundo plano ao lançar a OB, **exceto** em execução retroativa: competência anterior à data "Desconsiderar alertas a partir de" do contrato (ou ao corte global de 01/09/2026) conclui normalmente, mas **não envia e-mail**; o motivo fica em `email_ob_erro` e `POST …/ordem-bancaria/reenviar-email` continua disponível para quem quiser avisar mesmo assim. Vale também para a OB concluída pelo SIGEO.
- **Erros:** `400` etapa errada ou arquivo inválido; `401`; `403` sem permissão; `404` contrato ou competência inexistente.
- **Auditoria:** `contrato.execucao.ordem_bancaria` (com o débito e as NEs usadas).

## Competência retroativa (anterior ao corte de alertas)

Competência que termina **antes do corte de alertas** (parâmetro `corte_alertas_a_partir_de`, maior que o "Desconsiderar alertas a partir de" do contrato; ver [contratos-parametros.md](contratos-parametros.md)) e que **ainda não passou** por retenção, checklist, CADIN ou consolidado segue um **caminho curto**: **medição → avaliação (quando houver) → nota fiscal → OB**. É a execução de períodos antigos lançada depois (carga histórica, vigência retroativa).

- `etapas` do detalhe vêm sem `retencao`, `checklist`, `cadin` e `consolidado`; juntar a nota fiscal leva direto a `ordem_bancaria`. O checklist não é copiado e o Financeiro não recebe a pendência de retenção. O campo `retroativa` do detalhe indica o caminho curto. Competência que já passou por alguma dessas etapas (ou está nelas) **mantém o fluxo completo**, para não esconder dados gravados.
- **Sem e-mails e sem avisos:** não saem o e-mail da medição, da avaliação nem da nota fiscal, nem os avisos na caixa de notificações; o e-mail de pagamento (OB) também não sai (o motivo fica em `email_ob_erro` e `POST …/ordem-bancaria/reenviar-email` continua valendo). Ao concluir a medição **não se exige preposto nem prazo de contestação** (`prepostos_ids` e `prazo_contestacao_dias` são ignorados).
- **Busca da OB no SIGEO** pela tela: ver a rota abaixo; ao juntar a nota fiscal de uma competência retroativa de contrato com Processo Financeiro, a tela pergunta se quer buscar a OB agora. Se não, vale a conferência geral do sistema.

### `POST /api/contratos/{contrato_id}/competencias/{competencia_id}/ordem-bancaria/sigeo`

Busca agora no SIGEO as OBs do Processo Financeiro cujo texto traz o mês da competência (ou, sem mês, o número da nota fiscal da competência; ver [integracao-sigeo.md](integracao-sigeo.md)); se a soma for igual ao líquido a pagar, conclui a etapa (comprovante, débito nas NEs). Só com a competência na etapa `ordem_bancaria` e o contrato com Processo Financeiro (`400` nos outros casos). Quem pode: quem edita o contrato ou tem a ação "Lançar ordem bancária". Resposta `200`: `{"concluida": bool, "mensagem": str}` (OB encontrada, motivo da pendência ou "ainda não saiu"; nada é alterado se não concluir). O detalhe da competência traz `pode_buscar_ob_sigeo` (espera a OB e o contrato tem Processo Financeiro).

### `POST /api/contratos/{contrato_id}/competencias/{competencia_id}/ordem-bancaria/sigeo/juntar`

Junta à competência uma das OBs que a conferência do SIGEO **sugeriu** e não pôde juntar sozinha (botão "Juntar esta OB" na etapa da OB). A pessoa confere que o pagamento é desta competência; o sistema faz o resto, como na OB achada sozinha.

- **Quem pode:** quem edita o contrato (equipe vigente, criador, controle total ou SuperRoot, com Modificação em Contratos) **ou** quem tem no perfil a ação "Lançar ordem bancária".
- **Corpo (JSON):**

| Campo | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `codigo` | string | sim | `codigo` de uma das OBs em `ob_sigeo_sugestoes` do detalhe da competência (ex.: `390001000012026OB02059`). |

- **Efeito:** gera o "Comprovante de pagamento (SIGEO)" com o nome de quem confirmou, debita o **valor a pagar** nas NEs escolhidas (como na OB anexada), grava `ob_origem = sigeo`, `ob_numero`, `ob_data`, `ob_valor`, limpa `ob_sigeo_pendencia` e `ob_sigeo_sugestoes`, conclui a competência, audita (`contrato.execucao.ordem_bancaria.sigeo`) e envia o e-mail de pagamento em segundo plano.
- **Resposta `200`:** o detalhe da competência (`DetalheCompetencia`), já concluída.
- **Erros:** `400` (`regra_contrato`) se a competência não está na etapa `ordem_bancaria`, se a OB não está entre as sugeridas, se já foi juntada a outra competência; `409 saldo_ne_insuficiente` se falta saldo nas NEs e o corpo não traz `ciente_falta_saldo: true`; `403` sem permissão; `404` contrato ou competência inexistente.

Exemplo:

```json
{"codigo": "390001000012026OB02059"}
```

O detalhe da competência traz `ob_sigeo_sugestoes`: lista de `{codigo, numero, lancamento, valor, descricao}` com as OBs candidatas (vazia fora da etapa da OB ou quando não há pendência).

## Competência lançada por carga histórica (`carga_historica`)

Competências pagas antes de entrarem no sistema podem ser lançadas depois, a partir dos documentos do processo de pagamento (medição, notas fiscais e OBs). Elas ficam marcadas (`carga_historica_em`, `carga_historica_obs` em `contratos_competencias`) e o detalhe da competência traz `carga_historica`: `em` (quando), `observacao` (de onde vieram os dados e o que não foi aplicado) e `excedentes[]` (itens medidos **e pagos** acima do saldo mensal previsto, com a conta de cada um: "a medição (152,0000) passa do teto (140,0000 = …)"). A tela da competência mostra o aviso **Lançamento histórico** com essa lista, para ficar claro que o limite mensal de quantidades **não foi aplicado** àquele lançamento. `carga_historica` é `null` nas competências normais.

## OB concluída pelo SIGEO

Além do PDF juntado pela equipe, a etapa da OB pode ser concluída pela conferência diária do SIGEO (08:00), para contratos com Processo Financeiro: ver [integracao-sigeo.md](integracao-sigeo.md). O detalhe da competência traz `ob_origem` (`manual` | `sigeo`), `ob_numero`, `ob_data`, `ob_valor` (SIGEO), `ob_sigeo_pendencia` (por que a conferência ainda não concluiu), `ob_sigeo_sugestoes` (OBs candidatas para juntar com um clique) e `ob_sigeo_verificado_em`. Com origem SIGEO o arquivo da OB é o "Comprovante de pagamento (SIGEO)" gerado pelo sistema. A reabertura limpa esses campos.

## Diário de bordo no documento consolidado

Toda competência com ocorrência no diário de bordo que a afeta (`ocorrencias_da_competencia`: a competência apontada no registro ou, nos registros antigos, a que contém a data) leva o **diário de bordo** no documento consolidado, com ou sem avaliação de qualidade: o PDF "Diário de bordo da competência" (com os anexos das ocorrências) é gerado na hora do consolidado e entra logo depois da medição e da avaliação, antes das notas fiscais, com SHA-256 na Folha de autenticação. Sem ocorrência, nada muda.
