import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink, ActivatedRoute, Router } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { CampoEscolhaComponent, OpcaoEscolha } from '../../../shared/componentes/campo-escolha/campo-escolha.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { CategoriaItil, GravacaoCategoriaItil } from '../chamados.models';

@Component({
  selector: 'app-itil-detalhe',
  standalone: true,
  imports: [RouterLink, FormsModule, EsqueletoComponent, CampoEscolhaComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros/itil" class="link-voltar-params">← Categorias ITIL</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>{{ editandoId() ? 'Editar categoria ITIL' : 'Nova categoria ITIL' }}</h2>
          @if (editandoId()) {
            <button type="button" class="acao-perigo acao-pequena" (click)="excluir()">Excluir</button>
          }
        </div>

        @if (carregando()) {
          <app-esqueleto tipo="formulario" [linhas]="3" />
        } @else {
          <form class="grade-formulario form-detalhe-params" (ngSubmit)="salvar()" #fi="ngForm">
            <div>
              <label for="pi-nome">Nome</label>
              <input id="pi-nome" name="nome" required maxlength="150" placeholder="Ex.: Servidores" [(ngModel)]="dados.nome" />
            </div>
            <div>
              <label for="pi-pai">Dentro de</label>
              <app-campo-escolha idCampo="pi-pai" name="pai" [opcoes]="opItil()" vazio="Nenhum (categoria principal)" [excluir]="editandoId() ?? undefined" [(ngModel)]="dados.pai_id" />
            </div>
            <div class="ocupa-duas">
              <label class="linha-caixa">
                <input type="checkbox" name="ativa" [(ngModel)]="dados.ativa" /> Ativa
              </label>
            </div>
            <div class="ocupa-duas acoes-detalhe-params">
              <button type="submit" class="acao-primaria" [class.carregando]="salvando()" [disabled]="fi.invalid || salvando()">
                {{ editandoId() ? 'Salvar' : 'Criar categoria ITIL' }}
              </button>
            </div>
          </form>
        }
      </section>
    </div>
  `,
})
export class ItilDetalheComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly rota = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly dialogos = inject(DialogosService);

  protected readonly editandoId = signal<string | null>(null);
  protected readonly carregando = signal(true);
  protected readonly salvando = signal(false);

  protected dados: GravacaoCategoriaItil = { nome: '', pai_id: null, ativa: true, ordem: 0 };

  private readonly todasCategorias = signal<CategoriaItil[]>([]);
  protected readonly opItil = computed<OpcaoEscolha[]>(() => this.todasCategorias().map((i) => ({ valor: i.id, rotulo: i.caminho })));

  ngOnInit(): void {
    // Carrega todas as categorias para o campo "Dentro de"
    this.api.categoriasItil().subscribe({ next: (x) => this.todasCategorias.set(x) });

    const id = this.rota.snapshot.paramMap.get('id');
    if (id) {
      this.api.categoriasItil().subscribe({
        next: (lista) => {
          const item = lista.find((i) => i.id === id);
          if (item) {
            this.editandoId.set(id);
            this.dados = { nome: item.nome, pai_id: item.pai_id, ativa: item.ativa, ordem: item.ordem };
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
    this.salvando.set(true);
    this.api.salvarCategoriaItil(this.editandoId(), this.dados).subscribe({
      next: () => {
        this.salvando.set(false);
        this.router.navigate(['/chamados/parametros/itil']);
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
      titulo: `Excluir a categoria ITIL "${this.dados.nome}"?`,
      mensagem: 'Só é possível excluir sem subcategorias e sem chamados classificados nela (senão, desative). Não há como desfazer.',
      rotuloConfirmar: 'Excluir categoria ITIL', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirCategoriaItil(id).subscribe({
      next: () => this.router.navigate(['/chamados/parametros/itil']),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir'),
    });
  }
}
