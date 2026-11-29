// Criado por José Eduardo Santana Martins
// Admin da Wiki: criação, edição e arquivamento de livros.
// Acesso restrito a quem tem CONTROLE_TOTAL no recurso wiki (ou superusuário).

import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../shared/servicos/dialogos.service';
import { GravacaoLivro, LivroResumo, SetorSimples } from './wiki.models';
import { WikiApiService } from './wiki-api.service';

// Ícones disponíveis no picker
const ICONES_DISPONIVEIS = ['📖', '📚', '🖥️', '🔧', '📋', '🗂️', '🏢', '👥', '🔗', '📊', '📝', '🌐'];

const LIVRO_VAZIO = (): GravacaoLivro => ({
  titulo: '', descricao: null, setor_id: null, visibilidade_padrao: 'publica', icone: '📖', ordem: 0,
});

@Component({
  selector: 'app-wiki-admin',
  imports: [FormsModule, RouterLink, EsqueletoComponent],
  template: `
    <div class="pagina-conteudo">
      <div class="pagina-cabecalho">
        <div>
          <nav class="wiki-breadcrumb">
            <a routerLink="/wiki">Wiki</a>
            <span> / </span>
            <span>Gerenciar livros</span>
          </nav>
          <h1 class="pagina-titulo">Gerenciar livros</h1>
        </div>
        <button type="button" class="botao acao-primaria" (click)="abrirFormulario(null)">+ Novo livro</button>
      </div>

      @if (carregando()) {
        <app-esqueleto [linhas]="6" />
      } @else if (livros().length === 0) {
        <p class="texto-vazio">Nenhum livro criado ainda.</p>
      } @else {
        <table class="tabela-dados">
          <thead>
            <tr>
              <th>Ícone</th>
              <th>Título</th>
              <th>Setor</th>
              <th>Visibilidade</th>
              <th>Artigos</th>
              <th>Ordem</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            @for (livro of livros(); track livro.id) {
              <tr>
                <td style="font-size:1.3rem;text-align:center;">{{ livro.icone }}</td>
                <td>{{ livro.titulo }}</td>
                <td>{{ livro.setor_nome ?? '—' }}</td>
                <td>
                  <span class="wiki-vis-badge wiki-vis-{{ livro.visibilidade_padrao }}">
                    {{ livro.visibilidade_padrao === 'publica' ? 'Pública' : livro.visibilidade_padrao === 'setor' ? 'Setor' : 'Interna' }}
                  </span>
                </td>
                <td>{{ livro.total_artigos }}</td>
                <td>{{ livro.ordem }}</td>
                <td class="acoes-coluna">
                  <button type="button" class="botao acao-terciaria" (click)="abrirFormulario(livro)">Editar</button>
                  <button type="button" class="botao acao-perigo-terciaria" (click)="confirmarArquivar(livro)">Arquivar</button>
                </td>
              </tr>
            }
          </tbody>
        </table>
      }

      <!-- Formulário em modal inline -->
      @if (formularioAberto()) {
        <div class="modal-fundo" (click)="fecharFormulario()"></div>
        <div class="modal-caixa">
          <h2 class="modal-titulo">{{ editandoId() ? 'Editar livro' : 'Novo livro' }}</h2>
          <form class="formulario" (ngSubmit)="salvarLivro()">

            <div class="campo-formulario">
              <label>Ícone</label>
              <div class="wiki-icone-picker">
                @for (ic of icones; track ic) {
                  <button type="button"
                          class="wiki-icone-opcao"
                          [class.selecionado]="form.icone === ic"
                          (click)="form.icone = ic">
                    {{ ic }}
                  </button>
                }
              </div>
            </div>

            <div class="campo-formulario">
              <label for="livro-titulo">Título *</label>
              <input id="livro-titulo" type="text" [(ngModel)]="form.titulo" name="titulo" required maxlength="200" />
            </div>

            <div class="campo-formulario">
              <label for="livro-desc">Descrição</label>
              <textarea id="livro-desc" [(ngModel)]="form.descricao" name="descricao" rows="2"></textarea>
            </div>

            <div class="linha-formulario">
              <div class="campo-formulario">
                <label for="livro-setor">Setor</label>
                <select id="livro-setor" [(ngModel)]="form.setor_id" name="setor_id">
                  <option [ngValue]="null">— Nenhum (livro transversal) —</option>
                  @for (s of setores(); track s.id) {
                    <option [ngValue]="s.id">{{ s.nome }}</option>
                  }
                </select>
              </div>
              <div class="campo-formulario">
                <label for="livro-vis">Visibilidade padrão</label>
                <select id="livro-vis" [(ngModel)]="form.visibilidade_padrao" name="visibilidade_padrao">
                  <option value="publica">Pública</option>
                  <option value="setor">Restrita ao setor</option>
                  <option value="interna">Interna</option>
                </select>
              </div>
              <div class="campo-formulario">
                <label for="livro-ordem">Ordem</label>
                <input id="livro-ordem" type="number" [(ngModel)]="form.ordem" name="ordem" min="0" style="width:80px" />
              </div>
            </div>

            <div class="acoes-formulario">
              <button type="submit" class="botao acao-primaria" [disabled]="salvando()">
                {{ salvando() ? 'Salvando…' : 'Salvar' }}
              </button>
              <button type="button" class="botao acao-terciaria" (click)="fecharFormulario()">Cancelar</button>
            </div>
          </form>
        </div>
      }
    </div>
  `,
})
export class WikiAdminComponent implements OnInit {
  private readonly api = inject(WikiApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly icones = ICONES_DISPONIVEIS;
  protected readonly carregando = signal(true);
  protected readonly salvando = signal(false);
  protected readonly livros = signal<LivroResumo[]>([]);
  protected readonly setores = signal<{ id: number; nome: string }[]>([]);
  protected readonly formularioAberto = signal(false);
  protected readonly editandoId = signal<string | null>(null);
  protected form: GravacaoLivro = LIVRO_VAZIO();

  ngOnInit(): void {
    this.carregarLivros();
    this.api.setoresAtivos().subscribe({ next: (s) => this.setores.set(s) });
  }

  private carregarLivros(): void {
    this.api.listarLivros().subscribe({
      next: (l) => { this.livros.set(l); this.carregando.set(false); },
      error: () => this.carregando.set(false),
    });
  }

  protected abrirFormulario(livro: LivroResumo | null): void {
    if (livro) {
      this.editandoId.set(livro.id);
      this.form = {
        titulo: livro.titulo,
        descricao: livro.descricao,
        setor_id: livro.setor_id,
        visibilidade_padrao: livro.visibilidade_padrao,
        icone: livro.icone,
        ordem: livro.ordem,
      };
    } else {
      this.editandoId.set(null);
      this.form = LIVRO_VAZIO();
    }
    this.formularioAberto.set(true);
  }

  protected fecharFormulario(): void { this.formularioAberto.set(false); }

  protected salvarLivro(): void {
    if (!this.form.titulo.trim()) return;
    this.salvando.set(true);
    const id = this.editandoId();
    const req = id ? this.api.editarLivro(id, this.form) : this.api.criarLivro(this.form);
    req.subscribe({
      next: () => { this.fecharFormulario(); this.salvando.set(false); this.carregarLivros(); },
      error: (e) => { this.dialogos.mostrarErro(e, 'Erro ao salvar o livro'); this.salvando.set(false); },
    });
  }

  protected async confirmarArquivar(livro: LivroResumo): Promise<void> {
    const ok = await this.dialogos.confirmar({
      titulo: 'Arquivar livro',
      mensagem: `Deseja arquivar "${livro.titulo}"? Os artigos não serão excluídos, mas o livro deixará de aparecer.`,
    });
    if (!ok) return;
    this.api.arquivarLivro(livro.id).subscribe({
      next: () => this.carregarLivros(),
      error: (e) => this.dialogos.mostrarErro(e, 'Erro ao arquivar o livro'),
    });
  }
}
