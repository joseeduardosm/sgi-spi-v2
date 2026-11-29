// Criado por José Eduardo Santana Martins
// Editor de artigos da Wiki: cria ou edita um artigo com editor rico, tags, visibilidade e seleção de livro.

import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { EditorRicoComponent } from '../contratacoes/editor-rico.component';
import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../shared/servicos/dialogos.service';
import { ArtigoLeitura, GravacaoArtigo, LivroResumo } from './wiki.models';
import { WikiApiService } from './wiki-api.service';

@Component({
  selector: 'app-wiki-editor',
  imports: [FormsModule, RouterLink, EditorRicoComponent, EsqueletoComponent],
  template: `
    <div class="pagina-conteudo">
      <div class="pagina-cabecalho">
        <div>
          <nav class="wiki-breadcrumb">
            <a routerLink="/wiki">Wiki</a>
            <span> / </span>
            <span>{{ artigo() ? 'Editar artigo' : 'Novo artigo' }}</span>
          </nav>
          <h1 class="pagina-titulo">{{ artigo() ? 'Editar artigo' : 'Novo artigo' }}</h1>
        </div>
      </div>

      @if (carregando()) {
        <app-esqueleto [linhas]="6" />
      } @else {
        <form class="formulario" (ngSubmit)="salvar()">
          <div class="campo-formulario">
            <label for="titulo">Título *</label>
            <input id="titulo" type="text" [(ngModel)]="titulo" name="titulo" required maxlength="300" placeholder="Título do artigo" />
          </div>

          <div class="campo-formulario">
            <label for="livro">Livro</label>
            <select id="livro" [(ngModel)]="livroId" name="livro">
              <option value="">— Sem livro —</option>
              @for (l of livros(); track l.id) {
                <option [value]="l.id">{{ l.titulo }}{{ l.setor_nome ? ' (' + l.setor_nome + ')' : '' }}</option>
              }
            </select>
          </div>

          <div class="linha-formulario">
            <div class="campo-formulario">
              <label for="visibilidade">Visibilidade</label>
              <select id="visibilidade" [(ngModel)]="visibilidade" name="visibilidade">
                <option value="publica">Pública</option>
                <option value="setor">Restrita ao setor</option>
                <option value="interna">Interna (só analistas)</option>
              </select>
            </div>

            <div class="campo-formulario">
              <label for="status">Status</label>
              <select id="status" [(ngModel)]="status" name="status">
                <option value="rascunho">Rascunho</option>
                <option value="publicado">Publicado</option>
                <option value="desatualizado">Desatualizado</option>
              </select>
            </div>

            <div class="campo-formulario">
              <label for="revisar_ate">Revisar até</label>
              <input id="revisar_ate" type="date" [(ngModel)]="revisarAte" name="revisar_ate" />
            </div>
          </div>

          <div class="campo-formulario">
            <label for="tags">Tags (separadas por vírgula)</label>
            <input id="tags" type="text" [(ngModel)]="tagsTexto" name="tags" placeholder="vpn, impressora, senha" />
          </div>

          <div class="campo-formulario">
            <label>Conteúdo *</label>
            @defer (on idle) {
              <app-editor-rico [(html)]="corpo" [modoDocumento]="true" rotulo="Corpo do artigo" />
            } @placeholder {
              <div class="esqueleto-editor" style="height:280px;"></div>
            }
          </div>

          <div class="acoes-formulario">
            <button type="submit" class="botao acao-primaria" [disabled]="salvando()">
              {{ salvando() ? 'Salvando…' : 'Salvar artigo' }}
            </button>
            <a routerLink="/wiki" class="botao acao-terciaria">Cancelar</a>
          </div>
        </form>
      }
    </div>
  `,
})
export class WikiEditorComponent implements OnInit {
  private readonly api = inject(WikiApiService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly dialogos = inject(DialogosService);

  protected readonly carregando = signal(true);
  protected readonly salvando = signal(false);
  protected readonly artigo = signal<ArtigoLeitura | null>(null);
  protected readonly livros = signal<LivroResumo[]>([]);

  protected titulo = '';
  protected livroId = '';
  protected visibilidade: 'publica' | 'setor' | 'interna' = 'setor';
  protected status: 'rascunho' | 'publicado' | 'desatualizado' = 'publicado';
  protected tagsTexto = '';
  protected corpo = '';
  protected revisarAte = '';

  ngOnInit(): void {
    const id = this.route.snapshot.paramMap.get('id');
    const livroIdParam = this.route.snapshot.paramMap.get('livro_id');

    // Carrega livros para o seletor
    this.api.listarLivros().subscribe({
      next: (l) => this.livros.set(l),
    });

    if (id && id !== 'novo') {
      // Modo edição
      this.api.artigoDetalhe(id).subscribe({
        next: (a) => {
          this.artigo.set(a);
          this.titulo = a.titulo;
          this.livroId = a.livro_id ?? '';
          this.visibilidade = a.visibilidade;
          this.status = a.status;
          this.tagsTexto = a.tags.join(', ');
          this.corpo = a.corpo;
          this.revisarAte = a.revisar_ate ?? '';
          this.carregando.set(false);
        },
        error: () => this.carregando.set(false),
      });
    } else {
      // Modo criação — pode ter livro_id na rota
      if (livroIdParam) this.livroId = livroIdParam;
      this.carregando.set(false);
    }
  }

  protected salvar(): void {
    if (!this.titulo.trim() || !this.corpo.trim()) {
      this.dialogos.mostrarErro(new Error('Preencha o título e o conteúdo do artigo.'), 'Campo obrigatório');
      return;
    }
    this.salvando.set(true);

    const dados: GravacaoArtigo = {
      livro_id: this.livroId || null,
      titulo: this.titulo.trim(),
      corpo: this.corpo,
      visibilidade: this.visibilidade,
      status: this.status,
      tags: this.tagsTexto.split(',').map(t => t.trim()).filter(Boolean),
      proprietario_id: null,
      revisar_ate: this.revisarAte || null,
      chamado_origem_numero: null,
    };

    const id = this.artigo()?.id;
    const req = id ? this.api.editarArtigo(id, dados) : this.api.criarArtigo(dados);

    req.subscribe({
      next: (a) => this.router.navigate(['/wiki/artigo', a.id]),
      error: (e) => { this.dialogos.mostrarErro(e, 'Erro ao salvar o artigo'); this.salvando.set(false); },
    });
  }
}
