import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink, ActivatedRoute, Router } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { CampoEscolhaComponent, OpcaoEscolha } from '../../../shared/componentes/campo-escolha/campo-escolha.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { EditorRicoComponent } from '../../contratacoes/editor-rico.component';
import { ChamadosApiService } from '../chamados-api.service';
import { GravacaoRecorrente, Recorrente, Servico } from '../chamados.models';

/** ISO (UTC) → valor do campo datetime-local, no horário de São Paulo. */
function paraCampoLocal(iso: string): string {
  const partes = new Intl.DateTimeFormat('sv-SE', { timeZone: 'America/Sao_Paulo', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
    .format(new Date(iso));
  return partes.replace(' ', 'T');
}

/** Valor do campo datetime-local (horário de São Paulo, sem horário de verão desde 2019) → ISO com o fuso. */
function deCampoLocal(valor: string): string {
  return `${valor}:00-03:00`;
}

function recorrenteVazio(): GravacaoRecorrente {
  return { nome: '', servico_id: '', titulo: '', descricao: '', periodicidade_quantidade: 1, periodicidade_unidade: 'dia', antecedencia_min: 0, so_dias_uteis: true,
    proxima_em: '', fim_em: null, ativo: true, necessita_patrimonio: false, solicitante_id: null };
}

@Component({
  selector: 'app-recorrente-detalhe',
  standalone: true,
  imports: [RouterLink, FormsModule, EsqueletoComponent, CampoEscolhaComponent, EditorRicoComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros/recorrentes" class="link-voltar-params">← Recorrentes</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>{{ editandoId() ? 'Editar recorrente' : 'Novo recorrente' }}</h2>
          @if (editandoId()) {
            <button type="button" class="acao-perigo acao-pequena" (click)="excluir()">Excluir</button>
          }
        </div>

        @if (carregando()) {
          <app-esqueleto tipo="formulario" [linhas]="6" />
        } @else {
          <form class="grade-formulario form-detalhe-params" (ngSubmit)="salvar()" #fr="ngForm">
            <div>
              <label for="pr-nome">Nome interno do recorrente</label>
              <input id="pr-nome" name="nome" required maxlength="200" placeholder="Ex.: Validar os backups" [(ngModel)]="rec.nome" />
            </div>
            <div>
              <label for="pr-cat">Serviço</label>
              <app-campo-escolha idCampo="pr-cat" name="cat" required [opcoes]="opServicos()" [(ngModel)]="rec.servico_id" />
            </div>
            <div class="ocupa-duas">
              <label for="pr-titulo">Título do chamado</label>
              <input id="pr-titulo" name="titulo" required minlength="3" maxlength="250" [(ngModel)]="rec.titulo" />
            </div>
            <div class="ocupa-duas">
              <label>Descrição <small>(opcional)</small></label>
              @defer (on idle) {
                <app-editor-rico [(html)]="rec.descricao" rotulo="Descrição do chamado recorrente" [colarFormatado]="true" />
              } @placeholder {
                <textarea name="desc" rows="3" [(ngModel)]="rec.descricao"></textarea>
              }
            </div>
            <div>
              <label for="pr-qtd">A cada</label>
              <input id="pr-qtd" name="qtd" type="number" min="1" required [(ngModel)]="rec.periodicidade_quantidade" />
            </div>
            <div>
              <label for="pr-uni">Período</label>
              <app-campo-escolha idCampo="pr-uni" name="uni" [opcoes]="opPeriodicidade" [(ngModel)]="rec.periodicidade_unidade" />
            </div>
            <div>
              <label for="pr-prox">Próxima ocorrência</label>
              <input id="pr-prox" name="prox" type="datetime-local" required [(ngModel)]="proximaLocal" />
            </div>
            <div>
              <label for="pr-ant">Abrir antes (minutos)</label>
              <input id="pr-ant" name="ant" type="number" min="0" max="10080" [(ngModel)]="rec.antecedencia_min" />
            </div>
            <div>
              <label for="pr-fim">Termina em <small>(opcional)</small></label>
              <input id="pr-fim" name="fim" type="datetime-local" [(ngModel)]="fimLocal" />
            </div>
            <div class="ocupa-duas">
              <label class="linha-caixa">
                <input type="checkbox" name="uteis" [(ngModel)]="rec.so_dias_uteis" /> Só em dia útil (fim de semana e feriado do RH passam para o próximo dia útil)
              </label>
              <label class="linha-caixa">
                <input type="checkbox" name="rec-ativo" [(ngModel)]="rec.ativo" /> Ativo
              </label>
              <label class="linha-caixa">
                <input type="checkbox" name="necessita-patrimonio" [(ngModel)]="rec.necessita_patrimonio" /> Exige validação de localização pelo Patrimônio
              </label>
            </div>
            <div class="ocupa-duas acoes-detalhe-params">
              <button type="submit" class="acao-primaria" [class.carregando]="salvando()" [disabled]="fr.invalid || salvando()">
                {{ editandoId() ? 'Salvar' : 'Criar recorrente' }}
              </button>
            </div>
          </form>
        }
      </section>
    </div>
  `,
})
export class RecorrenteDetalheComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly rota = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly dialogos = inject(DialogosService);

  protected readonly editandoId = signal<string | null>(null);
  protected readonly carregando = signal(true);
  protected readonly salvando = signal(false);

  protected rec: GravacaoRecorrente = recorrenteVazio();
  protected proximaLocal = '';
  protected fimLocal = '';

  private readonly servicos = signal<Servico[]>([]);
  protected readonly opServicos = computed<OpcaoEscolha[]>(() => this.servicos().filter((s) => s.ativa).map((s) => ({ valor: s.id, rotulo: s.caminho })));

  protected readonly opPeriodicidade: OpcaoEscolha[] = [
    { valor: 'dia', rotulo: 'Dia(s)' },
    { valor: 'semana', rotulo: 'Semana(s)' },
    { valor: 'mes', rotulo: 'Mês(es)' },
  ];

  ngOnInit(): void {
    this.api.servicos().subscribe({ next: (s) => this.servicos.set(s) });

    const id = this.rota.snapshot.paramMap.get('id');
    if (id) {
      this.api.recorrentes().subscribe({
        next: (lista) => {
          const item = lista.find((r) => r.id === id);
          if (item) {
            this.editandoId.set(id);
            this.rec = {
              nome: item.nome, servico_id: item.servico_id, titulo: item.titulo, descricao: item.descricao,
              periodicidade_quantidade: item.periodicidade_quantidade, periodicidade_unidade: item.periodicidade_unidade,
              antecedencia_min: item.antecedencia_min, so_dias_uteis: item.so_dias_uteis,
              proxima_em: item.proxima_em, fim_em: item.fim_em, ativo: item.ativo,
              necessita_patrimonio: item.necessita_patrimonio ?? false, solicitante_id: item.solicitante_id,
            };
            this.proximaLocal = paraCampoLocal(item.proxima_em);
            this.fimLocal = item.fim_em ? paraCampoLocal(item.fim_em) : '';
          }
          this.carregando.set(false);
        },
        error: () => this.carregando.set(false),
      });
    } else {
      this.carregando.set(false);
    }
  }

  protected salvar(): void {
    const dados: GravacaoRecorrente = { ...this.rec, proxima_em: deCampoLocal(this.proximaLocal), fim_em: this.fimLocal ? deCampoLocal(this.fimLocal) : null };
    this.salvando.set(true);
    this.api.salvarRecorrente(this.editandoId(), dados).subscribe({
      next: () => {
        this.salvando.set(false);
        this.router.navigate(['/chamados/parametros/recorrentes']);
      },
      error: (e) => {
        this.salvando.set(false);
        this.dialogos.mostrarErro(e, 'Não foi possível salvar');
      },
    });
  }

  protected async excluir(): Promise<void> {
    const id = this.editandoId();
    if (!id) return;
    const ok = await this.dialogos.confirmar({
      titulo: `Excluir o recorrente "${this.rec.nome}"?`,
      mensagem: 'Os chamados que ele já abriu continuam.',
      rotuloConfirmar: 'Excluir recorrente', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirRecorrente(id).subscribe({
      next: () => this.router.navigate(['/chamados/parametros/recorrentes']),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir'),
    });
  }
}
