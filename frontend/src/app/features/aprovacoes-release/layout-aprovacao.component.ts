// Criado por José Eduardo Santana Martins
// Este arquivo serve para o layout enxuto da aprovação de releases: cabeçalho com o nome e "Sair", sem o menu do SGI.

import { Component, inject } from '@angular/core';
import { RouterLink, RouterOutlet } from '@angular/router';

import { AutenticacaoService } from '../../core/autenticacao/autenticacao.service';

@Component({
  selector: 'app-layout-aprovacao',
  imports: [RouterOutlet, RouterLink],
  template: `
    <header class="cabecalho-aprovacao">
      <a routerLink="/aprovacoes" class="marca-aprovacao">SGI SPI · Aprovação de releases</a>
      <div class="usuario-aprovacao">
        <span>{{ autenticacao.usuario()?.nome_completo }}</span>
        @if (autenticacao.usuario()?.conta_root) {
          <a routerLink="/admin/releases" class="acao-secundaria acao-pequena">Voltar ao SGI</a>
        }
        <button type="button" class="acao-secundaria acao-pequena" (click)="autenticacao.sair()">Sair</button>
      </div>
    </header>
    <main class="conteudo-aprovacao">
      <router-outlet />
    </main>
  `,
  styles: `
    .cabecalho-aprovacao { display: flex; justify-content: space-between; align-items: center; gap: 16px; padding: 12px 24px;
      border-bottom: 1px solid var(--cor-borda, #dfe2e6); background: var(--cor-superficie, #fff); }
    .marca-aprovacao { font-weight: bold; text-decoration: none; color: inherit; }
    .usuario-aprovacao { display: flex; align-items: center; gap: 12px; }
    .conteudo-aprovacao { max-width: 960px; margin: 0 auto; padding: 24px; }
  `,
})
export class LayoutAprovacaoComponent {
  protected readonly autenticacao = inject(AutenticacaoService);
}
