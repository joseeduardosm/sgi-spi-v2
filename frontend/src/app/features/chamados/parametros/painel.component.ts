import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { CampoEscolhaComponent, OpcaoEscolha } from '../../../shared/componentes/campo-escolha/campo-escolha.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { ColunaPainel, ConfigPainel } from '../chamados.models';

@Component({
  selector: 'app-painel-parametros',
  standalone: true,
  imports: [RouterLink, FormsModule, EsqueletoComponent, CampoEscolhaComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros" class="link-voltar-params">← Parâmetros</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>Painel</h2>
        </div>
        <p class="dica-formulario">
          O painel é sempre com login: cada pessoa vê os chamados em que o seu setor é o setor responsável (Chamados › Painel).
          Aqui fica como ele aparece para todos. As cores do prazo (amarelo, laranja e vermelho) mudam em Geral.
        </p>

        @if (!dados()) {
          <app-esqueleto tipo="formulario" [linhas]="4" />
        } @else {
          <form class="grade-formulario form-detalhe-params" (ngSubmit)="salvar()">
            <div>
              <label for="pp-linhas">Linhas por página</label>
              <input id="pp-linhas" name="linhas" type="number" min="0" max="50" [(ngModel)]="dados()!.linhas_por_pagina" />
              <small class="ajuda">0 = automático: quantas couberem na tela.</small>
            </div>
            <div>
              <label for="pp-tamanho">Tamanho do texto</label>
              <app-campo-escolha idCampo="pp-tamanho" name="tamanho" [opcoes]="opTamanhos" [(ngModel)]="dados()!.tamanho" />
            </div>
            <div>
              <label for="pp-segundos">Segundos em cada página</label>
              <input id="pp-segundos" name="segundos" type="number" min="5" max="300" [(ngModel)]="dados()!.segundos_pagina" />
            </div>
            <fieldset class="ocupa-duas grupo-caixas">
              <legend>Colunas mostradas</legend>
              <div class="linha-caixas">
                @for (c of colunas; track c[0]) {
                  <label>
                    <input type="checkbox" [name]="'col-' + c[0]" [disabled]="c[0] === 'titulo'" [checked]="dados()!.colunas.includes(c[0])" (change)="alternarColuna(c[0])" />
                    {{ c[1] }}
                  </label>
                }
              </div>
            </fieldset>
            <div class="ocupa-duas">
              <label class="linha-caixa">
                <input type="checkbox" name="cor-linha" [(ngModel)]="dados()!.cor_linha" />
                Cor do prazo na linha inteira (desmarcado: só na coluna Prazo final)
              </label>
              <label class="linha-caixa">
                <input type="checkbox" name="voz" [(ngModel)]="dados()!.voz" />
                Anunciar por voz os chamados novos ("Novo chamado de …")
              </label>
            </div>
            <div class="ocupa-duas acoes-detalhe-params">
              <button type="submit" class="acao-primaria" [class.carregando]="salvando()" [disabled]="salvando()">Salvar</button>
            </div>
          </form>
        }
      </section>
    </div>
  `,
})
export class PainelComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly dados = signal<ConfigPainel | null>(null);
  protected readonly salvando = signal(false);

  protected readonly colunas: [ColunaPainel, string][] = [
    ['abertura', 'Abertura'], ['titulo', 'Título (sempre)'], ['usuario', 'Usuário (quem pediu)'], ['responsavel', 'Técnico responsável'],
    ['local', 'Local'], ['espera', 'Tempo de espera'], ['prazo', 'Prazo final (prazo de solução e situação)'],
  ];

  protected readonly opTamanhos: OpcaoEscolha[] = [
    { valor: 'compacto', rotulo: 'Compacto (cabem mais chamados)' },
    { valor: 'normal', rotulo: 'Normal' },
    { valor: 'grande', rotulo: 'Grande (para ler de longe)' },
  ];

  ngOnInit(): void {
    this.api.configPainel().subscribe({
      next: (x) => this.dados.set(x),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível carregar a configuração do painel'),
    });
  }

  protected alternarColuna(c: ColunaPainel): void {
    const pc = this.dados();
    if (!pc || c === 'titulo') return;
    pc.colunas = pc.colunas.includes(c) ? pc.colunas.filter((x) => x !== c) : [...pc.colunas, c];
  }

  protected salvar(): void {
    const pc = this.dados();
    if (!pc) return;
    this.salvando.set(true);
    this.api.salvarConfigPainel(pc).subscribe({
      next: (x) => {
        this.salvando.set(false);
        this.dados.set(x);
        this.dialogos.avisar('Salvo', 'Configuração do painel salva.');
      },
      error: (e) => {
        this.salvando.set(false);
        this.dialogos.mostrarErro(e, 'Não foi possível salvar');
      },
    });
  }
}
