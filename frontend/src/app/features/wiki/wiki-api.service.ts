// Criado por José Eduardo Santana Martins
// Serviço Angular para chamar a API do módulo Wiki (/api/wiki)

import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { ambiente } from '../../../environments/ambiente';
import {
  ArtigoLeitura,
  ArtigoResumo,
  GravacaoArtigo,
  GravacaoLivro,
  LivroLeitura,
  LivroResumo,
  PainelWiki,
  RevisaoLeitura,
  SetorSimples,
} from './wiki.models';

@Injectable({ providedIn: 'root' })
export class WikiApiService {
  private readonly http = inject(HttpClient);
  private readonly base = `${ambiente.urlApi}/wiki`;

  // ── Dashboard ─────────────────────────────────────────────────────────────

  painel(): Observable<PainelWiki> {
    return this.http.get<PainelWiki>(`${this.base}/painel`);
  }

  listarArtigos(livroId?: string, q?: string, limite = 50): Observable<ArtigoResumo[]> {
    let params = new HttpParams().set('limite', limite.toString());
    if (livroId) params = params.set('livro_id', livroId);
    if (q?.trim()) params = params.set('q', q.trim());
    return this.http.get<ArtigoResumo[]>(`${this.base}/artigos`, { params });
  }

  artigosRecentes(limite = 8): Observable<ArtigoResumo[]> {
    return this.http.get<ArtigoResumo[]>(`${this.base}/artigos/recentes`, {
      params: new HttpParams().set('limite', limite),
    });
  }

  // ── Busca ─────────────────────────────────────────────────────────────────

  /** Busca full-text nos artigos visíveis ao usuário. Retorna [] para q vazio. */
  buscar(q: string, livroId?: string, limite = 10): Observable<ArtigoResumo[]> {
    let params = new HttpParams().set('q', q).set('limite', limite.toString());
    if (livroId) params = params.set('livro_id', livroId);
    return this.http.get<ArtigoResumo[]>(`${this.base}/buscar`, { params });
  }

  // ── Artigos ───────────────────────────────────────────────────────────────

  artigoDetalhe(id: string): Observable<ArtigoLeitura> {
    return this.http.get<ArtigoLeitura>(`${this.base}/artigos/${id}`);
  }

  criarArtigo(dados: GravacaoArtigo): Observable<ArtigoLeitura> {
    return this.http.post<ArtigoLeitura>(`${this.base}/artigos`, dados);
  }

  editarArtigo(id: string, dados: GravacaoArtigo): Observable<ArtigoLeitura> {
    return this.http.put<ArtigoLeitura>(`${this.base}/artigos/${id}`, dados);
  }

  arquivarArtigo(id: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/artigos/${id}`);
  }

  revisoes(id: string): Observable<RevisaoLeitura[]> {
    return this.http.get<RevisaoLeitura[]>(`${this.base}/artigos/${id}/revisoes`);
  }

  // ── Livros ────────────────────────────────────────────────────────────────

  listarLivros(): Observable<LivroResumo[]> {
    return this.http.get<LivroResumo[]>(`${this.base}/livros`);
  }

  detalheLivro(id: string): Observable<LivroLeitura> {
    return this.http.get<LivroLeitura>(`${this.base}/livros/${id}`);
  }

  criarLivro(dados: GravacaoLivro): Observable<LivroResumo> {
    return this.http.post<LivroResumo>(`${this.base}/livros`, dados);
  }

  editarLivro(id: string, dados: GravacaoLivro): Observable<LivroResumo> {
    return this.http.put<LivroResumo>(`${this.base}/livros/${id}`, dados);
  }

  arquivarLivro(id: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/livros/${id}`);
  }

  // ── Imagens ───────────────────────────────────────────────────────────────

  /** Envia um arquivo de imagem para o servidor e retorna a URL para inserção no editor. */
  uploadImagem(arquivo: File): Observable<{ url: string }> {
    const form = new FormData();
    form.append('arquivo', arquivo, arquivo.name);
    return this.http.post<{ url: string }>(`${this.base}/imagens`, form);
  }

  // ── Setores (para o seletor de setor no admin de livros) ──────────────────

  setoresAtivos(): Observable<SetorSimples[]> {
    return this.http.get<SetorSimples[]>(`${ambiente.urlApi}/chamados/setores`);
  }
}
