// Criado por José Eduardo Santana Martins
// Este arquivo serve para testar os alertas da ciência da medição: falta de saldo nas NEs e medição acima do objeto (pergunta, repetição com ciência e cancelamento).

import { HttpErrorResponse } from '@angular/common/http';
import { firstValueFrom, Observable, of, throwError } from 'rxjs';

import { ACAO_CANCELADA, DialogosService, Escolha, OpcoesConfirmacao } from '../../../shared/servicos/dialogos.service';
import { Cientes, comCienciaDeSaldo, mensagemFaltaSaldo } from './ciencia-saldo';

const alerta = { codigo: 'saldo_ne_insuficiente', contrato: '008/2024', notas: ['2025NE117'], necessario: '17.29', disponivel: '14.14', falta: '3.15', etapa: 'nota fiscal' };
const semSaldo = () => throwError(() => new HttpErrorResponse({ status: 409, error: alerta }));
const objeto = { codigo: 'medicao_acima_do_objeto', contrato: '008/2024', itens: [{ item: 'Material', total: '100', executado: '0', medicao: '150', excesso: '50' }] };
const acimaDoObjeto = () => throwError(() => new HttpErrorResponse({ status: 409, error: objeto }));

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
    const chamadas: Cientes[] = [];
    const resultado = await firstValueFrom(comCienciaDeSaldo(dialogos, (ciente) => { chamadas.push(ciente); return of('ok'); }, () => of('corrigido')));
    expect(resultado).toBe('ok');
    expect(chamadas).toEqual([{}]);
    expect(pedidos.length).toBe(0);
  });

  it('com falta de saldo, mostra o alerta de 5 s em vermelho e, confirmado, repete com a ciência', async () => {
    const { dialogos, pedidos } = dialogosQueRespondem(true);
    const chamadas: Cientes[] = [];
    const acao = (c: Cientes): Observable<string> => { chamadas.push(c); return c.ciente_falta_saldo ? of('ok') : semSaldo(); };
    expect(await firstValueFrom(comCienciaDeSaldo(dialogos, acao, () => of('corrigido')))).toBe('ok');
    expect(chamadas).toEqual([{}, { ciente_falta_saldo: true }]);
    expect(pedidos[0].segundos).toBe(5);
    expect(pedidos[0].perigo).toBe(true);
    expect(pedidos[0].mensagem).toContain('A NE 2025NE117 do Contrato 008/2024');
    expect(pedidos[0].mensagem).toContain('se responsabiliza por solicitar o reforço do empenho');
  });

  it('cancelado, não repete e termina com ACAO_CANCELADA', async () => {
    const { dialogos } = dialogosQueRespondem(false);
    const chamadas: Cientes[] = [];
    const erro = await firstValueFrom(comCienciaDeSaldo(dialogos, (ciente) => { chamadas.push(ciente); return semSaldo(); }, () => of('corrigido'))).catch((e: unknown) => e);
    expect(erro).toBe(ACAO_CANCELADA);
    expect(chamadas).toEqual([{}]);
  });

  it('"Corrigir antes" executa a correção e não repete a ciência', async () => {
    const { dialogos, pedidos } = dialogosQueRespondem('alternativa');
    const chamadas: Cientes[] = [];
    const r = await firstValueFrom(comCienciaDeSaldo(dialogos, (ciente) => { chamadas.push(ciente); return semSaldo(); }, () => of('corrigido')));
    expect(r).toBe('corrigido');
    expect(chamadas).toEqual([{}]);
    expect(pedidos[0].mensagem).toContain('todas as ciências desta medição são canceladas');
  });

  it('outros erros seguem sem perguntar', async () => {
    const { dialogos, pedidos } = dialogosQueRespondem(true);
    const outro = new HttpErrorResponse({ status: 400, error: { codigo: 'regra_contrato' } });
    const erro = await firstValueFrom(comCienciaDeSaldo(dialogos, () => throwError(() => outro), () => of('corrigido'))).catch((e: unknown) => e);
    expect(erro).toBe(outro);
    expect(pedidos.length).toBe(0);
  });

  it('falta de saldo e acima do objeto: dois alertas, um depois do outro, e a ciência repete assumindo os dois', async () => {
    const { dialogos, pedidos } = dialogosQueRespondem(true);
    const chamadas: Cientes[] = [];
    const acao = (c: Cientes): Observable<string> => {
      chamadas.push(c);
      return !c.ciente_falta_saldo ? semSaldo() : !c.ciente_acima_do_objeto ? acimaDoObjeto() : of('ok');
    };
    expect(await firstValueFrom(comCienciaDeSaldo(dialogos, acao, () => of('corrigido')))).toBe('ok');
    expect(chamadas).toEqual([{}, { ciente_falta_saldo: true }, { ciente_falta_saldo: true, ciente_acima_do_objeto: true }]);
    expect(pedidos.map((p) => p.titulo)).toEqual(['Saldo de empenho insuficiente', 'Medição acima do objeto do contrato']);
    expect(pedidos[1].mensagem).toContain('se responsabiliza por medir uma quantidade de Material maior que o objeto');
    expect(pedidos[1].mensagem).toContain('todas as ciências desta medição são canceladas');
  });

  it('com várias NEs, a mensagem vai no plural', () => {
    expect(mensagemFaltaSaldo({ ...alerta, codigo: 'saldo_ne_insuficiente', notas: ['A', 'B'] })).toContain('As NEs A, B do Contrato 008/2024 cadastradas no SGI não possuem');
  });
});
