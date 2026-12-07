// Criado por José Eduardo Santana Martins
// Este arquivo serve para testar o alerta de falta de saldo nas Notas de Empenho (pergunta, repetição com ciência e cancelamento).

import { HttpErrorResponse } from '@angular/common/http';
import { firstValueFrom, Observable, of, throwError } from 'rxjs';

import { ACAO_CANCELADA, DialogosService, Escolha, OpcoesConfirmacao } from '../../../shared/servicos/dialogos.service';
import { comCienciaDeSaldo, mensagemFaltaSaldo } from './ciencia-saldo';

const alerta = { codigo: 'saldo_ne_insuficiente', contrato: '008/2024', notas: ['2025NE117'], necessario: '17.29', disponivel: '14.14', falta: '3.15', etapa: 'nota fiscal' };
const semSaldo = () => throwError(() => new HttpErrorResponse({ status: 409, error: alerta }));

/** Diálogos falsos: guarda as confirmações pedidas e responde `resposta`. */
function dialogosQueRespondem(resposta: boolean | Escolha) {
  const pedidos: OpcoesConfirmacao[] = [];
  const escolha: Escolha = resposta === true ? 'confirmar' : resposta === false ? 'cancelar' : resposta;
  const dialogos = { escolher: (o: OpcoesConfirmacao) => { pedidos.push(o); return Promise.resolve(escolha); } } as unknown as DialogosService;
  return { dialogos, pedidos };
}

describe('comCienciaDeSaldo', () => {
  it('sem falta de saldo, executa uma vez e não pergunta nada', async () => {
    const { dialogos, pedidos } = dialogosQueRespondem(true);
    const chamadas: boolean[] = [];
    const resultado = await firstValueFrom(comCienciaDeSaldo(dialogos, (ciente) => { chamadas.push(ciente); return of('ok'); }, () => of('corrigido')));
    expect(resultado).toBe('ok');
    expect(chamadas).toEqual([false]);
    expect(pedidos.length).toBe(0);
  });

  it('com falta de saldo, mostra o alerta de 5 s em vermelho e, confirmado, repete com a ciência', async () => {
    const { dialogos, pedidos } = dialogosQueRespondem(true);
    const chamadas: boolean[] = [];
    const acao = (ciente: boolean): Observable<string> => { chamadas.push(ciente); return ciente ? of('ok') : semSaldo(); };
    expect(await firstValueFrom(comCienciaDeSaldo(dialogos, acao, () => of('corrigido')))).toBe('ok');
    expect(chamadas).toEqual([false, true]);
    expect(pedidos[0].segundos).toBe(5);
    expect(pedidos[0].perigo).toBe(true);
    expect(pedidos[0].mensagem).toContain('A NE 2025NE117 do Contrato 008/2024');
    expect(pedidos[0].mensagem).toContain('se responsabiliza por solicitar o reforço do empenho');
  });

  it('cancelado, não repete e termina com ACAO_CANCELADA', async () => {
    const { dialogos } = dialogosQueRespondem(false);
    const chamadas: boolean[] = [];
    const erro = await firstValueFrom(comCienciaDeSaldo(dialogos, (ciente) => { chamadas.push(ciente); return semSaldo(); }, () => of('corrigido'))).catch((e: unknown) => e);
    expect(erro).toBe(ACAO_CANCELADA);
    expect(chamadas).toEqual([false]);
  });

  it('"Corrigir antes" executa a correção e não repete a ciência', async () => {
    const { dialogos, pedidos } = dialogosQueRespondem('alternativa');
    const chamadas: boolean[] = [];
    const r = await firstValueFrom(comCienciaDeSaldo(dialogos, (ciente) => { chamadas.push(ciente); return semSaldo(); }, () => of('corrigido')));
    expect(r).toBe('corrigido');
    expect(chamadas).toEqual([false]);
    expect(pedidos[0].mensagem).toContain('todas as ciências desta medição são canceladas');
  });

  it('outros erros seguem sem perguntar', async () => {
    const { dialogos, pedidos } = dialogosQueRespondem(true);
    const outro = new HttpErrorResponse({ status: 400, error: { codigo: 'regra_contrato' } });
    const erro = await firstValueFrom(comCienciaDeSaldo(dialogos, () => throwError(() => outro), () => of('corrigido'))).catch((e: unknown) => e);
    expect(erro).toBe(outro);
    expect(pedidos.length).toBe(0);
  });

  it('com várias NEs, a mensagem vai no plural', () => {
    expect(mensagemFaltaSaldo({ ...alerta, codigo: 'saldo_ne_insuficiente', notas: ['A', 'B'] })).toContain('As NEs A, B do Contrato 008/2024 cadastradas no SGI não possuem');
  });
});
