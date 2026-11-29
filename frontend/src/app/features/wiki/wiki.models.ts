// Criado por José Eduardo Santana Martins
// Interfaces TypeScript para o módulo Wiki (Base de Conhecimento interna)

// ── Painel ────────────────────────────────────────────────────────────────────

export interface PainelWiki {
  total_livros: number;
  total_artigos: number;
  atualizados_30d: number;
  pode_administrar: boolean;
}

// ── Setores (seletor no admin de livros) ─────────────────────────────────────

export interface SetorSimples { id: number; nome: string; }

// ── Livro ─────────────────────────────────────────────────────────────────────

export interface LivroResumo {
  id: string;
  titulo: string;
  descricao: string | null;
  setor_id: number | null;
  setor_nome: string | null;
  visibilidade_padrao: 'publica' | 'setor' | 'interna';
  icone: string;
  ordem: number;
  total_artigos: number;
}

export interface LivroLeitura extends LivroResumo {
  artigos: ArtigoResumo[];
}

export interface GravacaoLivro {
  titulo: string;
  descricao: string | null;
  setor_id: number | null;
  visibilidade_padrao: 'publica' | 'setor' | 'interna';
  icone: string;
  ordem: number;
}

// ── Artigo ────────────────────────────────────────────────────────────────────

export interface ArtigoResumo {
  id: string;
  titulo: string;
  snippet: string;
  visibilidade: 'publica' | 'setor' | 'interna';
  status: 'rascunho' | 'publicado' | 'desatualizado';
  tags: string[];
  livro_id: string | null;
  livro_titulo: string | null;
  visualizacoes: number;
  eh_novo: boolean;
  criado_em: string;
  atualizado_em: string;
}

export interface AutorArtigo {
  id: number;
  login: string;
  nome_completo: string;
  cargo: string;
  ativo: boolean;
}

export interface ArtigoLeitura extends ArtigoResumo {
  corpo: string;
  versao_atual: number;
  revisar_ate: string | null;
  chamado_origem_numero: number | null;
  proprietario_id: number | null;
  proprietario_nome: string | null;
  criado_por_id: number | null;
  criado_por_nome: string | null;
  autores_ids: number[];
  autores: AutorArtigo[];
  pode_editar: boolean;
}

export interface GravacaoArtigo {
  livro_id: string | null;
  titulo: string;
  corpo: string;
  visibilidade: 'publica' | 'setor' | 'interna';
  status: 'rascunho' | 'publicado' | 'desatualizado';
  tags: string[];
  proprietario_id: number | null;
  revisar_ate: string | null;
  chamado_origem_numero: number | null;
  autores_ids: number[];
}

// ── Revisão ───────────────────────────────────────────────────────────────────

export interface RevisaoLeitura {
  id: string;
  artigo_id: string;
  titulo: string;
  corpo: string;
  numero: number;
  autor_id: number | null;
  autor_nome: string | null;
  criado_em: string;
}
