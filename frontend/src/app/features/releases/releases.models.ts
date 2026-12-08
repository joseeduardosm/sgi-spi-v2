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
/** prod_direta: subida direta para a produção (exceção do root, sem homologação/aprovação/testes). */
export type OperacaoRelease = 'holog' | 'prod' | 'prod_direta' | 'commit';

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
  /** Rodada de aprovação atual (cada envio para a homologação abre uma; 0 = nunca enviada). */
  rodada: number;
  /** O que os aprovadores devem testar (HTML limpo pelo servidor). */
  instrucoes_teste: string | null;
  prazo_teste: string | null;
  aprovadores_atuais: AprovadorRelease[];
  rodada_liberada?: boolean;
}

export type SituacaoAprovador = 'pendente' | 'aprovado' | 'reprovado' | 'encerrado' | 'substituido';

export const ROTULOS_APROVADOR: Record<SituacaoAprovador, string> = {
  pendente: 'Pendente',
  aprovado: 'Aprovado',
  reprovado: 'Reprovado',
  encerrado: 'Encerrado sem resposta',
  substituido: 'Substituído',
};

/** Aprovador de uma rodada e a resposta dele. */
export interface AprovadorRelease {
  id: string;
  usuario: { id: number; nome: string };
  situacao: SituacaoAprovador;
  justificativa: string | null;
  respondido_em: string | null;
  /** Preenchido quando o root aprovou no lugar dele (prazo vencido). */
  respondido_por: number | null;
  email_enviado_em: string | null;
  lembrete_vespera_em: string | null;
  lembrete_prazo_em: string | null;
}

/** Evento do histórico da aprovação. */
export interface EventoHistoricoRelease {
  rodada: number;
  evento: string;
  autor_nome: string;
  texto: string | null;
  dados: Record<string, unknown>;
  em: string;
}

/** Release vista pelo aprovador (tela dedicada do dev). */
export interface AprovacaoRelease {
  release_id: string;
  nome: string;
  descricao: string | null;
  estado: EstadoRelease;
  rodada: number;
  instrucoes_teste: string | null;
  prazo_teste: string | null;
  prazo_vencido: boolean;
  link_homologacao: string;
  minha_situacao: SituacaoAprovador;
  minha_justificativa: string | null;
  pode_responder: boolean;
  aprovadores: { nome: string; situacao: SituacaoAprovador }[];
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
