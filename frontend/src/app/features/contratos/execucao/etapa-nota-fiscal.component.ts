// Criado por José Eduardo Santana Martins
// Este arquivo serve para controlar a etapa 3 (nota fiscal): envio do PDF e do XML, recebimento e prazo de pagamento.

import { Component, inject, input, OnChanges, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { DatePipe } from '@angular/common';

import { CampoArquivoComponent } from '../../../shared/componentes/campo-arquivo/campo-arquivo.component';
import { EnvioPdfComponent } from '../../../shared/componentes/envio-pdf/envio-pdf.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { PIPES_FORMATACAO } from '../../../shared/utilitarios/formatadores.pipes';
import { DespesaVariavel, DetalheCompetencia, NotaFiscal } from '../compartilhado/contratos.models';
import { comCienciaDeSaldo } from '../compartilhado/ciencia-saldo';
import { ExecucaoApiService } from '../compartilhado/execucao-api.service';
import { oferecerBuscaObSigeo } from './busca-ob-sigeo';
import { HistoricoRecusasComponent } from './historico-recusas.component';

/** Linha do formulário: uma nota fiscal (registrada e/ou com arquivos novos escolhidos). */
interface LinhaNota {
  existente: NotaFiscal | null;
  arquivo: File | null;
  xml: File | null;
  /** Valor bruto e número, digitados quando a nota não tem XML. */
  valor: string;
  numero: string;
}

/** Linha do formulário: um documento de despesa variável (nota de débito, recibo ou outros). */
interface LinhaDespesa {
  existente: DespesaVariavel | null;
  tipo: 'nota_debito' | 'recibo' | 'outros';
  numero: string;
  valor: string;
  arquivo: File | null;
}

/** Valor da API (ex.: "771.28") no formato digitado no Brasil ("771,28"). */
function emReais(valor: string | number | null | undefined): string {
  if (valor === null || valor === undefined || valor === '') return '';
  return Number(valor).toFixed(2).replace('.', ',');
}

/** Lê o valor digitado: "1.234,56" e "771,28" (vírgula decimal); sem vírgula, "771.28" também vale (ponto com 1 ou 2 casas). */
function lerValor(texto: string | null | undefined): number {
  const t = String(texto ?? '').trim();
  if (!t.includes(',') && /^\d+\.\d{1,2}$/.test(t)) return Number(t);
  return Number(t.replace(/\./g, '').replace(',', '.'));
}

/** Etapa 3: a equipe junta uma ou mais NFs (PDF + XML de cada). Os valores vêm dos XMLs; as retenções são conferidas na etapa 4. */
@Component({
  selector: 'app-etapa-nota-fiscal',
  imports: [FormsModule, DatePipe, CampoArquivoComponent, EnvioPdfComponent, HistoricoRecusasComponent, ...PIPES_FORMATACAO],
  templateUrl: './etapa-nota-fiscal.component.html',
})
export class EtapaNotaFiscalComponent implements OnChanges {
  // "Enviar por e-mail" começa desmarcado: só envia quem marcar
  readonly detalhe = input.required<DetalheCompetencia>();
  readonly editavel = input(false);
  readonly atualizado = output<DetalheCompetencia>();

  private readonly api = inject(ExecucaoApiService);
  private readonly dialogos = inject(DialogosService);

  /** Atalhos de prazo de pagamento, em dias corridos. */
  protected readonly atalhosPrazo = [15, 30, 45];
  protected recebidaEm = '';
  protected prazo = 30;
  /** Uma linha por nota fiscal: a já registrada (`existente`, que mantém os arquivos) e/ou os arquivos novos escolhidos. */
  protected linhas: LinhaNota[] = [];
  /** Documentos de despesas variáveis (só quando a medição tem item marcado). */
  protected despesas: LinhaDespesa[] = [];
  protected readonly reenviando = signal(false);

  /** Resumo do que já foi registrado: o formulário só é refeito quando isso muda (e não a cada atualização da tela). */
  private registrado = '';

  /** Quando o registro da nota fiscal muda, preenche o formulário com o que já foi registrado. */
  ngOnChanges(): void {
    const d = this.detalhe();
    const registrado = JSON.stringify([d.id, d.nf_recebida_em, d.prazo_pagamento_dias, d.notas_fiscais.map((n) => n.id), (d.despesas_variaveis ?? []).map((x) => x.id), d.tem_despesas_variaveis]);
    // Atualizações sem mudança na nota (ex.: consulta do e-mail) não podem apagar os arquivos já escolhidos
    if (registrado === this.registrado) return;
    this.registrado = registrado;
    this.recebidaEm = d.nf_recebida_em ?? '';
    this.prazo = d.prazo_pagamento_dias ?? 30;
    this.linhas = d.notas_fiscais.length ? d.notas_fiscais.map((n) => ({ existente: n, arquivo: null, xml: null, valor: n.dados_xml ? '' : emReais(n.valor_bruto), numero: n.dados_xml ? '' : n.numero })) : [{ existente: null, arquivo: null, xml: null, valor: d.valor_autorizado ? emReais(d.valor_autorizado) : '', numero: '' }];
    this.carregarDespesas();
  }

  /** Recarrega as linhas dos documentos de despesas variáveis a partir do que já foi registrado (ou uma linha em branco). */
  private carregarDespesas(): void {
    const d = this.detalhe();
    if (!d.tem_despesas_variaveis) {
      this.despesas = [];
      return;
    }
    const registradas = d.despesas_variaveis ?? [];
    this.despesas = registradas.length
      ? registradas.map((x) => ({ existente: x, tipo: x.tipo, numero: x.numero, valor: emReais(x.valor), arquivo: null }))
      : [{ existente: null, tipo: 'nota_debito', numero: '', valor: '', arquivo: null }];
  }

  protected adicionarDespesa(): void {
    this.despesas = [...this.despesas, { existente: null, tipo: 'nota_debito', numero: '', valor: '', arquivo: null }];
  }

  protected removerDespesa(linha: LinhaDespesa): void {
    this.despesas = this.despesas.filter((l) => l !== linha);
  }

  /** Soma dos valores digitados nos documentos de despesas variáveis. */
  protected totalDespesas(): number {
    return this.despesas.reduce((t, l) => t + (Number.isFinite(lerValor(l.valor)) ? lerValor(l.valor) : 0), 0);
  }

  /** Subtotal - Despesas Variáveis da medição (o que os documentos precisam somar). */
  protected esperadoDespesas(): number {
    return Number(this.detalhe().subtotal_despesas_variaveis ?? 0);
  }

  /** Com despesas variáveis: ao menos um documento, cada um com valor e PDF, e a soma igual ao subtotal da medição. */
  protected despesasValidas(): boolean {
    if (!this.detalhe().tem_despesas_variaveis) return true;
    const completas = this.despesas.length > 0 && this.despesas.every((l) => lerValor(l.valor) > 0 && (!!l.arquivo || !!l.existente?.arquivo));
    return completas && Math.abs(this.totalDespesas() - this.esperadoDespesas()) < 0.005;
  }

  protected adicionarNota(): void {
    this.linhas = [...this.linhas, { existente: null, arquivo: null, xml: null, valor: '', numero: '' }];
  }

  protected removerNota(linha: LinhaNota): void {
    this.linhas = this.linhas.filter((l) => l !== linha);
  }

  /** Guarda o XML escolhido (só .xml). */
  protected escolherXml(evento: Event, linha: LinhaNota): void {
    const arquivo = (evento.target as HTMLInputElement).files?.[0] ?? null;
    if (arquivo && !arquivo.name.toLowerCase().endsWith('.xml')) {
      this.dialogos.avisar('Arquivo inválido', 'Selecione o XML da nota fiscal (arquivo .xml).');
      (evento.target as HTMLInputElement).value = '';
      return;
    }
    linha.xml = arquivo;
  }

  /** Soma dos valores brutos das notas já lidas (as notas novas só têm valor depois que o XML é lido no envio). */
  protected totalRegistrado(): number {
    return this.linhas.reduce((t, l) => t + Number(l.existente?.valor_bruto ?? 0), 0);
  }

  /** Valor autorizado no formato digitado no campo (vírgula decimal). */
  protected valorAutorizadoTexto(): string {
    return emReais(this.detalhe().valor_autorizado);
  }

  /** Soma dos valores das notas, ou nulo enquanto houver nota nova com XML (o valor só é lido no envio). */
  protected somaConhecida(): number | null {
    let total = 0;
    for (const l of this.linhas) {
      if (l.xml) return null;
      total += l.existente?.dados_xml ? Number(l.existente.valor_bruto ?? 0) : this.valorDigitado(l);
    }
    return total;
  }

  /** Soma das notas menos o valor autorizado (0 quando confere), ou nulo se a soma ainda não é conhecida. */
  protected diferenca(): number | null {
    const soma = this.somaConhecida();
    if (soma === null) return null;
    const dif = Math.round((soma - Number(this.detalhe().valor_autorizado ?? 0)) * 100) / 100;
    return dif === 0 ? 0 : dif;
  }

  /** O que ainda falta para poder juntar a nota (aparece ao lado do botão). */
  protected pendencias(): string[] {
    const falta: string[] = [];
    this.linhas.forEach((l, i) => {
      const nome = this.linhas.length > 1 ? ` da nota ${i + 1}` : ' da nota';
      if (!l.arquivo && !l.existente?.arquivo) falta.push(`PDF${nome}`);
      if (!this.temXml(l) && !(this.valorDigitado(l) > 0)) falta.push(`valor bruto${nome}`);
    });
    if (!this.recebidaEm) falta.push('data de recebimento');
    if (!(this.prazo >= 1 && this.prazo <= 3650)) falta.push('prazo de pagamento');
    if (!this.despesasValidas()) falta.push('documentos das despesas variáveis');
    return falta;
  }

  /** Data de vencimento do pagamento (recebimento + prazo), calculada em UTC para não sofrer com fuso. */
  protected vencimento(): string {
    if (!this.recebidaEm || !this.prazo) return '—';
    const data = new Date(`${this.recebidaEm}T00:00:00Z`);
    data.setUTCDate(data.getUTCDate() + Number(this.prazo));
    return data.toISOString().slice(0, 10).split('-').reverse().join('/');
  }

  /** Cada nota com PDF e XML (novos ou já enviados), recebimento e prazo válidos. */
  protected valido(): boolean {
    // O PDF é obrigatório; o XML é opcional (sem ele, informe o valor bruto da nota)
    const completas = this.linhas.length > 0 && this.linhas.every((l) => (!!l.arquivo || !!l.existente?.arquivo) && (this.temXml(l) || this.valorDigitado(l) > 0));
    return completas && this.despesasValidas() && !!this.recebidaEm && this.prazo >= 1 && this.prazo <= 3650;
  }

  /** A nota tem XML (novo ou já enviado). */
  protected temXml(linha: LinhaNota): boolean {
    return !!linha.xml || !!linha.existente?.dados_xml;
  }

  /** Valor bruto digitado (aceita vírgula decimal); 0 se vazio ou inválido. */
  protected valorDigitado(linha: LinhaNota): number {
    const numero = lerValor(linha.valor);
    return Number.isFinite(numero) ? numero : 0;
  }

  /** Envia (multipart) os arquivos e as datas; a etapa conclui e o Financeiro é avisado por e-mail. */
  protected async concluir(): Promise<void> {
    const ok = await this.dialogos.confirmar({
      titulo: 'Juntar a nota fiscal?',
      mensagem: 'Com XML, ele é lido para preencher número, valor e retenções; sem XML, vale o valor bruto informado. A retenção de tributos (Financeiro, que recebe um e-mail com cópia para a equipe), o CADIN e o checklist ficam liberados ao mesmo tempo; o documento consolidado só é gerado com os três concluídos.',
      rotuloConfirmar: 'Juntar nota fiscal',
    });
    if (!ok) return;
    const d = this.detalhe();
    // Os arquivos novos vão em duas listas; cada nota aponta para a posição dos seus arquivos
    const arquivos: File[] = [];
    const xmls: File[] = [];
    const notas = this.linhas.map((l) => ({
      id: l.existente?.id ?? null,
      arquivo: l.arquivo ? arquivos.push(l.arquivo) - 1 : null,
      xml: l.xml ? xmls.push(l.xml) - 1 : null,
      // Sem XML, o valor bruto e o número vão digitados
      valor_bruto: this.temXml(l) ? null : this.valorDigitado(l).toFixed(2),
      numero: this.temXml(l) ? null : l.numero.trim() || null,
    }));
    const arquivosDespesas: File[] = [];
    const despesas = this.despesas.map((l) => ({
      id: l.existente?.id ?? null, tipo: l.tipo, numero: l.numero.trim() || null, valor: lerValor(l.valor).toFixed(2),
      arquivo: l.arquivo ? arquivosDespesas.push(l.arquivo) - 1 : null,
    }));
    const dados = { recebida_em: this.recebidaEm, prazo_pagamento_dias: this.prazo, notas, arquivos, xmls, despesas, arquivosDespesas };
    comCienciaDeSaldo(this.dialogos, (ciente) => this.dialogos.executar(this.api.notaFiscal(d.contrato_id, d.id, dados, ciente), 'Lendo os XMLs e enviando as notas fiscais…')).subscribe({
      next: (novo) => {
        this.atualizado.emit(novo);
        // Competência retroativa de contrato com Processo Financeiro: já oferece buscar a OB no SIGEO
        if (novo.retroativa && novo.pode_buscar_ob_sigeo) void oferecerBuscaObSigeo(this.api, this.dialogos, novo, (n) => this.atualizado.emit(n));
      },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível juntar a nota fiscal'),
    });
  }

  /** Reenvia o e-mail ao Financeiro. */
  protected reenviarEmail(): void {
    const d = this.detalhe();
    this.reenviando.set(true);
    this.api.reenviarEmail(d.contrato_id, d.id, 'nf').subscribe({
      next: (novo) => {
        this.reenviando.set(false);
        this.atualizado.emit(novo);
      },
      error: (e) => {
        this.reenviando.set(false);
        this.dialogos.mostrarErro(e, 'Não foi possível reenviar o e-mail');
      },
    });
  }

  /** Baixa um arquivo da competência (PDF ou XML). */
  protected baixar(anexoId: string): void {
    const d = this.detalhe();
    this.api.baixar(d.contrato_id, d.id, anexoId).subscribe({ error: (e) => this.dialogos.mostrarErro(e) });
  }
}
