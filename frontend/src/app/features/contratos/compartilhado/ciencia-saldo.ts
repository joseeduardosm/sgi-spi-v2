// Criado por José Eduardo Santana Martins
// Este arquivo serve para pedir, na ciência da medição, que cada pessoa assuma a falta de saldo nas Notas de Empenho
// e a medição acima do total do objeto (ou peça a correção antes).

import { HttpErrorResponse } from '@angular/common/http';
import { catchError, from, Observable, switchMap, throwError } from 'rxjs';

import { ACAO_CANCELADA, DialogosService } from '../../../shared/servicos/dialogos.service';
import { formatarMoeda, formatarQuantidade } from '../../../shared/utilitarios/formatadores';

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

/** Corpo do `409 medicao_acima_do_objeto` devolvido pela API. */
interface AlertaObjeto {
  codigo: 'medicao_acima_do_objeto';
  contrato: string;
  itens: { item: string; total: string; executado: string; medicao: string; excesso: string }[];
}

/** O que a pessoa já assumiu nesta ciência (vai no corpo do `POST /medicao/ciencia`). */
export interface Cientes {
  ciente_falta_saldo?: boolean;
  ciente_acima_do_objeto?: boolean;
}

/** Regra que aparece em todo alerta da ciência. */
const REGRA =
  'Regra: todos que registram ciência nesta medição recebem este aviso. Se alguém da equipe ou com controle total do contrato ' +
  'escolher "Corrigir antes", todas as ciências desta medição são canceladas e precisam ser registradas de novo depois da correção.';

/** Texto do alerta de falta de saldo, com os números que a API mandou e a regra da ciência. */
export function mensagemFaltaSaldo(a: AlertaSaldo): string {
  const varias = a.notas.length > 1;
  return (
    `${varias ? 'As NEs' : 'A NE'} ${a.notas.join(', ')} do Contrato ${a.contrato} ${varias ? 'cadastradas' : 'cadastrada'} no SGI ` +
    `${varias ? 'não possuem' : 'não possui'} saldo suficiente para esta medição: disponível ${formatarMoeda(a.disponivel)}, ` +
    `necessário ${formatarMoeda(a.necessario)}, faltam ${formatarMoeda(a.falta)}.\n\n` +
    'Deseja registrar sua ciência mesmo assim? Ao prosseguir, você se responsabiliza por solicitar o reforço do empenho e por atualizar a NE no SGI.\n\n' +
    REGRA
  );
}

/** Texto do alerta de medição acima do total do objeto, item a item, com a regra da ciência. */
export function mensagemAcimaDoObjeto(a: AlertaObjeto): string {
  const linhas = a.itens.map(
    (i) => `• ${i.item}: total do objeto ${formatarQuantidade(i.total)}, já executado ${formatarQuantidade(i.executado)}, ` +
      `esta medição ${formatarQuantidade(i.medicao)}, excesso de ${formatarQuantidade(i.excesso)}.`,
  );
  const nomes = a.itens.map((i) => i.item).join(', ');
  return (
    `Esta medição do Contrato ${a.contrato} passa da quantidade total do objeto na vigência:\n${linhas.join('\n')}\n\n` +
    `Deseja registrar sua ciência mesmo assim? Ao prosseguir, você se responsabiliza por medir uma quantidade de ${nomes} maior que o objeto do contrato.\n\n` +
    REGRA
  );
}

/**
 * Registra a ciência; a cada alerta da API (falta de saldo nas NEs, medição acima do objeto) mostra o modal vermelho
 * (5 s até liberar "Prosseguir"):
 * - Prosseguir: repete a ciência assumindo esse alerta (e os anteriores);
 * - Corrigir antes: executa `corrigirAntes` (cancela todas as ciências);
 * - Cancelar: termina com `ACAO_CANCELADA` (o `mostrarErro` não mostra nada).
 * Decisões de 2026-12-07: esses alertas só aparecem na ciência da medição.
 */
export function comCienciaDeSaldo<T>(dialogos: DialogosService, acao: (cientes: Cientes) => Observable<T>, corrigirAntes: () => Observable<T>): Observable<T> {
  const tentar = (cientes: Cientes): Observable<T> =>
    acao(cientes).pipe(
      catchError((erro: unknown) => {
        const corpo = erro instanceof HttpErrorResponse && erro.status === 409 ? (erro.error as { codigo?: string } | null) : null;
        let alerta: { titulo: string; mensagem: string; assume: Cientes } | null = null;
        if (corpo?.codigo === 'saldo_ne_insuficiente' && !cientes.ciente_falta_saldo) {
          alerta = { titulo: 'Saldo de empenho insuficiente', mensagem: mensagemFaltaSaldo(corpo as AlertaSaldo), assume: { ciente_falta_saldo: true } };
        } else if (corpo?.codigo === 'medicao_acima_do_objeto' && !cientes.ciente_acima_do_objeto) {
          alerta = { titulo: 'Medição acima do objeto do contrato', mensagem: mensagemAcimaDoObjeto(corpo as AlertaObjeto), assume: { ciente_acima_do_objeto: true } };
        }
        if (!alerta) return throwError(() => erro);
        const { titulo, mensagem, assume } = alerta;
        return from(
          dialogos.escolher({
            titulo, mensagem,
            rotuloConfirmar: 'Prosseguir e me responsabilizar',
            rotuloAlternativa: 'Corrigir antes (cancela as ciências)',
            segundos: 5,
            perigo: true,
          }),
        ).pipe(
          switchMap((escolha) =>
            escolha === 'confirmar' ? tentar({ ...cientes, ...assume }) : escolha === 'alternativa' ? corrigirAntes() : throwError(() => ACAO_CANCELADA),
          ),
        );
      }),
    );
  return tentar({});
}
