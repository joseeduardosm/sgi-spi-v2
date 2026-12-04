// Criado por José Eduardo Santana Martins
// Este arquivo serve para listar todas as releases da esteira CI/CD e permitir criar uma nova.

import { DatePipe } from '@angular/common';
import { Component, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { TrilhaComponent } from '../../shared/componentes/trilha/trilha.component';
import { COR_ESTADO, Release, ROTULOS_ESTADO } from './releases.models';
import { ReleasesApiService } from './releases-api.service';

@Component({
  selector: 'app-lista-releases',
  imports: [RouterLink, DatePipe, EsqueletoComponent, TrilhaComponent],
  template: `
    <div class="cabecalho-pagina">
      <div>
        <app-trilha [itens]="[{ rotulo: 'Administração' }, { rotulo: 'Releases' }]" />
        <h1>Releases</h1>
        <small>Gerencie a esteira de desenvolvimento: crie branches, envie para homologação e faça deploy em produção — tudo pelo browser.</small>
      </div>
      <a routerLink="nova" class="acao-primaria">+ Nova release</a>
    </div>

    @if (carregando()) {
      <app-esqueleto [linhas]="6" />
    } @else if (erro()) {
      <p class="aviso-bloco erro" role="alert">{{ erro() }}</p>
    } @else {
      <section class="painel-gestao">
        <div class="barra-ferramentas">
          <div>
            <h2>Todas as releases</h2>
            <p>Cada release corresponde a um branch no GitHub. O fluxo é: desenvolvimento → homologação → aprovação → produção.</p>
          </div>
        </div>

        @if (!releases().length) {
          <div class="corpo-release">
            <p class="aviso-formulario vazio-release">Nenhuma release cadastrada ainda. <a routerLink="nova">Crie a primeira</a>.</p>
          </div>
        } @else {
          <div class="tabela-gestao-envoltorio">
          <table class="tabela-gestao tabela-releases">
            <thead>
              <tr>
                <th>Nome</th>
                <th>Branch</th>
                <th>Estado</th>
                <th>Criada por</th>
                <th>Criada em</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              @for (r of releases(); track r.id) {
                <tr>
                  <td><strong>{{ r.nome }}</strong></td>
                  <td><code class="codigo-inline">{{ r.ramo }}</code></td>
                  <td>
                    <span class="chip-estado" [attr.data-estado]="corEstado(r)">
                      {{ rotuloEstado(r) }}
                    </span>
                  </td>
                  <td>{{ r.criador?.nome ?? '—' }}</td>
                  <td>{{ r.criado_em | date:'dd/MM/yyyy HH:mm' }}</td>
                  <td class="coluna-acoes">
                    <a [routerLink]="r.id" class="acao-secundaria acao-pequena">Ver detalhes</a>
                  </td>
                </tr>
              }
            </tbody>
          </table>
          </div>
        }
      </section>
    }
  `,
})
export class ListaReleasesComponent implements OnInit {
  private readonly api = inject(ReleasesApiService);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly releases = signal<Release[]>([]);
  protected readonly carregando = signal(true);
  protected readonly erro = signal<string | null>(null);

  ngOnInit(): void {
    this.api.listar()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (lista) => {
          this.releases.set(lista);
          this.carregando.set(false);
        },
        error: () => {
          this.erro.set('Não foi possível carregar as releases.');
          this.carregando.set(false);
        },
      });
  }

  protected rotuloEstado(r: Release): string {
    return ROTULOS_ESTADO[r.estado] ?? r.estado;
  }

  protected corEstado(r: Release): string {
    return COR_ESTADO[r.estado] ?? '';
  }
}
