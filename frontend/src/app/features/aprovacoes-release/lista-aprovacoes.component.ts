// Criado por José Eduardo Santana Martins
// Este arquivo serve para listar as releases que o usuário logado precisa aprovar (as que aguardam resposta primeiro).

import { DatePipe } from '@angular/common';
import { Component, inject, OnInit, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { DialogosService } from '../../shared/servicos/dialogos.service';
import { AprovacaoRelease, ROTULOS_APROVADOR } from '../releases/releases.models';
import { AprovacoesApiService } from './aprovacoes-api.service';

@Component({
  selector: 'app-lista-aprovacoes',
  imports: [DatePipe, RouterLink],
  template: `
    <h1>Releases para aprovar</h1>
    @if (carregando()) {
      <p>Carregando…</p>
    } @else if (!aprovacoes().length) {
      <p class="aviso-bloco informativo">Nenhuma release aguarda a sua aprovação.</p>
    } @else {
      <table class="tabela-gestao">
        <thead><tr><th>Release</th><th>Prazo para testar</th><th>Sua resposta</th></tr></thead>
        <tbody>
          @for (a of aprovacoes(); track a.release_id) {
            <tr>
              <td><a [routerLink]="['/aprovacoes', a.release_id]">{{ a.nome }}</a></td>
              <td [class.texto-erro]="a.prazo_vencido && a.pode_responder">{{ a.prazo_teste | date:'dd/MM/yyyy HH:mm' }}</td>
              <td>{{ a.pode_responder ? 'Aguardando você' : rotulo(a) }}</td>
            </tr>
          }
        </tbody>
      </table>
    }
  `,
})
export class ListaAprovacoesComponent implements OnInit {
  private readonly api = inject(AprovacoesApiService);
  private readonly dialogos = inject(DialogosService);
  protected readonly aprovacoes = signal<AprovacaoRelease[]>([]);
  protected readonly carregando = signal(true);

  ngOnInit(): void {
    this.api.listar().subscribe({
      next: (lista) => {
        this.aprovacoes.set(lista);
        this.carregando.set(false);
      },
      error: (e) => {
        this.carregando.set(false);
        this.dialogos.mostrarErro(e);
      },
    });
  }

  protected rotulo(a: AprovacaoRelease): string {
    return a.minha_situacao === 'pendente' ? 'Aguardando a homologação' : ROTULOS_APROVADOR[a.minha_situacao];
  }
}
