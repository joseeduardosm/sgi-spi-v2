// Criado por José Eduardo Santana Martins
// Este arquivo serve para definir o mapa de rotas (endereços) da aplicação e quem pode acessar cada uma.

import { inject } from '@angular/core';
import { Routes } from '@angular/router';

import { guardaAcl, guardaChamados, guardaPainelExecutivo, guardaPerfil, guardaRede } from './core/acesso/acesso.guards';
import { guardaAutenticacao, guardaContaRoot, guardaForaDaAprovacao, guardaPapel, guardaVisitante } from './core/autenticacao/autenticacao.guards';
import { AutenticacaoService } from './core/autenticacao/autenticacao.service';

/**
 * Mapa de rotas do portal.
 *
 * - `loadComponent`/`loadChildren` carregam o código da tela só quando ela é aberta (lazy loading),
 *   deixando a primeira carga mais leve.
 * - `canActivate` recebe as guardas: funções que decidem se a navegação pode continuar
 *   (usuário logado, perfil em dia, ACL do módulo, papel SuperRoot).
 * - `title` é o texto da aba do navegador.
 */
export const rotas: Routes = [
  {
    // Tela de login, dentro do layout público; `guardaVisitante` manda quem já está logado para o início
    path: 'login',
    loadComponent: () =>
      import('./shared/layout/layout-publico/layout-publico.component').then((m) => m.LayoutPublicoComponent),
    canActivate: [guardaVisitante],
    children: [
      {
        path: '',
        title: 'Entrar | SGI SPI',
        loadComponent: () => import('./features/auth/login/login.component').then((m) => m.LoginComponent),
      },
    ],
  },
  {
    // Portal de notícias para visitantes (sem login): página inicial, arquivo e notícia, no layout público do portal.
    // Quem está logado não passa por aqui (`canMatch`) e vê as mesmas telas dentro do layout com barra lateral.
    path: '',
    canMatch: [() => !inject(AutenticacaoService).autenticado()],
    loadComponent: () => import('./shared/layout/layout-portal/layout-portal.component').then((m) => m.LayoutPortalComponent),
    children: [
      { path: '', pathMatch: 'full', title: 'Notícias | SGI SPI', loadComponent: () => import('./features/noticias/publico/portal.component').then((m) => m.PortalComponent) },
      // A gestão exige login: o visitante vai para a tela de entrada e volta depois
      { path: 'noticias/gestao', canActivate: [guardaAutenticacao], children: [] },
      { path: 'noticias/gestao/**', canActivate: [guardaAutenticacao], children: [] },
      { path: 'noticias', title: 'Todas as notícias | SGI SPI', loadComponent: () => import('./features/noticias/publico/arquivo-noticias.component').then((m) => m.ArquivoNoticiasComponent) },
      { path: 'noticias/:slug', title: 'Notícia | SGI SPI', loadComponent: () => import('./features/noticias/publico/noticia.component').then((m) => m.NoticiaComponent) },
      // Qualquer outra página exige login
      { path: '**', canActivate: [guardaAutenticacao], children: [] },
    ],
  },
  {
    // Aprovação de releases: tela dedicada, sem o layout do SGI. No dev é tudo o que quem não é root enxerga.
    path: 'aprovacoes',
    canActivate: [guardaAutenticacao],
    loadComponent: () => import('./features/aprovacoes-release/layout-aprovacao.component').then((m) => m.LayoutAprovacaoComponent),
    children: [
      { path: '', title: 'Aprovação de releases | SGI SPI', loadComponent: () => import('./features/aprovacoes-release/lista-aprovacoes.component').then((m) => m.ListaAprovacoesComponent) },
      { path: ':id', title: 'Aprovar release | SGI SPI', loadComponent: () => import('./features/aprovacoes-release/aprovacao-release.component').then((m) => m.AprovacaoReleaseComponent) },
    ],
  },
  {
    // Rotas autenticadas, exibidas dentro do layout com barra lateral.
    // Cada módulo novo entra como filho desta rota e ganha um item em core/navegacao/navegacao.ts.
    path: '',
    loadComponent: () =>
      import('./shared/layout/layout-autenticado/layout-autenticado.component').then((m) => m.LayoutAutenticadoComponent),
    // guardaForaDaAprovacao: no dev, quem não é root vai para a tela de aprovação de releases
    canActivate: [guardaAutenticacao, guardaForaDaAprovacao],
    // Com o perfil pendente, só /perfil fica acessível
    canActivateChild: [guardaPerfil],
    children: [
      {
        // Página inicial: o portal de notícias (o mesmo que o visitante vê, aqui com a barra lateral)
        path: '',
        pathMatch: 'full',
        title: 'Início | SGI SPI',
        loadComponent: () => import('./features/noticias/publico/portal.component').then((m) => m.PortalComponent),
      },
      {
        // Gestão de notícias: a API confere o papel (redator ou aprovador) na ACL `noticias`
        path: 'noticias/gestao',
        loadChildren: () => import('./features/noticias/noticias.routes').then((m) => m.ROTAS_GESTAO_NOTICIAS),
      },
      { path: 'noticias', title: 'Todas as notícias | SGI SPI', loadComponent: () => import('./features/noticias/publico/arquivo-noticias.component').then((m) => m.ArquivoNoticiasComponent) },
      { path: 'noticias/:slug', title: 'Notícia | SGI SPI', loadComponent: () => import('./features/noticias/publico/noticia.component').then((m) => m.NoticiaComponent) },
      // Rotas antigas (Mensagens e Mensageria): quem tem o endereço salvo cai na tela nova
      { path: 'mensagens', redirectTo: 'notificacoes', pathMatch: 'full' },
      { path: 'admin/mensageria', redirectTo: 'admin/notificacoes-sistema', pathMatch: 'full' },
      {
        // Changelog: novidades do sistema para o usuário final, por dia (todo usuário autenticado, sem ACL)
        path: 'changelog',
        title: 'Changelog | SGI SPI',
        loadComponent: () => import('./features/changelog/changelog.component').then((m) => m.ChangelogComponent),
      },
      {
        path: 'changelog/:data',
        title: 'Changelog | SGI SPI',
        loadComponent: () => import('./features/changelog/changelog.component').then((m) => m.ChangelogComponent),
      },
      {
        // Notificações: todo usuário autenticado (sem ACL)
        path: 'notificacoes',
        title: 'Notificações | SGI SPI',
        loadComponent: () => import('./features/notificacoes/notificacoes.component').then((m) => m.NotificacoesComponent),
      },
      {
        // Link do pop-up do navegador: abre a notificação da entrega
        path: 'notificacoes/:entregaId',
        title: 'Notificações | SGI SPI',
        loadComponent: () => import('./features/notificacoes/notificacoes.component').then((m) => m.NotificacoesComponent),
      },
      {
        path: 'perfil',
        title: 'Meu perfil | SGI SPI',
        loadComponent: () => import('./features/perfil/perfil.component').then((m) => m.PerfilComponent),
      },
      // Módulos protegidos pela ACL: `data.acl` informa o slug do recurso conferido por `guardaAcl`
      {
        path: 'usuarios',
        title: 'Usuários | SGI SPI',
        canActivate: [guardaAcl],
        data: { acl: 'usuarios' },
        loadComponent: () => import('./features/usuarios/usuarios.component').then((m) => m.UsuariosComponent),
      },
      {
        // Página do usuário: `novo` (conta local) ou o id (edição)
        path: 'usuarios/:id',
        title: 'Usuário | SGI SPI',
        canActivate: [guardaAcl],
        data: { acl: 'usuarios' },
        loadComponent: () => import('./features/usuarios/usuario-edicao.component').then((m) => m.UsuarioEdicaoComponent),
      },
      // Setores passaram para o RH; o endereço antigo continua valendo
      { path: 'setores', redirectTo: 'rh/setores', pathMatch: 'full' },
      {
        // Assinatura de e-mail institucional: todo usuário autenticado (os dados vêm do perfil em vigor)
        path: 'assinatura-email',
        title: 'Assinatura de e-mail | SGI SPI',
        loadComponent: () => import('./features/assinatura/assinatura-email.component').then((m) => m.AssinaturaEmailComponent),
      },
      {
        // Módulo RH: todo usuário autenticado (as telas de CGP e autorizador conferem o papel na API)
        path: 'rh',
        loadChildren: () => import('./features/rh/rh.routes').then((m) => m.ROTAS_RH),
      },
      {
        // Módulo Patrimônio (bens móveis do prédio SPI, uso no celular): cada rota confere o recurso ACL `patrimonio` e a API confere em toda ação
        path: 'patrimonio',
        loadChildren: () => import('./features/patrimonio/patrimonio.routes').then((m) => m.ROTAS_PATRIMONIO),
      },
      {
        // Módulo Protocolo: numeração institucional; cada rota confere o recurso ACL `protocolo` e a API confere em toda ação
        path: 'protocolo',
        loadChildren: () => import('./features/protocolo/protocolo.routes').then((m) => m.ROTAS_PROTOCOLO),
      },
      {
        // Módulo Contratações (ETP e TR): cada rota confere o recurso ACL `contratacoes`; o papel em cada documento é conferido pela API
        path: 'contratacoes',
        loadChildren: () => import('./features/contratacoes/contratacoes.routes').then((m) => m.ROTAS_CONTRATACOES),
      },
      {
        // Painel Executivo: slides de contratos, RH e tarefas; a guarda consulta a API (sem regras na ACL, só o SuperRoot)
        path: 'painel-executivo',
        canActivate: [guardaPainelExecutivo],
        title: 'Painel Executivo | SGI SPI',
        loadComponent: () => import('./features/painel-executivo/pagina-painel-executivo.component').then((m) => m.PaginaPainelExecutivoComponent),
      },
      {
        // Chamados: abrir, acompanhar, atender e Parâmetros; cada rota filha exige o seu papel (a API confere de novo)
        path: 'chamados',
        canActivate: [guardaChamados],
        loadChildren: () => import('./features/chamados/chamados.routes').then((m) => m.ROTAS_CHAMADOS),
      },
      {
        path: 'rede',
        canActivate: [guardaRede],
        loadChildren: () => import('./features/rede/rede.routes').then((m) => m.ROTAS_REDE),
      },
      {
        // Manuais do BookStack lidos pelo portal: a ACL `manuais` é conferida em cada rota filha (sem regras = todo usuário logado)
        path: 'manuais',
        loadChildren: () => import('./features/manuais/manuais.routes').then((m) => m.ROTAS_MANUAIS),
      },
      {
        // Wiki: base de conhecimento interna — livros por setor, artigos com histórico de revisões
        path: 'wiki',
        loadChildren: () => import('./features/wiki/wiki.routes').then((m) => m.ROTAS_WIKI),
      },
      {
        // Diretório de ramais (cartões de visita): todo usuário autenticado
        path: 'ramais',
        loadChildren: () => import('./features/diretorio/diretorio.routes').then((m) => m.ROTAS_DIRETORIO),
      },
      {
        // Módulo Melhorias: todo usuário vê as próprias sugestões; a triagem confere o acesso na API (ACL `melhorias`)
        path: 'melhorias',
        loadChildren: () => import('./features/melhorias/melhorias.routes').then((m) => m.ROTAS_MELHORIAS),
      },
      {
        // Módulo Tarefas: todo usuário autenticado (a API confere o papel em cada tarefa e equipe)
        path: 'tarefas',
        loadChildren: () => import('./features/tarefas/tarefas.routes').then((m) => m.ROTAS_TAREFAS),
      },
      {
        // Reserva de Espaços: todo usuário autenticado (a API confere o papel de fiscal nas telas e ações restritas)
        path: 'reserva-espacos',
        loadChildren: () => import('./features/reserva-espacos/reserva-espacos.routes').then((m) => m.ROTAS_RESERVA_ESPACOS),
      },
      {
        // Módulo de contratos: todas as telas exigem ACL `contratos` (a API valida o nível de cada ação)
        path: 'contratos',
        canActivate: [guardaAcl],
        data: { acl: 'contratos' },
        loadChildren: () => import('./features/contratos/contratos.routes').then((m) => m.ROTAS_CONTRATOS),
      },
      // Administração: só para o papel SuperRoot
      {
        path: 'admin/acl',
        title: 'Controle de acesso | SGI SPI',
        canActivate: [guardaPapel],
        data: { papeis: ['SuperRoot'] },
        loadComponent: () => import('./features/administracao/acl/acl.component').then((m) => m.AclComponent),
      },
      {
        path: 'admin/ldap',
        title: 'Diretórios LDAP | SGI SPI',
        canActivate: [guardaPapel],
        data: { papeis: ['SuperRoot'] },
        loadComponent: () =>
          import('./features/administracao/ldap/diretorios-ldap.component').then((m) => m.DiretoriosLdapComponent),
      },
      {
        path: 'admin/smtp',
        title: 'Servidores SMTP | SGI SPI',
        canActivate: [guardaPapel],
        data: { papeis: ['SuperRoot'] },
        loadComponent: () =>
          import('./features/administracao/smtp/servidores-smtp.component').then((m) => m.ServidoresSmtpComponent),
      },
      {
        path: 'admin/bookstack',
        title: 'Integração BookStack | SGI SPI',
        canActivate: [guardaPapel],
        data: { papeis: ['SuperRoot'] },
        loadComponent: () =>
          import('./features/administracao/bookstack/integracao-bookstack.component').then((m) => m.IntegracaoBookstackComponent),
      },
      {
        path: 'admin/glpi',
        title: 'Integração GLPI | SGI SPI',
        canActivate: [guardaPapel],
        data: { papeis: ['SuperRoot'] },
        loadComponent: () =>
          import('./features/administracao/glpi/integracao-glpi.component').then((m) => m.IntegracaoGlpiComponent),
      },
      {
        // Backup geral (banco inteiro + anexos): gerar, baixar e importar. Só o SuperRoot
        path: 'admin/backup',
        title: 'Backup geral | SGI SPI',
        canActivate: [guardaPapel],
        data: { papeis: ['SuperRoot'] },
        loadComponent: () => import('./features/administracao/backup/backup-geral.component').then((m) => m.BackupGeralComponent),
      },
      {
        // Setup Agent: infraestrutura, serviços, banco e CI/CD. Só o SuperRoot
        path: 'admin/setup',
        title: 'Setup Agent | SGI SPI',
        canActivate: [guardaPapel],
        data: { papeis: ['SuperRoot'] },
        loadComponent: () => import('./features/setup/setup-admin.component').then((m) => m.SetupAdminComponent),
      },
      {
        path: 'admin/releases',
        canActivate: [guardaPapel],
        data: { papeis: ['SuperRoot'] },
        loadChildren: () => import('./features/releases/releases.routes').then((m) => m.RELEASES_ROUTES),
      },
      {
        // Versões do sistema: homologação atualiza pelo GitHub e aprova; produção instala versões aprovadas. Só o SuperRoot
        path: 'admin/versoes',
        title: 'Versões do sistema | SGI SPI',
        canActivate: [guardaPapel],
        data: { papeis: ['SuperRoot'] },
        loadComponent: () => import('./features/administracao/versoes/versoes-sistema.component').then((m) => m.VersoesSistemaComponent),
      },
      {
        // Integração com o SIGEO (ordens bancárias pagas concluem a etapa da OB): só o SuperRoot
        path: 'admin/sigeo',
        title: 'Integração SIGEO | SGI SPI',
        canActivate: [guardaPapel],
        data: { papeis: ['SuperRoot'] },
        loadComponent: () =>
          import('./features/administracao/sigeo/integracao-sigeo.component').then((m) => m.IntegracaoSigeoComponent),
      },
      {
        // Política de SLA de prazos: quem tem ao menos LEITURA no recurso `sla` (gravar exige MODIFICACAO)
        path: 'admin/sla',
        title: 'SLA de prazos | SGI SPI',
        canActivate: [guardaAcl],
        data: { acl: 'sla', nivelAcl: 'LEITURA' },
        loadComponent: () => import('./features/administracao/sla/gestao-sla.component').then((m) => m.GestaoSlaComponent),
      },
      {
        // Menu lateral configurável (ordem, grupos, links, itens ocultos): quem tem MODIFICACAO no recurso `atalhos`
        path: 'admin/menu',
        title: 'Menu | SGI SPI',
        canActivate: [guardaAcl],
        data: { acl: 'atalhos', nivelAcl: 'MODIFICACAO' },
        loadComponent: () => import('./features/administracao/menu/gestao-menu.component').then((m) => m.GestaoMenuComponent),
      },
      // Endereço antigo da tela de atalhos fixos (favoritos e marcadores salvos continuam funcionando)
      { path: 'admin/atalhos', redirectTo: 'admin/menu', pathMatch: 'full' },
      {
        // Notificações do sistema (e-mail de changelog): exclusiva da conta root
        path: 'admin/notificacoes-sistema',
        title: 'Notificações do sistema | SGI SPI',
        canActivate: [guardaContaRoot],
        loadComponent: () =>
          import('./features/administracao/notificacoes-sistema/notificacoes-sistema.component').then((m) => m.NotificacoesSistemaComponent),
      },
    ],
  },
  // Qualquer endereço desconhecido volta para o início
  { path: '**', redirectTo: '' },
];
