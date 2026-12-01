// Criado por José Eduardo Santana Martins
// ARQUIVO: absorcao.component.ts
// FINALIDADE: Wizard de absorção de contrato — transfere dados de um contrato origem para o destino em preparação
// RESUMO TÉCNICO: 4 passos: 1) buscar origem + selecionar grupos; 2) tratar número; 3) justificativa; 4) confirmação
// NEGÓCIO: Corrige erros estruturantes de cadastro que CorrecaoItens não resolve (número, itens, equipe, etc.)
// CONTEXTO: Acessível apenas para contratos em_preparacao=true; executado por controle_total
import { Component, inject, input, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { CabecalhoModuloComponent } from '../compartilhado/cabecalho-modulo.component';
import { ContratosApiService } from '../compartilhado/contratos-api.service';
import { DetalheContrato, PreviaAbsorcao, GravacaoAbsorcao, NumeroModoAbsorcao, ContagemGrupoAbsorcao } from '../compartilhado/contratos.models';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { PIPES_FORMATACAO } from '../../../shared/utilitarios/formatadores.pipes';
import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';

/** Metadados de cada grupo, organizados por seção para a UI. */
interface GrupoUi {
  grupo: string;
  rotulo: string;
  secao: string;
  /** Selecionado pelo usuário */
  selecionado: boolean;
  /** Dados no origem */
  qtdOrigem: number;
  /** Dados no destino (avisa se vai sobrescrever) */
  qtdDestino: number;
  /** Destino já tem dados: começa desmarcado */
  destinoTemDados: boolean;
}

/** Ordem e rótulos das seções */
const SECOES = [
  'Dados do contrato',
  'Equipe e portarias',
  'Financeiro',
  'Histórico de alterações',
  'Documentação e diário',
];

@Component({
  selector: 'app-absorcao',
  imports: [FormsModule, RouterLink, CabecalhoModuloComponent, EsqueletoComponent, ...PIPES_FORMATACAO],
  templateUrl: './absorcao.component.html',
})
export class AbsorcaoComponent implements OnInit {
  readonly id = input.required<string>();

  private readonly api = inject(ContratosApiService);
  private readonly dialogos = inject(DialogosService);
  private readonly router = inject(Router);

  // --- Estado ---
  protected readonly contrato = signal<DetalheContrato | null>(null);
  protected readonly carregando = signal(true);
  protected readonly erro = signal('');
  protected readonly passo = signal(1); // 1–4

  // Passo 1: busca do contrato origem + seleção de grupos
  protected origemNumero = '';
  protected origemId = '';
  protected readonly previaCarregando = signal(false);
  protected readonly previa = signal<PreviaAbsorcao | null>(null);
  protected readonly grupos = signal<GrupoUi[]>([]);
  protected readonly secoes = SECOES;

  // Passo 2: tratamento do número
  protected numeroModo: NumeroModoAbsorcao = 'manter_provisorio';
  protected excluirOrigem = false;

  // Passo 3: justificativa
  protected justificativa = '';

  // Passo 4: confirmação
  protected readonly confirmacaoTimer = signal(5);
  private intervaloTimer: ReturnType<typeof setInterval> | undefined;
  protected readonly salvando = signal(false);

  ngOnInit(): void {
    this.api.consultar(this.id()).subscribe({
      next: (c) => { this.contrato.set(c); this.carregando.set(false); },
      error: () => { this.erro.set('Não foi possível carregar o contrato.'); this.carregando.set(false); },
    });
  }

  // --- Passo 1 ---

  buscarPrevia(): void {
    if (!this.origemId.trim()) return;
    this.previaCarregando.set(true);
    this.previa.set(null);
    const dados = this._buildGravacao(['dados_gerais', 'numero', 'sei', 'equipe', 'portarias', 'notas_empenho', 'competencias', 'reajustes', 'repactuacoes', 'prorrogacoes', 'alteracoes', 'itens', 'checklists', 'diario', 'documentos']);
    dados.contrato_origem_id = this.origemId.trim();
    this.api.previaAbsorcao(this.id(), dados).subscribe({
      next: (p) => {
        this.previa.set(p);
        // Monta a lista de grupos com estado UI
        this.grupos.set(p.contagens.map((c): GrupoUi => ({
          grupo: c.grupo,
          rotulo: c.rotulo,
          secao: c.secao,
          qtdOrigem: c.quantidade_origem,
          qtdDestino: c.quantidade_destino,
          destinoTemDados: c.destino_tem_dados,
          // Padrão: marcar grupos com dados no origem e sem dados no destino
          selecionado: c.quantidade_origem > 0 && !c.destino_tem_dados,
        })));
        this.previaCarregando.set(false);
      },
      error: (e) => {
        this.previaCarregando.set(false);
        this.dialogos.mostrarErro(e, 'Não foi possível buscar o contrato origem');
      },
    });
  }

  gruposDaSecao(secao: string): GrupoUi[] {
    return this.grupos().filter(g => g.secao === secao);
  }

  todosSecaoSelecionados(secao: string): boolean {
    return this.gruposDaSecao(secao).every(g => g.selecionado);
  }

  toggleSecao(secao: string, marcar: boolean): void {
    this.grupos.update(gs => gs.map(g => g.secao === secao ? { ...g, selecionado: marcar } : g));
  }

  toggleTudo(marcar: boolean): void {
    this.grupos.update(gs => gs.map(g => ({ ...g, selecionado: marcar })));
  }

  gruposCount(secao: string): string {
    const todos = this.gruposDaSecao(secao);
    const sel = todos.filter(g => g.selecionado).length;
    return `${sel} de ${todos.length} selecionados`;
  }

  gruposSelecionados(): string[] {
    return this.grupos().filter(g => g.selecionado).map(g => g.grupo);
  }

  podeAvancarP1(): boolean {
    return !!this.previa() && this.gruposSelecionados().length > 0;
  }

  // --- Passo 2 (número) ---

  grupoNumeroSelecionado(): boolean {
    return this.grupos().some(g => g.grupo === 'numero' && g.selecionado);
  }

  podeAvancarP2(): boolean {
    // Se "numero" não está selecionado, pulo direto o passo 2 (número_modo = manter_provisorio)
    if (!this.grupoNumeroSelecionado()) return true;
    // Se selecionou numero, precisa definir o modo
    return this.numeroModo !== 'manter_provisorio';
  }

  // --- Passo 4: timer e confirmação ---

  iniciarTimer(): void {
    this.confirmacaoTimer.set(5);
    this.intervaloTimer = setInterval(() => {
      this.confirmacaoTimer.update(v => {
        if (v <= 1) { clearInterval(this.intervaloTimer); return 0; }
        return v - 1;
      });
    }, 1000);
  }

  avancarPara(passo: number): void {
    if (passo === 4) this.iniciarTimer();
    this.passo.set(passo);
  }

  confirmar(): void {
    if (this.confirmacaoTimer() > 0 || this.salvando()) return;
    this.salvando.set(true);
    const dados = this._buildGravacao(this.gruposSelecionados());
    this.api.aplicarAbsorcao(this.id(), dados).subscribe({
      next: () => {
        this.router.navigate(['/contratos', this.id()]);
      },
      error: (e) => {
        this.salvando.set(false);
        this.dialogos.mostrarErro(e, 'Não foi possível executar a absorção');
      },
    });
  }

  private _buildGravacao(grupos: string[]): GravacaoAbsorcao {
    return {
      contrato_origem_id: this.origemId.trim(),
      grupos,
      numero_modo: this.grupoNumeroSelecionado() ? this.numeroModo : 'manter_provisorio',
      excluir_origem: this.excluirOrigem,
      justificativa: this.justificativa.trim(),
    };
  }

  protected get previaAviso() {
    return this.previa()?.avisos ?? [];
  }
}
