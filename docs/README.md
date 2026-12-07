# Documentação do sgi-spi

Documentação técnica e funcional da API do **sgi-spi**, sistema de gestão de contratos da Secretaria de Parcerias em Investimentos (SPI).

Esta pasta é parte do código-fonte. Ela é a referência para o desenvolvimento do backend, para o frontend Angular e para futuros sistemas consumidores.

## Índice

| Documento | Conteúdo |
|---|---|
| [api.md](api.md) | Finalidade, arquitetura, URL base, convenções, formato de erros, índice de endpoints |
| [autenticacao.md](autenticacao.md) | Login local e LDAP, token JWT, perfil institucional, papéis, ACL e integração com o Angular |
| [endpoints/autenticacao.md](endpoints/autenticacao.md) | `/api/autenticacao/*`: login, sessão e próprio perfil |
| [endpoints/releases.md](endpoints/releases.md) | `/api/releases/*` e `/api/aprovacoes/releases/*`: esteira de releases e aprovação pelos aprovadores |
| [endpoints/usuarios.md](endpoints/usuarios.md) | `/api/usuarios/*`: cadastro de usuários |
| [endpoints/setores.md](endpoints/setores.md) | `/api/setores/*`: setores e membros |
| [endpoints/acl.md](endpoints/acl.md) | `/api/acl/*`: recursos, regras e acessos efetivos |
| [endpoints/ldap.md](endpoints/ldap.md) | `/api/ldap/diretorios/*`: diretórios LDAP |
| [endpoints/smtp.md](endpoints/smtp.md) | `/api/smtp/servidores/*`: servidores SMTP (envio de e-mail) |
| [endpoints/rh-cadastro.md](endpoints/rh-cadastro.md) | `/api/rh/cadastro/*`, `/api/rh/papeis`: Módulo RH, atualização cadastral validada pela CGP |
| [endpoints/rh-afastamentos.md](endpoints/rh-afastamentos.md) | `/api/rh/afastamentos/*`, `/api/rh/parametros`, `/api/rh/feriados`: férias, licença-prêmio, feriados e pontos facultativos |
| [endpoints/noticias.md](endpoints/noticias.md) | `/api/portal`, `/api/noticias/*`: portal de notícias (público) e gestão editorial com aprovação, capa 2:1, slider configurável |
| [endpoints/melhorias.md](endpoints/melhorias.md) | `/api/melhorias/*`: sugestões de melhoria (botão flutuante), minhas sugestões, triagem, tarefa, XLSX e PDF |
| [endpoints/diretorio.md](endpoints/diretorio.md) | `/api/diretorio/*`: ramais em cartões, aniversariantes (dia/semana/mês), mural de parabéns, favoritos, vCard/QR Code, foto e selo de férias |
| [endpoints/painel-executivo.md](endpoints/painel-executivo.md) | `/api/painel-executivo/*`: slides de contratos, RH e tarefas para a Diretoria, PDF e verificação de acesso (ACL `painel-executivo`) |
| [endpoints/sla.md](endpoints/sla.md) | `/api/sla/politicas`: política de SLA de prazos (Tarefas e Melhorias), cálculo e onde aparece |
| [endpoints/tarefas.md](endpoints/tarefas.md) | `/api/tarefas/*`: Módulo Tarefas (pipeline com validação, linha do tempo, equipes, avisos) |
| [endpoints/rh-folha-ponto.md](endpoints/rh-folha-ponto.md) | `/api/rh/folha-ponto`: folha de ponto do usuário em PDF |
| [endpoints/assinatura-email.md](endpoints/assinatura-email.md) | `/api/assinatura-email`: assinatura de e-mail institucional (PNG em alta resolução e HTML) |
| [endpoints/protocolo.md](endpoints/protocolo.md) | `/api/protocolo`: numeração institucional por tipo e exercício (reserva do próximo número, sigilo, painel, exportação) |
| [endpoints/contratacoes.md](endpoints/contratacoes.md) | `/api/contratacoes`: ETP e TR (árvore de itens, revisões, versões com diferença, conferência, Word/PDF) |
| [endpoints/contratos-correcao-itens.md](endpoints/contratos-correcao-itens.md) | `/api/contratos/{id}/itens/correcoes`: correção de preço e quantidade dos itens com dois olhos; competências abertas seguem o cadastro e as concluídas congelam |
| [endpoints/notificacoes.md](endpoints/notificacoes.md) | `/api/notificacoes/*`: notificações (caixa de notificações, avisos automáticos, e-mail e lembretes) |
| [endpoints/notificacoes-changelog.md](endpoints/notificacoes-changelog.md) | `/api/notificacoes/changelog/*`: telas Notificações da conta root (e-mail de changelog) |
| [endpoints/sistema.md](endpoints/sistema.md) | `/api/saude` |
| [endpoints/contratos-empresas.md](endpoints/contratos-empresas.md) | `/api/contratos/empresas/*`: empresas contratadas e prepostos |
| [endpoints/contratos-cadastro.md](endpoints/contratos-cadastro.md) | `/api/contratos/*`: carteira, cadastro, detalhe, documentos importantes e histórico |
| [endpoints/contratos-orcamento.md](endpoints/contratos-orcamento.md) | Previsão orçamentária e Notas de Empenho |
| [endpoints/contratos-execucao.md](endpoints/contratos-execucao.md) | Checklists, formulários de avaliação, competências e etapas 1 a 7 |
| [endpoints/contratos-diario.md](endpoints/contratos-diario.md) | Diário de bordo: ocorrências, glosas e e-mails à equipe e ao preposto |
| [endpoints/contratos-alteracoes.md](endpoints/contratos-alteracoes.md) | Prorrogação, reajuste e aditamento/supressão |
| [endpoints/contratos-painel.md](endpoints/contratos-painel.md) | Painel, relatórios gerenciais e modelos globais |
| [endpoints/contratos-migracao-sgi.md](endpoints/contratos-migracao-sgi.md) | `/api/contratos/migracao-sgi`: botão "Importar do SGI" (SuperRoot) |
| [migracao-sgi.md](migracao-sgi.md) | Migração do Módulo de Contratos do SGI SPI (10.23.1.220): extração, carga, conferência e virada |

## Documentação automática (OpenAPI)

O FastAPI gera a especificação a partir do código. Ela permanece sempre habilitada:

| Recurso | URL |
|---|---|
| Swagger UI | `/api/documentacao` | (exige login e ACL `documentacao-api`)
| ReDoc | `/api/redoc` |
| Especificação OpenAPI (JSON) | `/api/openapi.json` |

O teste `backend/tests/test_autenticacao.py::test_openapi_documenta_endpoints` falha se a lista de caminhos publicada no OpenAPI mudar sem que o teste (e esta documentação) seja atualizado.

## Regra obrigatória de manutenção

Qualquer alteração que envolva a API só está concluída quando a documentação desta pasta estiver atualizada **na mesma implementação**. Isso inclui:

- criação, alteração ou remoção de endpoint;
- alteração de parâmetros, schemas, respostas ou códigos HTTP;
- alteração de autenticação ou autorização;
- criação ou alteração de funcionalidades consumidas pelo frontend.

Fluxo para cada nova funcionalidade:

```text
Implementação → API/Endpoint → Schemas e regras → Documentação em docs/ → OpenAPI/FastAPI → Frontend Angular → Testes
```

Ao remover um endpoint, remova a seção correspondente ou marque-a como **Obsoleto**, indicando a versão e a alternativa, conforme a estratégia de versionamento que vier a ser adotada.

### Como documentar um novo endpoint

1. Crie ou atualize `docs/endpoints/<recurso>.md` seguindo o modelo de [endpoints/autenticacao.md](endpoints/autenticacao.md): finalidade, autorização, requisição, respostas, códigos HTTP, exemplos e consumo no Angular.
2. Inclua o endpoint no índice de [api.md](api.md).
3. No código, declare `summary`, `description`, `response_model` e `responses` na rota, para que o OpenAPI fique completo.
4. Atualize os testes, incluindo `test_openapi_documenta_endpoints`.

Todo o conteúdo (nomes de rotas, campos, códigos de erro e textos) é escrito em português do Brasil. Ver `AGENTS.md` na raiz do projeto.
