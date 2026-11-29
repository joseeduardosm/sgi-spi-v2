import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink, ActivatedRoute, Router } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { CampoEscolhaComponent, OpcaoEscolha } from '../../../shared/componentes/campo-escolha/campo-escolha.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { GravacaoRespostaPronta, RespostaPronta, SetorResumo } from '../chamados.models';

@Component({
  selector: 'app-resposta-detalhe',
  standalone: true,
  imports: [RouterLink, FormsModule, EsqueletoComponent, CampoEscolhaComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros/respostas" class="link-voltar-params">← Respostas prontas</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>{{ editandoId() ? 'Editar resposta pronta' : 'Nova resposta pronta' }}</h2>
          @if (editandoId()) {
            <button type="button" class="acao-perigo acao-pequena" (click)="excluir()">Excluir</button>
          }
        </div>

        @if (carregando()) {
          <app-esqueleto tipo="formulario" [linhas]="4" />
        } @else {
          <form class="grade-formulario form-detalhe-params" (ngSubmit)="salvar()" #fp="ngForm">
            <div>
              <label for="prp-titulo">Título</label>
              <input id="prp-titulo" name="titulo" required minlength="2" maxlength="120" placeholder="Ex.: Reiniciar e testar" [(ngModel)]="dados.titulo" />
            </div>
            <div>
              <label for="prp-setor">Setor <small>(opcional)</small></label>
              <app-campo-escolha idCampo="prp-setor" name="setor" [opcoes]="opSetores()" vazio="Todos os que atendem" [(ngModel)]="dados.setor_id" />
            </div>
            <div class="ocupa-duas">
              <label for="prp-texto">Texto</label>
              <textarea id="prp-texto" name="texto" rows="4" required maxlength="20000" [(ngModel)]="textoSimples"></textarea>
            </div>
            <div class="ocupa-duas">
              <label class="linha-caixa">
                <input type="checkbox" name="resp-ativo" [(ngModel)]="dados.ativo" /> Ativa
              </label>
            </div>
            <div class="ocupa-duas acoes-detalhe-params">
              <button type="submit" class="acao-primaria" [class.carregando]="salvando()" [disabled]="fp.invalid || salvando()">
                {{ editandoId() ? 'Salvar' : 'Criar resposta' }}
              </button>
            </div>
          </form>
        }
      </section>
    </div>
  `,
})
export class RespostaDetalheComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly rota = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly dialogos = inject(DialogosService);

  protected readonly editandoId = signal<string | null>(null);
  protected readonly carregando = signal(true);
  protected readonly salvando = signal(false);

  protected dados: GravacaoRespostaPronta = { titulo: '', texto: '', setor_id: null, ativo: true, ordem: 0 };
  protected textoSimples = '';

  private readonly setores = signal<SetorResumo[]>([]);
  protected readonly opSetores = computed<OpcaoEscolha[]>(() => this.setores().map((s) => ({ valor: s.id, rotulo: s.caminho || s.nome })));

  ngOnInit(): void {
    // Carrega setores para o campo de escolha
    this.api.setores().subscribe({ next: (s) => this.setores.set(s) });

    const id = this.rota.snapshot.paramMap.get('id');
    if (id) {
      this.api.parametrosRespostas().subscribe({
        next: (lista) => {
          const item = lista.find((r) => r.id === id);
          if (item) {
            this.editandoId.set(id);
            this.dados = { titulo: item.titulo, texto: item.texto, setor_id: item.setor_id, ativo: item.ativo, ordem: item.ordem };
            // Converte HTML simples de volta para texto (cada </p> vira quebra de linha)
            const div = document.createElement('div');
            div.innerHTML = item.texto.replace(/<\/p>/g, '\n');
            this.textoSimples = (div.textContent ?? '').trim();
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
    // Texto simples → parágrafos HTML (o servidor saneia de novo)
    const escapar = (t: string) => t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    const html = this.textoSimples.split(/\n+/).filter((l) => l.trim()).map((l) => `<p>${escapar(l.trim())}</p>`).join('');
    this.salvando.set(true);
    this.api.salvarResposta(this.editandoId(), { ...this.dados, texto: html }).subscribe({
      next: () => {
        this.salvando.set(false);
        this.router.navigate(['/chamados/parametros/respostas']);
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
      titulo: `Excluir a resposta pronta "${this.dados.titulo}"?`,
      mensagem: 'As respostas já enviadas com ela continuam.',
      rotuloConfirmar: 'Excluir resposta', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirResposta(id).subscribe({
      next: () => this.router.navigate(['/chamados/parametros/respostas']),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir'),
    });
  }
}
