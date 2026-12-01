// Criado por José Eduardo Santana Martins
// Este arquivo serve para exibir o cabeçalho do plano de face da rede (trilha, título e atalhos conforme o papel da pessoa).

import { Component, computed, ElementRef, inject, input, signal } from '@angular/core';
import { Router, RouterLink, RouterLinkActive } from '@angular/router';

import { AcessoService } from '../../core/acesso/acesso.service';
import { ItemTrilha, TrilhaComponent } from '../../shared/componentes/trilha/trilha.component';

@Component({
  selector: 'app-cabecalho-rede',
  imports: [RouterLink, RouterLinkActive, TrilhaComponent],
  // Fecha o menu da Topologia com Esc e com clique fora dele
  host: { '(document:keydown.escape)': 'menuTopologia.set(false)', '(document:click)': 'fecharSeFora($event)' },
  // Âncora do menu da Topologia. A lista usa a classe global .menu-flutuante (só reaproveitada, sem alterar o original)
  styles: [`
    .menu-topologia-rede { position: relative; display: inline-flex; }
    .menu-topologia-rede > button.ativo { border-color: var(--spi-vermelho); color: var(--spi-vermelho); }
    .menu-topologia-rede .menu-flutuante { top: 44px; left: 0; right: auto; min-width: 240px; animation: mov-entra var(--mov-padrao) var(--ease-entra) backwards; }
    .menu-topologia-rede .menu-flutuante button { display: flex; justify-content: space-between; align-items: baseline; gap: 16px; border: 0; white-space: nowrap; }
    .menu-topologia-rede .menu-flutuante button small { color: var(--spi-apagado); font-weight: 400; }
    .menu-topologia-rede .menu-flutuante button.atual { font-weight: 700; }
    /* No celular a barra de atalhos rola na horizontal e cortaria o menu: ele passa a ficar preso à tela */
    @media (max-width: 767px) { .menu-topologia-rede .menu-flutuante { position: fixed; top: auto; left: 16px; right: 16px; } }
    @media (prefers-reduced-motion: reduce) { .menu-topologia-rede .menu-flutuante { animation: none; } }
  `],
  template: `
    <div class="cabecalho-modulo">
      <div class="cabecalho-pagina" style="margin: 0">
        <div>
          <app-trilha [itens]="itensTrilha()" />
          <h1>{{ titulo() }}</h1>
          @if (descricao()) { <small>{{ descricao() }}</small> }
        </div>
      </div>
      <nav aria-label="Atalhos da rede">
        <a class="acao-secundaria" routerLink="/rede" routerLinkActive="ativo" [routerLinkActiveOptions]="{ exact: true }">Equipamentos</a>
        <!-- Topologia: o botão abre um menu com as duas versões (a 01, árvore de caixas, e a 02, faces reais com os cabos porta a porta) -->
        <div class="menu-topologia-rede">
          <button type="button" class="acao-secundaria" [class.ativo]="naTopologia()" aria-haspopup="menu" [attr.aria-expanded]="menuTopologia()"
            (click)="menuTopologia.set(!menuTopologia())">Topologia ▾</button>
          @if (menuTopologia()) {
            <div class="menu-flutuante" role="menu" animate.leave="mov-sai">
              <button type="button" role="menuitem" [class.atual]="versaoAtual() === 1" (click)="abrirTopologia('/rede/topologia')">Versão 01 <small>árvore</small></button>
              <button type="button" role="menuitem" [class.atual]="versaoAtual() === 2" (click)="abrirTopologia('/rede/topologia/v2')">Versão 02 <small>faces e cabos</small></button>
            </div>
          }
        </div>
        <a class="acao-secundaria" routerLink="/rede/cadastros" routerLinkActive="ativo">Pontos, VLANs e modelos</a>
      </nav>
    </div>
  `,
})
export class CabecalhoRedeComponent {
  readonly titulo = input.required<string>();
  readonly descricao = input('');
  /** Passos depois de "Rede" (ex.: o equipamento e a porta), para voltar de uma porta à face do equipamento. */
  readonly trilha = input<ItemTrilha[]>([]);
  protected readonly itensTrilha = computed<ItemTrilha[]>(() => [{ rotulo: 'Rede', rota: '/rede' }, ...this.trilha()]);
  protected readonly papeis = inject(AcessoService).rede;

  private readonly roteador = inject(Router);
  private readonly elemento = inject(ElementRef<HTMLElement>);
  /** Menu do botão Topologia aberto ou fechado. */
  protected readonly menuTopologia = signal(false);

  /** Está numa das duas Topologias (o botão fica marcado como ativo). */
  protected naTopologia(): boolean {
    return this.roteador.url.split('?')[0].startsWith('/rede/topologia');
  }

  /** Qual versão está aberta (0 = nenhuma), para marcar o item no menu. */
  protected versaoAtual(): number {
    const url = this.roteador.url.split('?')[0];
    return url === '/rede/topologia/v2' ? 2 : url === '/rede/topologia' ? 1 : 0;
  }

  protected abrirTopologia(rota: string): void {
    this.menuTopologia.set(false);
    this.roteador.navigateByUrl(rota);
  }

  /** Clique em qualquer lugar fora do menu fecha o menu. */
  protected fecharSeFora(evento: Event): void {
    const ancora = this.elemento.nativeElement.querySelector('.menu-topologia-rede');
    if (this.menuTopologia() && ancora && !ancora.contains(evento.target as Node)) this.menuTopologia.set(false);
  }
}
