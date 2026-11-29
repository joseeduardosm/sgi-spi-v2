"""
===============================================================================
ARQUIVO: acl_niveis.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Dizer, em cada módulo (recurso da ACL), o que cada nível de acesso libera,
em linguagem de quem configura as permissões.

RESUMO TÉCNICO:
Os valores gravados continuam sendo `LEITURA`, `MODIFICACAO` e
`CONTROLE_TOTAL` (hierárquicos: o maior inclui o menor). NIVEIS_POR_RECURSO
mapeia o slug do módulo para os três textos: `rotulo` é o nome curto (selo e
seletor) e `descricao`, a frase completa. GENERICOS cobre um slug sem
entrada, e textos_do_recurso() devolve sempre os três níveis.

FINALIDADE DE NEGÓCIO:
Quem monta os perfis de acesso precisa saber exatamente o que está liberando
(ex.: "Reservar números de documentos" no Protocolo), e não apenas "Leitura"
ou "Modificação". Nível que o módulo não diferencia diz isso no texto.

CONTEXTO NO SISTEMA:
Todo recurso novo da ACL precisa de uma entrada aqui, escrita a partir do que
as rotas do módulo realmente exigem com `exigir_acl` (o teste
`test_acl_niveis.py` falha se faltar). `acl_acoes.py` usa estes textos para
montar as ações de cada módulo nos perfis; a tela de ACL os exibe.

===============================================================================
"""

from typing import TypedDict


class TextoNivel(TypedDict):
    """Texto de um nível em um módulo.

    `TypedDict` é um dicionário comum em tempo de execução; a classe só
    documenta (para o editor e o verificador de tipos) quais chaves ele tem.
    """
    rotulo: str
    descricao: str


def _n(rotulo: str, descricao: str) -> TextoNivel:
    """Atalho para escrever as entradas da tabela abaixo com menos ruído.

    Recebe o rótulo curto e a frase completa e devolve o dicionário TextoNivel.
    """
    return {"rotulo": rotulo, "descricao": descricao}


# Textos padrão, usados só se um slug não tiver entrada em NIVEIS_POR_RECURSO
# (o teste impede que isso aconteça em produção).
GENERICOS: dict[str, TextoNivel] = {
    "LEITURA": _n("Leitura", "Consulta o módulo."),
    "MODIFICACAO": _n("Modificação", "Consulta e altera dados do módulo."),
    "CONTROLE_TOTAL": _n("Controle total", "Faz tudo no módulo, inclusive administrar."),
}

# Tabela principal: slug do módulo -> nível -> textos. O slug é o mesmo usado
# com exigir_acl nas rotas (ex.: `exigir_acl("contratos", nivel)`) e na tabela `acl_recursos`.
# Convenção: descrição começando com "Igual a ..." ou rótulo começando com
# "Sem ..." indica um nível que o módulo não diferencia (acl_acoes.py usa isso
# para não oferecer esse nível como ação separada no perfil).
NIVEIS_POR_RECURSO: dict[str, dict[str, TextoNivel]] = {
    "protocolo": {
        "LEITURA": _n("Consultar números", "Vê a grade de números, o histórico, o painel e baixa os documentos que não são sigilosos."),
        "MODIFICACAO": _n("Reservar números de documentos", "Reserva o próximo número de ofício, portaria ou resolução, anexa o documento, marca sigilo, vincula a contrato e libera a própria reserva."),
        "CONTROLE_TOTAL": _n("Administrar o Protocolo", "Tudo isso e também cria tipos de documento e faixas de numeração, lança números já usados e anula números."),
    },
    "patrimonio": {
        "LEITURA": _n("Consultar o patrimônio", "Vê bens, locais, histórico, trajeto, movimentações e painéis, e exporta para Excel e PDF."),
        "MODIFICACAO": _n("Cadastrar bens e solicitar", "Cadastra e edita bens (avulso e em lote), informa a sala dos bens ainda sem local (levantamento inicial) e solicita movimentações, classificações como inservível ou extraviado e baixas, sem aprovar nenhuma."),
        "CONTROLE_TOTAL": _n("Administrar o patrimônio", "Tudo isso e também autoriza, recusa e confirma o recebimento das movimentações, aprova ou recusa classificações e baixas, cadastra salas e grupos, ajusta a UFESP e muda o local de um bem sem movimentação."),
    },
    "patrimonio-excluir-bem": {
        "LEITURA": _n("Sem efeito", "Excluir bens exige Modificação ou Controle total."),
        "MODIFICACAO": _n("Excluir bens do patrimônio", "Remove permanentemente um bem e todo o seu histórico. Ação irreversível; use apenas para corrigir cadastros errados ou dados de teste."),
        "CONTROLE_TOTAL": _n("Excluir bens do patrimônio", "Igual a Modificação: o recurso não diferencia os níveis acima de Modificação."),
    },
    "contratos": {
        "LEITURA": _n("Consultar contratos", "Vê contratos, empresas, execução, calendário de vencimentos e relatórios do módulo."),
        "MODIFICACAO": _n("Editar contratos e conduzir a execução", "Cria contratos e empresas, importa planilhas e, sendo da equipe do contrato (ou o criador), edita o contrato, conduz as etapas da competência e solicita a portaria de designação. Exclui os contratos que ele mesmo criou e torna sem efeito, com motivo, reajustes, repactuações, aditamentos/supressões e prorrogações dos contratos da sua equipe."),
        "CONTROLE_TOTAL": _n("Administrar contratos e empresas", "Tudo isso, em qualquer contrato (mesmo sem ser da equipe nem o criador), e também exclui contratos e empresas, cadastra as autoridades signatárias e as máscaras das portarias e vê a aba Eventos, com tudo o que aconteceu em cada contrato."),
    },
    "relatorios": {
        "LEITURA": _n("Sem efeito hoje", "Os relatórios gerenciais da carteira são restritos ao SuperRoot; este nível ainda não libera nada."),
        "MODIFICACAO": _n("Sem efeito hoje", "Igual a Leitura: o módulo não diferencia."),
        "CONTROLE_TOTAL": _n("Sem efeito hoje", "Igual a Leitura: o módulo não diferencia."),
    },
    "contratacoes": {
        "LEITURA": _n("Acompanhar seus documentos", "Vê os documentos de contratação em que participa (criador, editor ou revisor)."),
        "MODIFICACAO": _n("Criar documentos de contratação", "Tudo isso e também cria novos documentos de contratação."),
        "CONTROLE_TOTAL": _n("Administrar todos os documentos", "Tudo isso e também vê e administra todos os documentos, de qualquer pessoa."),
    },
    "painel-executivo": {
        "LEITURA": _n("Ver o Painel Executivo", "Abre os slides e baixa os PDFs do painel."),
        "MODIFICACAO": _n("Ver o Painel Executivo", "Igual a Leitura: o módulo não diferencia."),
        "CONTROLE_TOTAL": _n("Ver o Painel Executivo", "Igual a Leitura: o módulo não diferencia."),
    },
    "melhorias": {
        "LEITURA": _n("Sugerir melhorias", "Qualquer nível permite enviar e acompanhar as próprias sugestões."),
        "MODIFICACAO": _n("Sugerir melhorias", "Igual a Leitura: o módulo não diferencia."),
        "CONTROLE_TOTAL": _n("Fazer a triagem das sugestões", "Tudo isso e também faz a triagem (muda a situação, responde) e recebe o aviso de sugestão nova."),
    },
    "noticias": {
        "LEITURA": _n("Ler notícias", "Lê as notícias publicadas."),
        "MODIFICACAO": _n("Redigir notícias", "Tudo isso e também escreve e edita notícias e as envia para aprovação."),
        "CONTROLE_TOTAL": _n("Aprovar e publicar notícias", "Tudo isso e também aprova e publica; recebe o pedido de aprovação."),
    },
    "notificacoes-setores": {
        "LEITURA": _n("Sem efeito", "O envio para setores só existe no Controle total."),
        "MODIFICACAO": _n("Sem efeito", "O envio para setores só existe no Controle total."),
        "CONTROLE_TOTAL": _n("Enviar notificações a setores", "Envia notificações para setores inteiros."),
    },
    "notificacoes-obrigatorias": {
        "LEITURA": _n("Sem efeito", "Definir eventos obrigatórios só existe no Controle total."),
        "MODIFICACAO": _n("Sem efeito", "Definir eventos obrigatórios só existe no Controle total."),
        "CONTROLE_TOTAL": _n("Definir notificações obrigatórias", "Escolhe quais eventos e canais (e-mail, navegador, desktop) são obrigatórios para um setor ou usuário; ninguém consegue desligar."),
    },
    "usuarios": {
        "LEITURA": _n("Consultar usuários", "Vê a lista e os dados dos usuários."),
        "MODIFICACAO": _n("Consultar usuários", "Igual a Leitura: criar e alterar usuários exige Controle total."),
        "CONTROLE_TOTAL": _n("Gerenciar usuários", "Tudo isso e também cria, altera, ativa e desativa usuários (menos os papéis e senhas reservados ao SuperRoot)."),
    },
    "setores": {
        "LEITURA": _n("Consultar setores", "Vê a estrutura de setores e seus integrantes."),
        "MODIFICACAO": _n("Consultar setores", "Igual a Leitura: alterar a estrutura exige Controle total."),
        "CONTROLE_TOTAL": _n("Gerenciar setores", "Tudo isso e também cria, move, renomeia e exclui setores e define seus integrantes."),
    },
    "abrir-chamado": {
        "LEITURA": _n("Abrir chamados no GLPI", "Abre chamados de suporte pelo SGI e vê os que abriu."),
        "MODIFICACAO": _n("Abrir chamados no GLPI", "Igual a Leitura: o módulo não diferencia."),
        "CONTROLE_TOTAL": _n("Abrir chamados no GLPI", "Igual a Leitura: o módulo não diferencia."),
    },
    "atalhos": {
        "LEITURA": _n("Sem efeito", "O menu e os atalhos fixos aparecem para todos; este nível não libera nada."),
        "MODIFICACAO": _n("Gerenciar o menu e os atalhos", "Ordena, agrupa, renomeia e oculta os módulos do menu lateral e cria grupos e links (atalhos fixos) para todos."),
        "CONTROLE_TOTAL": _n("Gerenciar o menu e os atalhos", "Igual a Modificação: o módulo não diferencia."),
    },
    "documentacao-api": {
        "LEITURA": _n("Ver a documentação da API", "Abre a documentação técnica (Swagger e ReDoc) e baixa a especificação."),
        "MODIFICACAO": _n("Ver a documentação da API", "Igual a Leitura: o módulo não diferencia."),
        "CONTROLE_TOTAL": _n("Ver a documentação da API", "Igual a Leitura: o módulo não diferencia."),
    },
    "manuais": {
        "LEITURA": _n("Ler os manuais", "Navega, busca e lê os manuais do BookStack dentro do SGI."),
        "MODIFICACAO": _n("Ler os manuais", "Igual a Leitura: o módulo não diferencia."),
        "CONTROLE_TOTAL": _n("Ler os manuais", "Igual a Leitura: o módulo não diferencia."),
    },
    "sla": {
        "LEITURA": _n("Ver as políticas de SLA", "Vê as metas de prazo (dias úteis) de tarefas e melhorias."),
        "MODIFICACAO": _n("Alterar as políticas de SLA", "Tudo isso e também altera as metas de resposta e resolução."),
        "CONTROLE_TOTAL": _n("Alterar as políticas de SLA", "Igual a Modificação: o módulo não diferencia."),
    },
    "rh": {
        "LEITURA": _n("Consultar a estrutura do RH", "Vê setores, cargos, vagas, ocupantes e o organograma. Só leitura: não altera nada."),
        "MODIFICACAO": _n("Gerir setores e cargos", "Cria, altera e exclui setores, cargos e vagas, aloca e retira pessoas dos cargos e registra exonerações. Não valida o cadastro das pessoas nem mexe nos parâmetros."),
        "CONTROLE_TOTAL": _n("Ser o RH do sistema", "É o RH: valida alterações cadastrais, decide férias e licenças, importa dados funcionais, gere feriados, parâmetros e modelos, mantém as fichas de pré-cadastro e as admissões (dados pessoais sensíveis) e recebe os avisos do RH. Inclui Gerir setores e cargos."),
    },
    "financeiro": {
        "LEITURA": _n("Consultar o Financeiro", "Reservado: por ora o módulo não oferece telas só de leitura. Para ser o Financeiro marque Modificação."),
        "MODIFICACAO": _n("Ser o Financeiro dos contratos", "Confere e salva a retenção de tributos das notas fiscais de qualquer contrato, recebe o aviso da nota fiscal por e-mail e a pendência da retenção e vê essas pendências no painel de Contratos."),
        "CONTROLE_TOTAL": _n("Ser o Financeiro dos contratos", "Igual a Modificação: o módulo ainda não tem parâmetros próprios."),
    },
    "chamados": {
        "LEITURA": _n("Abrir chamados", "Abre chamados e acompanha os seus (como solicitante, pelo setor em nome do qual pediu ou em cópia): responde, anexa, põe pessoas em cópia, diz que não resolveu e aprova quando pedem. Não vê a fila."),
        "MODIFICACAO": _n("Atender chamados", "Além de abrir, vê a fila dos seus setores (e dos setores abaixo, se for líder), assume, responde (inclusive em privado), põe em pendente, cria tarefas, pede aprovação, troca responsável, setor, categoria e prioridade, e resolve."),
        "CONTROLE_TOTAL": _n("Administrar os Chamados", "Faz tudo, vê os chamados de todos os setores, cuida dos Parâmetros (categorias, campos, SLAs, expedientes, status, recorrentes, setores de atendimento, respostas prontas, motivos de pendência, TVs do painel e chamados do RH) e recebe os avisos do painel de saúde. Sem nenhuma regra, o módulo fica fechado: só o SuperRoot entra."),
    },
    "rede": {
        "LEITURA": _n("Ver o plano de face", "Vê os switches, patch panels, a face de cada um, a configuração das portas, as VLANs, o que está ligado em cada porta, os pontos de rede e os chamados de cada porta (só os que já vê nos Chamados). Não muda nada."),
        "MODIFICACAO": _n("Editar portas e pontos", "Além de ver, configura as portas (access/trunk, VLANs, velocidade, situação e observação), liga, troca e desliga conexões (inclusive fundo e frente do patch panel) e cadastra, altera e exclui pontos de rede."),
        "CONTROLE_TOTAL": _n("Administrar a rede", "Faz tudo e ainda cria, altera e exclui modelos de face, equipamentos (com a função na topologia, o IP de gerência e o acesso SSH só leitura) e VLANs, lê o equipamento por SSH e aplica o que foi lido, e ajusta o intervalo do ping dos equipamentos. Sem nenhuma regra, o módulo fica fechado: só o SuperRoot entra."),
    },
    "reserva-espacos": {
        "LEITURA": _n("Solicitar reservas", "Vê a agenda, solicita reservas e altera ou cancela as próprias. Só isso: não aprova nada."),
        "MODIFICACAO": _n("Aprovar reservas", "Vê a fila, defere, indefere e cancela reservas de qualquer pessoa. Só isso: para também solicitar, marque \"Solicitar reservas\" junto."),
        "CONTROLE_TOTAL": _n("Administrar a reserva de espaços", "Faz tudo (solicitar e aprovar) e ainda cria, altera e exclui espaços, lança reservas predefinidas e vê o painel, a exportação e a configuração."),
    },
    "rede-scan-mac": {
        "LEITURA": _n("Executar scan MAC", "Conecta ao switch por SSH (só comandos de leitura), lê a tabela MAC, cruza com o Patrimônio e apresenta as propostas de ligação porta ↔ bem para o analista confirmar. Não muda nada automaticamente."),
        "MODIFICACAO": _n("Executar scan MAC e aplicar", "Além do scan, confirma as propostas e cria as ligações no cadastro da rede. Inclui o nível Leitura."),
        "CONTROLE_TOTAL": _n("Executar scan MAC e aplicar", "Igual a Modificação: o recurso não diferencia os níveis acima de Modificação."),
    },
    "wiki": {
        "LEITURA": _n("Ler a Wiki", "Pesquisa e lê artigos públicos e dos setores de que faz parte. Sem regras cadastradas, qualquer autenticado já tem este nível."),
        "MODIFICACAO": _n("Escrever na Wiki", "Além de ler, cria e edita artigos e publica soluções de chamados como artigos."),
        "CONTROLE_TOTAL": _n("Administrar a Wiki", "Faz tudo e ainda cria, edita e exclui livros, arquiva artigos e altera qualquer conteúdo, independentemente do setor."),
    },
}


def textos_do_recurso(slug: str) -> dict[str, TextoNivel]:
    """Textos dos três níveis do recurso (os genéricos para um slug sem entrada, o que o teste impede).

    Parâmetro: `slug` do recurso da ACL (ex.: "contratos").
    Retorno: dicionário {"LEITURA": ..., "MODIFICACAO": ..., "CONTROLE_TOTAL": ...};
    cada nível ausente na tabela do módulo cai no texto genérico.
    """
    return {nivel: NIVEIS_POR_RECURSO.get(slug, {}).get(nivel, GENERICOS[nivel]) for nivel in GENERICOS}
