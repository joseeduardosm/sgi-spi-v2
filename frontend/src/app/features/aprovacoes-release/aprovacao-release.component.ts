// Criado por José Eduardo Santana Martins
// Este arquivo serve para a tela em que o aprovador vê o que testar e o prazo, e responde "Aprovado" ou "Reprovar" (com justificativa).

import { DatePipe } from '@angular/common';
import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';

import { DialogosService } from '../../shared/servicos/dialogos.service';
import { AprovacaoRelease, ROTULOS_APROVADOR, SituacaoAprovador } from '../releases/releases.models';
import { AprovacoesApiService } from './aprovacoes-api.service';

@Component({
  selector: 'app-aprovacao-release',
  imports: [DatePipe, FormsModule, RouterLink],
  template: `
    <p><a routerLink="/aprovacoes">← Minhas aprovações</a></p>
    @if (erro()) {
      <p class="aviso-bloco erro" role="alert">{{ erro() }}</p>
    } @else if (aprovacao(); as a) {
      <h1>{{ a.nome }}</h1>
      @if (a.descricao) { <p>{{ a.descricao }}</p> }
      <p>
        Teste na homologação: <a [href]="a.link_homologacao" target="_blank" rel="noopener">{{ a.link_homologacao }}</a><br />
        Prazo para testar: <strong [class.texto-erro]="a.prazo_vencido">{{ a.prazo_teste | date:'dd/MM/yyyy HH:mm' }}{{ a.prazo_vencido ? ' (vencido)' : '' }}</strong>
        · rodada {{ a.rodada }}
      </p>

      <section class="painel-gestao">
        <div class="barra-ferramentas"><div><h2>O que validar</h2></div></div>
        <div class="corpo conteudo-rico" [innerHTML]="a.instrucoes_teste"></div>
      </section>

      <section class="painel-gestao">
        <div class="barra-ferramentas"><div><h2>Sua resposta</h2></div></div>
        <div class="corpo">
          @if (a.pode_responder) {
            <p>A release só segue para a produção quando todos os aprovadores aprovarem. Se reprovar, explique o motivo: ela volta ao desenvolvimento.</p>
            @if (reprovando()) {
              <label for="justificativa-reprovacao">Por que está reprovando? *</label>
              <textarea id="justificativa-reprovacao" class="campo-texto" rows="4" maxlength="2000" [(ngModel)]="justificativa"></textarea>
              <div class="grupo-botoes-decisao">
                <button type="button" class="acao-secundaria" (click)="reprovando.set(false)">Cancelar</button>
                <button type="button" class="acao-perigo" [disabled]="enviando() || justificativa.trim().length < 5" (click)="reprovar()">Reprovar</button>
              </div>
            } @else {
              <div class="grupo-botoes-decisao">
                <button type="button" class="acao-perigo" [disabled]="enviando()" (click)="reprovando.set(true)">Reprovar</button>
                <button type="button" class="acao-positiva" [disabled]="enviando()" (click)="aprovar()">Aprovado</button>
              </div>
            }
          } @else if (a.minha_situacao === 'pendente') {
            <p class="aviso-bloco informativo">A homologação ainda está sendo atualizada. Você recebe um e-mail quando puder testar.</p>
          } @else {
            <p><strong>{{ rotulo(a.minha_situacao) }}</strong>@if (a.minha_justificativa) { — {{ a.minha_justificativa }} }</p>
          }
        </div>
      </section>

      <section class="painel-gestao">
        <div class="barra-ferramentas"><div><h2>Aprovadores desta rodada</h2></div></div>
        <ul class="corpo">
          @for (p of a.aprovadores; track $index) {
            <li>{{ p.nome }}: {{ rotulo(p.situacao) }}</li>
          }
        </ul>
      </section>
    } @else {
      <p>Carregando…</p>
    }
  `,
})
export class AprovacaoReleaseComponent implements OnInit {
  private readonly api = inject(AprovacoesApiService);
  private readonly rota = inject(ActivatedRoute);
  private readonly dialogos = inject(DialogosService);
  protected readonly aprovacao = signal<AprovacaoRelease | null>(null);
  protected readonly erro = signal<string | null>(null);
  protected readonly reprovando = signal(false);
  protected readonly enviando = signal(false);
  protected justificativa = '';
  private id = '';

  ngOnInit(): void {
    this.id = this.rota.snapshot.paramMap.get('id') ?? '';
    this.api.obter(this.id).subscribe({
      next: (a) => this.aprovacao.set(a),
      error: () => this.erro.set('Aprovação não encontrada: esta release não está com você na rodada atual.'),
    });
  }

  protected async aprovar(): Promise<void> {
    const ok = await this.dialogos.confirmar({
      titulo: 'Aprovar a release?',
      mensagem: 'Confirma que testou na homologação e que a release pode seguir para a produção?',
      rotuloConfirmar: 'Aprovado',
      simNao: true,
    });
    if (ok) this.responder(this.api.aprovar(this.id));
  }

  protected reprovar(): void {
    this.responder(this.api.reprovar(this.id, this.justificativa.trim()));
  }

  private responder(pedido: ReturnType<AprovacoesApiService['aprovar']>): void {
    this.enviando.set(true);
    pedido.subscribe({
      next: (a) => {
        this.aprovacao.set(a);
        this.reprovando.set(false);
        this.enviando.set(false);
      },
      error: (e) => {
        this.enviando.set(false);
        this.dialogos.mostrarErro(e);
      },
    });
  }

  protected rotulo(situacao: SituacaoAprovador): string {
    return ROTULOS_APROVADOR[situacao] ?? situacao;
  }
}
