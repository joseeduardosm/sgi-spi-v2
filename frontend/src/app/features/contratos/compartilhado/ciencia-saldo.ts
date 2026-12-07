// Criado por José Eduardo Santana Martins
// Este arquivo serve para pedir, na ciência da medição, que cada pessoa assuma a falta de saldo nas Notas de Empenho (ou peça a correção antes).

import { HttpErrorResponse } from '@angular/common/http';
import { catchError, from, Observable, switchMap, throwError } from 'rxjs';

import { ACAO_CANCELADA, DialogosService } from '../../../shared/servicos/dialogos.service';
import { formatarMoeda } from '../../../shared/utilitarios/formatadores';

/** Corpo do `409 saldo_ne_insuficiente` devolvido pela API. */
interface AlertaSaldo {
  codigo: 'saldo_ne_insuficiente';
  contrato: string;
  notas: string[];
  necessario: string;
  disponivel: string;
  falta: string;
  etapa: string;
}

/** Texto do alerta, com os números que a API mandou e a regra da ciência. */
export function mensagemFaltaSaldo(a: AlertaSaldo): string {
  const varias = a.notas.length > 1;
  return (
    `${varias ? 'As NEs' : 'A NE'} ${a.notas.join(', ')} do Contrato ${a.contrato} ${varias ? 'cadastradas' : 'cadastrada'} no SGI ` +
    `${varias ? 'não possuem' : 'não possui'} saldo suficiente para esta medição: disponível ${formatarMoeda(a.disponivel)}, ` +
    `necessário ${formatarMoeda(a.necessario)}, faltam ${formatarMoeda(a.falta)}.\n\n` +
    'Deseja registrar sua ciência mesmo assim? Ao prosseguir, você se responsabiliza por solicitar o reforço do empenho e por atualizar a NE no SGI.\n\n' +
    'Regra: todos que registram ciência nesta medição recebem este aviso. Se alguém da equipe ou com controle total do contrato ' +
    'escolher "Corrigir antes", todas as ciências desta medição são canceladas e precisam ser registradas de novo depois da correção.'
  );
}

/**
 * Registra a ciência; se a API responder que falta saldo nas NEs, mostra o alerta (5 s até liberar "Prosseguir"):
 * - Prosseguir: repete a ciência assumindo a falta;
 * - Corrigir antes: executa `corrigirAntes` (cancela todas as ciências);
 * - Cancelar: termina com `ACAO_CANCELADA` (o `mostrarErro` não mostra nada).
 * Decisão de 2026-12-07: a falta de saldo só é perguntada na ciência da medição.
 */
export function comCienciaDeSaldo<T>(dialogos: DialogosService, acao: (ciente: boolean) => Observable<T>, corrigirAntes: () => Observable<T>): Observable<T> {
  return acao(false).pipe(
    catchError((erro: unknown) => {
      const corpo = erro instanceof HttpErrorResponse && erro.status === 409 ? (erro.error as Partial<AlertaSaldo> | null) : null;
      if (corpo?.codigo !== 'saldo_ne_insuficiente') return throwError(() => erro);
      return from(
        dialogos.escolher({
          titulo: 'Saldo de empenho insuficiente',
          mensagem: mensagemFaltaSaldo(corpo as AlertaSaldo),
          rotuloConfirmar: 'Prosseguir e me responsabilizar',
          rotuloAlternativa: 'Corrigir antes (cancela as ciências)',
          segundos: 5,
          perigo: true,
        }),
      ).pipe(
        switchMap((escolha) => (escolha === 'confirmar' ? acao(true) : escolha === 'alternativa' ? corrigirAntes() : throwError(() => ACAO_CANCELADA))),
      );
    }),
  );
}
