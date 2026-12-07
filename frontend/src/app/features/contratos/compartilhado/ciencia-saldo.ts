// Criado por José Eduardo Santana Martins
// Este arquivo serve para pedir a ciência da falta de saldo nas Notas de Empenho antes de seguir com uma etapa da competência.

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

/** Texto do alerta, com os números que a API mandou. */
export function mensagemFaltaSaldo(a: AlertaSaldo): string {
  const varias = a.notas.length > 1;
  return (
    `${varias ? 'As NEs' : 'A NE'} ${a.notas.join(', ')} do Contrato ${a.contrato} ${varias ? 'cadastradas' : 'cadastrada'} no SGI ` +
    `${varias ? 'não possuem' : 'não possui'} saldo suficiente para esta etapa (${a.etapa}): disponível ${formatarMoeda(a.disponivel)}, ` +
    `necessário ${formatarMoeda(a.necessario)}, faltam ${formatarMoeda(a.falta)}.\n\n` +
    'Deseja prosseguir mesmo assim? Ao prosseguir, você se responsabiliza por solicitar o reforço do empenho e por atualizar a NE no SGI.'
  );
}

/**
 * Executa a ação; se a API responder que falta saldo nas NEs, mostra o alerta (5 s até liberar o botão) e,
 * com a confirmação, repete a ação com a ciência. Falta de saldo é alerta, não bloqueio (decisão de 2026-12-07).
 * Se a pessoa cancelar, o Observable termina com `ACAO_CANCELADA` (o `mostrarErro` não mostra nada).
 */
export function comCienciaDeSaldo<T>(dialogos: DialogosService, acao: (ciente: boolean) => Observable<T>): Observable<T> {
  return acao(false).pipe(
    catchError((erro: unknown) => {
      const corpo = erro instanceof HttpErrorResponse && erro.status === 409 ? (erro.error as Partial<AlertaSaldo> | null) : null;
      if (corpo?.codigo !== 'saldo_ne_insuficiente') return throwError(() => erro);
      return from(
        dialogos.confirmar({
          titulo: 'Saldo de empenho insuficiente',
          mensagem: mensagemFaltaSaldo(corpo as AlertaSaldo),
          rotuloConfirmar: 'Prosseguir e me responsabilizar',
          segundos: 5,
          perigo: true,
        }),
      ).pipe(switchMap((confirmou) => (confirmou ? acao(true) : throwError(() => ACAO_CANCELADA))));
    }),
  );
}
