import { Component, inject, OnInit, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { dataHora, SaudeChamados } from '../chamados.models';

@Component({
  selector: 'app-saude-parametros',
  standalone: true,
  imports: [RouterLink, EsqueletoComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros" class="link-voltar-params">← Parâmetros</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>Saúde</h2>
          <button type="button" class="acao-secundaria acao-pequena" (click)="carregar()">Atualizar</button>
        </div>

        @if (!dados()) {
          <app-esqueleto tipo="tabela" [linhas]="3" [colunas]="5" />
        } @else {
          <!-- Problemas detectados -->
          @if (dados()!.problemas.length) {
            @for (p of dados()!.problemas; track p) {
              <p class="aviso-formulario erro">{{ p }}</p>
            }
          } @else {
            <p class="aviso-formulario">Tudo funcionando: as tarefas automáticas estão rodando e os e-mails estão saindo.</p>
          }

          <!-- Tabela de tarefas e e-mails -->
          <div class="tabela-gestao-envoltorio">
            <table class="tabela-gestao">
              <thead>
                <tr>
                  <th>Tarefa automática</th>
                  <th>Última rodada</th>
                  <th>Situação</th>
                  <th>Última com sucesso</th>
                  <th>Resultado</th>
                </tr>
              </thead>
              <tbody>
                @for (t of dados()!.tarefas; track t.tarefa) {
                  <tr>
                    <td><strong>{{ t.tarefa === 'minuto' ? 'Prazos e recorrentes (a cada minuto)' : 'Vigia (a cada 5 minutos)' }}</strong></td>
                    <td>{{ t.ultima_em ? dataHora(t.ultima_em) : 'Nunca rodou' }}</td>
                    <td>
                      <span class="selo-status" [attr.data-chamado]="t.ultimo_estado === 'ok' ? 'sucesso' : t.ultimo_estado === 'erro' ? 'perigo' : 'neutro'">
                        {{ t.ultimo_estado === 'ok' ? 'Funcionando' : t.ultimo_estado === 'erro' ? 'Falhou' : t.ultimo_estado === 'rodando' ? 'Rodando' : 'Sem registro' }}
                      </span>
                    </td>
                    <td>{{ t.ultima_ok_em ? dataHora(t.ultima_ok_em) : '—' }}</td>
                    <td><small>{{ t.ultimo_erro || t.ultimo_resumo }}</small></td>
                  </tr>
                }
                <tr>
                  <td><strong>E-mails</strong></td>
                  <td>{{ dados()!.email_mais_antigo ? 'Mais antigo na fila: ' + dataHora(dados()!.email_mais_antigo!) : 'Fila vazia' }}</td>
                  <td>
                    <span class="selo-status" [attr.data-chamado]="dados()!.email_parados || dados()!.email_falhas_24h ? 'perigo' : 'sucesso'">
                      {{ dados()!.email_parados || dados()!.email_falhas_24h ? 'Com problema' : 'Funcionando' }}
                    </span>
                  </td>
                  <td>{{ dados()!.email_parados }} parado(s) · {{ dados()!.email_falhas_24h }} falha(s) em 24h</td>
                  <td><small>{{ dados()!.ultimo_erro_email }}</small></td>
                </tr>
              </tbody>
            </table>
          </div>
        }
      </section>
    </div>
  `,
})
export class SaudeComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly dados = signal<SaudeChamados | null>(null);
  protected readonly dataHora = dataHora;

  ngOnInit(): void {
    this.carregar();
  }

  protected carregar(): void {
    this.dados.set(null);
    this.api.saude().subscribe({
      next: (x) => this.dados.set(x),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível ler a saúde do módulo'),
    });
  }
}
