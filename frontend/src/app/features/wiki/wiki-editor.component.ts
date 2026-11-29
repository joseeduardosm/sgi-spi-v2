// Criado por José Eduardo Santana Martins
// Editor de artigos da Wiki: layout tipo BookStack — barra de ações no topo, título em destaque,
// editor principal à esquerda e painel de metadados (livro, visibilidade, tags) à direita.

import { Component, inject, OnInit, signal, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { OpcaoUsuario } from '../../core/modelos/usuario.model';
import { UsuariosApiService } from '../usuarios/usuarios-api.service';
import { EditorRicoComponent } from '../contratacoes/editor-rico.component';
import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { SeletorUsuariosComponent } from '../../shared/componentes/seletor-usuarios/seletor-usuarios.component';
import { DialogosService } from '../../shared/servicos/dialogos.service';
import { ArtigoLeitura, AutorArtigo, GravacaoArtigo, LivroResumo } from './wiki.models';
import { WikiApiService } from './wiki-api.service';

@Component({
  selector: 'app-wiki-editor',
  imports: [FormsModule, RouterLink, EditorRicoComponent, EsqueletoComponent, SeletorUsuariosComponent],
  template: `
    @if (carregando()) {
      <div class="pagina-conteudo"><app-esqueleto [linhas]="8" /></div>
    } @else {
      <form class="wiki-editor-layout" (ngSubmit)="salvar()">

        <!-- ── Barra superior ─────────────────────────────────── -->
        <div class="wiki-editor-barra">
          <nav class="wiki-breadcrumb">
            <a routerLink="/wiki">Wiki</a>
            @if (artigo()?.livro_id) {
              <span> / </span>
              <a [routerLink]="['/wiki/livros', artigo()!.livro_id]">{{ artigo()!.livro_titulo ?? 'Livro' }}</a>
            } @else if (livroId) {
              <span> / </span>
              <a [routerLink]="['/wiki/livros', livroId]">{{ livroNome }}</a>
            }
            <span> / </span>
            <span>{{ artigo() ? 'Editar' : 'Novo artigo' }}</span>
          </nav>
          <div class="wiki-editor-barra-acoes">
            <a routerLink="/wiki" class="botao acao-terciaria">Cancelar</a>
            <button type="submit" class="botao acao-primaria" [disabled]="salvando()">
              {{ salvando() ? 'Salvando…' : (artigo() ? 'Salvar alterações' : 'Criar artigo') }}
            </button>
          </div>
        </div>

        <!-- ── Título em destaque ─────────────────────────────── -->
        <div class="wiki-editor-titulo-bloco">
          <input
            class="wiki-editor-titulo-input"
            type="text"
            [(ngModel)]="titulo"
            name="titulo"
            required
            maxlength="300"
            placeholder="Título do artigo"
            autocomplete="off"
          />
        </div>

        <!-- ── Corpo + Sidebar ───────────────────────────────── -->
        <div class="wiki-editor-corpo-grid">

          <!-- Editor principal -->
          <div class="wiki-editor-principal">
            @defer (on idle) {
              <app-editor-rico #editorRef [(html)]="corpo" [modoDocumento]="true" rotulo="Conteúdo do artigo"
                (imagemColada)="aoImagemColada($event)" />
            } @placeholder {
              <div style="height:400px;border:1px solid var(--spi-borda,#dee2e6);border-radius:.4rem;"></div>
            }
          </div>

          <!-- Sidebar de metadados -->
          <aside class="wiki-editor-sidebar">

            <div class="wiki-sidebar-secao">
              <span class="wiki-sidebar-label">Livro</span>
              <select [(ngModel)]="livroId" name="livro" class="wiki-sidebar-select" (ngModelChange)="aoMudarLivro($event)">
                <option value="">— Sem livro —</option>
                @for (l of livros(); track l.id) {
                  <option [value]="l.id">{{ l.titulo }}{{ l.setor_nome ? ' (' + l.setor_nome + ')' : '' }}</option>
                }
              </select>
            </div>

            <!-- Autores adicionais: só para artigo avulso (sem livro) -->
            @if (!livroId) {
              <div class="wiki-sidebar-secao">
                <span class="wiki-sidebar-label">Autores adicionais</span>
                <app-seletor-usuarios
                  [fonte]="buscarUsuarios"
                  [(selecionados)]="autoresSelecionados"
                  textoAjuda="Buscar por nome ou login"
                />
                <span class="wiki-sidebar-dica">O proprietário do artigo já pode editar. Adicione outros aqui.</span>
              </div>
            } @else {
              <div class="wiki-sidebar-secao">
                <span class="wiki-sidebar-label">Editores</span>
                <span class="wiki-sidebar-dica">Determinados pelo setor do livro.</span>
              </div>
            }

            <div class="wiki-sidebar-secao">
              <span class="wiki-sidebar-label">Visibilidade</span>
              <div class="wiki-sidebar-opcoes">
                <label class="wiki-sidebar-radio" [class.ativa]="visibilidade === 'publica'">
                  <input type="radio" name="vis" value="publica" [(ngModel)]="visibilidade" />
                  <span class="wiki-sidebar-radio-icone">🌐</span>
                  <span>Pública</span>
                </label>
                <label class="wiki-sidebar-radio" [class.ativa]="visibilidade === 'setor'">
                  <input type="radio" name="vis" value="setor" [(ngModel)]="visibilidade" />
                  <span class="wiki-sidebar-radio-icone">🏢</span>
                  <span>Setor</span>
                </label>
                <label class="wiki-sidebar-radio" [class.ativa]="visibilidade === 'interna'">
                  <input type="radio" name="vis" value="interna" [(ngModel)]="visibilidade" />
                  <span class="wiki-sidebar-radio-icone">🔒</span>
                  <span>Interna</span>
                </label>
              </div>
            </div>

            <div class="wiki-sidebar-secao">
              <span class="wiki-sidebar-label">Status</span>
              <select [(ngModel)]="status" name="status" class="wiki-sidebar-select">
                <option value="rascunho">Rascunho</option>
                <option value="publicado">Publicado</option>
                <option value="desatualizado">Desatualizado</option>
              </select>
            </div>

            <div class="wiki-sidebar-secao">
              <span class="wiki-sidebar-label">Revisar até</span>
              <input type="date" [(ngModel)]="revisarAte" name="revisar_ate" class="wiki-sidebar-input" />
            </div>

            <div class="wiki-sidebar-secao">
              <span class="wiki-sidebar-label">Tags</span>
              <input
                type="text"
                [(ngModel)]="tagsTexto"
                name="tags"
                class="wiki-sidebar-input"
                placeholder="vpn, impressora, senha"
              />
              <span class="wiki-sidebar-dica">Separadas por vírgula</span>
            </div>

          </aside>
        </div>

      </form>
    }
  `,
})
export class WikiEditorComponent implements OnInit {
  private readonly api = inject(WikiApiService);
  private readonly usuariosApi = inject(UsuariosApiService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly dialogos = inject(DialogosService);

  // Referência ao editor para chamar inserirImagemUrl() após upload
  protected readonly editorRef = viewChild<EditorRicoComponent>('editorRef');

  protected readonly carregando = signal(true);
  protected readonly salvando = signal(false);
  protected readonly artigo = signal<ArtigoLeitura | null>(null);
  protected readonly livros = signal<LivroResumo[]>([]);

  protected titulo = '';
  protected livroId = '';
  protected visibilidade: 'publica' | 'setor' | 'interna' = 'publica';
  protected status: 'rascunho' | 'publicado' | 'desatualizado' = 'publicado';
  protected tagsTexto = '';
  protected corpo = '';
  protected revisarAte = '';
  protected autoresSelecionados: OpcaoUsuario[] = [];

  readonly buscarUsuarios = (busca: string) => this.usuariosApi.opcoes(busca);

  protected get livroNome(): string {
    return this.livros().find(x => x.id === this.livroId)?.titulo ?? 'Livro';
  }

  protected async aoMudarLivro(novoLivroId: string): Promise<void> {
    // Avisa que autores adicionais serão descartados ao associar artigo avulso a um livro
    if (novoLivroId && this.autoresSelecionados.length > 0) {
      const ok = await this.dialogos.confirmar({
        titulo: 'Autores adicionais serão removidos',
        mensagem: 'Este artigo tem autores adicionais. Ao associá-lo a um livro, os editores passam a ser os membros do setor do livro e os autores adicionais serão removidos. Deseja continuar?',
      });
      if (!ok) {
        // Reverte a seleção
        this.livroId = '';
        return;
      }
      this.autoresSelecionados = [];
    }
  }

  ngOnInit(): void {
    const id = this.route.snapshot.paramMap.get('id');
    const livroIdParam = this.route.snapshot.paramMap.get('livro_id');

    this.api.listarLivros().subscribe({ next: (l) => this.livros.set(l) });

    if (id && id !== 'novo') {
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
          // Pré-popula o seletor de autores com os dados retornados pela API
          this.autoresSelecionados = (a.autores ?? []).map(au => ({
            id: au.id,
            login: au.login,
            nome_completo: au.nome_completo,
            cargo: au.cargo,
            ativo: au.ativo,
          }));
          this.carregando.set(false);
        },
        error: () => this.carregando.set(false),
      });
    } else {
      if (livroIdParam) this.livroId = livroIdParam;
      this.carregando.set(false);
    }
  }

  /** Upload de imagem colada ou selecionada pelo botão do editor — insere no cursor após receber a URL. */
  protected aoImagemColada(arquivo: File): void {
    this.api.uploadImagem(arquivo).subscribe({
      next: (r) => this.editorRef()?.inserirImagemUrl(r.url, arquivo.name),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível enviar a imagem'),
    });
  }

  protected salvar(): void {
    if (!this.titulo.trim()) {
      this.dialogos.avisar('Campo obrigatório', 'Preencha o título do artigo.');
      return;
    }
    if (!this.livroId) {
      this.dialogos.avisar('Campo obrigatório', 'Selecione um livro para o artigo.');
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
      autores_ids: this.autoresSelecionados.map(u => u.id),
    };

    const req = this.artigo()?.id
      ? this.api.editarArtigo(this.artigo()!.id, dados)
      : this.api.criarArtigo(dados);

    req.subscribe({
      next: (a) => this.router.navigate(['/wiki/artigos', a.id]),
      error: (e) => { this.dialogos.mostrarErro(e, 'Erro ao salvar o artigo'); this.salvando.set(false); },
    });
  }
}
