// Criado por José Eduardo Santana Martins
// Este arquivo serve para o formulário de criação de nova release (branch + registro no banco).

import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { TrilhaComponent } from '../../shared/componentes/trilha/trilha.component';
import { ReleasesApiService } from './releases-api.service';

@Component({
  selector: 'app-nova-release',
  imports: [FormsModule, RouterLink, TrilhaComponent],
  template: `
    <div class="cabecalho-pagina">
      <div>
        <app-trilha [itens]="[{ rotulo: 'Administração' }, { rotulo: 'Releases', rota: '/admin/releases' }, { rotulo: 'Nova release' }]" />
        <h1>Nova release</h1>
        <small>Cria um branch no GitHub e registra a release para acompanhamento.</small>
      </div>
    </div>

    <section class="painel-gestao">
      <div class="barra-ferramentas">
        <div><h2>Dados da release</h2></div>
      </div>

      <form class="formulario-release" (ngSubmit)="salvar()" #f="ngForm" novalidate>
        <div class="grade-formulario">

          <div>
            <label for="nr-nome">Nome da release <span class="obrigatorio">*</span></label>
            <input
              id="nr-nome"
              type="text"
              name="nome"
              [(ngModel)]="nome"
              required
              maxlength="100"
              placeholder="ex.: Vinculação chamado ↔ patrimônio"
              [disabled]="salvando()"
            />
            <p class="dica-formulario">Nome legível para identificar o que esta release entrega.</p>
          </div>

          <div>
            <label for="nr-ramo">Branch (nome do branch no GitHub) <span class="obrigatorio">*</span></label>
            <input
              id="nr-ramo"
              type="text"
              name="ramo"
              [(ngModel)]="ramo"
              required
              maxlength="100"
              placeholder="ex.: feat/chamados-patrimonio"
              [disabled]="salvando()"
            />
            <p class="dica-formulario">Use <code>feat/</code>, <code>fix/</code> ou <code>chore/</code> como prefixo. Só letras minúsculas, números e hífens.</p>
          </div>

          <div class="ocupa-duas">
            <label for="nr-desc">Descrição (opcional)</label>
            <textarea
              id="nr-desc"
              name="descricao"
              [(ngModel)]="descricao"
              rows="5"
              maxlength="1000"
              placeholder="O que esta release entrega? Qual problema resolve?"
              [disabled]="salvando()"
            ></textarea>
          </div>

        </div>

        @if (erroApi()) {
          <p class="aviso-formulario erro" role="alert">{{ erroApi() }}</p>
        }

        <footer class="acoes-formulario">
          <a routerLink=".." class="acao-secundaria" [class.disabled]="salvando()">Cancelar</a>
          <button
            type="submit"
            class="acao-primaria"
            [class.carregando]="salvando()"
            [disabled]="!f.valid || salvando()"
          >
            Criar release e branch
          </button>
        </footer>
      </form>
    </section>
  `,
})
export class NovaReleaseComponent {
  private readonly api = inject(ReleasesApiService);
  private readonly router = inject(Router);

  protected nome = '';
  protected ramo = '';
  protected descricao = '';

  protected readonly salvando = signal(false);
  protected readonly erroApi = signal<string | null>(null);

  protected salvar(): void {
    if (!this.nome.trim() || !this.ramo.trim()) return;
    this.salvando.set(true);
    this.erroApi.set(null);

    this.api.criar({ nome: this.nome.trim(), ramo: this.ramo.trim(), descricao: this.descricao.trim() || undefined })
      .subscribe({
        next: (release) => void this.router.navigate(['/admin/releases', release.id]),
        error: (err) => {
          const msg = err?.error?.detalhe ?? 'Não foi possível criar a release. Verifique o nome do branch.';
          this.erroApi.set(msg);
          this.salvando.set(false);
        },
      });
  }
}
