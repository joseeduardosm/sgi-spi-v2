# Changelog

Todas as mudanças relevantes do SGI SPI (antigo contratos-spi) ficam registradas aqui, da mais recente para a mais antiga.
Toda alteração é registrada aqui assim que é feita; commit e push só quando o usuário pedir (ver `AGENTS.md`, seção "Changelog e commits").

Formato de cada entrada: data, e as seções **Adicionado**, **Alterado**, **Corrigido** e **Removido**, conforme o caso.
Informe também migrações do banco e endpoints novos ou alterados.

## 2026-12-01

### Adicionado
- **Chamados — Tarefa cíclica (recorrente sem serviço)**: chamados recorrentes não precisam mais de um serviço ITIL. Cada recorrente agora define destinatários (setores e/ou pessoas) diretamente. O chamado gerado automaticamente aparece na fila do setor destinatário sem SLA.
  - Modelos: tabela `chamados_recorrentes_destinatarios` (recorrente_id + setor_id | usuario_id); `Chamado.servico_id` passa a aceitar `null`
  - Backend: `configuracao.py`, `tarefas_agendadas.py`, `chamados.py` (rotas), `schemas/chamados.py`
  - Frontend: `chamados.models.ts`, `recorrente-detalhe.component.ts`, `recorrentes-lista.component.ts`, `parametros-chamados.component.ts`
  - Migration: `b3c7d9e1f5a2_chamados_recorrentes_sem_servico` (rodar `alembic upgrade head`)
- **Instalar — Wizard: correção de travamento no sudo**: `subprocess.run()` recebia `stdin=subprocess.DEVNULL` para evitar que `sudo bash -c '...'` bloqueie pedindo senha no tty. Sudoers do wizard atualizado para incluir `/bin/bash *`.

### Corrigido
- **Nginx — conflito de porta 8000 com uvicorn causava queda do nginx ao reiniciar**: o config gerado na instalação original usava `listen 8000` para permitir acesso HTTP interno (bypassa redirect HTTPS). Uvicorn também ocupa `127.0.0.1:8000`, então nginx não conseguia fazer bind ao reiniciar. Corrigido em produção (listen 80) e futuros installs já usam `__PORTA__` (padrão 80) no template.
  - Arquivo: `/etc/nginx/sites-available/sgi-spi` (produção)
- **Instalar — Seção 9: vault, qmd e Claude Code**: `instalar.sh` agora provisiona a seção 9 completa — instala `uv`/`uvx`, configura o prefixo npm global (`~/.npm-global`), instala Claude Code, instala e configura o `qmd` (motor de busca semântica do vault), cria `~/vault`, baixa os 3 modelos GGUF do qmd (~2,2 GB) e registra `qmd` e `context7` como MCP servers no `~/.claude.json`. Idempotente: cada passo só age se necessário. O vault é criado vazio e será populado na sincronização com o servidor oficial.
  - Arquivo: `scripts/instalar.sh`
- **Chamados — Recorrentes: travas de Patrimônio não eram totalmente ignoradas quando `necessita_patrimonio = false`**: a implementação anterior só bypassava a trava de "aguardando validação de localização", mas mantinha a trava de "vincule um bem patrimonial antes de resolver" (vinda do `exige_patrimonio` do serviço). Ambas as travas agora são ignoradas para chamados gerados por recorrentes com `necessita_patrimonio = false`. Também corrigida a resposta da API: o campo `exige_patrimonio` no detalhe do chamado agora retorna `false` para chamados de recorrentes com `necessita_patrimonio = false`, para que o frontend não exiba a obrigatoriedade.
  - Arquivo: `backend/app/services/chamados/servico.py` (função `resolver`)
  - Arquivo: `backend/app/api/routes/chamados.py` (campo `exige_patrimonio` no detalhe do chamado)
- **Contratos — Reajuste: meses em haver não aparecem no segundo reajuste consecutivo em atraso**: quando o primeiro reajuste era concluído e gerava a competência de diferença, ele carimbava os meses medidos com `diferenca_coberta_por_reajuste_id`. O filtro de `_competencias_medidas` excluía qualquer mês carimbado — inclusive para o *segundo* reajuste, que tem uma diferença de preço completamente distinta. Corrigido: o filtro agora exclui apenas meses já cobertos pelo *mesmo* reajuste (`!= reajuste.id`), permitindo que reajustes subsequentes calculem a diferença sobre os mesmos meses.
  - Exemplo: 1º reajuste (4,84%) cobre 06/2025–10/2026 → paga R$ 2.040,21. 2º reajuste (3,92%, a partir de 25/06/2026) também precisa dos meses 06–10/2026 para pagar mais R$ 769,35. Antes: retornava "nada em haver". Depois: exibe os meses e o total correto.
  - Arquivo: `backend/app/services/contratos/servico_reajuste.py` (`_competencias_medidas`)
- **`scripts/instalar.sh` — Compatibilidade com Python 3.14 (Ubuntu 26.04+)**: a instalação completa tentava instalar `python3.12` via PPA deadsnakes, indisponível no Ubuntu 25+/26+, abortando com `set -euo pipefail`. Removida a dependência de python3.12; o flag `PYO3_USE_ABI3_FORWARD_COMPATIBILITY=1` cobre a compilação em qualquer versão. Versões modernas de pydantic (≥ 2.14) e sqlalchemy (≥ 2.1) já distribuem wheels nativos para Python 3.14, sem compilação alguma.
  - Arquivos: `scripts/instalar.sh`, `setup_agent/requirements.txt`
- **`scripts/instalar.sh` — Bug no sudoers do wizard**: `command -v psql` retornava vazio num servidor novo (psql ainda não instalado), gerando entrada inválida no sudoers e abortando o `visudo`. Corrigido para usar `/usr/bin/psql` como fallback.
  - Arquivo: `scripts/instalar.sh`
- **Setup Agent — Autenticação via token SGI**: a validação de token SuperRoot chamava `GET /api/autenticacao/eu`, endpoint inexistente (retornava 404). Resultado: todas as requisições Angular ao Setup Agent retornavam 401, que o interceptor HTTP transformava em redirecionamento para o login. Corrigido para validar os `papeis` diretamente no payload do JWT (após verificação de assinatura), sem chamada de volta ao SGI. Fallback via API mantido para tokens antigos sem o campo `papeis`.
  - Arquivo: `setup_agent/autenticacao.py`
- **Setup Agent — Estilização das abas** (`/admin/setup`): botões das abas (Infraestrutura, Git, Nginx, Ambiente, Banco, Releases) apareciam sem estilo porque o template usava `class="abas-secundarias"/"aba-secundaria"` inexistentes. Corrigido para usar o padrão global `.abas > button[.ativa]`.
  - Arquivo: `frontend/src/app/features/setup/setup-admin.component.ts`
- **Setup Agent — Padding interno das seções** (`/admin/setup`): conteúdo não-tabela após a `barra-ferramentas` em várias abas (Nginx, Manutenção, Servidores parceiros, Banco, Releases) ficava sem recuo horizontal, colado na borda do painel. Corrigido adicionando `formulario-perfil` ou `padding: 0 24px 24px` nos wrappers de conteúdo.
  - Arquivo: `frontend/src/app/features/setup/setup-admin.component.ts`

### Alterado
- **Contratos — Competência de diferença de reajuste/repactuação**: fluxo simplificado para os tipos `diferenca_reajuste` e `diferenca_repactuacao`. As etapas de retenção, checklist, CADIN e consolidado são dispensadas; o caminho passa a ser `medição → nota fiscal → OB → concluída`. Avaliação já era dispensada nesses tipos.
  - Migration: avança para `ordem_bancaria` competências de diferença presas nas etapas dispensadas (`f1a2b3c4d5e6`)

## 2026-11-30

### Adicionado
- **Contratos — Versionamento de itens / Fluxo de aprovação por toda a equipe**: o fluxo de correção de itens (`CorrecaoItens`) foi reescrito. O autor propõe; todos os demais membros da equipe vigente precisam aprovar (ou um controle_total aprova sozinho). Uma reprova cancela imediatamente. O contrato fica suspenso para medição, reajuste e repactuação enquanto houver correção pendente. A aba Correções exibe o painel de votos (quem aprovou ✓, quem reprovou ✗, quem ainda falta) com as justificativas individuais.
  - Novo endpoint: `POST /api/contratos/{id}/itens/correcoes/{id}/votar` (substitui `/confirmar` e `/recusar`)
  - Migration: tabela `contratos_correcoes_itens_votos` com `UNIQUE(correcao_id, usuario_id)` (`d4e5f6a7b8c9`)
  - `ListaCorrecoes` agora retorna `ha_pendente: bool` (sinaliza o bloqueio)
- **Contratos — Versionamento de itens**: o campo `calcula_pro_rata` passa a ser corrigível pelo fluxo de aprovação (CorrecaoItens). A cada correção aplicada o item ganha versão (`_v2`, `_v3` …) visível na aba Correções; documentos gerados não exibem o sufixo.
  - Migration: coluna `versao INT DEFAULT 1` em `contratos_itens` (`b2c3d4e5f6a7`)
- **Contratos — Meses parciais**: aba permanente "Meses parciais" com grade editável (item × mês). Permite informar a quantidade real para cada mês com fator < 1 (início/fim no meio do mês); deixar em branco usa o cálculo automático (pró-rata ou integral por item). Se a quantidade informada divergir > 20% do esperado, modal com contagem regressiva de 5 s exige confirmação antes de salvar.
  - Novo `GET /api/contratos/{id}/meses-parciais`
  - Novo `PUT /api/contratos/{id}/meses-parciais`
  - Migration: tabela `contratos_itens_meses_parciais` com `UNIQUE(item_id, competencia)` (`c3d4e5f6a7b8`)
- **Contratos — Wizard pós-cadastro de meses parciais**: ao criar um contrato com meses parciais, o sistema exibe automaticamente a grade de meses parciais num modal antes de redirecionar para o detalhe. Contratos sem meses parciais redirecionam diretamente.
- **Chamados — Recorrentes / "Exige validação pelo Patrimônio"**: novo campo `necessita_patrimonio` (padrão `false`) no cadastro do chamado recorrente. Quando `false`, chamados gerados por esse recorrente ignoram a trava de validação de localização pelo Patrimônio, mesmo que o serviço tenha `exige_patrimonio = true`.
  - Migration: coluna `necessita_patrimonio BOOLEAN DEFAULT false` em `chamados_recorrentes`

### Corrigido
- **Contratos — Painel / Vigência atual**: card "Valor global (vigência atual)" exibia o valor total do contrato; agora usa corretamente o valor da vigência em vigor.
- **Patrimônio — Painel**: adicionados cards de resumo no cabeçalho (total de bens, em uso, disponíveis, em manutenção).

## 2026-11-26

### Adicionado
- **Chamados — Marcadores por serviço**: cada serviço (catálogo de chamados) pode ter marcadores coloridos (paleta de 12 cores, igual a Tarefas). O chamado nasce com o marcador padrão do serviço; durante o atendimento a equipe pode adicionar/remover marcadores. Os marcadores aparecem no painel ao vivo; quando pendente, exibe só badge "Pendente".
  - `GET/POST /api/chamados/parametros/servicos/{id}/marcadores`, `PUT/DELETE .../marcadores/{mid}` (CONTROLE_TOTAL)
  - `PUT /api/chamados/{numero}/marcadores` (atendente)
  - Migrações: tabelas `chamados_marcadores`, `chamados_marcadores_vinculos`

### Alterado
- **RH — Fluxo de férias/LP: líder imediato e autoridade**: o líder imediato passa a ser chamado de autorizador (etapa 1 = "autorizar"); o autorizador configurado em Dados Funcionais passa a ser "autoridade" (etapa 2 = "dar ciência"). Só a ciência da autoridade (verde) agenda definitivamente. Campo "Autorizador de férias e LP" renomeado para "Ciência da autoridade"; "Substituto do autorizador" vira "Substituto da autoridade". Calendário agora tem 3 cores: cinza (aguardando líder), amarelo (líder autorizou), verde (autoridade deu ciência).
- **Chamados — Renomeação interna categoria→serviço**: tabelas `chamados_categorias→chamados_servicos`, `chamados_categorias_setores→chamados_servicos_setores`; coluna `categoria_id→servico_id` em chamados e tabelas relacionadas; rotas `/parametros/categorias→/parametros/servicos`. A classificação ITIL (`chamados_categorias_itil`) não foi alterada.

### Corrigido
- **Chamados — layout responsivo do detalhe**: coluna da direita (Situação, Prazos, Pessoas, Classificação) não aparecia em telas com escala do sistema elevada (ex.: 125%). Corrigido substituindo o media query `max-width: 1100px` por container query `@container (max-width: 900px)` no `.modulo-chamados`.


## 2026-11-17

### Alterado
- **Rede — acesso em cascata**: switch de acesso pode ser cadastrado ligado a outro switch de acesso (`pode_ficar_acima`). A cadeia passa a ser conferida pelo caminho até o core (`chega_ao_topo`) no cadastro (o de cima precisa chegar ao core, `409 cadeia_invalida`), no desligar, no excluir e no trocar (`409 unica_ligacao_para_cima`): dois acessos ligados só um no outro não contam como ligados para cima.
- **Rede — distribuição em cascata**: switch de distribuição pode ser cadastrado ligado a outra distribuição, além do core primário e do secundário (`pode_ficar_acima`, `ROTULO_ACIMA` e o filtro do cadastro na tela), com a mesma conferência do caminho até o core.
- **Rede — rack e U obrigatórios** (menos access point): `400 sem_rack` no `POST` e no `PUT` de equipamento (`_validar_equipamento`); a importação LLDP não exige (`exigir_rack=False`). Testes usam um rack por equipamento (`_rack`).
- **Rede — cadastro do equipamento**: rack desenhado ao escolher (`app-rack-rede` com modo escolha) e U por clique com confirmação Sim/Não (opção `simNao` nova no `DialogosService`); `*` nos obrigatórios; no passo Conexão, portas escolhidas pela face (`app-seletor-porta-face`, novo), velocidade em fichas e "Copiar da porta …".

### Adicionado
- **Rede — tipos firewall e servidor**: `TIPOS_EQUIPAMENTO`/`TipoEquipamento` e o CHECK `ck_rede_equipamentos_tipo` (migração `f6b8d0a2c4e5`, nova cabeça); tratados como roteador e "outro" (IP, rack e U, abaixo de switch de acesso, sem função). Filtros "Firewalls" e "Servidores" na lista de equipamentos.
- `GET /api/rede/equipamentos/destinos-cadastro?tipo=&funcao=` (Controle total): equipamentos e portas elegíveis para a ligação do cadastro (`servico.destinos_do_cadastro`), usado em "Conectado em".


## 2026-11-13

Migrações novas (cabeça `e5a7c9b1d3f4`): Rede `c3e5a7b9d1f2` (acesso SSH do equipamento e tabela `rede_leituras`); Contratos `d4f6b8a0c2e3` (`modo_retroativo`/`modo_retroativo_em` em reajustes e repactuações, `valores_meses` na diferença manual; quem tinha diferença manual vira `manual`, os encerrados `automatico`) e `e5a7c9b1d3f4` (situação `sem_efeito` em reajustes, repactuações e alterações; colunas `sem_efeito_em/por_id/por_nome/motivo` nelas e no processo de prorrogação; processos `desfeito` viram `sem_efeito`). Nova dependência: `netmiko==4.4.0`.
Correção de dados: contrato 007/2024 (LIMPEZA), as duas repactuações apagadas, itens de volta ao preço original, competência de diferença excluída e CCT retirada dos Documentos importantes (backup completo do banco antes, em `/home/administrador/backup-antes-repactuacao-007-2024-20261113-1055.dump`).

### Adicionado
- **Contratos — tornar sem efeito** um evento concluído (`POST /api/contratos/{id}/{reajustes|repactuacoes|alteracoes|prorrogacoes|vigencias-retroativas}/{registro_id}/sem-efeito`, `{motivo}` 10+ caracteres, `204`; `services/contratos/servico_sem_efeito.py`): desfaz preços, quantidades, competência de diferença, crédito no fundo, meses travados da diferença manual e o valor global reajustado; prorrogação e vigência retroativa reaproveitam o desfazer delas. Bloqueia (`409`, motivo em `detalhe`) com evento concluído depois, prorrogação ou correção de itens posterior, diferença com medição/NF, crédito aplicado ou mês medido com o valor novo. Situação `sem_efeito` com quem/quando/motivo nos históricos (`pode_tornar_sem_efeito`, `motivo_bloqueio`), auditoria `contrato.<tipo>.sem_efeito`. Botão `app-tornar-sem-efeito` (modal com motivo) nos históricos de reajuste, repactuação, aditamento/supressão, prorrogação e vigência retroativa.
- **Contratos — aba Eventos** (só Controle total): `GET /api/contratos/{id}/eventos` (`categoria`, `busca`, `ordem`, `sentido`, `pagina`, `por_pagina`; `services/contratos/servico_eventos.py` e `eventos_catalogo.py`), com chips por categoria, busca sem acento, colunas ordenáveis e o botão "Tornar sem efeito" nas conclusões. As conclusões passam a gravar `registro_id` na auditoria.
- **Contratos — cálculo manual ou automático** da memória retroativa (reajuste e repactuação): `PUT …/{reajustes|repactuacoes}/{id}/modo-retroativo` (`{modo}`); a memória e a conclusão exigem a escolha. No manual o sistema não calcula a diferença dos meses medidos; a diferença é informada **mês a mês** (`PUT …/diferenca-manual` com `competencias_ids` + `valores` repetidos), da data de efeito até o mês em andamento, medidos ou não; complementar com uma linha por mês.
- **Contratos — contracapa** antes de cada documento do checklist no consolidado da repactuação (padrão do consolidado da competência).
- **Rede — trocar a ligação** numa operação só (`POST /api/rede/portas/{id}/conexao/trocar`, `{lado?, porta_id | bem_id | descricao, outro_lado?, religar_antigo?}`): muda o destino sem passar por "sem cabo para cima"; com `religar_antigo`, põe um patch panel no meio de um cabo existente (o outro lado da porta do patch panel fica com o destino antigo). A cadeia é conferida no fim (`409 unica_ligacao_para_cima`, nada muda).
- **Rede — leitura do equipamento por SSH** (DESATIVADA por enquanto: `LEITURA_SSH_ATIVA = False` no backend e no frontend; as rotas respondem `409 leitura_desativada`). Leitor genérico com Netmiko (`services/rede/leitura_ssh.py`): detecta o fabricante e tenta Huawei VRP/YunShan, Dell OS6, H3C Comware e Cisco IOS; só comandos `display`/`show` (trava em `_so_consulta`), várias tentativas por informação, prazo de 45 s. `services/rede/servico_leitura.py`: testar no cadastro (sugere o cabo de subida pelo LLDP), ler e guardar (liga sozinho os vizinhos LLDP), resumo e aplicar. Rotas `POST /api/rede/leitura/testar`, `POST|GET /api/rede/equipamentos/{id}/leitura`, `POST …/leitura/aplicar`. Acesso por equipamento (`acesso_usuario`, `acesso_senha` cifrada com Fernet, `acesso_porta`, `acesso_tipo`). Saídas reais do Huawei S5755 em `tests/dados_rede/`.
- **Changelog — só os módulos da pessoa**: a tela e a bolinha do menu mostram só as novidades dos módulos a que a pessoa tem acesso (`core/changelog/visibilidade-novidades.ts`; SuperRoot vê tudo).

### Alterado
- **Contratos — diferença manual**: `meses_sem_medicao` ganha `medida`, `em_andamento` e `valor`; a observação dos documentos passa a dizer "referente aos meses … no cálculo manual" (antes "devido à falta de medição"). Desfazer prorrogação e vigência retroativa (`DELETE …`) exigem `motivo` na query (`422` sem ele).
- **Rede — patch panel**: os lados aparecem como **Conector RJ45** (frente) e **Terminal Punch Down** (fundo) na tela, na descrição automática e no caminho; o valor gravado continua `frente`/`fundo`.
- **Rede — tela da porta**: no patch panel, Fundo e Frente em cartões lado a lado, com o formulário de ligar aberto só no lado escolhido; "O que está ligado" em botões (`.seletor-segmentado`; no patch panel só bem ou equipamento de rede); o que está ligado num cartão com "Abrir porta", "Trocar" e "Desligar"; lado do patch panel em botões Fundo | Frente com o lado ocupado bloqueado e legendado. Configuração em **modo leitura** com "Editar configuração", campos em duas colunas, velocidade e duplex em botões e **"Copiar da outra ponta"** (segue o cabo pelos patch panels até a porta de switch do outro lado). "Última alteração" foi para a lateral. Dica da porta no patch panel mostra Fundo e Frente.
- **Rede — equipamento**: dados em pares rótulo/valor (função, ping, IP, série, rack, sala, última alteração com botão da porta); lista de portas sem link solto (a porta e o "Ligado a" viram botões) e com a Observação no lugar da Descrição.
- **Changelog**: a lista lateral de dias deu lugar a setas (← dia anterior · próximo dia →) e à lista "Ir para o dia", no topo e no fim do dia.
- `.seletor-segmentado` (global): aparência de opção desabilitada.

### Corrigido
- **Contratos — painel**: erro 500 ao abrir o painel com repactuação em elaboração (tipo de pendência `repactuacao` faltava no schema `Pendencia`).

## 2026-11-12

Migração nova: Rede `f7a1c3e5b9d2` (lados `lado_a`/`lado_b` nas ligações, índices únicos por porta e lado, `rede_portas.observacao`, descrição padrão "Desligado"). A Rede de produção foi recomeçada: `backend/scripts_manutencao/recomecar_rede.py` apagou equipamentos, portas, ligações, pontos e racks (ficaram as VLANs e os modelos de face).

### Adicionado
- **Rede — cadastro em cadeia**: sem core não entra distribuição, sem core e distribuição não entra acesso, sem acesso não entra AP/roteador/outro (`409 cadeia_incompleta`); todo equipamento, menos core primário e patch panel, entra com o cabo para quem fica acima (`ligacao` no `POST /api/rede/equipamentos`, `400 sem_ligacao`, `409 cadeia_invalida`), inclusive atravessando um lado de patch panel. Página própria de cadastro em passos (Dados → Conexão → Revisão, `/rede/equipamentos/novo`) e de edição (`/rede/equipamentos/:id/editar`, botão vermelho "Editar").
- **Rede — fundo e frente do patch panel**: cada porta de patch panel tem duas ligações (`lado` e `outro_lado` em ligar, desligar e dispositivos atrás).
- **Rede — indicador "Patch panel com um lado só"** (`GET /api/rede/portas-patch-um-lado`), no lugar de "Portas ativas sem descrição".

### Alterado
- **Rede — descrição gerada pelo sistema** a partir do "Ligado a" ("Desligado" sem nada); o texto livre da porta é a `observacao`. Porta sem nada ligado fica `down`/`desativada` e em branco (`409 porta_sem_ligacao`); configuração só em porta ligada.
- **Rede — desligar e excluir** não deixam equipamento sem cabo para cima (`409 unica_ligacao_para_cima`); a ponta que fica sem nada passa a desligada e em branco.
- **Rede — topologia por camadas** (core → distribuição → acesso → demais; patch panel nunca no topo) e **caminho que segue o fio de cada porta** (`lado_entrada`/`lado_saida` nas etapas).
- **Rede — modelo, tipo e função travados** depois de criado (`409 funcao_travada`); a função é só do switch.

### Removido
- Rede: "Salto: …" gravado na descrição, descrição obrigatória e o `forcar`/`409 porta_com_dispositivo` da ligação; rota `/api/rede/portas-sem-descricao`.
- Rede: cargas automáticas por LLDP e pelo GLPI desativadas (`carga_desativada`).

## 2026-11-11

Migração nova: Contratos `a3c5e7f9b1d4` (`contratos_diario_emails_salvos`; `email_prepostos_ids` e `email_adicionais` nas ocorrências).

### Adicionado
- **Contratos — diário de bordo**: outros e-mails além dos prepostos em cada ocorrência, guardados no contrato e oferecidos nas próximas (`DELETE /api/contratos/{id}/diario/emails-salvos/{email_id}`); o reenvio repete os destinatários escolhidos.

## 2026-11-10

Migrações novas: Tarefas `d1f3a5b7c9e2` (`tarefas_rdms`) e Contratos `e2a4c6e8f0b1` (`contratos_diferencas_manuais`, `…_competencias`; créditos voltam ao fundo do contrato).

### Adicionado
- **Tarefas — RDM** (Requisição de Mudança) dentro da tarefa de equipe, numerada no Protocolo ("RDM SGI"), com aprovação, PDF e lista de RDMs (`/api/tarefas/rdms`, `/api/tarefas/{numero}/rdm[/enviar|/aprovar|/reprovar|/pdf]`).
- **Changelog do usuário final** (tela `/changelog`, `features/changelog/novidades.ts`, bolinha no menu com `core/changelog/ultima-novidade.ts`).
- **Contratos — diferença do reajuste/repactuação informada à mão** para meses pagos fora do sistema (valor, justificativa e PDF; positiva vira competência complementar, negativa vira crédito).

### Alterado
- **Contratos — créditos de reajuste e repactuação** ficam no fundo do contrato e o gestor aplica cada um numa medição (`POST`/`DELETE /api/contratos/{id}/competencias/{cid}/creditos/{credito_id}`).

## 2026-11-06

Migrações novas (aplicar com `alembic upgrade head`; cabeça `c8e0a2b4d6f9`): Rede `b7d9f1a3c5e8` (liga à porta as auditorias antigas de configuração) e `c8e0a2b4d6f9` (cor das VLANs).

### Adicionado
- **Atualização do sistema pela tela** (Administração › **Versões do sistema**, `/admin/versoes`, só SuperRoot): a homologação acompanha o ramo do GitHub (`ATUALIZACAO_RAMO`, padrão `estado-atual-servidor`) e **aprova** a versão em execução (tag `vAAAA.MM.DD` enviada ao GitHub, com as novidades do CHANGELOG); a produção lista só as versões aprovadas mais novas e as instala. A instalação roda fora da API (unidade `sgi-spi-atualizar`, `scripts/atualizar-versao.py`): backup geral, código, dependências, migrações, build (trocado de uma vez) e reinício, com modal de andamento; **se falhar, volta sozinha** (código anterior e banco do backup). Endpoints `/api/admin/versoes[/buscar|/atualizar|/aprovar]` (`docs/endpoints/versoes.md`). A versão da aplicação passa a vir do Git (`git describe`). Rode `scripts/instalar.sh` uma vez em cada servidor (unidade, sudoers e `dados/atualizacao`).
- **Rede — indicadores no topo** (estilo Painel de chamados): **Portas alteradas nos últimos 7 dias** e **Portas ativas sem descrição**, cada um abrindo a lista `/rede/portas-lista/…` (equipamento | porta | descrição | quem alterou e quando), com busca e colunas ordenáveis (`GET /api/rede/indicadores`, `/portas-alteradas`, `/portas-sem-descricao`).
- **Rede — histórico por porta**: toda alteração de porta (configurar, ligar/desligar nas duas pontas, dispositivo atrás, ponto, carga LLDP) entra na auditoria com a porta como alvo. A porta mostra "Última alteração: nome - dd/mm/aaaa hh:mm:ss" e o equipamento, a alteração mais recente entre as portas dele (com link para a porta).
- **Rede — VLANs com cor**, como os marcadores das Tarefas: selo só com o número (nome ao passar o mouse), "Todas" e "Limpar", resumo em faixas ("Com tag: 2469–2483 (15 VLANs)"); quem tem Controle total troca cor e nome pelo selo, valendo em todas as portas e na aba VLANs (`cor_indice` em `/api/rede/vlans`).
- **Rede — navegação**: trilha Rede › equipamento › porta (da porta volta para a face do equipamento).
- `scripts/limpar-portas-fora-de-rack.py`: limpa as especificações das portas dos equipamentos fora de rack (com backup em JSON e ensaio).
- **Regra de interface**: toda tabela de dados com todas as colunas ordenáveis (`DESIGN.md`, "Tabela"; `CLAUDE.md`).

### Alterado
- **Contratos — mês de virada de vigência sem interrupção é cheio, na vigência nova** (prorrogação ou vigência retroativa): uma linha por item no mês inteiro, em vez de dois trechos; só o início e o fim de fato (ou intervalo entre vigências) deixam o mês parcial. Reajuste no meio do mês continua dividindo. O valor de cada vigência e o orçamento continuam contados pelos dias.
- **Contratos — competência do mês de virada se ajusta sozinha**: cadastrar ou desfazer vigência retroativa ou prorrogação realinha ao calendário as competências ainda sem medição (antes ficavam com o período antigo e sem itens); desfazer a prorrogação mantém a competência do último mês.
- **Rede — modelo de face travado**: escolhido na criação, não muda mais (`409 modelo_travado`); o tipo patch panel × demais também não (`409 tipo_travado`); a grade de um modelo em uso não muda (`409 modelo_em_uso`). A edição do equipamento passa a ser auditada (`rede.equipamento.alterar`).
- **Rede — porta**: descrição obrigatória ao salvar; porta de patch panel sem parte lógica (só descrição e situação; a dica, o caminho e a lista também a escondem); VLAN de voz sai da tela; VLANs com e sem tag em campos de busca com selos; ligar porta com porta grava a descrição do salto nas duas pontas ("Salto: PP-5A · 1"), pedindo confirmação se já havia outra.

### Corrigido
- Contratos: competência do mês de virada sem itens e sem etapas depois do cadastro de vigência retroativa (ex.: 08/2026 do 010/2024 e 12/2025 do 018/2024, corrigidas nos dados).
- Rede: link para outro equipamento (ou outra porta) na mesma tela não recarregava o conteúdo.

## 2026-11-04

Migração nova (aplicar com `alembic upgrade head`; cabeça `a6c8e0b2d4f7`): `a6c8e0b2d4f7` (repactuação: tabelas da repactuação, competência `diferenca_repactuacao`, crédito com `repactuacao_id` e modelo `checklist_repactuacao`).

### Adicionado
- **Repactuação de contrato pela CCT** (Contrato › aba Itens › **Repactuação**, `/contratos/:id/repactuacao`): a Convenção Coletiva muda componentes de custo (vale-transporte, vale-alimentação…) e a diferença de cada um soma no preço dos itens do contrato vinculados a ele (1..N), a partir da data de vigência.
  - **Cadastro**: CCT (vai para os Documentos importantes como "CCT mm/aaaa"), data-base, data "a partir de" e os itens (Nº, descrição, valor vigente e repactuado por posto/mês, itens vinculados).
  - **Memória de cálculo** (PDF e XLSX): preço vigente → novo de cada item × quantidade, base mensal vigente, total das diferenças e nova base.
  - **Retroativo**: competências medidas (pagas ou não) com valor pago × repactuado e a diferença; não medidas com a situação; mês quebrado pro rata ou integral, como no reajuste.
  - **Checklist** (modelo novo "Checklist Repactuação" em Contratos › Modelos), **documento consolidado** (capa + CCT + checklist + memória) e **finalização** com o apostilamento: atualiza os preços e a base mensal, refaz as competências não medidas e lança o retroativo — positivo vira competência **"Diferença de repactuação"** (`AAAA-MM-dif-repactuacao`; cada repactuação gera a sua, numeradas no mesmo período), negativo vira crédito na próxima medição.
  - Endpoints `/api/contratos/{id}/repactuacoes/*` (`docs/endpoints/contratos-alteracoes.md`, seção Repactuação).

### Alterado
- A linha do tempo de preços dos itens considera reajustes **e** repactuações concluídos; a diferença de cada repactuação é a do próprio componente (nunca cobra de novo a de outra).
- Crédito de desconto (abatimento) pode vir de um reajuste ou de uma repactuação; o PDF da medição mostra a origem.
- Painel de pendências e linha do tempo do contrato mostram a repactuação; desfazer prorrogação/vigência retroativa é bloqueado se houver repactuação valendo nela.

## 2026-11-03

Migrações novas (aplicar com `alembic upgrade head`; cabeça `f4b6d8e0a2c3`): Chamados `d4f6a8c0e2b5` (módulo e recurso `chamados` na ACL), `e7a9c1d3f5b8` (campos adicionais, em cópia, tarefas e aprovações), `f8b0d2e4a6c9` (status, sub-status, recorrentes e tarefas automáticas), `9e2c4a6b8d10` (TVs do painel e serviços do RH), `b3d5f7a9c1e4` (satisfação, respostas prontas e motivos de pendência), `d7f9b1c3e5a8` (painel com login e Exoneração), `a4c6e8b0d2f3` (categoria ITIL), `c8e0a2b4d6f7` (setores que podem escolher o assunto), `d0f2b4c6e8a9` (fila, prioridade e prazos por serviço do RH); Rede `c5e7a9b1d3f6` (plano de face), `e1a3c5d7f9b2` (racks), `f2b4d6e8a0c1` (modos de porta), `b6d8f0a2c4e5` (dispositivos em cascata na porta), `e2a4c6e8b0d1` (função na topologia, access point, ping e parâmetros) e `f4b6d8e0a2c3` (porta com ligação fica "ligada").

### Adicionado
- **Módulo Chamados** (substitui o GLPI; `/chamados`, recurso ACL `chamados`): abertura com assunto, campos adicionais e "Onde podemos te encontrar?" (salas do Patrimônio), fila por setor, atendimento (assumir, responder, transferir, pendência com motivo, solução, reabertura), em cópia, tarefas e aprovações com o seletor de pessoas padrão, prazos de atendimento e solução (SLA com expediente e feriados), status e sub-status configuráveis, recorrentes, satisfação, respostas prontas, **categoria ITIL** (árvore própria, só para quem atende) e tempo real (SSE). Endpoints em `docs/endpoints/chamados.md`.
- **Painel de TV dos Chamados** com voz: anuncia chamado novo, assumido, resolvido, reaberto e transferido; responder um chamado sem responsável atribui quem respondeu (`docs/painel-tv-chamados.md`).
- **Relatórios dos Chamados** redesenhados: 6 indicadores com minigráficos, semanas, desempenho da equipe (7 dias, 30 dias, por semana), satisfação, por categoria e por setor (este só para Controle total ou líder de setor com setores abaixo); todo elemento abre a lista de chamados já filtrada. **Exportar** em PDF (paisagem) ou XLSX, com ou sem solução (`GET /api/chamados/relatorios/exportar`).
- **Parâmetros dos Chamados**: todos os campos de escolha com busca (`app-campo-escolha`), "Quem pode escolher este assunto" por setor, novos nomes e ajudas nas opções, **Atendimento no SGI a partir de** (antes da data só Controle total abre no SGI; os demais vão ao GLPI) e **RH com fila, prioridade e prazos por serviço**, com o destino "GLPI até a data, depois o SGI" (`na_data`), que vira o RH sozinho no dia.
- **Chamados do RH**: Nomeação e Exoneração abrem um chamado por serviço no módulo (assuntos fixos "Nomeação (RH)" e "Exoneração (RH)", invisíveis para quem abre).
- **Módulo Rede** (`/rede`, recurso ACL `rede`): modelos de face, racks, equipamentos, portas com os modos de Cisco, Huawei e 3Com (access, trunk, hybrid, QinQ, DTP, roteada; VLAN de voz), VLANs, conexões (conferindo as duas pontas), pontos de rede, dispositivos em cascata na porta (switch → telefone IP → PC), porta e ponto no chamado e "Rede" no cadastro do bem (`docs/endpoints/rede.md`).
- **Topologia da rede** (`/rede/topologia`), no desenho do Organograma: os cores no topo pela **função** do equipamento (Core primário/secundário, Distribuição, Acesso); se o ping der o primário fora do ar, o secundário assume a frente.
- **Ping dos equipamentos** (timer `sgi-spi-rede-ping`): no ar / fora do ar depois de 3 falhas seguidas; intervalo em Rede › Pontos, VLANs e modelos › Monitoramento (`GET/PUT /api/rede/parametros`).
- **Caminho até o core** na tela da porta e no cadastro do bem (`GET /api/rede/portas/{id}/caminho`): caixas em cascata ligadas pelos quadradinhos das portas (mesma dica da face ao passar o mouse; a porta aberta tem contorno vermelho).
- **Dica da porta** ao passar o mouse na face do switch, com a configuração toda formatada.
- **Carga da rede por LLDP** (`scripts/importar-rede-lldp.py`, ensaio por padrão): 29 switches Huawei, 3 Dell, 1 3Com, 63 access points, 96 cabos e o status de 1.566 portas.
- Tipo de equipamento **Access point**; portas extras do modelo de face com **nome e tipo** (uma linha por porta).

### Alterado
- **ACL: os perfis do usuário somam** (acabou a troca de perfil ativo; a rota de perfil ativo e o `pa` do token saíram).
- **Rede**: IP de gerência e função obrigatórios em todo equipamento menos patch panel (os antigos aparecem como "cadastro incompleto"); porta com algo ligado fica "ligada" e só muda de status depois de retirar o equipamento (`409 porta_com_equipamento`); ligar um bem na porta é um campo único com busca.
- Escolha de pessoas nos Chamados com o `app-seletor-usuarios` (o mesmo da Equipe do contrato).
- `scripts/deploy.sh` espera a API responder (até 60 s) antes de conferir a saúde.

### Corrigido
- **Perfil vencido** (revalidação de 30 dias): não abre mais a janela de erro junto com o redirecionamento para o Perfil.
- Diário de bordo: o atualizador automático parava ao sair da tela (evita o "Não autenticado").

### Removido
- Migração de chamados pelo botão do GLPI desativada (os chamados trazidos por ela foram excluídos; vale a data "a partir de").
- `backend/app/services/servico_chamados.py` (abertura no GLPI substituída pelo módulo).

## 2026-10-30

Migrações novas (aplicar com `alembic upgrade head`; cabeça `c3e5a7b9d2f4`): `c9e3a7f1b5d2` (parâmetros de contratos), `e2a6c0d4f8b1` (modalidade, garantia, representante legal e parâmetros da prorrogação), `a4c8e2f6b0d3` (minutas da prorrogação), `b5d9f3a7c1e4` (enquadramento da prorrogação), `c6e0a4b8d2f5` (pós-assinatura da prorrogação), `d4f8b2c6a0e3` (vigências retroativas), `d1f5b9c3e7a4` (competência de carga histórica), `a7c1e5b9d3f6` (pedido do processo financeiro ao DOF), `b8d2f6a0c4e7` (análise de empenhos do SIGEO), `d1e3f5a7b9c2` (competência com diferença coberta por reajuste), `e4c7a9b2d6f1` e `f2b8d4a6c1e3` (meses quebrados do reajuste), `a7c3e9b5d1f4` (orientação das seções de Contratações), `b8d2f4a6c9e1` (documentos incluídos nos checklists) e `c3e5a7b9d2f4` (fluxo novo da prorrogação).

### Adicionado
- **Backup geral** (Administração › Backup geral, `/admin/backup`, só SuperRoot): gera um `.zip` com o banco inteiro (configurações, ACLs, servidores SMTP e LDAP, tudo) e todos os anexos, e importa um backup de outro servidor (ex.: produção → homologação). A importação pede "SUBSTITUIR", guarda antes um backup automático do estado atual, restaura o banco numa transação só, troca os anexos, aplica as migrações e reinicia a API. **Modal de andamento** com trilha de etapas, barra de percentual e o que está sendo feito (ex.: "Juntando os anexos: 812 de 4.310 (600 MB de 1,3 GB)"). **Download direto pelo navegador** (aparece na barra de downloads do Chrome) por link assinado de 5 minutos. Endpoints `GET/POST /api/admin/backups`, `GET /arquivo/{nome}`, `POST /arquivo/{nome}/link`, `GET /arquivo/{nome}/baixar`, `POST /importar` (`docs/endpoints/backup-geral.md`).
- **Modo homologação** (`MODO_HOMOLOGACAO=true`): e-mails e pop-ups do navegador não saem, mas ficam registrados como enviados com a nota "Simulado (homologação)"; SIGEO, sincronização do AD e aniversários parados; faixa "HOMOLOGAÇÃO" no topo; `GET /api/saude` informa `homologacao`. GLPI e BookStack **não** são simulados.
- **`scripts/instalar.sh` baixa o sistema do GitHub**: numa máquina nova basta baixar só o script (`curl … raw.githubusercontent.com/…/scripts/instalar.sh`); ele instala o git, clona o repositório em `~/projeto` (`--diretorio`, `--ramo`) e segue a instalação. Numa máquina com o projeto, `--atualizar` faz `git pull --ff-only` antes (recusa com alteração local não commitada).
- **`scripts/instalar.sh` sobe um servidor do zero**: pacotes e Node 22, fuso, banco e usuário do PostgreSQL, `.env` com chaves geradas (pede a senha do SuperRoot), pastas de anexos e backups, sudoers do restart, certificado autoassinado e opções `--homologacao`, `--sem-testes`, `--sem-pacotes`, `--porta`. O Nginx aceita arquivo grande só na importação do backup.
- **Prorrogação no fluxo novo**: meses → meses quebrados (pro rata × integral lado a lado) → sob demanda → memória de cálculo (PDF e XLSX com capa, tabela mês a mês, total por ano e total da nova vigência) → checklist (modelo "Checklist Prorrogação" em Contratos › Modelos, com PDFs e documentos incluídos) → termo e registro. O registro exige a escolha dos meses quebrados, a memória atualizada e os obrigatórios do checklist. Também: pós-assinatura (PNCP, DOE, garantia), vigências retroativas, modalidade/garantia/representante legal no contrato e parâmetros do módulo de contratos.
- **Reajuste com meses quebrados**: quando a data de efeito cai no meio de um mês, uma escolha só (pro rata ou integral) para todos esses meses, com as duas opções lado a lado; escolher gera a memória (PDF e XLSX). Os meses medidos aguardando OB aparecem na memória.
- **Checklists "a partir de…"** na execução mensal e na admissão do RH: incluir documentos durante o processo (nome, descrição, PDF), sempre opcionais e excluíveis, sem mudar o modelo.
- **Contratações**: sumário lateral, reabrir edição de documento concluído, botão de copiar por seção (sem o título, com os números dos itens em negrito), orientação de cada seção (só na tela; não copia nem exporta) com as orientações da IN SEGES/ME 58/2022, e ações agrupadas no menu ⋮.
- **Item do contrato por perguntas** (tipo e faturamento) no lugar dos dois selects, valendo também para sob demanda.
- Empenhos do SIGEO cadastrados a partir da análise das Notas de Empenho, carga histórica de competências e registro de quem pediu o processo financeiro ao DOF.

### Alterado
- **Prorrogação**: minutas, enquadramento e parecer saíram da tela (as rotas e os dados das prorrogações antigas continuam).
- **Contratações › Entrada em lote**: "Criar itens" cria direto, sem a prévia.

### Corrigido
- **Reajuste**: competências anteriores ao mês de referência voltaram a ficar fora da diferença (01/2025 entrava indevidamente).
- **Prorrogação**: valor calculado no rascunho saía R$ 0 (a nova vigência ainda não existia); agora vem da memória mês a mês.
- **Contratações**: layout das versões quebrado por colisão de classe CSS e modal "+ Item" que não deixava digitar.

## 2026-10-28

### Corrigido
- **Reajuste: diferença de itens "sempre integral" calculada com mês cheio.** Quando a data de efeito do reajuste cai no meio de uma competência já medida, itens com faturamento sempre integral (`calcula_pro_rata = false`) passavam a ter a diferença calculada proporcionalmente (só os dias restantes do mês), como se fossem pró-rata. Corrigido em `_fracao_apos_efeito`: itens sempre integrais recebem a diferença do mês todo, independentemente de quando o efeito cai dentro do período.

## 2026-10-25

Migrações novas (aplicar com `alembic upgrade head`; cabeça `c3e7a1f5b9d2`): `b2d6f0a4c8e1` (configuração do menu lateral) e `c3e7a1f5b9d2` (curtidas nos cartões do Diretório).

### Adicionado
- **Menu lateral configurável pelo administrador** (Administração › Gerenciar menu, `/admin/menu`): ordenar, agrupar, renomear e ocultar módulos, e criar grupos e links para todos. Ocultar tira o item do menu e da busca global, sem mudar o acesso (ACL e rota seguem valendo). Os atalhos fixos viraram grupos e links do mesmo menu; `/admin/atalhos` redireciona. Endpoints `GET/PUT/DELETE /api/menu` (gravar exige ACL `atalhos` ≥ Modificação). Migração `b2d6f0a4c8e1`.
- **RH com painel de entrada** (`/rh`): as telas agrupadas por finalidade (Estrutura, Entrada de pessoas, Vida funcional, Configuração), com numeração só nas sequências reais (Setores → Cargos → Organograma; Pré-cadastro → Admissões). As telas internas ganharam "Voltar ao RH" e a sub-navegação do grupo no lugar dos 12 botões soltos.
- **Curtir o cartão de contato** no Diretório de ramais: botão de polegar, uma curtida por pessoa, com o total visível a todos. **Só o dono do cartão vê quem curtiu.** O dono recebe janela e notificação no sino na primeira curtida de cada pessoa (novo evento `diretorio.curtida_cartao`, nas Preferências). `PUT/DELETE /api/diretorio/ramais/{id}/curtida`. Migração `c3e7a1f5b9d2`.
- **LinkedIn e WhatsApp como botões** no cartão: o LinkedIn abre o perfil quando preenchido e fica apagado e sem clique quando não; o WhatsApp aparece ao lado do celular (que deixou de ser link).

### Alterado
- **Cartão de contato redesenhado**: janela mais larga em duas colunas (pessoa, contatos e QR Code à esquerda; sobre, chefia e equipe em grade, em ordem alfabética, à direita). Contas locais de sistema (ex.: "TV TI") não aparecem mais na equipe.
- **Painel de afastamentos** (`/rh/painel-afastamentos` e exportação): só para quem está no recurso ACL `rh` (qualquer nível) e para os autorizadores (que aprovam por ele); os demais recebem `403`.
- **Tarefas de contratos**: as competências deixaram de gerar "Subir no SEI" e "Despachar" (7 tarefas por competência em vez de 9). As 70 já existentes foram removidas (`scripts_manutencao/remover_tarefas_sei_despacho.py`).
- **Contratos: quem é o Financeiro** agora vem da ACL (recurso `financeiro`, Modificação ou mais); a migração já criou a regra com o setor atual (migração `a1c5e9b3d7f4`, já descrita em 2026-10-23).

## 2026-10-23

Migrações novas (aplicar com `alembic upgrade head`; cabeça `f9a5b1c7d3e6`): `a1c5e9b3d7f4` (recurso ACL `financeiro`), `b5c1d7e3f9a2` (faixa reservada do Protocolo passa a ser da CGI), `c6d2e8f4a0b3` (setor que consome os números do tipo), `d7e3f9a5b1c4` (setor de apoio como parâmetro do RH), `e8f4a0b6c2d5` (tipo do Protocolo da resolução e resolução sem número), `f9a5b1c7d3e6` (ocupação sem data de posse), `d5a1c7e3b9f2` (recurso ACL `rh`), `e6b2d8f4a1c3` (cargos, ocupações e histórico), `a8d4f0b6c2e5` (pré-cadastro), `b9e5a1c7d3f6` (admissão), `c0f6b2d8e4a7` (checklist por classificação), `d1a7c3e9b5f8` (login web e formulário do GLPI), `e2f8d4a0c6b9`, `f3a9e5b1d7c0`, `f7c3e9a5b2d4` e `a4b0f6c2e8d1` (ajustes da admissão, foto, setor de apoio e erro de e-mail).

### Adicionado
- **RH reestruturado em quatro frentes**, com manual publicado no BookStack (capítulo "Módulo RH", 9 páginas e 60 prints).
- **Estrutura**: recurso de ACL `rh` (Leitura consulta, Modificação gere setores e cargos, Controle total é o RH); setores passam a ser geridos no RH (sigla e tipo de unidade); **cargos como vagas** (CCESP/FCESP/OUTRO, grupo 1/2, nível) com ocupações e histórico; **organograma** em árvore com zoom, foto e card da pessoa (vagas visíveis só ao RH e à liderança em cadeia); **histórico funcional** de cada pessoa (livro-razão) e **busca de usuários** por palavras (chefia, cargo, setor, bio liberada, dados do RH).
- **Pré-cadastro**: ficha completa (identificação, documentos, contato, endereço, vínculo, formações, experiências), CPF único, login proposto conferido no SGI, nas outras fichas e no AD, vínculo automático com a conta quando ela aparece, e **ficha por planilha** (XLSX de uma pessoa, protegido, com listas e validações; prévia e importação tudo-ou-nada).
- **Admissão em 7 etapas** com trilha: formulário no GLPI (envio pela tela web, com foto), documentos por checklist de classificação, resolução com botão de copiar para o SEI, número no Protocolo, publicação (e-mail de nomeação automático), posse e entrada no SGI. **Modelos editáveis** e checklists por tipo e nível.
- **Da ficha ao usuário**: boas-vindas no primeiro acesso, bio opcional com opção de exibir, "Meu cadastro" (legados preenchem e o RH valida) e foto levada ao GLPI e ao Diretório.
- Endpoints novos em `docs/endpoints/rh-cargos.md` e `rh-admissao.md`; scripts `scripts/migrar-cargos-legados.py` e `scripts/carga-historico-rh.py` (simulação por padrão, `--aplicar`) e scripts de manutenção em `backend/scripts_manutencao/`.

- **Contratos: quem é o Financeiro vira parametrizável.** Novo recurso de ACL `financeiro`: quem tem Modificação ou mais confere a retenção de tributos, recebe o aviso da nota fiscal e a pendência da retenção. A migração já cria a regra com o setor "Diretoria de Orçamento e Finanças", seus filhos e quem o tem como Departamento. Sem regras, vale `SETOR_FINANCEIRO`. `GET /contratos/{id}/financeiro` agrupa pelo setor de cada pessoa (`setor_id` pode ser nulo).

### Alterado
- **Protocolo**: a faixa reservada passa a ser da Coordenadoria de Gestão e Infraestrutura (CGI), cada tipo tem o setor que pode consumir os números, e a resolução do RH pode ficar sem número.
- Cargo e departamento do usuário viram espelho do cargo ocupado (mudança passa a ser do RH). Escrita em `/setores` exige ACL `rh`.

### Corrigido
- Organograma ficava fechado a quem não tinha ACL do RH; busca de usuários não listava pessoas ao digitar o nome.

## 2026-10-20

Migrações novas (aplicar com `alembic upgrade head`; cabeça `c4f9a2d7e1b8`): `a2d7b9e1c5f3` (baixa herda a lista aprovada), `f1c6a8d2e4b7` (recurso ACL da Reserva de Espaços), `b3e8d1f6a9c4` (dados do SAM no bem) e `c4f9a2d7e1b8` (prazo de contestação e envio da medição).

### Adicionado
- **Trilha de etapas comum (`app-trilha-etapas`)**, extraída da competência da execução (numeração 1 → 2 → 3, ✓ nas concluídas, vermelho na atual, barra de progresso, rolagem no celular, `aria-current`). Regra escrita no `DESIGN.md` e no `CLAUDE.md`. Aplicada em: portaria de designação, competência, reajuste, prorrogação, correção de itens, aditamento/supressão (as abas viraram a trilha navegável), importações XLSX (contratos, checklist/formulário e dados funcionais do RH), RH férias e licença-prêmio, Patrimônio (movimentação, inservíveis/extraviados e baixa), notícias, melhorias e modal do número do Protocolo. Ramos (devolvida, recusada, cancelada) aparecem como selo sob a trilha.
- **Patrimônio: baixa de bens com a regra nova.** A baixa herda uma lista de inservíveis aprovada (uma lista por baixa; botão "Dar baixa" na lista), fica "Aguardando aceite da autoridade" com o termo em PDF e **conclui quando alguém com controle total anexa o PDF do de acordo/D.O.E.**; os bens passam a Baixado. Status: `rascunho` → `aguardando_aceite` → `concluida` (ou `recusada`). Migração `a2d7b9e1c5f3` (`classificacao_origem_id`, `doe_anexo_id`; `pendente` → `aguardando_aceite`, `aprovada`/`parcial` → `concluida`). Endpoints: `POST /baixas` agora exige `classificacao_id`; novos `POST /baixas/{id}/conclusao`, `POST /baixas/{id}/recusa` e `GET /baixas/{id}/conclusao`.
- **Patrimônio: importação das planilhas do SAM (Visão Geral).** `scripts/importar-patrimonio-sam.py` (simulação por padrão, `--aplicar`, idempotente por `sam:<chapa>`) cadastrou 2.540 bens ativos e 303 baixados, completou 34 já existentes e criou um grupo de material por código do SAM. Chapa = SPI + 6 dígitos. Migração `b3e8d1f6a9c4` com 18 campos novos no bem (item, UO, contas contábil e de depreciação, depreciação acumulada e mensal, vida útil e meses depreciados, incorporação, empenho, documento, último histórico, estado e responsável no SAM). `BemLeitura` ganhou o objeto `sam` e o detalhe do bem, a seção "Dados do SAM" (só leitura).
- **Reserva de Espaços na ACL:** recurso `reserva-espacos` com as colunas **Solicitar reservas** (só solicita), **Aprovar reservas** (só defere, indefere e cancela; quem faz os dois precisa dos dois) e **Controle total** (tudo, mais criar espaços). `ContextoReserva` ganhou `pode_solicitar` e `pode_administrar`. Migração `f1c6a8d2e4b7`.

### Adicionado (medição e avaliação)
- **Contratos: e-mail único da medição à contratada, obrigatório e em um só envio.** Dá ciência da medição, pede a nota fiscal (PDF e XML) no valor líquido a faturar **em até N dias úteis ou a contestação nesse prazo** e, havendo avaliação de qualidade, pede a assinatura do relatório. Anexos: só a medição (memória de cálculo; o PDF das despesas variáveis, se houver) e, com avaliação, o relatório de avaliação (sem diário de bordo). Sem avaliação, sai ao concluir a medição; **com avaliação, sai quando a equipe clica em "Enviar Medição e Avaliação"** (`POST /competencias/{id}/avaliacao/enviar`: gera o relatório e envia). Os prepostos (um ou mais, ativos e com e-mail) e o prazo (1 a 60 dias úteis) são obrigatórios: na conclusão da medição (`POST …/medicao/concluir`, sem avaliação) ou no envio (com avaliação). O botão "Enviar por e-mail" saiu da medição; o reenvio livre (`POST …/reenviar-email-medicao`) foi removido e virou `POST …/medicao/reemitir` (contestação aceita: nova versão do documento executivo, novo e-mail e novo prazo). `POST …/avaliacao/assinada` só vale depois do envio e apenas conclui a etapa.
- **Prazo de contestação em dias úteis, com barra de progresso.** O prazo conta a partir do e-mail, sem sábados, domingos e feriados do RH, e **anexar a nota fiscal o encerra**. Novo componente `app-barra-prazo` (aberto, vencido e encerrado) e objeto `contestacao` no detalhe da competência; o calendário passa a usar o limite (tipo `prazo_nf_48h` mantido por compatibilidade). Competências enviadas antes da regra seguem com o prazo antigo de 48 h. Migração `c4f9a2d7e1b8` (prazo, início, limite, documento executivo e versão).
- **Documento executivo da medição** (PDF com total medido, nota e % da avaliação, desconto de reajuste, itens com glosas e valor líquido a faturar), gerado a cada envio e disponível para baixar; não vai mais anexado ao e-mail.
- **Contratos: o cadastrante (quem criou o contrato) também cria e conduz a portaria de designação**, além da equipe e do controle total.

### Alterado (medição e avaliação)
- A confirmação de "Concluir a medição?" explica quando o e-mail sai (com avaliação, só depois do envio na etapa de avaliação).
- Na avaliação, o botão vermelho "Enviar Medição e Avaliação" substitui "Exportar novo PDF" e o "Enviar por e-mail" antigo; o texto "Enviando…" enganoso foi trocado por "Ainda não enviado".

### Operações pontuais (scripts em `backend/scripts_manutencao/`)
- Contrato 006/2023: equipe implantada direto (Guilherme, Anderson e José Eduardo) e portaria cancelada. Contrato 017/2026: equipe implantada sem portaria e descrição do item corrigida ("Serviços de Fornecimento de Hardware como Serviço"). Contrato 004/2025: avaliação da competência 09/2026 excluída (a competência segue para a nota fiscal sem avaliação). Todas auditadas.

### Alterado
- ACL: formulário "Novo perfil" ocupa a largura toda e a aba passou a se chamar "Quem recebe".
- Diário de bordo: tratamento de datas sem fuso (UTC) na pendência de CADIN.

### Corrigido
- Formulário "Novo perfil" apertado; recurso ACL ausente da Reserva de Espaços; teste instável de data do CADIN no SQLite.

## 2026-10-19

Migrações novas desde 2026-10-15 (aplicar com `alembic upgrade head`; cabeça `e9b3c5a7d1f2`): `c1e7a3d9f5b2` (e-mail de CADIN por máscara), `d2f8b6a4c0e1`, `e3a9c7b5d1f4` e `f4b0d8c6e2a5` (perfis de acesso, nomes e ações independentes), `a7c3e9f1b5d2` (setor sistêmico "Equipes de contratos"), `b8d4f0a6c2e3` (diário: pendências de CADIN antigas), `c9e5a1b7d3f8` (rascunhos compartilhados do contrato), `d0f6b2c8e4a9` (conta de integração), `e1a7c3b9d5f2` e `a3c9e5b1d7f4` (colaboradores das listas e da baixa), `f2b8d4c0a6e1` (e-mail de pagamento da OB), `b4d0f6c2e8a5` (categoria do inservível), `c5e1a7d3f9b6` (perfis por setor), `d7a2f5c8b1e4` (remove os recursos de ACL de importação) e `e9b3c5a7d1f2` (portarias em etapas).

### Adicionado
- **Contratos: portaria de designação em etapas (único caminho para mudar a equipe).** Máquina de estados em `contratos_portarias.status`: `nomeacao` → `aguardando_ciencia` → `aguardando_autoridade` → `aguardando_aceite` → `aceita` → `publicada` (ou `cancelada`). Nova tabela `contratos_portarias_nomeacoes` (função, usuário, `ciente_em`; única por portaria+função; até 6) e `contratos_portarias.evidencia_anexo_id`; `numero`, `exercicio` e `sigla` ficam nulos até a escolha da autoridade (migração `e9b3c5a7d1f2`; as portarias em andamento do fluxo antigo foram canceladas).
  - Endpoints: `POST /contratos/{id}/portarias` (nomeações), `PUT …/{portaria}/nomeacoes`, `POST …/autoridade` (gera o texto da máscara e **reserva** o número no Protocolo), `POST …/aceite`, `…/devolucao` (libera o número), `…/cancelamento`, `GET …/evidencia` (PDF), `GET /portarias/ciencias` e `POST /portarias/{id}/ciencia` (qualquer usuário autenticado). Removidos `…/reenviar`, `…/minuta` e `…/publicacao`.
  - Dados do RH: a nomeação exige RS/PV, RG/CIN (`rh_dados_funcionais`) e cargo; faltando, fica com `dados_pendentes` e a CGP é avisada (`contratos.portaria_dados_rh`). `servico_cadastro` reavalia as portarias quando o RH salva os dados.
  - Ciência: aviso `contratos.portaria_nomeacao` no sino **e por e-mail forçado** (`forcar_email`), com link `?aba=equipe&ciencia=<id>` que reabre o modal `app-janela-ciencia-nomeacao`. A autoridade só é escolhida com cadastro completo e todas as ciências (`409`).
  - Publicação: `servico_protocolo.anexar` chama `servico_portaria.validar_anexo_no_numero` (só PDF e só depois do aceite) e `publicar_pelo_protocolo`, que aplica a equipe (`servico_contratos.aplicar_equipe_por_ids`, exatamente a nomeada), sincroniza o setor "Equipes de contratos" e grava o tipo 16 de Documentos Importantes. `servico_protocolo.liberar` ganhou `ignorar_dono`.
  - PDF de evidência (`portaria_documento.gerar_evidencia`, no aceite): função, nomeado e ciência de cada um, autoridade e aceite. A minuta Word/PDF e `app/recursos/portarias/` foram removidos.
  - Front: a aba "Portarias" saiu; o fluxo fica na aba **Equipe** (`portarias-equipe.component`, tabela de nomeações com colunas ordenáveis Função | Nome | Situação e marcadores de cadastro e ciência).
- **Contratos: `GET /contratos/{id}/pagamentos`** ("Pagamento MM/AAAA" em Documentos Importantes: documento consolidado + OB/PD e a data da juntada).
- **Contratos: diário de bordo em PDF** reescrito em formato de diário (uma página por dia com ocorrência; glosas por item no fim) com **anexos das ocorrências juntados ao fim** (lista de anexos, folha de rosto por arquivo; PDF como está, PNG/JPG como página, demais formatos só na folha), numerados "Página X de N".
- **ACL: perfis de acesso.** Perfis com ações independentes por módulo (`LANCAR_OB` etc.), perfil ativo (claim `pa`), personificação (`imp`), perfis atribuídos **por setor ou grupo sistêmico** (`acl_perfis_setores`, `PUT /acl/perfis/{id}/setores`, árvore de setores na aba Usuários e "recebe pelo setor X" na ficha do usuário). Nova conta de integração (tratada como root nas dispensas).
- **Contratos: rascunhos compartilhados, e-mail de CADIN e de pagamento da OB por máscara, setor sistêmico "Equipes de contratos", diário com ocorrência automática do CADIN.**
- **Patrimônio: colaboradores das listas e da baixa, categorias do inservível (ocioso, recuperável, antieconômico, irrecuperável), justificativa em editor rico (até 2000 caracteres) editável e removível, busca em todos os campos e seleção de uma sala inteira.** Relatório em PDF com as mesmas colunas do Excel.
- **Tarefas:** histórico e comentários com texto rico; concluir a tarefa mãe conclui as subtarefas.

### Alterado
- **Contratos: a equipe não é mais editável no Editar** (`PUT /contratos/{id}` responde `400` se a equipe difere da vigente, nem o SuperRoot); a tela de edição não mostra os campos. No cadastro (`POST`) a equipe inicial continua aceita.
- **ACL:** as importações XLSX (contratos, checklists e formulários) passam a exigir só `contratos` ≥ MODIFICACAO; os recursos `importacao-contratos` e `importacao-modelos` foram removidos (migração `d7a2f5c8b1e4`).
- **E-mails do sistema:** layout em largura total, texto de 14 px e cabeçalho/rodapé mantidos (`modelo_email.py`).
- `guardar_pdf_gerado` tem limite próprio de 300 MB (o consolidado soma anexos de até 25 MB cada); `splitInRow` na tabela comum dos PDFs.
- Botões: catálogo de classes em `DESIGN.md` e regra no `CLAUDE.md` para não usar classe de botão que dependa de ancestral.

### Corrigido
- Erro ao gerar o consolidado quando os anexos somavam mais de 25 MB; `LayoutError` em PDFs (diário, relatórios de Patrimônio) com texto muito longo numa célula.
- Chave duplicada ao trocar o nomeado de uma função já existente na portaria.

## 2026-10-15

Migrações novas desde 2026-10-13 (aplicar com `alembic upgrade head`; cabeça `a8c4e6f1b3d5`): `e6a2c4d8b1f3` (número das relações do Patrimônio), `f7b3d5e9c2a4` (devolve à etapa pendente as competências paradas em CADIN) e `a8c4e6f1b3d5` (autoridade do despacho no contrato e tipo de modelo `despacho`).

### Adicionado
- **Contratos: despacho de pagamento.** Nova máscara em **Contratos → Modelos → Despacho de pagamento** (editor rico; placeholders `#nome`, `#nome#` ou `##nome##` do contrato, da competência, de cada função da equipe — nome, cargo, função e setor — e da autoridade; só uma máscara ativa). O texto preenchido aparece na etapa **6. Download**, logo abaixo do documento consolidado, em cartão **dobrável que nasce dobrado**, com botão **Copiar despacho** (copia com formatação). Parágrafo com pessoa vazia (função sem designado, autoridade não cadastrada) é omitido. **O documento consolidado não muda.** Endpoint `GET /api/contratos/{id}/competencias/{id}/despacho` e `GET /api/contratos/modelos/despacho/placeholders`.
- **Contratos: autoridade do despacho.** Campo no contrato (`autoridade_despacho_id`, usuário ativo; nome, cargo e setor vêm do cadastro), na edição ("Gestão e fiscalização") e na aba Principal. Migração `a8c4e6f1b3d5`.
- **Contratos: card de empenho na aba Principal.** Card fixo "Empenho do exercício" com **Empenhado | Comprometido | Utilizado** e o saldo livre; clicar abre a aba Notas de Empenho.
- **Contratos: diário de bordo com rich text.** A ocorrência usa o mesmo editor rico das tarefas (HTML sanitizado pela API; limite de 20 000 caracteres); PDFs, XLSX, avisos e resumos da medição usam o texto puro.
- **Patrimônio: número `#n` nas relações.** Listas de inservíveis, de extraviados e baixas ganham número único (mesma sequência entre elas), mostrado nos cartões e no topo. Migração `e6a2c4d8b1f3`.
- **Patrimônio: relacionar todos os bens de uma sala.** Nas telas de inservíveis, extraviados e baixa, escolher a sala abre a confirmação "Você deseja relacionar os X ativos da sala Y?" com a lista chapa | série | descrição.
- **Patrimônio: painel.** As barras do gráfico são clicáveis e abrem os bens do grupo numa **tabela com colunas ordenáveis**.
- **Tarefas: subtarefas herdam os responsáveis da mãe.** Quem entra ou sai da mãe (edição ou transferência) entra ou sai das subtarefas abertas; a subtarefa pode ter responsáveis além dos da mãe, mas não retirar os dela. Na tela "Nova subtarefa" os herdados aparecem marcados e travados.

### Alterado
- **Contratos: ordem das etapas da execução.** Depois da nota fiscal, **retenção e checklist** correm juntos e o **CADIN** passa a ser a última etapa antes do Download; só abre com todas as anteriores concluídas. Vale para todas as competências (migração `f7b3d5e9c2a4` ajusta as que estavam paradas em CADIN). Reabrir a retenção descarta o CADIN. O conteúdo e a ordem dos documentos do consolidado seguem como antes.
- **Contratos: diário de bordo.** "Haverá glosa:" e "Impacta a avaliação da qualidade:" só aparecem quando a resposta é Sim (tela, PDF, no relato; e e-mail).
- **Contratos: poderes da equipe.** Estar na equipe do contrato (ou ser o criador) já dá os poderes de modificação sobre ele, sem exigir nível de ACL; previsões seladas e execução de nova vigência seguem a mesma regra.
- **Contratos: telas de execução, formulário e abas** (medição, nota fiscal, retenção, CADIN, checklists, histórico de recusas) revisadas no padrão do DESIGN.md.
- **Gráficos:** o componente aceita clique (`clicavel`/`itemClicado`).
- **Notificações:** tela de preferências com o bloco "E-mail e não perturbe" reorganizado (rótulos acima dos campos, opções empilhadas).

### Corrigido
- **Consolidado:** PDF enviado com senha de proprietário quebrava a geração com erro 500; agora é lido (e o que exige senha para abrir fica de fora, com aviso na contracapa).
- **Gráficos de barras horizontais:** o tooltip mostrava o índice da barra em vez do valor.

## 2026-10-13

Migrações novas desde 2026-10-09 (aplicar com `alembic upgrade head`; cabeça `d5f1b3a9c8e2`): `f8b3c5d7e9a1`, `a1c4e7b9d2f6`, `b7d2e9a4c1f3`, `a2c8e4f6b1d9`, `b3d9f5a7c2e1`, `554e409aefd2`, `c3badbe90657`, `d4e8a1c6b2f7`, `e5f9b2d7a3c1`, `f1a7c3e9b4d6`, `c4e8a2f6d1b7`, `d5f1b3a9c8e2`.

### Adicionado
- **Contratos: NE de cancelamento.** Cada NE pode ser cancelada total ou parcialmente por uma **NE de cancelamento** com número próprio (único no contrato, entre NEs e cancelamentos), valor até o saldo da NE (mesmo que parte esteja reservada por medições) e justificativa. Se todas as NEs ficarem sem saldo, **salvar e concluir a medição** são recusados. NE com cancelamento não pode ser excluída. Botão **Cancelar NE** na aba de NEs. Migração `d5f1b3a9c8e2`; `POST /api/contratos/{id}/notas-empenho/{nota_id}/cancelamentos`; `LeituraNotaEmpenho` ganha `cancelado` e `cancelamentos[]`.
- **Contratos: acerto de centavos na medição.** Coluna **Acerto (R$)** por item (de −1,00 a +1,00, 2 casas) que soma ao valor do item e aos totais; entra na memória de cálculo e nos PDFs. Migração `c4e8a2f6d1b7`.
- **Contratos: alertas por contrato e DOF.** Pendências e alertas só dos contratos de quem recebe; o DOF vê apenas as tarefas pendentes da retenção de tributos.
- **Patrimônio (módulo novo):** bens com chapa (prefixo + 6 dígitos; prefixos SLT, DERSA, SPI, ARTESP e ARSESP, criáveis em Parâmetros), cadastro avulso e em lote, leitor de código de barras e QR (câmera), número de série equivalente à chapa em todas as telas, busca com sugestões, salas e halls com código/QR por porta, movimentações, classificação (inservível e extraviado, listas e baixa), histórico imutável, importação do GLPI, relatórios em PDF e Excel e fila offline. Migrações `a1c4e7b9d2f6`, `b7d2e9a4c1f3`, `a2c8e4f6b1d9`, `b3d9f5a7c2e1`; `docs/endpoints/patrimonio.md` e manuais em `docs/manuais/patrimonio/`.
- **Notificações:** a mensageria virou **Notificações** (canais, preferências por tipo, aviso no navegador com Web Push/VAPID para todos os usuários e atalho para baixar o SGI Alertas). Migrações `d4e8a1c6b2f7`, `e5f9b2d7a3c1`, `f1a7c3e9b4d6`.
- **Preferências de colunas das listagens** (por usuário e visão global). Migrações `554e409aefd2`, `c3badbe90657`.
- **Protocolo:** liberar números a partir de uma data (`f8b3c5d7e9a1`) e manual de uso atualizado.
- **Tarefas:** descrição com **editor rico** (colar com formatação); **subtarefas** com quadro próprio, tela dedicada **+ Nova subtarefa** (`/tarefas/{numero}/subtarefas/nova`) com dependências de uma ou várias tarefas (`bloqueada_por_numeros`) e opção `depende_da_anterior`; visão **Gantt** (dependências em curvas, início previsto pela bloqueadora, zoom − / + e Ctrl+roda, realce da linha ao passar o mouse, tela cheia também no quadro de subtarefas); visão **Atividade** (o que aconteceu por dia, só liderança, `GET /api/tarefas/equipes/{id}/atividade`); anexos com **Ctrl+V** nos comentários; resposta a qualquer evento da linha do tempo; aviso visível de subtarefas aguardando validação; **cartões grandes** no quadro.
- **Notícias:** formato **Tweet Card** (autor, texto e mídia) na lista de /noticias; **Border Beam** no cartão de login.
- **Interface:** `DESIGN.md` adotado (tokens `--spi-*` de superfícies, status, raios, sombras e tipografia nos dois temas; selos e chips unificados; borda no lugar de sombra; raios e pesos em vocabulário fechado; menu lateral com filete vermelho; **Inter** e **Geist Mono** hospedadas no build); sistema de movimento (esqueletos, barra de progresso, transições, carga preguiçosa, `docs/movimento.md`); botão **copiar** padrão, seletor de cor em bolinhas, cartão de ramais com inclinação 3D e gráficos com cursor, degradê e cores por tema.

### Alterado
- **Tarefas:** na criação rápida do quadro de subtarefas, a nova subtarefa já depende da anterior aberta; o Gantt começa a barra da tarefa bloqueada onde a bloqueadora termina.
- `CLAUDE.md` e `AGENTS.md`: regras de interface (tokens, raios, pesos, borda em vez de sombra, `.texto-codigo`).

### Corrigido
- Testes do Gantt no jsdom (`scrollTo` ausente) e janela de cor dos marcadores (bolinhas em uma fileira, botões Excluir e Fechar no padrão).

## 2026-10-09

### Adicionado
- **Contratos: portarias de designação de gestão e fiscalização.** Nova aba **Portarias** no contrato (depois de Execução). Quem edita o contrato solicita a portaria escolhendo a autoridade signatária; o número é **reservado no Protocolo** (tipo "Portaria", faixa do ano) e vinculado ao contrato. A autoridade (o usuário vinculado a ela) dá o **aceite** ou devolve; o solicitante reenvia ou cancela (o número volta a ficar livre). Word e PDF saem com a marca d'água **MINUTA**, antes e depois do aceite, para postar no SEI e no DOE; o **PDF publicado** volta pela própria aba e fica anexado ao número do Protocolo e em Documentos Importantes (tipo 16). O aceite é bloqueado se faltar o RS (lido do RH, sem aparecer na tela), o processo SEI ou o objeto. O cadastro das **autoridades** fica na mesma aba (controle total em Contratos). Migração `d6f1a3c5e7b9`; endpoints `/api/contratos/{id}/portarias*` e `/api/portarias/autoridades*` (`docs/endpoints/contratos-portarias.md`).
- **Contratos: máscaras de portaria em Contratos → Modelos.** O texto da portaria vem de **duas máscaras** (com e sem portaria anterior, escolhida sozinha), editadas em página própria com editor de texto formatado e a lista de placeholders ao lado (clique insere). Aceita **somente os placeholders da lista** (`#nomegestor`, `#rsgestor`, `#numerodocontrato`, `#objetodocontrato`…); qualquer outro `#` impede salvar. Parágrafos de pessoa sem valor somem e os incisos são renumerados. Editável por SuperRoot ou por quem tem controle total em Contratos. Migração `e7a2b4d6f8c1` (tipo `portaria` em `contratos_modelos` e as duas máscaras iniciais); `GET /api/contratos/modelos/portaria/placeholders`.
- **Contratos: carteira com marcadores da competência atual.** Nova coluna **Competência** com chips: a competência em aberto mais antiga, a(s) etapa(s) aberta(s) (Medição pendente/disponível, Avaliação, Nota fiscal, Retenção, CADIN, Checklist…), **Atrasada**, **Sem competências** ou **Em dia**. Clicar abre a execução da competência. `ResumoContrato` ganha `competencia_atual`, `sem_competencias` e `criador_id`.
- **Tarefas: dias em aberto.** O cartão do quadro (ex.: "12d"), o detalhe da tarefa e o memorial das tarefas atrasadas mostram há quantos dias a tarefa está aberta (`dias_em_aberto`).
- **Tarefas: relatório memorial da tarefa (PDF e XLSX).** No detalhe da tarefa, botões que emitem o memorial com os dados da tarefa e **todos os acontecimentos** da linha do tempo, do mais antigo ao mais recente. `GET /api/tarefas/{numero}/memorial?formato=pdf|xlsx`.
- **Tarefas: quadro próprio das subtarefas.** O detalhe da tarefa-mãe tem o atalho **Abrir quadro de subtarefas** (`/tarefas/{numero}/subtarefas`, título "Equipe X - Tarefa Título - Subtarefas"), com visões Quadro e Lista e andamento independente. `GET /api/tarefas?escopo=subtarefas&tarefa=N`.
- **Tarefas: colunas da Lista ordenáveis.** Clicar no título de Tarefa, Pessoas, Prazo, Prioridade ou Checklist ordena (crescente, decrescente e ordem manual); a escolha fica na URL.

### Alterado
- **Tarefas: subtarefas fora do quadro principal.** Quadro, lista, calendário, contadores, "Minhas tarefas", agenda, carga das pessoas, busca global, painel executivo e contagem das equipes mostram só tarefas-mãe. A tarefa-mãe **não é mais bloqueada** por subtarefa em aberto (acabou o erro "Conclua antes as subtarefas em aberto"): ao mover a mãe (situação ou estágio), cada subtarefa só recebe um registro no histórico, sem mudar de posição.
- **Tarefas: cartões do quadro com altura fixa** (título em até 2 linhas) e novo nível de densidade **compacto** entre o normal e o reduzido, para os cartões não encolherem à toa quando há espaço.
- **Contratos: ACL.** **Controle total** passa a fazer tudo em qualquer contrato (editar, itens com execução gerada, previsão selada, desfazer prorrogação, reabrir competência, correção de itens e **dar ciência**, com o papel "administrador"); o nível agora se chama "Administrar contratos e empresas". **Modificação** passa a poder **excluir os contratos que ele mesmo criou**. `permissoes` do contrato ganha `pode_administrar`.
- **Contratos → Modelos** ganha a coluna **Portarias**; a tela é acessível também a quem tem controle total em Contratos (só vê as portarias).
- **Protocolo:** `anexar` aceita anexar o documento de um número reservado por outro módulo (usado pela publicação da portaria).

## 2026-10-08

### Adicionado
- **Contratos: despesas variáveis na medição.** A medição ganhou a coluna **Despesas Variáveis**: marque os itens que são despesa variável. No fim da medição aparecem **Subtotal - Medição**, **Subtotal - Despesas Variáveis** e o **Total** (a soma dos dois). Na etapa da **nota fiscal**, quando há item marcado, passa a ser obrigatório juntar **ao menos uma nota fiscal e ao menos uma nota de débito, recibo ou outro documento** da despesa; a soma desses documentos precisa ser igual ao Subtotal - Despesas Variáveis. Só a nota fiscal vai para a validação do DOF; a nota de débito, o recibo e os outros documentos ficam apenas juntados e seguem para o documento consolidado. A memória de cálculo sai em dois PDFs e o e-mail da medição concluída pede também esses documentos à empresa. O consolidado fica na ordem: medição (itens que não são despesas variáveis) → NF → medição das despesas variáveis → nota de débito/recibo/outros → demais etapas.
- **Contratos: checklist reaproveita documentos entre contratos da mesma empresa mesmo sem validade.** Se o item está marcado "Vale para outros contratos" e o documento foi juntado na mesma competência (mês) em outro contrato da empresa, o sistema oferece usá-lo. Os checklists da Prodesp foram padronizados (nomes iguais para CEEP, CEIS e e-Sanções e marca "Vale para outros contratos" nas certidões e consultas: CND Estadual, Federal e Municipal de Origem, CNDT, CRF-FGTS, CEEP, CEIS, CNEP, e-Sanções, TCE-SP, CNCIAI, SICAF e CADIN Estadual).
- **Tarefas: equipe "Contratos".** Todas as tarefas geradas pelo módulo Contratos ficam na equipe **Contratos**, da qual passam a ser membros todos os integrantes das equipes dos contratos e o Financeiro. Essas tarefas saem da fila pessoal ("Minhas tarefas") e são acompanhadas pela equipe.
- **Tarefas: repetição automática.** Ao criar uma tarefa, o bloco **Repetir** permite que ela se renove sozinha (todo dia, toda semana, todo mês ou todo ano), com intervalo, dias da semana, opção de só dias úteis e fim por data ou por quantidade de repetições. A próxima tarefa é criada alguns dias antes do prazo, e todos os responsáveis são avisados. Se algo impedir a criação (por exemplo, responsável desligado), a repetição é pausada e quem a criou recebe um aviso. A tela **Recorrências** lista as séries e permite pausar, retomar e encerrar.
- **Tarefas: tela Desempenho para a liderança.** Quatro gráficos mostram como a equipe está indo: **Burndown** (quantas tarefas faltam e se o ritmo basta para zerar), **Vazão semanal** (quanto entra e quanto é entregue por semana), **Tempo de ciclo e lead time** (quantos dias uma tarefa leva para ficar pronta) e **Fluxo acumulado** (onde as tarefas estão se acumulando). Há também o total por pessoa e filtros de período e de marcador. Cada gráfico tem um botão **?** que explica, em linguagem simples, como ler.
- **Tarefas: marcadores como no Odoo.** Os marcadores aparecem como etiquetas coloridas (12 cores). Ao clicar no campo, aparecem os mais usados; ao digitar, a lista filtra; se o marcador não existe, dá para criá-lo na hora. Para tirar, é só clicar no ×. A liderança pode trocar a cor, renomear ou excluir. O campo agora fica acima das subtarefas, na janela da tarefa.
- **Tarefas: subtarefas e dependências.** Uma tarefa grande pode ser dividida em subtarefas, com barra de progresso na tarefa principal. Também é possível dizer que uma tarefa só pode começar depois de outra. A tarefa principal não vai para validação nem conclui enquanto houver subtarefa aberta, e uma tarefa bloqueada não inicia até a que a bloqueia terminar; o sistema avisa quais estão pendentes.
- **Tarefas: etapas próprias para cada equipe.** A equipe pode criar as colunas do quadro com os nomes que usa (como "Análise" ou "Aguardando fornecedor"). Cada etapa continua pertencendo a uma das quatro fases de sempre (a fazer, em andamento, em validação e concluída), então validações, avisos e relatórios seguem funcionando.
- **Tarefas: atividades, seguidores e menções.** Dentro da tarefa dá para **agendar atividades** (um compromisso curto, com data e responsável) e concluí-las; o responsável é lembrado no dia e quando atrasa. Quem quer só acompanhar uma tarefa pode **segui-la** e recebe os avisos de comentários, prazos e validação. Escrevendo **@login** num comentário, a pessoa citada é avisada.
- **Tarefas: marcos e status da equipe.** A liderança pode criar **marcos** (entregas importantes com data-alvo) e ligar tarefas a eles. O marco fica **atingido** quando todas as tarefas terminam, e é mostrado como **no prazo**, **em risco** (há tarefa atrasada ou com prazo depois da data-alvo) ou **atrasado**. A liderança também publica **atualizações de status** da equipe e recebe, toda segunda-feira, um lembrete quando passam 7 dias sem atualização.
- **Contratos: calendário de vencimentos.** Nova tela com os vencimentos dos contratos (fim de vigência, reajuste, pagamento da nota, prazo de 48 h da nota, validade de documentos, medição atrasada, empenho insuficiente e tarefas do contrato), em visão de mês e de semana, com filtros por contrato, empresa e "meus contratos". `GET /api/contratos/calendario`.
- **SLA de prazos (Tarefas e Melhorias).** Metas de resposta e resolução em **dias úteis** (com os feriados do RH), editáveis em Administração › SLA (recurso ACL `sla`). Tarefas e sugestões mostram a situação (no prazo, em risco, estourado, cumprido) e o Desempenho mostra o % de cumprimento. Migração `b4d7f1a9c2e6`.
- **Paleta de comandos (Ctrl+K).** Ações rápidas, telas e resultados de busca em uma janela só, respeitando o acesso de cada pessoa.
- **Contratos: autenticação dos PDFs.** Avaliação, memória de cálculo e consolidado ganham hash SHA-256 e código de verificação; a **folha de autenticação** vem antes do resumo executivo do consolidado. Há tela para **verificar um PDF** (`POST /api/contratos/verificar-documento`). Não é assinatura digital. Migração `c5e8a2b6d9f1`.
- **Tarefas: responder a um comentário** e aba **Histórico** (antes "Atividade"); botão **Anexar** sempre visível ao comentar.
- **Protocolo: manual no BookStack.** Capítulo "Módulo Protocolo" (5 páginas, 30 imagens) no livro SGI SPI; fontes em `docs/manuais/protocolo/` (`publicar.py` publica e atualiza).
- **ACL: o que cada nível libera, por módulo.** Cada recurso diz com clareza o que Leitura, Modificação e Controle total liberam nele (ex.: Protocolo — "Reservar números de documentos", "Administrar o Protocolo"). Os textos aparecem na lista de regras, no formulário, no acesso efetivo e na aba Recursos. Todo recurso novo precisa ter os textos (teste `test_acl_niveis.py`).

### Alterado
- **Contratos: e-mail da nota fiscal ao DOF é obrigatório.** Ao juntar a nota fiscal, o e-mail é sempre enviado a **todo o DOF** (com cópia à equipe); não há mais caixa para marcar nem escolha de destinatários. O reenvio continua disponível.
- **Contratos: retenção de tributos.** A confirmação passou a dizer "Conferi que as retenções de tributos estão de acordo com o valor da nota fiscal apresentada."
- **Tarefas de contratos:** o título traz o **apelido e o número do contrato** (ex.: "Medição — Limpeza - 001/2026 — 09/2026") e a criação ou conclusão dessas tarefas **não gera e-mail** (o módulo Contratos já avisa).
- **Tarefas: quadro.** As colunas abertas ficam sempre em **ordem crescente de prazo**.
- **Contratos: checklist.** Mais espaço visual na caixa "Disponível do contrato…".
- **Tarefas: "participantes" agora são "responsáveis".** Os participantes já cadastrados foram convertidos automaticamente, sem perder ninguém.
- **Mural de parabéns** passa a ocupar 80% da largura da tela.
- **Contratos: gerar o consolidado novamente** passa a ser permitido a todos que podem editar o contrato.
- **Ramais:** cards com identidade visual nova (Férias em vermelho, demais em verde) e tema escuro ajustado.
- **ACL:** `GET /api/acl/recursos`, `/regras`, `/meus-acessos` e `/efetivo/{id}` devolvem `niveis` (rótulo e descrição de cada nível no recurso); valores gravados e permissões não mudaram.

### Corrigido
- Erro ao salvar uma equipe de tarefas.
- Formatação do valor da nota fiscal em tela.

### Para a equipe técnica
- Migração `a3c6e9b1d4f7` (despesas variáveis: coluna no item da medição, PDF das despesas na memória e tabela dos documentos). Script `scripts/padronizar-checklists-prodesp.py` (idempotente, com ensaio) já executado. Endpoints alterados em `docs/endpoints/contratos-execucao.md` (`PUT …/medicao`, `POST …/nota-fiscal`, detalhe da competência) e `docs/endpoints/tarefas.md`.
- Migrações do banco: `a2b5c9d3e7f8`, `b3c6d0e4f8a9`, `c4d7e1f5a9b0`, `d5e8f2a6b1c3`, `e6f9a3b7c2d4` e `e9f3a7c1b5d6`, mais `f1a4b8d2c6e7` (cores dos marcadores). Os endpoints novos e alterados estão em `docs/endpoints/tarefas.md`. O limite do bundle inicial do Angular passou de 750 kB para 800 kB (`angular.json`). É preciso reiniciar a `sgi-spi-api` para as rotas novas funcionarem.
- Migrações novas: `b4d7f1a9c2e6` (SLA + recurso ACL `sla`) e `c5e8a2b6d9f1` (documentos autenticados). Endpoints: `/api/sla/*`, `/api/contratos/calendario`, `/api/contratos/verificar-documento`; ver `docs/endpoints/sla.md`, `contratos-painel.md`, `contratos-execucao.md`, `tarefas.md` e `acl.md`. Textos dos níveis da ACL em `backend/app/services/acl_niveis.py`. A API precisa ser reiniciada para valer.

## 2026-10-06

### Corrigido
- **Fuso horário de São Paulo em todo o sistema.** Alguns textos saíam no horário do servidor (UTC, 3 horas adiantado): o PDF do Painel Executivo ("gerado em"), o relatório de tarefas, o histórico de versões das contratações, a data de "hoje" do Protocolo e do Diretório (virava o dia às 21h), o agendador de parabéns e os metadados dos PDFs (como o documento consolidado). Novos utilitários `em_sao_paulo` e `hoje_sao_paulo` (`app/core/banco.py`) e o processo da API agora roda com `TZ=America/Sao_Paulo`; as datas com hora continuam gravadas em UTC.
- **Campos de formulário fora do padrão** (ex.: o seletor de Prioridade na janela da tarefa aparecia no visual nativo do navegador). Causa: o estilo dos campos só existia por contexto (`.grade-formulario select` etc.). Agora há um **estilo base global** para `select`, `textarea` e `input` de texto/número/data em `styles.scss`, com especificidade baixa (os estilos de contexto e a classe `.form-control` continuam mandando), de modo que todo campo novo já nasce no padrão; regra registrada no `CLAUDE.md`.
- **Busca global:** passa a pesquisar também as **empresas contratadas** (razão social, nome fantasia, CNPJ, endereço e nome dos prepostos), com o mesmo acesso dos contratos; o resultado abre a ficha da empresa.

### Adicionado
- **Manuais do BookStack dentro do portal.** Novo módulo **Manuais** (barra lateral): estantes e livros do BookStack (https://instrucoes.spi.sp.gov.br) lidos pelo portal, no layout do SGI, com sumário lateral, página anterior/próxima, busca e link "Abrir no BookStack". Os manuais continuam sendo escritos no BookStack. O portal lê pela API com uma **conta de serviço somente leitura** (token cifrado), então o usuário não precisa de conta lá; o acesso é pela ACL `manuais`, que nasce **sem regras (todos os usuários logados)**.
  - O HTML das páginas é **sanitizado** no servidor (sem scripts, iframes, estilos ou eventos); imagens passam por `/api/manuais/imagem` (só `/uploads/` da instância) e links entre páginas viram links do portal. Cache de 5 minutos para listas, sumários e páginas.
  - **Somente o livro "SGI SPI"**: nova configuração `livros_permitidos` (Administração › Integração BookStack, migração `e8b2d6f0a4c3`) limita o que o portal mostra; hoje só o livro 147. Com um único livro, **Manuais** abre direto nele; os demais livros não aparecem (nem na busca) e respondem 404. A regra **falha fechada**: lista vazia = nenhum livro (nunca todos).
  - Endpoints novos: `GET /api/manuais`, `/livros/{id}`, `/paginas/{id}`, `/busca`, `/imagem`; `GET`/`PUT /api/integracao-bookstack` e `POST …/testar` (SuperRoot), com a tela **Administração › Integração BookStack**. Migração `d7a1c5e9b3f2` (tabela `integracao_bookstack` e recurso de ACL `manuais`). Docs em `docs/endpoints/manuais.md`.
- **Documentação da API protegida por ACL.** `/api/documentacao` (Swagger), `/api/redoc` e `/api/openapi.json` deixam de ser públicos: só usuário logado com o recurso `documentacao-api` ≥ LEITURA (SuperRoot sempre). O recurso nasce **fechado** (só a conta administrativa) e o SuperRoot libera quem quiser em Controle de acesso; as páginas usam a sessão do SGI (basta estar logado no portal). O item "Documentação da API" saiu da seção só-SuperRoot e aparece a quem tem o recurso. Migração `c6e0a4b8d2f1`; docs em `docs/endpoints/documentacao-api.md`.
- **Atalhos fixos na barra lateral (módulo/CRUD).** Novo grupo dobrável **Atalhos** na barra lateral, igual para todos os usuários (internos e externos), com os links divididos em **categorias** (cada uma também dobrável); atalhos internos abrem a rota do SGI e externos (`http/https`) abrem em nova aba. Tela **Gerenciar atalhos** (`/admin/atalhos`) para criar, editar, ordenar, ativar/inativar e excluir categorias e atalhos, restrita ao recurso de ACL `atalhos` (nasce fechado: só o administrador até o SuperRoot liberar).
  - Endpoints novos: `GET /api/atalhos`, `GET /api/atalhos/gestao`, `POST|PUT|DELETE /api/atalhos/categorias[/{id}]` e `POST|PUT|DELETE /api/atalhos/itens[/{id}]` (docs em `docs/endpoints/atalhos.md`). Migração `b5d9f3a7c1e2` (tabelas `atalhos_categorias` e `atalhos_fixos` e recurso de ACL `atalhos`).
- **Recusa da nota fiscal pelo Financeiro (DOF) na retenção de tributos.** O Financeiro pode **recusar a nota com justificativa** (mínimo de 10 caracteres): a etapa da **nota fiscal volta a ficar aberta**, com novo campo para subir a nota (PDF; **XML opcional**), e o ciclo **se repete sem limite** até o Financeiro conferir a retenção. **CADIN e checklist já feitos são mantidos.**
  - A recusa gera um **PDF** (baixável na etapa, para juntar a um processo) e um **e-mail obrigatório à equipe do contrato e a todos os prepostos da empresa**, com a justificativa e o PDF anexado (reenvio disponível). A equipe recebe também uma pendência na caixa de mensagens.
  - O **documento consolidado** mostra a trilha: nota recusada → recusa nº N → outra nota → … → nota aprovada → retenção, e o resumo executivo ganha a tabela "Trilha da nota fiscal".
  - Endpoints novos: `POST /api/contratos/{id}/competencias/{id}/retencao/recusar` e `POST …/recusas/{recusa_id}/reenviar-email`; o detalhe da competência traz `recusas[]` e `pode_recusar`. Migração `a4c8e2f6b0d1` (tabela `contratos_competencias_recusas`). Docs em `docs/endpoints/contratos-execucao.md`.

## 2026-10-05

### Adicionado
- **Escalonamento de tarefas atrasadas (SLA, parte 1), em memorial diário:** no job das 07:00, a tarefa atrasada há 1+ dia é escalonada à liderança direta da equipe (pessoal: o criador) e, há 3+ dias, à liderança das equipes acima. Cada líder recebe **um aviso por dia** (caixa e e-mail) com a **tabela das tarefas atrasadas** dele (Nº, Título, Responsável, Atraso e Link), em vez de um e-mail por tarefa; cada nível registra o evento "escalonada" na linha do tempo, uma vez por prazo. O corpo dos e-mails da mensageria aceita tabela simples. Migração `f3b7d1e9a5c4`; sem endpoint novo (ver `docs/endpoints/tarefas.md`).
- **Abrir Chamado pelo SGI (integração com o GLPI).** Novo item **Abrir Chamado** na barra lateral, para todos os usuários, abre um modal com **Assunto** e **Descrição do problema**; nome, setor, superior imediato, e-mail, telefone, celular (se preenchido) e andar - lado vêm do cadastro, e o chamado termina com "Aberto pelo SGI". O chamado é criado no GLPI pela API REST, em nome do usuário (sem categoria: a TI classifica), com limite de 5 por hora por usuário.
  - Endpoints novos: `GET /api/chamados/solicitante`, `POST /api/chamados`, `GET /api/chamados`, `GET`/`PUT /api/integracao-glpi` e `POST /api/integracao-glpi/testar` (docs em `docs/endpoints/chamados.md`). Tela **Administração › Integração GLPI** (URL, tokens cifrados, liga/desliga, testar conexão). Migração `d1f4b8a2e6c9` (tabelas `integracao_glpi` e `chamados_glpi` e recurso de ACL `abrir-chamado`, sem regras = aberto a todos). Dependência nova: `httpx`.
  - **No GLPI** (alterações feitas por SSH): API ligada, cliente de API "SGI SPI" liberado só para o IP do servidor do SGI e conta de serviço `sgi.integracao`; como desfazer está em `docs/endpoints/chamados.md`. Integração **ativa** e testada contra o GLPI real (conexão, busca de usuário e um chamado de teste, apagado em seguida).
  - **Igual ao formulário "Informática" (id 3) do GLPI:** título `Informática | assunto`, conteúdo `1) Assunto … 2) Descrição de Problema … 3) Local do Problema …` (mais os dados do solicitante e "Aberto pelo SGI"), **Local do problema sempre o andar e lado do cadastro** (sem campo no modal; vira a localização equivalente no GLPI), requerente = o usuário, **grupo SUPORTE atribuído** (o chamado nasce "Em atendimento (atribuído)"), SLAs de atendimento e solução, incidente, sem categoria. Grupo, SLAs, modelo e prefixo ficam configuráveis na tela Integração GLPI. O modal mostra só "Seus dados". Migração `e2a6c4d8b0f3`. No GLPI foi criado o perfil **SGI INTEGRAÇÃO** (cópia do TECNOLOGIA + leitura de Localizações) para a conta de serviço.
  - **Anexos:** o modal aceita até 5 arquivos (imagem colada com Ctrl+V ou escolhida, PDF, .docx, .xlsx, CSV; 5 MB cada), enviados ao chamado na criação (`POST /api/chamados` agora é `multipart/form-data`). Testado no GLPI real (chamado e documento de teste apagados).
  - **Dados temporários:** enquanto a CGP não valida o cadastro, o chamado leva os dados que o usuário informou (marcados "temporário"); o primeiro cadastro já abre chamado completo. Removida do modal a frase sobre "Aberto pelo SGI" (a assinatura continua no texto do chamado).
- **Navegação inspirada no GLPI (fase 1):** **busca global** no topo (Ctrl+K ou `/`) em contratos, contratações, tarefas, pessoas, setores e telas do menu, respeitando o ACL; **favoritos** do menu salvos na conta e **recentes** no navegador; **anterior/próximo** no detalhe do contrato (‹ 3 de 34 ›) respeitando a busca, o filtro e a ordenação da carteira.
  - O breadcrumb (trilha) passa a existir também em Mensagens e Assinatura de e-mail, e a tela de Ramais aceita `?q=` (a busca global leva direto à pessoa).
  - Endpoints novos: `GET /api/busca`, `GET`/`PUT /api/favoritos` e `GET /api/contratos/{id}/vizinhos` (docs em `docs/endpoints/navegacao.md`). Migração `c9e3a7f1b5d8` (tabela `usuarios_favoritos`).

- **Reaproveitamento de documentos do checklist entre contratos da mesma empresa** ("documento da empresa"). O item do checklist ganha a opção **Documento da empresa** (com validade), nas abas Checklists, nos modelos globais e na importação XLSX (coluna **Vale para outros contratos**). Na etapa do checklist, o documento sem anexo mostra "Disponível do contrato X (competência mm/aaaa) · válido até …" quando outro contrato da mesma empresa tem o de **mesmo nome**, também marcado, anexado e com validade até o fim do período; **nada é copiado sozinho**: **Usar este documento** ou **Trazer os documentos válidos de outros contratos**. O reaproveitado mostra "Reaproveitado do contrato X (competência mm/aaaa) · válido até …" (só na tela; o consolidado não mostra).
  - Endpoints novos: `POST /api/contratos/{id}/competencias/{id}/checklist/{documento_id}/reaproveitar` e `POST …/checklist/reaproveitar-todos`; campos novos `vale_outros_contratos`, `reaproveitado_contrato` e `sugestao_outro_contrato` (ver `docs/endpoints/contratos-execucao.md`). Migração `b8d2f6a4c1e7`.
- **Links clicáveis em todo o portal:** endereços `http://` e `https://` digitados em campos de texto livre (observação do checklist, descrição e comentários de tarefas, mensagens, sugestões de melhoria, justificativas, diário de bordo, recados do mural, comentários das contratações etc.) viram links que abrem em outra aba (pipe `linkificar`, com o texto escapado). Só frontend.

### Alterado
- **Carteira de contratos (`/contratos`):** todas as colunas (número, empresa/objeto, datas, situação, base mensal e valor global) passam a ser **ordenáveis** (clicar no título ordena; clicar de novo inverte) e o **apelido** abaixo do número aparece em **caixa alta**. O número do contrato também é um link (Ctrl+clique ou botão do meio abre em nova aba) e o menu de ações ganhou "Abrir em nova aba". `GET /api/contratos` ganha os parâmetros `ordenar_por` e `direcao` (docs em `contratos-cadastro.md`); sem migração.
- **Consolidado:** documento opcional do checklist que não foi anexado deixa de aparecer como "Não anexado" no resumo executivo; só é citado quando anexado (já não tinha página nem índice).

### Corrigido
- **Recentes do menu lateral:** a lista era do navegador (duas pessoas no mesmo computador viam as telas uma da outra) e crescia até 8. Agora é **por usuário**, guarda **só as últimas 5 telas** e some da tela ao sair ou trocar de usuário; os favoritos também ficam por usuário no navegador. As chaves antigas são apagadas.

### Removido
- **E-mail resumo diário de mensagens pendentes** ("SGI SPI: N mensagem(ns) aguardando sua ciência"): o job das 07:00 deixa de enviá-lo. As pendências seguem na caixa de mensagens e nos lembretes de ciência pendente.
- **Cartão "Helpdesk"** da página inicial do portal (o chamado agora se abre pelo item "Abrir Chamado" da barra lateral).

## 2026-10-04

### Adicionado
- **Importação de checklists e formulários de avaliação por planilha XLSX**, no mesmo fluxo da importação de contratos (modelo, prévia com erros por linha e campo, confirmação). Documentação em `docs/endpoints/contratos-importacao-modelos-xlsx.md`.
  - No contrato (abas Checklists e Formulários): cria uma versão **inativa**. `GET`/`POST /api/contratos/{contrato_id}/{checklists|formularios}/importacao-xlsx/{modelo|previa}`, `POST /api/contratos/{contrato_id}/checklists/importacao-xlsx` e `POST /api/contratos/{contrato_id}/formularios/importacao-xlsx`.
  - Nos modelos globais (SuperRoot): `GET`/`POST /api/contratos/modelos/importacao-xlsx/{checklist|formulario}[/modelo|/previa]`.
  - O modelo da planilha é gerado pela API, com exemplo preenchido. As regras são as do cadastro manual (escala crescente, pesos de cada grupo somando 100).
  - Migração `e5a8c3d7f2b1`: recurso de ACL `importacao-modelos`, que nasce fechado (só a conta administrativa); o SuperRoot libera os demais.

- **Tema escuro opcional.** No menu do usuário (canto superior direito) há o seletor **Tema: Claro / Escuro / Auto** (Auto segue o tema do sistema operacional; é o padrão).
  - A escolha vale na hora e fica gravada no navegador (`localStorage`, `sgi-spi.tema`, aplicada antes do Angular carregar, sem piscar, inclusive na tela de login) **e na conta**, para acompanhar o usuário em outros aparelhos; depois do login, o tema da conta prevalece.
  - Endpoint novo `PUT /api/autenticacao/tema` e campo `tema` em `UsuarioSessao` (documentação em `docs/endpoints/autenticacao.md`). Migração `f6b9d4e8a3c2` (coluna `usuarios.tema`, padrão `auto`).
  - As cores neutras fixas dos estilos passaram a variáveis `--cor-<hex>` (definidas em `frontend/src/styles/_tema.scss`); no tema claro as cores são exatamente as de antes. Impressão e PDF saem sempre no tema claro. Gráficos e telas com cores fixas em código TypeScript podem precisar de ajuste fino no tema escuro.

### Alterado
- **Documento consolidado da execução:** o **índice passa a ser a primeira página**, e o título e as páginas de cada documento são **hiperlinks** que levam direto ao documento dentro do PDF (nos enviados, à contracapa). Os documentos também aparecem nos marcadores do leitor de PDF. A numeração "Página X de N" e a composição do resumo contam o índice. Ver `docs/endpoints/contratos-execucao.md`. Não há endpoint nem migração novos.

- **Ramais:** a página usa toda a largura da janela (antes limitada a 1280 px), com mais colunas em telas largas (cartões a partir de 270 px) e 60 contatos por página (antes 24). O limite de 1840 px do layout com barra lateral também deixa de valer nessa página.

### Corrigido
- **Departamento validado agora faz o usuário virar membro do setor.** Antes, o Departamento do perfil era só texto e a ACL (que consulta a participação no setor) não enxergava o vínculo: quem estava na "Subsecretaria de Gestão Corporativa" no perfil, mas fora de `membros_setor`, ficava sem os acessos liberados ao setor (caso do jesmartins na importação de XLSX).
  - Quando o Departamento passa a valer (validação da CGP, recusa com correção, alteração direta de CGP/SuperRoot ou edição pelo administrador), o usuário entra no setor de mesmo nome e sai do setor do Departamento anterior; participações em outros setores não são tocadas. Ver `docs/endpoints/setores.md`.
  - Renomear um setor atualiza o Departamento dos usuários que apontavam para o nome antigo.
  - Migração `a7c1e5b9d3f4`: inclui como membros os usuários que já tinham um Departamento válido e nenhum vínculo.

## 2026-10-02

### Adicionado
- **Módulo Contratações (ETP e TR)**, trazido do 10.23.1.220 e ampliado. Endpoints `/api/contratacoes/...` (documentação em `docs/endpoints/contratacoes.md`); migração `e5b8c3d7a921`.
  - Árvore de seções e itens (item, subitem, inciso, alínea, subseção) com editor de texto formatado (TipTap), entrada em lote com prévia, tabela do item 1.1 do TR, duplicar e mover.
  - **Acesso por documento:** criador, editores e revisores (o revisor só comenta e propõe). No 1.220 todos viam todos os documentos; aqui só o criador e a administração, e o criador compartilha.
  - **Versões no estilo BookStack:** cada versão guarda o documento inteiro e mostra o que foi incluído, retirado, alterado (diferença por palavra) e movido; dá para visualizar e restaurar. Existe também o **histórico de cada item**, com restauração só do item. Antes da primeira edição de uma sessão grava-se uma versão automática.
  - Revisões (comentário ou proposta, aplicar, resolver), com aviso ao criador e aos editores e lembrete diário de revisão parada.
  - Conferência antes de concluir, vínculo com contrato (aba na ficha do contrato), exportação em Word (sobre os modelos originais) e PDF, importação de Word com prévia.
  - Dados migrados do 1.220: 10 documentos, 122 seções, 1.547 itens, 2 linhas da tabela do TR e 30 revisões (3 aplicadas), cada documento com a versão "Migrado do SGI". Recurso ACL `contratacoes` criado com uma regra para os 5 autores.
  - Scripts `extrair-contratacoes-sgi.py` e `migrar-contratacoes-sgi.py`. Dependências novas: `python-docx`, `lxml` e `@tiptap/*`.
- **`scripts/conferir-sgi.py`:** conferência somente leitura entre o 1.220 e o sistema novo (ids por tabela, contratos por número, usuários por login), para o dia do desligamento do 1.220.
- **Módulo Protocolo** (numeração institucional por tipo e exercício), migrado do 1.220 com melhorias (próximo número, linha do tempo, sigilo, vínculo com contrato, painel, exportação). Migração `d4a7b2c6e815`; ver `docs/endpoints/protocolo.md`.
- Assinatura de e-mail (`/api/assinatura-email`), com `docs/endpoints/assinatura-email.md`.
- Migrações pendentes do repositório incluídas nesta entrega: `3f23277d8a5a`, `78fca44765aa`, `a7d3c91e5b20`, `b8e41f6a2c93`, `c1f2a8d94e57`.

### Alterado
- **Notícias:** a janela de prévia abre bem mais larga.

### Corrigido
- **Notícias:** editar uma notícia já aprovada com o campo "publicar em" vazio apagava a data de publicação e a notícia sumia do portal e do slider. Agora a data é mantida. A notícia "Outubro Rosa" foi restaurada.
- **Protocolo:** margens internas zeradas nas telas e campo "Contrato (opcional)" quebrado.

## 2026-10-01

### Alterado
- **Contratos: o valor unitário dos itens aceita até 4 casas decimais** (ex.: R$ 0,075 por página). Antes, o banco arredondava para 2 casas (0,075 virava 0,08).
  - Vale para o cadastro e a edição do contrato, a importação por XLSX, a medição, o reajuste (o novo preço passa a ter 4 casas, e o teto também aceita 4) e o aditamento/supressão.
  - Telas, PDFs e planilhas mostram o preço unitário com 2 a 4 casas (R$ 0,075; R$ 171,22). Subtotais, base mensal, valor global e medição continuam em centavos.
  - Migração `3f23277d8a5a`: `valor_unitario` de `contratos_itens`, `contratos_competencias_itens` e `contratos_alteracoes_itens`, e `valor_unitario_atual`, `valor_unitario_reajustado` e `valor_referencial` de `contratos_reajustes_itens`, de 2 para 4 casas. Nenhum valor existente muda.
  - Valores já gravados arredondados (ex.: 0,08) precisam ser corrigidos editando o contrato.

## 2026-09-30

### Alterado
- **Contratos › "Importar do SGI" volta, só para a conta root, com outro fluxo:**
  - a janela pede o número do contrato e a senha do SGI;
  - o contrato é lido no SGI, somente leitura;
  - abre "Novo contrato" já preenchido, **sem salvar** (cabeçalho, itens e equipe convertida para os usuários daqui); o usuário revisa e salva;
  - se a empresa não existir aqui, a tela oferece cadastrá-la com os dados e os prepostos do SGI;
  - avisos na tela: itens sem UF, pessoas sem conta aqui, prorrogações, e competências e NEs que não vêm.
  - Novo endpoint `POST /api/contratos/migracao-sgi/rascunho`. A importação completa com substituição saiu da tela, mas continua na API.
- `scripts/migrar-contratos-sgi.py`:
  - nova opção `--contrato NNN/AAAA`, que importa um contrato só do SGI (10.23.1.220) sem apagar nada daqui e reaproveita a empresa se ela já existir;
  - o script passa a gravar o campo `numero` do contrato.
  - Com essa opção, o **contrato 010/2024** (Suporte e infraestrutura - PD24008, PRODESP) foi importado.
- **HTTPS em `portal.spi.sp.gov.br`**, com o certificado emitido pela SPI-AD01-CA.
  - Com o DNS já apontando para o 10.23.0.254, todo acesso por HTTP, pelo IP ou por outro nome redireciona para `https://portal.spi.sp.gov.br`, com o mesmo caminho (favoritos e e-mails antigos com o IP continuam funcionando).
  - `nginx/sgi-spi.conf` e `scripts/instalar.sh` ganharam o HTTPS e a opção `--dominio`, com a conferência dos arquivos do certificado.
- `URL_PUBLICA` passa a ser `https://portal.spi.sp.gov.br`: os links dos e-mails usam o novo endereço.

### Adicionado
- **Módulo Melhorias**, trazido do "Banco de melhorias" do 10.23.1.220 e ampliado.
  - **Envio:** o botão flutuante **"Sugerir melhoria"** aparece em todas as telas autenticadas.
    - Pode ser **arrastado** para não cobrir o que importa.
    - O **"×"** esconde o botão só na aba atual; uma aba nova traz o botão de volta ao canto inferior direito.
    - O envio leva o texto, a tela de origem e até 3 prints (arquivo ou Ctrl+V).
  - **Minhas sugestões** (`/melhorias`, item em Módulos): o autor acompanha a situação e a resposta da equipe e recebe aviso na caixa de Mensagens, com e-mail, quando elas mudam.
  - **Triagem** (`/melhorias/triagem`), para o SuperRoot ou quem tem CONTROLE_TOTAL no novo recurso `melhorias` da ACL:
    - filtros por situação, módulo, período e busca;
    - resposta ao autor e observação interna (o autor não vê);
    - histórico;
    - **converter em tarefa** no Módulo Tarefas;
    - **exportar planilha** e **relatório em PDF** com os prints.
  - Quem faz a triagem recebe aviso a cada sugestão nova.
  - Migração `11d8a496ccab`: tabelas `melhorias_sugestoes`, `melhorias_anexos` e `melhorias_eventos`, e o recurso `melhorias` na ACL, sem regras.
  - Endpoints `/api/melhorias/…` (ver `docs/endpoints/melhorias.md`).
- **Contratos › Diário de bordo: anexos.** Até 5 arquivos por ocorrência, com o formato conferido pelo conteúdo. Os arquivos vão anexados ao e-mail da ocorrência (acima de 15 MB no total, o e-mail só lista os nomes) e aparecem no PDF do diário e na conversa, com download.
- **Contratos › Diário de bordo: a ocorrência pode impactar a avaliação da qualidade.** A pergunta "Esta ocorrência impacta a avaliação da qualidade?" vincula a ocorrência a itens do formulário de avaliação ativo. Na avaliação da competência do período:
  - os itens mostram as ocorrências;
  - **nota máxima nesses itens exige justificativa** (avaliação inicial e do gestor);
  - o PDF ganha a seção "Ocorrências do diário de bordo consideradas";
  - uma ocorrência registrada depois de salva a avaliação gera aviso para revisar as notas.
- **Contratos › Avaliação dos serviços: envio à contratada por e-mail.** Ao gerar o PDF, o relatório vai aos prepostos, com cópia para a equipe, pedindo a devolução assinada. A tela mostra o resultado e tem "Reenviar e-mail".
- Migração `57c0f7e1349f`:
  - tabelas `contratos_diario_anexos` e `contratos_diario_itens_avaliacao`;
  - coluna `impacta_avaliacao` na ocorrência;
  - colunas `email_enviado_em`, `email_ok`, `email_destinatarios` e `email_erro` na avaliação da competência.
- Migração `b3d91e7a0c24`: avaliações com PDF gerado antes desta versão ficam com o e-mail "não enviado", com a explicação, e podem ser reenviadas.
- Endpoints:
  - `GET /api/contratos/{id}/diario/{ocorrencia_id}/anexos/{anexo_id}`;
  - `POST /api/contratos/{id}/competencias/{cid}/reenviar-email-avaliacao`.

### Alterado
- `POST /api/contratos/{id}/diario` passa a receber `multipart/form-data`: o campo `dados` leva o JSON da ocorrência, agora com `impacta_avaliacao` e `itens_avaliacao`, e o campo `arquivos` leva os anexos.
- `DiarioContrato` ganha `itens_avaliacao`. `LeituraOcorrencia` ganha `anexos`, `impacta_avaliacao` e `itens_avaliacao`. `LeituraAvaliacao` ganha `ocorrencias` e `email`.
- A tela da competência consulta de novo, em instantes, enquanto o e-mail da medição ou o da avaliação ainda está sendo enviado.

### Corrigido
- Notícias › Configurar portal: a caixa "Incluir notícia publicada" da curadoria volta para "Escolha…" depois de incluir.
- Notícias: na janela "Aprovar e publicar", deixar a data vazia não publicava na hora quando o redator tinha pedido publicação agendada; agora data vazia publica imediatamente.

### Alterado
- Contratos: o e-mail da medição concluída pede à contratada a nota fiscal **em PDF e em XML** (o XML é lido automaticamente na etapa Nota fiscal).

### Removido
- Tela "Início" com a saudação: a página inicial agora é o portal de notícias.

### Adicionado
- **Módulo Notícias (Fases 2 a 4: telas, portal como página inicial e migração do 10.23.1.243).**
  - **A página inicial do sistema (`/`) passa a ser o portal de notícias:**
    - pública para visitantes, com "Entrar no SGI SPI";
    - para quem está logado, aparece com a barra lateral;
    - traz slider (passagem automática, setas, pontos, toque e teclado), cartões sem repetir os slides e atalhos.
  - `/noticias` (arquivo com busca, categoria e mês) e `/noticias/:slug` (notícia com PDF incorporado e "Leia também").
  - **Gestão** em Módulos › Notícias:
    - lista por situação, com o total aguardando aprovação;
    - editor com texto formatado, **recorte 2:1 da capa no próprio editor** (arrastar e zoom, ou "imagem inteira" sem cortes) e aviso de baixa resolução;
    - publicação imediata ou agendada, aviso a setores e pessoas, comunicado com ciência, anexos e prévia;
    - Aprovar em verde, Devolver com motivo e histórico de versões.
  - **Configurar portal** (aprovadores): quantidade de slides, tempo, passagem automática, curadoria manual, título sobreposto, cartões, atalhos e categorias, com prévia.
  - Rotas `GET /api/noticias/opcoes-setores` e `/opcoes-usuarios` para o público do aviso.
  - **Migração do 10.23.1.243** (`scripts/extrair-noticias-243.py`, somente leitura, e `scripts/migrar-noticias-243.py`): 23 notícias, 3 anexos e 4 atalhos, com categorias sugeridas e capas adequadas sem cortar as artes.
- **Módulo Notícias (Fase 1: backend)**, que traz para o SGI SPI o portal de notícias do 10.23.1.243, com melhorias.
  - **Portal público** (sem login): `GET /api/portal` (slider configurável, cartões sem repetir os slides, atalhos) e arquivo/detalhe em `/api/noticias/publicas`, com busca, categoria e mês.
  - **Fluxo de aprovação pela ACL `noticias`:** redator (MODIFICACAO) escreve e pede publicação imediata ou agendada; aprovadores (CONTROLE_TOTAL) recebem caixa + e-mail de aprovação pendente, aprovam ou devolvem com motivo. Sem regras no recurso, só o SuperRoot publica.
  - **Agendamento sem cron:** a visibilidade é calculada pela data; a rotina de e-mails (2 min) só dispara os avisos das notícias que acabaram de aparecer.
  - **Aviso ao público** (usuários e setores, com os setores abaixo) e **comunicado com ciência**, pela mensageria.
  - **Capa 2:1 sem ajuste manual:** recorte enviado pelo editor ou modo "imagem inteira" (fundo desfocado); versões WebP 1600/800/400.
  - Corpo em HTML **sanitizado** (`nh3`), histórico de versões, anexos conferidos pelo conteúdo, categorias, atalhos e configuração do slider.
  - Migração `aef1af3a69ff`: tabelas `noticias*` e `portal_*`, categorias iniciais, configuração e recurso `noticias` na ACL. Dependências `pillow` e `nh3` fixadas em `requirements.txt`. Ver `docs/endpoints/noticias.md`.

### Corrigido
- Contratos › Minhas pendências e Alertas de risco: a busca e os seletores de filtro apareciam sem o estilo do site.

### Adicionado
- **Módulo Tarefas: releitura da interface, estilo Trello (com lista estilo Asana como alternativa).**
  - **Navegação lateral do módulo:**
    - traz Nova tarefa, Minhas tarefas, "Para validar" (liderança, com o total) e a árvore de equipes com as contagens;
    - é recolhível;
    - a barra lateral do sistema continua com um só item.
  - **Quadro como tela principal:**
    - colunas do pipeline com cartões compactos: etiquetas coloridas, título, chip de prazo colorido, checklist, comentários, anexos e avatares;
    - arrastar entre colunas ou usar o menu "⋯";
    - coluna Concluída recolhível, com as 10 mais recentes;
    - **criação rápida** "+ Adicionar tarefa" (só o título; você como responsável, prazo em 7 dias às 18:00);
    - **raias por pessoa**.
  - **Cabeçalho do quadro:**
    - visões Quadro, Lista, Calendário e Pessoas;
    - **avatares que filtram por pessoa** (Shift+clique soma);
    - busca e filtros num popover;
    - linha de resumo clicável no lugar dos seis cartões de indicadores.
  - **Lista estilo Asana:** seções recolhíveis por situação, com ordem manual por arraste.
  - **Calendário** (mês ou semana): tarefas no dia do prazo; arrastar para outro dia abre "Alterar prazo" com a justificativa.
  - **Janela da tarefa sobre o quadro** (`?tarefa=123`) no lugar da página separada:
    - título e propriedades editáveis no lugar;
    - ações do pipeline na coluna direita;
    - atividade com comentários e linha do tempo;
    - o link `/tarefas/123` dos e-mails continua funcionando.
  - **Agenda da pessoa ao atribuir** (Nova tarefa, participantes e transferência): carga e tarefas da pessoa em lista ou **linha do tempo estilo Gantt** (4 semanas). Novo endpoint `GET /api/tarefas/pessoas/{usuario_id}/agenda`, aberto a quem atribui e **com os títulos de todas as tarefas da pessoa**, por decisão do usuário.
  - `TarefaResumo` ganhou `envolvidos`, `comentarios`, `anexos`, `criado_em`, `iniciada_em` e `concluida_em`, com contagens agregadas e sem consulta por tarefa. Sem migração.
- **Módulo Tarefas (Fase 4: migração do 10.23.1.220).** `scripts/extrair-tarefas-sgi.py` (somente leitura) e `scripts/migrar-tarefas-sgi.py` (ensaio por padrão, `--gravar`, `--substituir`, conferência que impede gravar com divergência). Carga feita: 159 tarefas, 971 eventos, 66 anexos (SHA-256 conferido), 5 equipes e 20 marcadores, com números, autores e datas preservados. Mapeamento em `docs/endpoints/tarefas.md`.
  - Migração `9639d1d834db`: `tarefas_marcadores.nome` passa de 60 para 120 caracteres.

### Alterado
- Linha de etapas: "Em validação" pulada (tarefa pessoal, ou concluída pela liderança) não aparece mais como alcançada.

### Removido
- Dados do teste automatizado do Módulo Tarefas (tarefas "(E2E)", equipe de teste e anexos). A tarefa #11, criada por um usuário, foi mantida.

- **Módulo Tarefas (Fase 3: equipes, liderança e relatórios).**
  - `/tarefas/equipes`: cartões por equipe (em aberto, atrasadas, em validação, concluídas, carga), subequipes abaixo da equipe pai, atalhos "Ver tarefas", "Pessoas", "Validar entregas" e "Configurar".
  - Configuração separada do acompanhamento (`/tarefas/equipes/:id/configurar`, só dono ou SuperRoot): nome, equipe pai (sem ciclos), líderes, membros, marcadores com cor e desativação.
  - **Visão da liderança** (`?visao=pessoas`): cartões por pessoa, da maior para a menor carga, com barras empilhadas por situação nesta equipe e link para as tarefas da pessoa.
  - **Relatório** XLSX (abas Tarefas e Por pessoa) ou PDF por escopo, período e marcador: `GET /api/tarefas/relatorio`.
  - `PessoaCarga.na_equipe`: contagens da pessoa só nas tarefas da equipe (com `equipe_id`).

### Alterado
- Título da lista de uma equipe não repete "Equipe" quando o nome já começa assim.

- **Módulo Tarefas (Fase 2: telas)**, item "Tarefas" em Módulos na barra lateral.
  - `/tarefas` (minhas), `/tarefas/equipes/:id`, `/tarefas/pessoas/:login`: indicadores clicáveis (em aberto, atrasadas, vencem hoje, críticas, em validação, carga), chips de situação e de filtros ativos, busca com atraso, ordenação; **tudo guardado na URL** (recarregar mantém o estado).
  - **Tabela** com prazo relativo ("Atrasada há 1 dia"), selo "prazo alterado N×" e ordem manual por arrastar (ou setas pelo teclado).
  - **Kanban** de 4 colunas: arrastar segue o pipeline (movimento proibido explica o caminho; recusa da API desfaz o movimento) e botões no cartão como alternativa.
  - `/tarefas/nova`: na equipe, o responsável é escolhido numa lista com a carga de cada pessoa e alerta de sobrecarga.
  - `/tarefas/:numero`: linha de etapas com data e autor, só as ações permitidas (validar em verde, devolver em vermelho claro), janelas de prazo, transferência, entrega e devolução/reabertura com motivo, edição, checklist com progresso, comentários com anexos e **linha do tempo agrupada por dia**, com ícone e cor por tipo, de/para em selos, prazo antigo riscado, justificativas destacadas, filtros em chips e "Carregar mais". SuperRoot remove itens com motivo.

### Alterado
- `TarefaResumo.participantes` passa a contar só os participantes além do responsável.

- **Módulo Tarefas (Fase 1: backend)**, reconstrução do app de tarefas do 10.23.1.220 com melhorias.
  - **Pipeline com validação:** A fazer → Em andamento → **Em validação** (o executor entrega) → Concluída (a liderança valida) ou volta com motivo. Tarefa sem equipe conclui na entrega.
  - **Prazo** só com justificativa, guardando o prazo original e o número de prorrogações.
  - **Transferência** dentro da equipe (a liderança, para qualquer pessoa), com justificativa.
  - **Linha do tempo** só cresce, com de/para, filtros por tipo e "carregar mais"; comentários com até 5 anexos de formatos conferidos pelo conteúdo.
  - **Avisos** com e-mail oficial: atribuição, prazo, transferência, entrega para validação, validação, devolução, comentário, vencimento, atraso e validação parada há 2 dias (janela que não bloqueia).
  - **Equipes** com dono, líderes, membros e hierarquia; marcadores por equipe; checklist; carga de trabalho com faixas.
  - Migração `2320f1538b36`: tabelas `tarefas*`. Endpoints `/api/tarefas/*` (ver `docs/endpoints/tarefas.md`). `servico_anexos.guardar_arquivo` aceita formatos além de PDF.

## 2026-09-29

### Alterado
- **Um só "Salvar usuário"** na página do usuário: grava conta, perfil, dados funcionais do RH e o ajuste do período (o bloco do RH perdeu os botões "Salvar dados funcionais" e "Ajustar" ali; em Validações eles continuam).

### Corrigido
- O botão "Salvar usuário" da nova página não gravava (o formulário usava `ngSubmit` sem o módulo que emite esse evento).

### Alterado
- **Edição de usuário em página própria** (`/usuarios/novo` e `/usuarios/:id`), no lugar da janela: cartões Conta e Perfil institucional, dados funcionais do RH ao lado e barra de ações fixa no rodapé; funciona no celular.
- **A CGP administra usuários e setores pela ACL.**
  - As gravações passaram a aceitar CONTROLE_TOTAL nas ACLs `usuarios` e `setores` (antes, só SuperRoot); recurso sem regras não libera gravação.
  - A migração `b2e4f6a8c0d1` cria as regras para o setor "Coordenadoria de Gestão de Pessoas" (membros). Com isso, só CGP e SuperRoot veem Usuários e Setores.
  - Sem escalada de privilégio: quem não é SuperRoot não concede o papel SuperRoot, não altera nem exclui contas SuperRoot, não define senha de outra pessoa e não mexe em grupos sistêmicos.
  - Negação sem CONTROLE_TOTAL passa a responder `403 acl_negado` (antes `acesso_negado`).
- **Painel de afastamentos:**
  - cada período do gráfico abre uma janela com os detalhes e, para quem pode decidir, Aprovar e Recusar;
  - botão Aprovar em verde (Recusar mantém o vermelho claro);
- **Padrão de cores das decisões:** aprovar e validar em verde; recusar mantém o vermelho claro. Aplicado também em RH › Validações (Validar, Validar selecionadas e Validar todas deste usuário). Classes `acao-aprovar` (linha de tabela) e `acao-positiva` (botão principal).
  - a justificativa da recusa (painel e Validações) ganhou o estilo dos campos do site;
  - os botões no rodapé das janelas não encostam mais na borda.
- **Validação do cadastro com data e hora:** em Meu perfil (e no histórico de Validações) o campo mostra "Validado por [nome] em dd/mm/aaaa hh:mm:ss" (antes, só a data).
- **Folha de ponto** some do menu da conta root, que não tem vínculo funcional.
- **Folha de ponto só sai com o cadastro em dia.**
  - Com alteração de cadastro aguardando validação, ou sem os dados funcionais (jornada, horário de trabalho, intervalo, RG/CIN, RS/PV), o usuário vê o aviso "Folha de ponto indisponível".
  - A CGP recebe mensagem e e-mail: "[Nome] quer baixar a folha de ponto, mas…", no máximo um por motivo e por dia. O aviso se encerra quando os dados são preenchidos ou as alterações são analisadas.
  - Endpoint `GET /api/rh/folha-ponto` passa a responder `409` (`folha_cadastro_pendente` ou `folha_dados_incompletos`).
  - Downloads mostram a mensagem de erro da API (antes, o corpo em `Blob` se perdia).
- **E-mail de changelog: marcar um setor pai marca os filhos**; a lista separa "Estrutura organizacional" e "Grupos sistêmicos".
- **E-mail de changelog também para usuários e setores escolhidos**, além de "todos os usuários ativos" e do teste.
  - Um ou mais usuários pelo seletor e/ou setores sistêmicos ou institucionais. O setor inclui os membros, quem o tem como Departamento e os setores filhos.
  - O histórico mostra quem foi escolhido.
  - Migração `a1d3f5b7c9e2`: destino `selecionados` e coluna `destino_descricao` em `mensageria_envios_changelog`.
  - Endpoints: `POST /api/mensageria/changelog/envios` aceita `destino = selecionados`, `usuarios_ids` e `setores_ids`; o rascunho traz `setores[]`.
- **Folha de ponto fiel ao modelo de frequência da SPI**, conservando a estrutura do documento.
  - **Frente:** cabeçalho em caixa com o brasão, identificação em duas colunas, a tabela do mês inteira com as marcas em vermelho ("---------" na hora; SÁBADO, DOMINGO, FERIADO, PONTO FACULTATIVO, FÉRIAS na assinatura), as informações financeiras e as assinaturas.
  - **Verso:** só as anotações ("CONSOLIDAÇÃO" com as linhas pautadas, data e assinatura do superior ou do responsável).
  - Sem mudança de API.

### Adicionado
- **Preparação para o lançamento do Módulo RH (MVP)**, a partir de uma análise de prontidão do banco de produção.
  - **Carga em lote dos dados funcionais por planilha** (RH › Validações › Importar planilha):
    - o modelo já traz todos os servidores ativos e os valores atuais; a CGP completa e envia;
    - a prévia mostra, por linha, o que muda e os erros; só grava sem nenhum erro;
    - célula vazia mantém o valor; "Dias disponíveis no período vigente" corrige o saldo de quem já gozou parte do período.
  - **Lançamento de afastamento pela CGP em nome do servidor** (Painel › Lançar afastamento), para férias e licença-prêmio já combinadas ou gozadas fora do sistema, inclusive retroativas, com motivo e opção de ignorar o saldo. O servidor recebe e-mail.
  - **Validação em lote** em RH › Validações: filtro por campo, seleção de vários usuários e "Validar todas deste usuário". Pensado para os ~210 setores que serão preenchidos no primeiro acesso.
  - **Relatório de saldos** (Painel, Excel e PDF), com período vigente, disponíveis, "pedir até" e licença-prêmio de cada servidor.
  - **Alerta em Parâmetros** quando o setor da CGP não tem ninguém (os avisos da CGP não chegariam a ninguém).
  - **Dados fictícios para demonstração:** `scripts/dados-ficticios-rh.py --criar` / `--remover` (pessoas "[FICTÍCIO]", sem e-mail, removidas em cascata).
  - Endpoints `POST /api/rh/afastamentos/lancamento`, `GET /api/rh/relatorios/saldos`, `POST /api/rh/cadastro/alteracoes/validar-lote` e `GET`/`POST /api/rh/cadastro/funcionais/importacao[/modelo|/previa]`; os parâmetros trazem `membros_cgp`. Sem migração.
- **Mensageria com e-mail de changelog** (Administração › Mensageria, só para a conta root).
  - O botão "Preparar e-mail de changelog" abre uma janela com um rascunho das novidades do CHANGELOG ainda não enviadas, em linguagem de usuário.
  - Assunto e texto editáveis, com prévia ao lado no layout oficial com brasão.
  - Envio de teste para um e-mail ou para todos os usuários ativos (um e-mail por pessoa, com confirmação), e histórico com o resultado de cada envio.
  - Migração `7a3c5e9f1b2d`: tabela `mensageria_envios_changelog`.
  - Endpoints `GET /api/mensageria/changelog/rascunho`, `POST /api/mensageria/changelog/previa`, `GET`/`POST /api/mensageria/changelog/envios` (ver `docs/endpoints/mensageria.md`); `GET /api/autenticacao/sessao` ganhou `conta_root`.
- **Férias por período aquisitivo** (Módulo RH).
  - A CGP informa o **início do período aquisitivo** de cada pessoa só como dia e mês (dd/mm). A cada 12 meses entram 30 dias de férias (parametrizável) e o saldo não usado **expira**.
  - Férias debitam o saldo do período em que começam; dá para agendar no período vigente ou no próximo.
  - **Aviso oficial de férias a vencer** por e-mail à pessoa, ao autorizador (ou substituto) e à CGP: 1º aviso com antecedência de saldo + antecedência mínima + folga (15 dias, parametrizável), lembrete 7 dias antes da data-limite para pedir e último aviso nessa data. No início de cada período, e-mail com os novos dias.
  - Tela de férias com o período vigente, o próximo e o alerta "Peça até…"; painel com "Férias a vencer"; parâmetros com os dias por período, a folga e a opção de desligar os avisos.
  - A CGP pode ajustar os dias do período vigente (ex.: férias gozadas antes do sistema) e vê o histórico dos períodos.
  - A licença-prêmio continua por exercício (ano civil), com saldo manual.
  - Migração `5de0447b97ad`: tabela `rh_periodos_aquisitivos`, colunas `inicio_aquisitivo_dia`/`_mes` em `rh_dados_funcionais`, `periodo_aquisitivo_id` em `rh_afastamentos` e parâmetros `dias_ferias_por_periodo`, `folga_aviso_ferias_dias` e `aviso_ferias_ativo`.
  - Endpoints: `PUT /api/rh/cadastro/usuarios/{id}/periodo-vigente` (novo); dados funcionais com `inicio_periodo_aquisitivo` e `periodos[]` (sem `saldo_ferias_dias`); `GET /api/rh/afastamentos/meus` com `periodo_vigente` e `proximo_periodo`; painel com `ferias_a_vencer`.
- **Folha de ponto em PDF** (menu do usuário, abaixo de "Meu perfil").
  - O usuário escolhe a competência (do mês atual, 12 meses para trás e 2 para frente) e baixa a folha no modelo de frequência da SPI.
  - Vem com o setor, a identificação (nome, RG/CIN, RS/PV, função, jornada, plantão, horários, estudante, intervalo), uma linha por dia com sábados, domingos, feriados, pontos facultativos e férias ou licença-prêmio aprovadas, as informações financeiras e as assinaturas na frente, e a consolidação no verso.
  - Endpoints `GET /api/rh/folha-ponto?competencia=AAAA-MM` e `GET /api/rh/folha-ponto/competencias` (ver `docs/endpoints/rh-folha-ponto.md`).
- **Feriados e pontos facultativos** (RH › Feriados): todos consultam; a CGP cadastra, edita e exclui.
  - Aparecem destacados no calendário de férias, no painel e na folha de ponto.
  - Novo parâmetro da CGP: "Períodos não podem começar em feriado ou ponto facultativo" (desligado por padrão).
  - Migração `9c5e7a1b3d4f`: tabela `rh_feriados` e parâmetro `inicio_vedado_feriado`.
  - Endpoints `GET`/`POST /api/rh/feriados` e `PUT`/`DELETE /api/rh/feriados/{feriado_id}`; `feriados[]` em `GET /api/rh/afastamentos/meus` e no painel.
- **Jornada, horários e documentos nos dados funcionais** (visíveis só para a CGP e o SuperRoot): jornada semanal, regime de plantão, horário de trabalho, horário de estudante, intervalo de almoço e descanso, RG/CIN nº e RS/PV nº. Alimentam a folha de ponto.
  - Migração `8b4d6f0a2c3e`: colunas novas em `rh_dados_funcionais`.
- **Trilha de navegação clicável em todo o site** ("Início / RH / Parâmetros"): Início leva à página inicial, o módulo à entrada do módulo e o nome da página à própria página. No módulo Contratos, o número do contrato leva ao contrato.
- **Dados funcionais do RH na tela de Usuários:** a janela de edição mostra, só para a CGP e o SuperRoot, o bloco de autorizador, substituto, topo da hierarquia, exercício e saldos, com gravação própria. É o mesmo componente da tela de Validações.
- **Módulo RH** (item "RH" em Módulos), com os papéis CGP (Coordenadoria de Gestão de Pessoas, pelo setor `SETOR_CGP` e filhos), autorizador (com substituto) e usuário.
  - **Atualização cadastral mensal:**
    - modal bloqueante "Confirme ou atualize seus dados" uma vez por **mês civil**, no lugar da regra de 30 dias;
    - **superior imediato obrigatório**, sem ser o próprio usuário e sem ciclos na hierarquia;
    - cada campo alterado fica **pendente de validação da CGP** (valem os dados anteriores), e a CGP recebe e-mail;
    - a CGP **valida** ("Validado por … em …") ou **recusa com justificativa e correção** (o usuário recebe e-mail);
    - histórico completo;
    - dados funcionais exclusivos da CGP: autorizador (sugestão: o superior), substituto, topo da hierarquia e saldos.
    - Tela `/rh/validacoes`.
  - **Férias e licença-prêmio:**
    - calendário do exercício (ano civil) com seleção de intervalo e "férias ou licença-prêmio?", com saldos visíveis;
    - regras parametrizáveis pela CGP (mínimo de dias, início vedado, antecedência, prazo de cancelamento, emenda, alerta de setor), além de saldo por tipo e sem sobreposição;
    - aprovação pelo autorizador, pelo substituto (com o autorizador afastado) ou pela CGP; recusa com justificativa;
    - alteração exige nova aprovação;
    - e-mails a cada status; `gozado` automático e lembrete de pedidos parados há 3 dias, no timer das 07:00;
    - **painel** mensal/anual (amarelo = aguardando, verde = aprovado; "[F]/[LP] Nome – Setor"), com filtros por pessoa, setor (com filhos) e tipo, alertas de setor e exportação em PDF e Excel.
    - Telas `/rh/ferias`, `/rh/painel-afastamentos` e `/rh/parametros`.
  - Endpoints `/api/rh/*` (ver `docs/endpoints/rh-cadastro.md` e `rh-afastamentos.md`); `GET /api/autenticacao/perfil` ganhou `situacao_campos` e `superior_obrigatorio`.
  - Migração `6be74b4141cb`: tabelas `rh_alteracoes_cadastrais`, `rh_dados_funcionais`, `rh_afastamentos`, `rh_afastamentos_eventos` e `rh_parametros`.
  - Nova variável `SETOR_CGP`.

### Alterado
- **Confirmação mensal do cadastro obrigatória também para os SuperRoot.** Só a conta `root` fica dispensada (e também de informar o superior imediato).
- **Janela de edição de usuário mais larga:** conta e perfil institucional à esquerda, em três colunas, e os dados funcionais do RH à direita; cabeçalho e botões fixos, rolagem só no meio; uma coluna no celular.

- **O projeto passa a se chamar SGI SPI – Sistema de Gestão Integrada** (antes: Contratos SPI / contratos-spi).
  - **Nome visível:** abas do navegador ("… | SGI SPI"), tela de login, e-mails, PDFs, OpenAPI ("API SGI SPI – Sistema de Gestão Integrada") e documentação. O módulo Contratos continua com o mesmo nome.
  - **Identificadores técnicos:**
    - serviço `sgi-spi-api` e timers `sgi-spi-mensageria-*` (no lugar de `contratos-spi-*`);
    - site do Nginx `sgi-spi`;
    - build em `frontend/dist/sgi-spi`;
    - pacote `sgi-spi-frontend`;
    - chaves do navegador `sgi-spi.*`: a sessão salva com o nome antigo é migrada, sem deslogar ninguém;
    - logs `sgi_spi.*`;
    - variável `SGI_SEM_RESTART` nos scripts.
  - Unidades e site reinstalados no servidor; as antigas foram removidas.
- **E-mails com layout oficial:** brasão do Estado embutido, cabeçalho "Governo do Estado de São Paulo · Secretaria de Parcerias em Investimentos", filete vermelho, botão de acesso e rodapé "SGI SPI – Sistema de Gestão Integrada". Vale para a mensageria, os avisos dos contratos, os lembretes e o teste do servidor SMTP (`app/services/modelo_email.py`; `ImagemEmbutida` em `cliente_smtp`).

- **Setores reorganizados pela estrutura oficial da SPI** (decreto de organização).
  - Raiz: "Secretaria de Parcerias em Investimentos".
  - Abaixo dela, os 6 órgãos vinculados ao Secretário e as 2 Subsecretarias, com as Diretorias e as Coordenadorias: 28 setores, em `app/services/estrutura_setores.py`.
  - Os setores institucionais antigos e os membros deles foram apagados. Os grupos sistêmicos (Administradores, Operadores de Contratos, Auditores) foram mantidos.
  - O **Departamento de todos os usuários foi limpo**: no próximo login, cada usuário comum é levado a "Meu perfil" para escolher o novo setor.
  - Novo script `scripts/reorganizar-setores.py` (ensaio por padrão; `--gravar` aplica) e a função `servico_setores.substituir_estrutura`. Sem migração de esquema e sem mudança de API.

## 2026-09-28

### Adicionado
- **Mensageria (caixa de mensagens)**, inspirada no sistema de referência e sem bloquear a navegação:
  - **sino** na barra superior com o total de pendentes e tela **`/mensagens`** (item "Mensagens" na barra lateral), com as abas **Recebidas** e **Enviadas por mim**;
  - **mensagem avulsa** para usuários e setores (setores exigem SuperRoot ou ACL `mensageria-setores` = CONTROLE_TOTAL):
    - prioridade, categoria, expiração e link interno;
    - "também enviar por e-mail", pelo servidor SMTP ativo;
  - estados **lida**, **ciente** ("Li e estou ciente") e **resolvida** (pendência encerrada pela ação no sistema). A busca não diferencia acentos;
  - **acompanhamento** de quem enviou: situação por destinatário, % de ciência e botão "Lembrar pendentes por e-mail".
- **Janela ao entrar na equipe de um contrato:** quem é cadastrado (ou trocado) como gestor, fiscal ou suplente recebe o modal "Você foi cadastrado como <papel> no contrato <número>…", também por e-mail.
- **Avisos automáticos dos contratos na caixa:**
  - ocorrência do diário;
  - medição concluída;
  - NF juntada: pendência do Financeiro, resolvida ao salvar a retenção;
  - retenção conferida: pendência da equipe, resolvida ao gerar o consolidado;
  - prorrogação, reajuste e aditamento/supressão concluídos.
  - Avisos de contrato excluído somem junto.
- **Tarefas agendadas** (systemd, instaladas por `scripts/instalar.sh`):
  - `contratos-spi-mensageria-emails.timer`, a cada 2 min: fila de e-mails dos avisos automáticos;
  - `contratos-spi-mensageria-lembretes.timer`, às 07:00 (America/Sao_Paulo):
    - vencimento do contrato a 90, 60 e 30 dias;
    - medição atrasada há mais de 30 dias;
    - lembrete de ciência de mensagens alta/crítica no 3º dia;
    - resumo diário por e-mail das pendências.
- Endpoints `/api/mensagens` (`resumo`, caixa, abrir, `ciencia`, envio, `destinatarios`, `enviadas`, `lembrar`). Migração `0c11fdac4f46`: tabelas `mensagens` e `mensagens_entregas` e recurso de ACL `mensageria-setores` (fechado).

### Alterado
- **Número do contrato em formato livre** (ex.: `012/2026`, `CT-45/2025`, `20214514`), até 60 caracteres, no cadastro, na edição e na importação XLSX.
  - Continua único, sem diferenciar maiúsculas. `1/2026` e `001/2026` seguem sendo o mesmo número.
  - `sequencial`/`ano` passam a ser opcionais: preenchidos só no padrão NNN/AAAA, para ordenar a carteira e sugerir o próximo número. Números livres vêm depois na ordenação.
  - A busca da carteira e das empresas encontra qualquer trecho do número.
  - Nomes de arquivo usam o número saneado (`CT-45/2025` → `CT_45_2025`).
  - A planilha XLSX mantém o número como digitado (`7/2026` não vira mais `007/2026`).
  - Na tela de cadastro, trocar a data inicial não sobrescreve mais um número digitado.
  - Migração `46921c091299`: coluna `contratos.numero`, preenchida com os números existentes, índice único em `lower(numero)`, `sequencial`/`ano` anuláveis.
- **Vigências:** removida a frase explicativa abaixo do título do quadro.

### Removido (temporariamente)
- **Botão "Importar do SGI"** oculto na carteira (`importacaoSgiHabilitada = false` em `carteira.component.ts`). O endpoint `/api/contratos/migracao-sgi` continua disponível ao SuperRoot.

### Adicionado
- **Relatório PDF da aba Itens** (`/contratos/:id?aba=itens`), com o botão "Relatório PDF".
  - Traz a identificação do contrato, os totais da vigência atual e a tabela dos itens (UF, tipo, códigos, quantidades total, mensal, executada e disponível, valor unitário, subtotal mensal).
  - Novo endpoint `GET /api/contratos/{contrato_id}/itens/pdf` (ACL `contratos` ≥ LEITURA).
- **Aba "Vigências"** (`/contratos/vigencias`), ao lado de "Painel" no cabeçalho do módulo de contratos.
  - Uma linha do tempo por contrato vigente, do que vence primeiro ao último.
  - Os trilhos têm a mesma largura, cada um na escala do próprio contrato (início → fim da vigência atual). O preenchimento é o tempo decorrido.
  - Mostra blocos das prorrogações e marcas de reajuste. A cor segue a proximidade do vencimento: até 90 dias, até 180 dias e acima disso.
  - Também mostra dias restantes, data de vencimento e meses ainda prorrogáveis, com filtro de empresa.
  - Novo endpoint `GET /api/contratos/painel/vigencias` (ACL `contratos` ≥ LEITURA).

### Alterado
- **Ícone do site (favicon)** com o brasão do Estado de São Paulo, no lugar do ícone padrão do Angular.
  - `favicon.ico` em 16 a 256 px, recortado de `assets/imagens/brasao.png` com fundo transparente.
  - Também `icone-192.png` e `apple-touch-icon` (180 px), referenciados em `index.html`.

### Alterado
- **Reajuste com reajustes e descontos por item** (tela `/contratos/:id/reajuste`):
  - cada item tem o seu percentual: positivo reajusta, negativo dá desconto, zero mantém o preço. Aceita de −100 (exclusive) a 1000; `indice_percentual` passou de `ge=-100` para `gt=-100`;
  - novo campo "Aplicar a todos os itens", que preenche o mesmo percentual em todos (depois ajustável item a item);
  - a evidência continua sendo um único PDF por reajuste;
  - no topo: mês de referência, mês de reajuste do contrato, vigência e competências recalculadas;
  - o novo preço e a variação de cada item são calculados enquanto se digita, com aviso de alterações não salvas. A memória (PDF/XLSX) ganhou a coluna "Variação" e o destino da diferença das competências já medidas.
- **Diferença retroativa líquida:** positiva continua gerando a competência `-dif` (itens com desconto entram com preço negativo). **Negativa vira crédito da SPI**, abatido no valor autorizado da próxima medição:
  - o que não couber passa para a seguinte, e a reabertura da medição devolve a sobra;
  - sem competência a medir, fica pendente até a próxima ser gerada.
- **Execução:**
  - `valor_autorizado` = medido × % liberado − desconto de reajuste;
  - novos campos `desconto_reajuste` e `descontos_reajuste` no detalhe da competência;
  - o desconto aparece no rodapé da medição, na etapa da NF, na memória de medição, no PDF da retenção e no resumo do consolidado.
- `LeituraReajuste` ganhou `diferenca_retroativa`, `competencia_credito`, `abatimentos` e `credito_pendente`.
- Migração `0ecc10bd1805`: tabela `contratos_abatimentos_reajuste` e coluna `contratos_reajustes.diferenca_retroativa`.

### Corrigido
- **Importação XLSX, quantidades grandes e dízimas:** números vindos de célula numérica do Excel passam a ser arredondados para as casas aceitas (4 nas quantidades, 2 no valor unitário). Antes, valores de fórmulas (ex.: 1/3) ou muito grandes, que o Excel guarda em ponto flutuante, eram recusados com "deve ter no máximo 4 casa(s) decimal(is)". Quantidades de até 99 trilhões (4 casas) continuam aceitas; número digitado como texto com casas a mais continua sendo erro.

## 2026-09-26

### Adicionado
- **Importação de contrato por planilha XLSX:** botão "Importar XLSX" na carteira de contratos.
  - Lê a planilha "Checklist de Alimentação do Sistema de Contratos" e mostra uma prévia com erros (com a linha da planilha) e avisos.
  - Depois da confirmação, cadastra numa transação só a empresa (se nova), o preposto (se novo) e o contrato com os itens.
  - Empresa e preposto já cadastrados são reaproveitados sem alteração, e as divergências viram avisos. A equipe não é importada.
  - Endpoints `POST /api/contratos/importacao-xlsx/previa`, `POST /api/contratos/importacao-xlsx` e `GET /api/contratos/importacao-xlsx/modelo`.
  - Novo recurso de ACL `importacao-contratos`, que nasce fechado (só a conta root) e é liberado por usuário ou setor na tela de ACL. Migração `d4f7b2c9e1a3`.

- **Unidade de Fornecimento (UF) nos itens do contrato:**
  - campo obrigatório na janela do item, logo depois do nome;
  - coluna "UF" nas tabelas de itens do cadastro e do detalhe;
  - coluna opcional "UF" (K) na planilha de importação.
  - Campo `unidade_fornecimento` em `GravacaoItem` e `LeituraItem`. Migração `e5a8c3d1f2b4`.

- **Limpar documento importante:** botão "Limpar" ao lado de "Substituir" na aba Documentos Importantes. O PDF sai do contrato e o documento volta a "Não anexado"; o arquivo fica guardado para auditoria. Endpoint `DELETE /api/contratos/{contrato_id}/documentos/{codigo}` (códigos 1 a 23).

### Alterado
- **Uma ciência já basta para avançar** em todas as etapas que pedem ciência da equipe:
  - **medição:** a conclusão exige uma ciência, e não mais duas de pessoas diferentes;
  - **aditamento/supressão:** uma ciência libera a memória e a formalização;
  - **ateste da avaliação:** deixou de ter assinantes indicados por papel e virou **ciência da equipe, como na medição**. Qualquer integrante vigente registra a sua, uma já libera o PDF, e mudar as notas apaga as ciências. Removido o endpoint `PUT .../avaliacao/assinaturas`; `avaliacao.assinaturas` e `assinaturas_definidas_em` deram lugar a `avaliacao.ciencias` (sem migração: a coluna JSON é a mesma);
  - **painel:** as pendências "registrar sua ciência" somem para todos depois da primeira ciência e voltam a apontar a etapa;
  - a prorrogação não muda, porque a ciência no parecer já era opcional.
  - Endpoints com regra alterada: `POST .../medicao/concluir`, `POST .../avaliacao/pdf`, `POST .../alteracoes/{id}/memoria`, anexos `de_acordo`/`termo` e conclusão da alteração. `ciencias_minimas` passa a valer 1.
- **Avaliação do gestor só quando necessária:** a seção só é habilitada quando alguma nota inicial fica abaixo da máxima. Com todas na máxima, vale a nota inicial, e a ciência no ateste vem logo depois. Novo campo `avaliacao.precisa_avaliacao_gestor`; `PUT .../avaliacao/gestor` responde 400 quando não é necessária.
- **Painel de contratos:** "Minhas pendências" e "Alertas de risco" viraram resumos clicáveis, só com título e total. A lista das primeiras ocorrências saiu, e o clique abre a tela correspondente em cartões.
- **Documento consolidado da competência:**
  - segue a ordem de execução: medição → avaliação (quando houver) → NF → retenção → CADIN → checklist → resumo executivo (agora por último, com a composição do documento e as páginas de cada parte);
  - cada documento enviado ganha uma contracapa na identidade visual do sistema, dizendo que documento é aquele, quando e por quem foi enviado (nome completo);
  - as páginas são numeradas em sequência ("Página X de N"), e os documentos enviados mantêm o layout e a orientação originais.
  - **Gerar novamente** passou a ser do gestor do contrato ou do SuperRoot, inclusive depois da OB; os demais recebem 403. Novo campo `pode_gerar_consolidado_novamente` no detalhe da competência.
- **Todos os PDFs gerados pelo sistema em A4 paisagem:** avaliação, retenção e parecer de prorrogação, que estavam em retrato, passaram para paisagem.
- **Módulos → Contratos abre no painel** (`/contratos/painel`), e não mais na carteira. A carteira continua acessível pelos atalhos do módulo, e o item da barra lateral fica destacado em todas as telas de contratos.
- **Painel, execução orçamentária:** o valor pago agora entra na barra do mês da competência paga, e não no mês em que a OB foi lançada. Assim, a liquidação de 08/2026 paga em setembro aparece em agosto.
- **Regra do projeto:** toda alteração entra no CHANGELOG na hora, e commit/push só acontecem quando o usuário pedir (`AGENTS.md` e `CLAUDE.md`).
- **Diário de bordo mais compacto:**
  - cabeçalho do balão numa linha, com selos de data e competência;
  - glosas em chips e balões mais largos;
  - área do chat acompanhando a altura da janela;
  - pergunta "Esta ocorrência implicará glosa?" com seletor Não | Sim, no lugar dos rádios desproporcionais.
- **Janela "Criar/Editar checklist" reorganizada:**
  - nome e modelo global no topo;
  - tabela dos documentos, com tipo Obrigatório | Opcional e ações ↑ ↓ remover (agora dá para reordenar);
  - faixa única para adicionar documento;
  - resumo de documentos e obrigatórios no rodapé.
- **Seletor de exercício** do painel e dos alertas com lista fixa (do contrato mais antigo, ou 8 anos atrás, até 2 anos à frente), rolável, que não muda ao escolher.
- **Prorrogação:** o parecer (opcional) passa a ser a última seção da tela, depois da formalização.
- **Tela de cadastro/edição do contrato reorganizada** em três grupos:
  - Identificação: empresa, número, apelido e objeto;
  - Vigência: data inicial, vigência, data final calculada, e vigência máxima com a data-limite;
  - Execução e reajuste: periodicidade, mês de reajuste e situação.
- Mensagens de validação de números decimais traduzidas para o português ("deve ser um número", "no máximo N casas decimais").

### Corrigido
- **Quantidade total dos itens contínuos:** no cadastro/edição do contrato, a quantidade aparecia como "—". Agora mostra qtd. mensal × meses da vigência, também na janela do item.

## 2026-09-25

### Adicionado
- **Servidores SMTP** (SuperRoot, `/admin/smtp`). Cadastro no mesmo molde dos diretórios LDAP: senha cifrada, um servidor ativo, teste de conexão e envio de e-mail de teste.
  - Endpoints `/api/smtp/servidores`, `/testar`, `/{id}`, `/{id}/testar` e `/{id}/enviar-teste`.
  - Migração `3486e80ca434` (tabela `servidores_smtp`).
- **Diário de bordo do contrato**, na aba "Diário de bordo" do detalhe.
  - A equipe registra ocorrências com data, opcionalmente com glosa (item e quantidade).
  - Cada ocorrência gera e-mail à equipe e aos prepostos ativos, e há PDF do diário.
  - Na medição aparecem as colunas "Saldo", "Glosas" e "Saldo líquido", e não é possível medir acima do saldo líquido.
  - Ao concluir a medição, um e-mail com a memória de cálculo e o diário em PDF pede a nota fiscal em até 48 h.
  - Endpoints `/api/contratos/{id}/diario`, `/diario/pdf`, `/diario/{ocorrencia_id}/reenviar` e `/competencias/{id}/reenviar-email-medicao`.
  - Migração `7566f71dd5a5`.
- **Etapa "Retenção de tributos"** na execução.
  - A NF-e/NFS-e é enviada com o XML, e os valores lidos do XML aparecem na etapa (incluindo a CSLL).
  - O setor DOF confere a retenção, o sistema gera o PDF e envia os e-mails da NF e da retenção.
  - Endpoints `/competencias/{id}/retencao`, `/reenviar-email-nf` e `/reenviar-email-retencao`.
  - Migração `508822e8dedd`.
- **Setores importados do SGI SPI:** os 28 setores foram trazidos do 10.23.1.220, em leitura apenas.
- **Departamento do perfil como combobox**, alimentado pelos setores (endpoint `/api/autenticacao/perfil/opcoes-departamento`).

### Alterado
- **Etapas paralelas:** depois da nota fiscal, retenção, CADIN e checklist ficam abertos ao mesmo tempo. O documento consolidado só é liberado com os três concluídos. Migração `c3e9a1f4b7d2`.

## 2026-09-24 a 2026-09-25

### Alterado
- Cabeçalho padrão ("Criado por José Eduardo Santana Martins" + finalidade do arquivo) e comentários explicativos em todos os `.py` do backend e `.ts` do frontend. O teste de cabeçalho cobre os dois.

## 2026-09-24

### Adicionado
- Versão inicial do contratos-spi:
  - autenticação local e LDAP, perfil institucional, usuários, setores, ACL e diretórios LDAP;
  - módulo de contratos: carteira, cadastro, empresas e prepostos, documentos importantes, previsão orçamentária, Notas de Empenho, checklists e formulários de avaliação, execução mensal, prorrogação, reajuste, aditamento/supressão, painel, relatórios e modelos globais;
  - importação dos contratos do SGI SPI.
