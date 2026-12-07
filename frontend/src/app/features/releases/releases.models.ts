// Criado por José Eduardo Santana Martins
// Modelos de dados do módulo Releases.

export type EstadoRelease =
  | 'desenvolvimento'
  | 'em_holog'
  | 'aprovada'
  | 'reprovada'
  | 'em_producao'
  | 'concluida'
  | 'falha_holog'
  | 'falha_producao';

/** Operação de longa duração: provisionar holog, deploy em produção ou commit & push. */
export type OperacaoRelease = 'holog' | 'prod' | 'commit';

export interface OperacaoEmAndamento {
  release_id: string;
  operacao: OperacaoRelease;
  inicio: number;
}

export interface LogOperacao {
  linhas: string[];
  /** null enquanto a operação roda */
  codigo_saida: number | null;
}

export interface UsuarioSimples {
  id: number;
  nome: string;
  login: string;
}

export type SituacaoTestes = 'em_execucao' | 'aprovados' | 'falharam' | 'nao_executados';

export const ROTULOS_TESTES: Record<SituacaoTestes, string> = {
  em_execucao:    'Em execução',
  aprovados:      'Aprovados',
  falharam:       'Falharam',
  nao_executados: 'Não executados',
};

export interface Release {
  id: string;
  nome: string;
  ramo: string;
  descricao: string | null;
  estado: EstadoRelease;
  criado_por: number | null;
  criado_em: string;
  aprovado_por: number | null;
  aprovado_em: string | null;
  comentario: string | null;
  holog_em: string | null;
  prod_em: string | null;
  /** Testes automáticos da última homologação; o deploy em produção exige 'aprovados' e instala `testes_commit`. */
  testes_situacao: SituacaoTestes | null;
  testes_resumo: string | null;
  testes_commit: string | null;
  testes_em: string | null;
  criador: UsuarioSimples | null;
  aprovador: UsuarioSimples | null;
}

export const ROTULOS_ESTADO: Record<EstadoRelease, string> = {
  desenvolvimento: 'Em desenvolvimento',
  em_holog:        'Em homologação',
  aprovada:        'Aprovada',
  reprovada:       'Reprovada',
  em_producao:     'Em produção',
  concluida:       'Concluída',
  falha_holog:     'Falhou na homologação',
  falha_producao:  'Falhou na produção',
};

// Tokens de cor usados no atributo data-estado do .chip-estado (ver _releases.scss)
export const COR_ESTADO: Record<EstadoRelease, string> = {
  desenvolvimento: 'info',
  em_holog:        'alerta',
  aprovada:        'sucesso',
  reprovada:       'perigo',
  em_producao:     'atencao',
  concluida:       'neutro',
  falha_holog:     'perigo',
  falha_producao:  'perigo',
};
