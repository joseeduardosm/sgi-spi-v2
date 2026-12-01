// Criado por José Eduardo Santana Martins
// Este arquivo serve para a página do bem: dados, edição, fotos, histórico por campo, linha do tempo, trajeto e ações (movimentar, ajustar local, devolver a Ativo).
import { DatePipe } from '@angular/common';
import { Component, DestroyRef, inject, input, OnDestroy, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { catchError, debounceTime, of, Subject, switchMap } from 'rxjs';

import { DialogosService } from '../../shared/servicos/dialogos.service';
import { classeMarcador } from '../tarefas/marcadores.paleta';
import { CabecalhoPatrimonioComponent } from './cabecalho-patrimonio.component';
import { montarChapa, separarChapa } from './chapa-prefixo';
import { LeitorCodigoComponent } from './leitor-codigo.component';
import { RedeDoBemComponent } from '../rede/rede-do-bem.component';
import { PatrimonioApiService } from './patrimonio-api.service';
import { PatrimonioEstadoService } from './patrimonio-estado.service';
import { Bem, ChamadoBem, CategoriaTI, COR_SITUACAO, DadosBem, Evento, PerifericoLeitura, ROTULOS_CONSERVACAO, ROTULOS_GARANTIA, ROTULOS_SITUACAO, rotuloCategoria } from './patrimonio.models';
import { SeletorSalaComponent } from './seletor-sala.component';
import { BuscaBemComponent } from './busca-bem.component';

import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
type Aba = 'dados' | 'linha' | 'trajeto' | 'chamados';

const ROTULOS_CAMPO: Record<string, string> = {
  chapa: 'Chapa', descricao: 'Descrição', conservacao: 'Conservação', situacao: 'Situação', origem: 'Origem', grupo_id: 'Grupo', uge: 'UGE', ua: 'UA', divisao: 'Divisão',
  valor_aquisicao: 'Valor de aquisição', valor_atual: 'Valor atual', data_aquisicao: 'Data de aquisição', garantia_meses: 'Meses de garantia', marca: 'Marca', modelo: 'Modelo',
  numero_serie: 'Número de série', nota_fiscal: 'Nota fiscal', fornecedor: 'Fornecedor', observacoes: 'Observações', localizacao: 'Sala', responsavel: 'Responsável', fotos: 'Fotos',
  categoria_ti_id: 'Categoria TI', ip: 'Endereço IP', mac: 'Endereço MAC',
};
const ROTULOS_EVENTO: Record<string, string> = {
  cadastrou: 'Cadastrado', alterou: 'Alterado', moveu: 'Movimentado', ajustou_local: 'Local ajustado', localizou: 'Localizado', responsavel: 'Responsável', classificou: 'Classificado', classificacao_pendente: 'Classificação pendente',
  classificacao_recusada: 'Classificação recusada', reverteu: 'Devolvido a Ativo', baixou: 'Baixado', baixa_recusada: 'Baixa recusada', nao_chegou: 'Não chegou ao destino',
};
const CAMPOS_EDITAVEIS = ['chapa', 'descricao', 'conservacao', 'situacao', 'origem', 'grupo_id', 'uge', 'ua', 'divisao', 'valor_aquisicao', 'valor_atual', 'data_aquisicao', 'garantia_meses', 'marca', 'modelo', 'numero_serie', 'nota_fiscal', 'fornecedor', 'observacoes', 'categoria_ti_id', 'ip', 'mac', 'ram_tipo', 'ram_qtd', 'processador', 'armazenamento_tipo', 'armazenamento_qtd'] as const;

// Tipos e tamanhos de RAM e armazenamento para os chips clicáveis no formulário de edição
const E_RAM_TIPOS = ['DDR3', 'DDR4', 'DDR5', 'LPDDR4', 'LPDDR5'] as const;
const E_RAM_CLOCKS: Record<string, string[]> = {
  DDR3: ['1333 MHz', '1600 MHz', '1866 MHz', '2133 MHz'],
  DDR4: ['2133 MHz', '2400 MHz', '2666 MHz', '3200 MHz', '3600 MHz', '4000 MHz'],
  DDR5: ['4800 MHz', '5200 MHz', '5600 MHz', '6000 MHz', '6400 MHz'],
  LPDDR4: ['2133 MHz', '2400 MHz', '3200 MHz', '4267 MHz'],
  LPDDR5: ['5500 MHz', '6400 MHz', '7500 MHz'],
};
const E_RAM_QTDS = ['4 GB', '8 GB', '16 GB', '32 GB', '64 GB'];
const E_ARM_TIPOS = ['HDD', 'SSD SATA', 'SSD NVMe'] as const;
const E_ARM_QTDS: Record<string, string[]> = {
  HDD: ['500 GB', '1 TB', '2 TB', '4 TB', '6 TB', '8 TB'],
  'SSD SATA': ['120 GB', '240 GB', '480 GB', '960 GB', '2 TB'],
  'SSD NVMe': ['256 GB', '512 GB', '1 TB', '2 TB', '4 TB'],
};

/** `/patrimonio/bens/:bemId`. */
@Component({
  selector: 'app-detalhe-bem',
  imports: [EsqueletoComponent, FormsModule, RouterLink, DatePipe, CabecalhoPatrimonioComponent, SeletorSalaComponent, LeitorCodigoComponent, RedeDoBemComponent, BuscaBemComponent],
  template: `
    <app-cabecalho-patrimonio [titulo]="bem() ? 'Bem ' + bem()!.rotulo : 'Bem'" [descricao]="bem()?.descricao ?? ''" />
    @if (bem(); as b) {
      <section class="painel-gestao patrimonio" [class.pat-compacto]="editando()" [class.pat-formulario]="editando()">
        <div class="pat-topo-bem">
          <span class="pat-marcadores">
            <span [class]="marcador(cores[b.situacao])">{{ situacoes[b.situacao] }}@if (b.categoria_inservivel) { · {{ rotuloCategoria(b.categoria_inservivel) }} }</span>
            @if (b.classificacao_pendente) { <span [class]="marcador(3)">Classificação pendente</span> }
            @if (b.em_movimentacao) { <span [class]="marcador(4)">Em movimentação</span> }
            @if (b.dados_contabeis_pendentes) { <span [class]="marcador(0)">Dados contábeis pendentes</span> }
          </span>
          <div class="pat-acoes">
            @if (b.situacao !== 'baixado') {
              @if (estado.podeOperar()) {
                <button type="button" class="acao-secundaria" (click)="editando() ? cancelarEdicao() : editar(b)">{{ editando() ? 'Cancelar edição' : 'Editar' }}</button>
                <a class="acao-primaria" [routerLink]="['/patrimonio/movimentacoes/nova']" [queryParams]="{ bem: b.id }">Movimentar</a>
              }
              @if (estado.podeAdministrar()) { <button type="button" class="acao-secundaria" (click)="ajustando.set(!ajustando())">Ajustar local</button> }
              @if (estado.podeAdministrar() && (b.situacao === 'inservivel' || b.situacao === 'extraviado')) {
                <button type="button" class="acao-secundaria" (click)="revertendo.set(!revertendo())">Devolver a Ativo</button>
              }
            }
            @if (estado.podeExcluirBem()) {
              <button type="button" class="acao-perigo acao-pequena" (click)="excluirBem(b)">Excluir bem</button>
            }
          </div>
        </div>
        @for (a of b.avisos; track a) { <p class="pat-aviso">{{ a }}</p> }

        @if (ajustando()) {
          <div class="pat-painel-acao">
            <strong>Ajustar o local sem movimentação</strong>
            <app-seletor-sala nome="ajuste" [leitor]="true" [valor]="novaSala" (valorChange)="novaSala = $event" [excluir]="[b.localizacao_id]" [soDeposito]="b.situacao === 'inservivel'" />
            <label for="aj-motivo">Motivo (obrigatório; fica no histórico)</label>
            <input id="aj-motivo" name="motivo-ajuste" [(ngModel)]="motivoAjuste" />
            <button type="button" class="acao-primaria" [disabled]="!novaSala || !motivoAjuste.trim()" (click)="ajustarLocal(b)">Ajustar local</button>
          </div>
        }
        @if (revertendo()) {
          <div class="pat-painel-acao">
            <strong>Devolver o bem a Ativo</strong>
            @if (b.situacao === 'extraviado') { <label>Sala onde foi encontrado *</label><app-seletor-sala nome="achado" [leitor]="true" [valor]="novaSala" (valorChange)="novaSala = $event" /> }
            <label for="rv-just">Justificativa (mínimo de 10 caracteres)</label>
            <textarea id="rv-just" name="justificativa-reversao" rows="3" [(ngModel)]="justificativa"></textarea>
            <button type="button" class="acao-primaria" [disabled]="justificativa.trim().length < 10 || (b.situacao === 'extraviado' && !novaSala)" (click)="reverter(b)">Devolver a Ativo</button>
          </div>
        }

        <nav class="pat-abas" aria-label="Seções do bem">
          <button type="button" [class.ativa]="aba() === 'dados'" (click)="aba.set('dados')">Dados</button>
          <button type="button" [class.ativa]="aba() === 'linha'" (click)="abrirAba('linha')">Linha do tempo</button>
          <button type="button" [class.ativa]="aba() === 'trajeto'" (click)="abrirAba('trajeto')">Trajeto</button>
          <button type="button" [class.ativa]="aba() === 'chamados'" (click)="abrirAba('chamados')">Chamados@if (chamadosBem().length) { <span class="pat-aba-contador">{{ chamadosBem().length }}</span> }</button>
        </nav>

        @if (aba() === 'dados') {
          @if (editando()) {
            <!-- Mesmo desenho da tela de adicionar: TI primeiro, identificação, descrição, botões de escolha e "Mais dados" -->
            <div class="grade-formulario pat-edicao">
              <!-- Toggle TI: aparece antes de Identificação para o analista saber logo se é TI -->
              <div class="ocupa-duas linha-caixas">
                <label><input type="checkbox" name="equipamento_ti_edit" [ngModel]="ehTIEditando()" (ngModelChange)="alterarTIEditando($event)" /> Equipamento de TI</label>
              </div>
              @if (ehTIEditando()) {
                <div class="ocupa-duas"><label for="e-cateti">Categoria TI *</label>
                  <select id="e-cateti" name="categoria_ti_id" [ngModel]="e['categoria_ti_id']" (ngModelChange)="eAoTrocarCategoriaTI($event)" required>
                    <option value="">Escolha a categoria</option>
                    @for (c of categoriasTI(); track c.id) { <option [value]="c.id">{{ c.nome }}</option> }
                  </select></div>
                @if (categoriaTIEditada(); as cat) {
                  @if (cat.exige_specs_txt) {
                    <div class="ocupa-duas">
                      <a class="acao-secundaria acao-pequena" href="/assets/inventario_v2.bat" download="inventario_v2.bat">Baixar .bat</a>
                      <input #eInputSpecs type="file" accept=".txt" hidden (change)="eImportarSpecs($event)" />
                      <button type="button" class="acao-secundaria acao-pequena" (click)="eInputSpecs.click()">Importar especificações (.txt)</button>
                      <small class="dica">Execute o .bat no computador inventariado, depois importe o arquivo .txt gerado.</small>
                    </div>
                  }
                  <!-- Marca com autocompletar (igual à descrição) -->
                  <div class="pat-campo-sugestoes">
                    <label for="e-marca">Marca{{ cat.exige_marca ? ' *' : '' }}</label>
                    <input id="e-marca" name="marca" maxlength="80" autocomplete="off" [required]="cat.exige_marca" [ngModel]="e['marca']" (ngModelChange)="eDigitouMarca($event)" />
                    @if (eSugestoesMarca().length) {
                      <ul class="pat-sugestoes">
                        @for (s of eSugestoesMarca(); track s) { <li (mousedown)="$event.preventDefault()" (click)="eUsarSugestao('marca', s)">{{ s }}</li> }
                      </ul>
                    }
                  </div>
                  <!-- Modelo com autocompletar, filtrado por categoria TI + marca -->
                  <div class="pat-campo-sugestoes">
                    <label for="e-modelo">Modelo{{ cat.exige_modelo ? ' *' : '' }}</label>
                    <input id="e-modelo" name="modelo" maxlength="80" autocomplete="off" [required]="cat.exige_modelo" [ngModel]="e['modelo']" (ngModelChange)="eDigitouModelo($event)" (focus)="eFocarModelo()" />
                    @if (eSugestoesModelo().length) {
                      <ul class="pat-sugestoes">
                        @for (s of eSugestoesModelo(); track s) { <li (mousedown)="$event.preventDefault()" (click)="eUsarSugestao('modelo', s)">{{ s }}</li> }
                      </ul>
                    }
                  </div>
                  @if (cat.exige_ip) {
                    <div><label for="e-ip">Endereço IP *</label>
                      <input id="e-ip" name="ip" maxlength="45" inputmode="text" autocomplete="off" placeholder="Ex.: 192.168.1.100" required [(ngModel)]="e['ip']" /></div>
                  }
                  @if (cat.exige_mac) {
                    <div><label for="e-mac">Endereço MAC *</label>
                      <input id="e-mac" name="mac" maxlength="17" inputmode="text" autocomplete="off" placeholder="AA:BB:CC:DD:EE:FF" required [ngModel]="e['mac']" (input)="formatarMacEdicao($event)" /></div>
                  }
                  @if (cat.exige_ram) {
                    <!-- Tipo de RAM: botões clicáveis -->
                    <div class="ocupa-duas">
                      <label id="e-ram-tipo-rotulo">Tipo de RAM *</label>
                      <div class="pat-segmentado envolve" role="radiogroup" aria-labelledby="e-ram-tipo-rotulo">
                        @for (t of eRamTipos; track t) {
                          <button type="button" role="radio" [class.ativo]="eRamTipoBase() === t" [attr.aria-checked]="eRamTipoBase() === t" (click)="eSelecionarRamTipo(t)">{{ t }}</button>
                        }
                      </div>
                      @if (eRamTipoBase() && eClocksDisponiveis().length) {
                        <div class="pat-segmentado secundario" role="radiogroup" aria-label="Clock de RAM">
                          @for (cl of eClocksDisponiveis(); track cl) {
                            <button type="button" role="radio" [class.ativo]="eRamClock() === cl" [attr.aria-checked]="eRamClock() === cl" (click)="eSelecionarRamClock(cl)">{{ cl }}</button>
                          }
                        </div>
                      }
                    </div>
                    <!-- Quantidade de RAM: botões clicáveis -->
                    <div>
                      <label id="e-ram-qtd-rotulo">Quantidade de RAM *</label>
                      <div class="pat-segmentado envolve" role="radiogroup" aria-labelledby="e-ram-qtd-rotulo">
                        @for (q of eRamQtds; track q) {
                          <button type="button" role="radio" [class.ativo]="e['ram_qtd'] === q" [attr.aria-checked]="e['ram_qtd'] === q" (click)="e['ram_qtd'] = e['ram_qtd'] === q ? null : q">{{ q }}</button>
                        }
                      </div>
                    </div>
                  }
                  @if (cat.exige_processador) {
                    <div class="ocupa-duas"><label for="e-processador">Processador *</label>
                      <input id="e-processador" name="processador" maxlength="120" placeholder="Ex.: Intel Core i5-12400" required [(ngModel)]="e['processador']" /></div>
                  }
                  @if (cat.exige_armazenamento) {
                    <!-- Tipo de armazenamento: botões clicáveis -->
                    <div>
                      <label id="e-arm-tipo-rotulo">Tipo de armazenamento *</label>
                      <div class="pat-segmentado envolve" role="radiogroup" aria-labelledby="e-arm-tipo-rotulo">
                        @for (t of eArmTipos; track t) {
                          <button type="button" role="radio" [class.ativo]="eArmTipo() === t" [attr.aria-checked]="eArmTipo() === t" (click)="eSelecionarArmTipo(t)">{{ t }}</button>
                        }
                      </div>
                    </div>
                    <!-- Capacidade: botões filtrados pelo tipo -->
                    <div>
                      <label id="e-arm-qtd-rotulo">Capacidade *</label>
                      <div class="pat-segmentado envolve" role="radiogroup" aria-labelledby="e-arm-qtd-rotulo">
                        @for (sz of eTamanhoArmDisponiveis(); track sz) {
                          <button type="button" role="radio" [class.ativo]="e['armazenamento_qtd'] === sz" [attr.aria-checked]="e['armazenamento_qtd'] === sz" (click)="e['armazenamento_qtd'] = e['armazenamento_qtd'] === sz ? null : sz">{{ sz }}</button>
                        }
                        @if (!eArmTipo()) { <span style="font-size:12px;opacity:.7">Escolha o tipo primeiro</span> }
                      </div>
                    </div>
                  }
                }
              }
              <fieldset class="ocupa-duas pat-identificacao">
                <legend>Identificação * <small>(chapa <b>ou</b> série)</small></legend>
                <div class="pat-identificacao-campos">
                  <div><label for="e-chapa">Chapa</label>
                    <div class="pat-entrada-com-acao">
                      <select name="prefixo" aria-label="Prefixo da chapa" class="pat-prefixo" [(ngModel)]="prefixo">
                        <option value="">Sem prefixo</option>
                        @for (p of estado.prefixos(); track p.id) { <option [value]="p.codigo">{{ p.codigo }}</option> }
                      </select>
                      <input id="e-chapa" name="chapa" maxlength="60" autocomplete="off" inputmode="text" placeholder="Número (ex.: 231)" [(ngModel)]="numero" />
                      <button type="button" class="pat-leitor" aria-label="Ler o código da chapa com a câmera" title="Ler código com a câmera" (click)="lendo.set('chapa')">
                        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2M7 12h10" /></svg></button>
                    </div>
                    @if (chapaFinal() && chapaFinal() !== numero.trim()) { <small class="dica">A chapa ficará <b>{{ chapaFinal() }}</b>.</small> }</div>
                  <div><label for="e-serie">Número de série</label>
                    <div class="pat-entrada-com-acao">
                      <input id="e-serie" name="numero_serie" maxlength="80" autocomplete="off" placeholder="Digite ou leia o código" [(ngModel)]="e['numero_serie']" />
                      <button type="button" class="pat-leitor" aria-label="Ler o código do número de série com a câmera" title="Ler código com a câmera" (click)="lendo.set('serie')">
                        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2M7 12h10" /></svg></button>
                    </div></div>
                </div>
              </fieldset>
              <div class="ocupa-duas"><label for="e-descricao">Descrição do material{{ ehTIEditando() ? '' : ' *' }}</label>
                <input id="e-descricao" name="descricao" maxlength="300" autocomplete="off" [(ngModel)]="e['descricao']" [required]="!ehTIEditando()" /></div>
              <div class="ocupa-duas"><label id="e-conservacao-rotulo">Estado de conservação *</label>
                <div class="pat-segmentado cinco" role="radiogroup" aria-labelledby="e-conservacao-rotulo">
                  @for (c of conservacoes; track c[0]) {
                    <button type="button" role="radio" [class.ativo]="e['conservacao'] === +c[0]" [attr.aria-checked]="e['conservacao'] === +c[0]" (click)="e['conservacao'] = +c[0]"><b>{{ c[0] }}</b><small>{{ c[1] }}</small></button>
                  }
                </div></div>
              <div><label id="e-situacao-rotulo">Situação *</label>
                <div class="pat-segmentado" role="radiogroup" aria-labelledby="e-situacao-rotulo">
                  <button type="button" role="radio" [disabled]="!situacaoEditavel(b)" [class.ativo]="e['situacao'] === 'ativo'" [attr.aria-checked]="e['situacao'] === 'ativo'" (click)="e['situacao'] = 'ativo'">Ativo</button>
                  <button type="button" role="radio" [disabled]="!situacaoEditavel(b)" [class.ativo]="e['situacao'] === 'em_manutencao'" [attr.aria-checked]="e['situacao'] === 'em_manutencao'" (click)="e['situacao'] = 'em_manutencao'">Manutenção</button>
                </div></div>
              <div><label id="e-origem-rotulo">Origem *</label>
                <div class="pat-segmentado" role="radiogroup" aria-labelledby="e-origem-rotulo">
                  <button type="button" role="radio" [class.ativo]="e['origem'] === 'proprio'" [attr.aria-checked]="e['origem'] === 'proprio'" (click)="e['origem'] = 'proprio'">Próprio</button>
                  <button type="button" role="radio" [class.ativo]="e['origem'] === 'terceiros'" [attr.aria-checked]="e['origem'] === 'terceiros'" (click)="e['origem'] = 'terceiros'">Terceiros</button>
                </div></div>
            </div>
            <details class="pat-mais-dados">
              <summary>Mais dados (opcionais)</summary>
              <div class="grade-formulario">
                <div><label for="e-grupo">Grupo de material</label>
                  <select id="e-grupo" name="grupo" [(ngModel)]="e['grupo_id']"><option [ngValue]="null">Sem grupo</option>@for (g of estado.grupos(); track g.id) { <option [value]="g.id">{{ g.nome }}</option> }</select></div>
                <div><label for="e-uge">UGE</label><input id="e-uge" name="uge" maxlength="40" [(ngModel)]="e['uge']" /></div>
                <div><label for="e-ua">UA</label><input id="e-ua" name="ua" maxlength="40" [(ngModel)]="e['ua']" /></div>
                <div><label for="e-divisao">Divisão</label><input id="e-divisao" name="divisao" maxlength="80" [(ngModel)]="e['divisao']" /></div>
                <div><label for="e-aquisicao">Valor de aquisição (R$)</label><input id="e-aquisicao" name="valor_aquisicao" inputmode="decimal" placeholder="0,00" [(ngModel)]="e['valor_aquisicao']" /></div>
                <div><label for="e-atual">Valor atual (R$)</label><input id="e-atual" name="valor_atual" inputmode="decimal" placeholder="0,00" [(ngModel)]="e['valor_atual']" /></div>
                <div><label for="e-data">Data de aquisição</label><input id="e-data" name="data_aquisicao" type="date" [(ngModel)]="e['data_aquisicao']" /></div>
                <div><label for="e-garantia">Meses de garantia</label><input id="e-garantia" name="garantia_meses" type="number" inputmode="numeric" min="0" [(ngModel)]="e['garantia_meses']" /></div>
                @if (!ehTIEditando()) {
                  <div><label for="e-marca">Marca</label><input id="e-marca" name="marca" maxlength="80" [(ngModel)]="e['marca']" /></div>
                  <div><label for="e-modelo">Modelo</label><input id="e-modelo" name="modelo" maxlength="80" [(ngModel)]="e['modelo']" /></div>
                }
                <div><label for="e-nf">Nota fiscal</label><input id="e-nf" name="nota_fiscal" maxlength="60" [(ngModel)]="e['nota_fiscal']" /></div>
                <div class="ocupa-duas"><label for="e-fornecedor">Fornecedor</label><input id="e-fornecedor" name="fornecedor" maxlength="200" [(ngModel)]="e['fornecedor']" /></div>
                <div class="ocupa-duas"><label for="e-obs">Observações</label><textarea id="e-obs" name="observacoes" rows="3" [(ngModel)]="e['observacoes']"></textarea></div>
              </div>
            </details>
            @if (ehTIEditando() && categoriaTIEditada()?.permite_ter_perifericos) {
              <div class="pat-secao-perifericos">
                <h4>Periféricos ({{ perifericos().length }})</h4>
                @if (perifericos().length) {
                  <ul class="pat-fila-perifericos">
                    @for (p of perifericos(); track p.id) {
                      <li>
                        <span><strong class="texto-codigo">{{ p.rotulo }}</strong> · {{ p.descricao }}</span>
                        <button type="button" class="acao-recusar acao-pequena" (click)="eDesconectarPeriferico(p, b)">Remover</button>
                      </li>
                    }
                  </ul>
                } @else {
                  <p class="estado-vazio" style="font-size:.8rem;margin-top:4px">Nenhum periférico conectado.</p>
                }
                <div class="pat-busca-periferico" style="margin-top:10px">
                  <app-busca-bem [(texto)]="eBuscaPerif" nome="perif-edit" placeholder="Adicionar periférico por chapa ou série" (escolhido)="eAoEscolherPeriferico($event, b)" (enviar)="eAoNaoEncontrarPeriferico($event, b)" />
                </div>
              </div>
            }

            @if (eModalPerifAberto()) {
              <div class="fundo-modal" (click)="eFecharModalPerif()" animate.leave="mov-fundo-sai"></div>
              <div class="modal-portal modal-periferico" role="dialog" aria-modal="true" animate.leave="mov-modal-sai">
                <header>
                  <h2>{{ eModalPerifModo() === 'categorizar' ? 'Definir categoria do periférico' : 'Registrar periférico' }}</h2>
                  <p>{{ eModalPerifModo() === 'categorizar' ? 'Este bem ainda não tem categoria TI definida.' : 'Bem não encontrado. Informe os dados para criá-lo.' }}</p>
                </header>
                <div class="grade-formulario">
                  @if (eModalPerifModo() !== 'criar') {
                    <div class="ocupa-duas">
                      <p style="margin:0;font-size:.875rem"><strong class="texto-codigo">{{ eModalPerifBemEncontrado()?.rotulo }}</strong> · {{ eModalPerifBemEncontrado()?.descricao }}</p>
                    </div>
                  }
                  <div class="ocupa-duas">
                    <label for="ep-cat">Categoria TI *</label>
                    <select id="ep-cat" name="ep_categoria" [(ngModel)]="eModalPerifCategoriaId" (ngModelChange)="eModalPerifArmQtd = ''">
                      <option value="">Escolha a categoria</option>
                      @for (c of categoriasTI(); track c.id) { @if (c.permite_ser_periferico) { <option [value]="c.id">{{ c.nome }}</option> } }
                    </select>
                  </div>
                  @if (eModalPerifCatObj(); as cat) {
                    @if (cat.exige_marca || cat.exige_modelo) {
                      <div>
                        <label for="ep-marca">Marca{{ cat.exige_marca ? ' *' : '' }}</label>
                        <input id="ep-marca" name="ep_marca" maxlength="80" autocomplete="off" [(ngModel)]="eModalPerifMarca" />
                      </div>
                      <div>
                        <label for="ep-modelo">Modelo{{ cat.exige_modelo ? ' *' : '' }}</label>
                        <input id="ep-modelo" name="ep_modelo" maxlength="80" autocomplete="off" [(ngModel)]="eModalPerifModelo" />
                      </div>
                    }
                    @if (cat.exige_ip) {
                      <div class="ocupa-duas">
                        <label for="ep-ip">Endereço IP *</label>
                        <input id="ep-ip" name="ep_ip" maxlength="45" autocomplete="off" placeholder="192.168.1.100" [(ngModel)]="eModalPerifIp" />
                      </div>
                    }
                    @if (cat.exige_mac) {
                      <div class="ocupa-duas">
                        <label for="ep-mac">Endereço MAC *</label>
                        <input id="ep-mac" name="ep_mac" maxlength="17" autocomplete="off" placeholder="AA:BB:CC:DD:EE:FF" [(ngModel)]="eModalPerifMac" />
                      </div>
                    }
                    @if (cat.exige_processador) {
                      <div class="ocupa-duas">
                        <label for="ep-proc">Processador *</label>
                        <input id="ep-proc" name="ep_proc" maxlength="120" placeholder="Ex.: Intel Core i5-12400" [(ngModel)]="eModalPerifProcessador" />
                      </div>
                    }
                    @if (cat.exige_ram) {
                      <div>
                        <label for="ep-ram-tipo">Tipo de RAM *</label>
                        <select id="ep-ram-tipo" name="ep_ram_tipo" [(ngModel)]="eModalPerifRamTipo">
                          <option value="">Escolha</option>
                          @for (t of eRamTipos; track t) { <option [value]="t">{{ t }}</option> }
                        </select>
                      </div>
                      <div>
                        <label for="ep-ram-qtd">Quantidade de RAM *</label>
                        <select id="ep-ram-qtd" name="ep_ram_qtd" [(ngModel)]="eModalPerifRamQtd">
                          <option value="">Escolha</option>
                          @for (q of eRamQtds; track q) { <option [value]="q">{{ q }}</option> }
                        </select>
                      </div>
                    }
                    @if (cat.exige_armazenamento) {
                      <div>
                        <label for="ep-arm-tipo">Tipo de armazenamento *</label>
                        <select id="ep-arm-tipo" name="ep_arm_tipo" [(ngModel)]="eModalPerifArmTipo" (ngModelChange)="eModalPerifArmQtd = ''">
                          <option value="">Escolha</option>
                          @for (t of eArmTipos; track t) { <option [value]="t">{{ t }}</option> }
                        </select>
                      </div>
                      <div>
                        <label for="ep-arm-qtd">Capacidade *</label>
                        <select id="ep-arm-qtd" name="ep_arm_qtd" [(ngModel)]="eModalPerifArmQtd">
                          <option value="">Escolha</option>
                          @for (s of eModalPerifArmQtds(); track s) { <option [value]="s">{{ s }}</option> }
                        </select>
                      </div>
                    }
                  }
                </div>
                <footer class="acoes-formulario">
                  <button type="button" class="acao-secundaria" [disabled]="eSalvandoModalPerif()" (click)="eFecharModalPerif()">Cancelar</button>
                  <button type="button" class="acao-primaria" [class.carregando]="eSalvandoModalPerif()" [disabled]="eSalvandoModalPerif() || !eModalPerifCategoriaId || !eModalPerifCamposValidos()" (click)="eConfirmarModalPerif(b)">
                    {{ eSalvandoModalPerif() ? 'Salvando…' : 'Salvar e adicionar' }}
                  </button>
                </footer>
              </div>
            }

            <div class="pat-barra-inferior"><button type="button" class="acao-secundaria" (click)="cancelarEdicao()">Cancelar</button><button type="button" class="acao-primaria" [disabled]="!edicaoValida()" (click)="salvarEdicao(b)">Salvar alterações</button></div>
            @if (lendo(); as campo) {
              <app-leitor-codigo [mensagem]="campo === 'serie' ? 'Aponte a câmera para o código de barras do número de série' : 'Aponte a câmera para o QR code ou código de barras da chapa'"
                                 (lido)="lerCodigo(campo, $event)" (fechar)="lendo.set(null)" />
            }
          } @else {
            <dl class="pat-dados">
              @for (d of dadosVisiveis(b); track d.campo) {
                <div><dt>{{ d.rotulo }}@if (d.campo) { <button type="button" class="pat-historico-campo" [attr.aria-label]="'Histórico de ' + d.rotulo" title="Histórico deste campo" (click)="historicoDoCampo(b, d.campo)">⟲</button> }</dt><dd>{{ d.valor || '—' }}</dd></div>
              }
            </dl>
            @if (dadosSam(b); as linhas) {
              <h3 class="pat-subtitulo">Dados do SAM</h3>
              <dl class="pat-dados">
                @for (d of linhas; track d.rotulo) { <div><dt>{{ d.rotulo }}</dt><dd>{{ d.valor || '—' }}</dd></div> }
              </dl>
            }
            @if (campoAberto(); as c) {
              <div class="pat-painel-acao">
                <strong>Histórico: {{ rotulosCampo[c] ?? c }}</strong>
                @for (ev of historicoCampo(); track ev.id) { <p class="pat-evento-curto">{{ ev.ocorrido_em | date: 'dd/MM/yyyy HH:mm' }} · {{ ev.autor_nome }}: <s>{{ ev.valor_anterior || '—' }}</s> → <b>{{ ev.valor_novo || '—' }}</b></p> }
                @empty { <p class="estado-vazio">Este campo ainda não foi alterado.</p> }
              </div>
            }
          }

          <!-- Rede: em qual switch e porta o bem está ligado (só para quem tem acesso à Rede) -->
          <app-rede-do-bem [bemId]="b.id" />

          <!-- Seção TI: exibida quando o bem tem uma categoria TI definida -->
          @if (b.categoria_ti_id) {
            <h3 class="pat-subtitulo">TI · {{ b.categoria_ti_nome }}</h3>
            <dl class="pat-dados">
              @if (b.ip) { <div><dt>Endereço IP</dt><dd class="texto-codigo">{{ b.ip }}</dd></div> }
              @if (b.mac) { <div><dt>Endereço MAC</dt><dd class="texto-codigo">{{ b.mac }}</dd></div> }
              @if (b.processador) { <div><dt>Processador</dt><dd>{{ b.processador }}</dd></div> }
              @if (b.ram_tipo) { <div><dt>RAM</dt><dd>{{ b.ram_qtd ? b.ram_qtd + ' · ' : '' }}{{ b.ram_tipo }}</dd></div> }
              @if (b.armazenamento_tipo) { <div><dt>Armazenamento</dt><dd>{{ b.armazenamento_qtd ? b.armazenamento_qtd + ' · ' : '' }}{{ b.armazenamento_tipo }}</dd></div> }
              @if (b.bem_principal_id) {
                <div>
                  <dt>Conectado a</dt>
                  <dd>
                    <a [routerLink]="['/patrimonio/bens', b.bem_principal_id]">{{ b.bem_principal_rotulo }}</a>
                    @if (estado.podeOperar() && b.situacao !== 'baixado') {
                      <button type="button" class="acao-recusar acao-pequena" style="margin-left:.5rem" (click)="desconectar(b)">Desconectar</button>
                    }
                  </dd>
                </div>
              }
            </dl>
            <!-- Botão "Conectar a host" para periféricos que ainda não têm host ou precisam mudar -->
            @if (b.permite_ser_periferico && estado.podeOperar() && b.situacao !== 'baixado') {
              <div class="pat-barra-inferior">
                <button type="button" class="acao-secundaria" (click)="conectandoAHost.set(!conectandoAHost())">
                  {{ conectandoAHost() ? 'Cancelar' : (b.bem_principal_id ? 'Mudar host' : '+ Conectar a host') }}
                </button>
              </div>
              @if (conectandoAHost()) {
                <div class="pat-painel-acao">
                  <strong>{{ b.bem_principal_id ? 'Mudar host de' : 'Conectar' }} {{ b.rotulo }} a um equipamento host</strong>
                  <app-busca-bem [soHosts]="true" [(texto)]="chapaBuscaHost" nome="host-chapa" placeholder="Chapa ou descrição do host" (escolhido)="hostBuscado.set($event)" />
                  @if (hostBuscado(); as h) {
                    <p><strong class="texto-codigo">{{ h.rotulo }}</strong> · {{ h.descricao }} · {{ h.sala_rotulo }}</p>
                    <button type="button" class="acao-primaria" (click)="conectarAHost(b, h)">Conectar</button>
                  }
                </div>
              }
            }

            @if (b.permite_ter_perifericos) {
              <h4 class="pat-subtitulo">Periféricos conectados ({{ perifericos().length }})</h4>
              @if (perifericos().length) {
                <ul class="pat-lista-itens">
                  @for (p of perifericos(); track p.id) {
                    <li>
                      <div>
                        <a [routerLink]="['/patrimonio/bens', p.id]"><strong class="texto-codigo">{{ p.rotulo }}</strong></a>
                        <span>{{ p.descricao }}</span>
                        @if (p.categoria_ti_nome) { <small>{{ p.categoria_ti_nome }}</small> }
                        @if (p.ip || p.mac) { <small class="texto-codigo">{{ p.ip ?? '' }}{{ p.ip && p.mac ? ' · ' : '' }}{{ p.mac ?? '' }}</small> }
                        <small>{{ p.sala_rotulo }}</small>
                      </div>
                    </li>
                  }
                </ul>
              } @else { <p class="estado-vazio">Nenhum periférico conectado.</p> }

              @if (estado.podeOperar() && b.situacao !== 'baixado') {
                <div class="pat-barra-inferior">
                  <button type="button" class="acao-secundaria" (click)="conectandoPeriferico.set(!conectandoPeriferico())">
                    {{ conectandoPeriferico() ? 'Cancelar conexão' : '+ Conectar periférico' }}
                  </button>
                </div>
                @if (conectandoPeriferico()) {
                  <div class="pat-painel-acao">
                    <strong>Conectar periférico</strong>
                    <p>Busque o bem pelo número de patrimônio (chapa) e clique em Conectar. Se a chapa não existir, abre o formulário para criar e conectar na hora.</p>
                    <app-busca-bem [(texto)]="chapaBuscaPeriferico" nome="perif-chapa" placeholder="Chapa do periférico" (escolhido)="bemBuscado.set($event)" (enviar)="buscarPerifericoParaConectar($event)" />
                    @if (bemBuscado(); as p) {
                      <p><strong class="texto-codigo">{{ p.rotulo }}</strong> · {{ p.descricao }} · {{ p.sala_rotulo }}</p>
                      <button type="button" class="acao-primaria" (click)="conectar(b, p)">Conectar</button>
                    }
                    @if (novoPerifericoAberto()) {
                      <hr style="margin:12px 0;border-color:var(--spi-borda)" />
                      <strong>Chapa <span class="texto-codigo">{{ novoPerifericoChapa }}</span> não encontrada — cadastrar novo periférico</strong>
                      <div class="grade-formulario" style="margin-top:8px">
                        <div class="ocupa-duas">
                          <label for="np-desc">Descrição *</label>
                          <input id="np-desc" name="np_descricao" maxlength="300" autocomplete="off" [(ngModel)]="novoPerifericoDescricao" />
                        </div>
                        <div class="ocupa-duas">
                          <label for="np-cat">Categoria TI</label>
                          <select id="np-cat" name="np_categoria" [(ngModel)]="novoPerifericoCategoriaId">
                            <option value="">Sem categoria TI</option>
                            @for (c of categoriasTI(); track c.id) { <option [value]="c.id">{{ c.nome }}</option> }
                          </select>
                        </div>
                      </div>
                      <div class="pat-barra-inferior">
                        <button type="button" class="acao-secundaria" (click)="novoPerifericoAberto.set(false)">Cancelar</button>
                        <button type="button" class="acao-primaria" [disabled]="!novoPerifericoDescricao.trim()" (click)="criarEConectarPeriferico(b)">Criar e conectar</button>
                      </div>
                    }
                  </div>
                }
              }
            }
          }

          <h3 class="pat-subtitulo">Fotos ({{ b.fotos.length }}/3)</h3>
          <div class="pat-fotos">
            @for (f of b.fotos; track f.id) {
              <figure>
                @if (urlsFotos()[f.id]; as u) { <img loading="lazy" decoding="async" [src]="u" [alt]="'Foto de ' + b.rotulo" /> } @else { <app-esqueleto tipo="formulario" [linhas]="5" /> }
                @if (estado.podeOperar() && b.situacao !== 'baixado') { <button type="button" class="acao-recusar acao-pequena" (click)="removerFoto(b, f.id)">Remover</button> }
              </figure>
            }
            @if (estado.podeOperar() && b.fotos.length < 3 && b.situacao !== 'baixado') {
              <label class="pat-adicionar-foto">+ Foto<input type="file" accept="image/*" capture="environment" hidden (change)="enviarFoto(b, $event)" /></label>
            }
          </div>
        }

        @if (aba() === 'linha') {
          <ol class="pat-linha-tempo">
            @for (ev of eventos(); track ev.id) {
              <li><strong>{{ rotulosEvento[ev.tipo] ?? ev.tipo }}</strong><span>{{ ev.ocorrido_em | date: 'dd/MM/yyyy HH:mm' }} · {{ ev.autor_nome }}{{ ev.origem ? ' · ' + ev.origem : '' }}</span>
                @if (ev.campo) { <p>{{ rotulosCampo[ev.campo] ?? ev.campo }}: <s>{{ ev.valor_anterior || '—' }}</s> → <b>{{ ev.valor_novo || '—' }}</b></p> }
                @if (ev.texto) { <p>{{ ev.texto }}</p> }</li>
            } @empty { <p class="estado-vazio">Nenhum evento.</p> }
          </ol>
        }
        @if (aba() === 'trajeto') {
          <ol class="pat-linha-tempo">
            @for (ev of trajeto(); track ev.id) {
              <li><strong>{{ ev.tipo === 'cadastrou' ? 'Cadastrado em ' + (ev.dados?.['sala'] ?? '') : (ev.dados?.['de'] ?? '') + ' → ' + (ev.dados?.['para'] ?? '') }}</strong>
                <span>{{ ev.ocorrido_em | date: 'dd/MM/yyyy HH:mm' }}</span>
                @if (ev.dados?.['solicitante']) { <p>Pediu: {{ ev.dados?.['solicitante'] }} · Autorizou: {{ ev.dados?.['autorizador'] }}@if (ev.dados?.['recebedor']) { · Recebeu: {{ ev.dados?.['recebedor'] }} }</p> }
                @else if (ev.dados?.['autorizador']) { <p>Autorizou: {{ ev.dados?.['autorizador'] }}</p> }
                @if (ev.texto) { <p>{{ ev.texto }}</p> }</li>
            } @empty { <p class="estado-vazio">Nenhum deslocamento.</p> }
          </ol>
        }
        @if (aba() === 'chamados') {
          @if (chamadosBem().length === 0) {
            <p class="estado-vazio">Nenhum chamado vinculado a este bem.</p>
          } @else {
            <table class="tabela-chamados-bem">
              <thead>
                <tr>
                  <th>#</th>
                  <th>Título</th>
                  <th>Serviço</th>
                  <th>Solicitante</th>
                  <th>Situação</th>
                  <th>Aberto em</th>
                </tr>
              </thead>
              <tbody>
                @for (c of chamadosBem(); track c.numero) {
                  <tr [class.chamado-resolvido]="c.solucionado_em">
                    <td><a [routerLink]="['/chamados', c.numero]">#{{ c.numero }}</a></td>
                    <td>{{ c.titulo }}</td>
                    <td>{{ c.servico_nome }}</td>
                    <td>{{ c.solicitante_nome }}</td>
                    <td><span class="pat-badge-status" [attr.data-status]="c.status_base">{{ c.status_base }}</span></td>
                    <td>{{ c.aberto_em | date: 'dd/MM/yyyy' }}</td>
                  </tr>
                }
              </tbody>
            </table>
          }
        }
      </section>
    } @else { <app-esqueleto tipo="formulario" [linhas]="5" /> }
  `,
})
export class DetalheBemComponent implements OnInit, OnDestroy {
  private readonly api = inject(PatrimonioApiService);
  private readonly roteador = inject(Router);
  private readonly dialogos = inject(DialogosService);
  protected readonly estado = inject(PatrimonioEstadoService);

  readonly bemId = input.required<string>();
  protected readonly bem = signal<Bem | null>(null);
  protected readonly aba = signal<Aba>('dados');
  protected readonly eventos = signal<Evento[]>([]);
  protected readonly trajeto = signal<Evento[]>([]);
  protected readonly chamadosBem = signal<ChamadoBem[]>([]);
  protected readonly editando = signal(false);
  /** Controla se a seção TI está expandida no formulário de edição. */
  protected readonly ehTIEditando = signal(false);
  protected readonly ajustando = signal(false);
  protected readonly revertendo = signal(false);
  protected readonly campoAberto = signal<string | null>(null);
  protected readonly historicoCampo = signal<Evento[]>([]);
  protected readonly urlsFotos = signal<Record<string, string>>({});
  protected e: Record<string, unknown> = {};
  /** Chapa em edição: prefixo e número separados (o servidor junta ao salvar). */
  protected prefixo = '';
  protected numero = '';
  /** Campo cuja leitura de código (câmera) está aberta. */
  protected readonly lendo = signal<'chapa' | 'serie' | null>(null);
  protected novaSala = '';
  protected motivoAjuste = '';
  protected justificativa = '';
  // Dados TI: categorias para o seletor de edição, periféricos conectados ao bem e controle do painel de conexão
  protected readonly categoriasTI = signal<CategoriaTI[]>([]);
  protected readonly perifericos = signal<PerifericoLeitura[]>([]);
  protected readonly conectandoPeriferico = signal(false);
  protected chapaBuscaPeriferico = '';
  protected readonly bemBuscado = signal<Bem | null>(null);

  // Chips de RAM e armazenamento para o formulário de edição
  protected readonly eRamTipos = E_RAM_TIPOS;
  protected readonly eRamQtds = E_RAM_QTDS;
  protected readonly eArmTipos = E_ARM_TIPOS;
  protected readonly eRamTipoBase = signal('');
  protected readonly eRamClock = signal('');
  protected readonly eArmTipo = signal('');
  // Valor que foi automaticamente preenchido na descrição ao selecionar a categoria TI
  private readonly _eDescricaoAutoPreenchida = signal('');
  // Autocompletar marca e modelo na edição
  protected readonly eSugestoesMarca = signal<string[]>([]);
  protected readonly eSugestoesModelo = signal<string[]>([]);
  private readonly eDigitacaoMarca$ = new Subject<string>();
  private readonly eDigitacaoModelo$ = new Subject<string>();
  // Painel para conectar este periférico a um host
  protected readonly conectandoAHost = signal(false);
  protected chapaBuscaHost = '';
  protected readonly hostBuscado = signal<Bem | null>(null);
  // Cadastro rápido de periférico quando não encontrado na busca do host
  protected readonly novoPerifericoAberto = signal(false);
  protected novoPerifericoChapa = '';
  protected novoPerifericoDescricao = '';
  protected novoPerifericoCategoriaId = '';

  // Estado da seção e modal de periféricos dentro do formulário de edição
  protected eBuscaPerif = '';
  protected readonly eModalPerifAberto = signal(false);
  protected readonly eModalPerifModo = signal<'categorizar' | 'criar'>('criar');
  protected readonly eModalPerifBemEncontrado = signal<Bem | null>(null);
  protected eModalPerifChapa = '';
  protected eModalPerifDescricao = '';
  protected eModalPerifCategoriaId = '';
  // Campos de hardware do periférico no modal de edição
  protected eModalPerifMarca = '';
  protected eModalPerifModelo = '';
  protected eModalPerifIp = '';
  protected eModalPerifMac = '';
  protected eModalPerifProcessador = '';
  protected eModalPerifRamTipo = '';
  protected eModalPerifRamQtd = '';
  protected eModalPerifArmTipo = '';
  protected eModalPerifArmQtd = '';
  protected readonly eSalvandoModalPerif = signal(false);

  protected readonly marcador = classeMarcador;
  protected readonly cores = COR_SITUACAO;
  protected readonly situacoes = ROTULOS_SITUACAO;
  protected readonly rotuloCategoria = rotuloCategoria;
  protected readonly conservacoes = Object.entries(ROTULOS_CONSERVACAO);
  protected readonly rotulosCampo = ROTULOS_CAMPO;
  protected readonly rotulosEvento = ROTULOS_EVENTO;
  /** Categoria TI da edição em curso (nula quando nenhuma está selecionada). Método puro para reavaliar a cada ciclo, pois e[...] não é sinal. */
  protected categoriaTIEditada(): CategoriaTI | null {
    return this.categoriasTI().find((c) => c.id === this.e['categoria_ti_id']) ?? null;
  }

  constructor() {
    const destroyRef = inject(DestroyRef);
    // Autocompletar marca na edição: filtra pelo texto digitado e pela categoria TI selecionada
    this.eDigitacaoMarca$.pipe(
      debounceTime(250),
      switchMap((t) => t.trim().length < 2 ? of([]) : this.api.sugestoesMarca(t, String(this.e['categoria_ti_id'] ?? '') || undefined).pipe(catchError(() => of([])))),
      takeUntilDestroyed(destroyRef),
    ).subscribe((lista) => this.eSugestoesMarca.set(lista.filter((s) => s.toLowerCase() !== String(this.e['marca'] ?? '').toLowerCase())));
    // Autocompletar modelo na edição: filtra por texto, marca atual e categoria TI
    this.eDigitacaoModelo$.pipe(
      debounceTime(250),
      switchMap((t) => t.trim().length < 2 ? of([]) : this.api.sugestoesModelo(t, String(this.e['marca'] ?? '') || undefined, String(this.e['categoria_ti_id'] ?? '') || undefined).pipe(catchError(() => of([])))),
      takeUntilDestroyed(destroyRef),
    ).subscribe((lista) => this.eSugestoesModelo.set(lista.filter((s) => s.toLowerCase() !== String(this.e['modelo'] ?? '').toLowerCase())));
  }

  ngOnInit(): void {
    void this.estado.carregar();
    this.carregar();
    // Categorias TI são necessárias no formulário de edição para exibir o seletor
    this.api.categoriasTI().subscribe((c) => this.categoriasTI.set(c));
  }

  ngOnDestroy(): void {
    Object.values(this.urlsFotos()).forEach((u) => URL.revokeObjectURL(u));
  }

  private carregar(): void {
    this.api.bem(this.bemId()).subscribe({
      next: (b) => { this.bem.set(b); this.carregarFotos(b); this.carregarPerifericos(b); },
      error: (e) => { this.dialogos.mostrarErro(e, 'Não foi possível carregar o bem'); void this.roteador.navigate(['/patrimonio']); },
    });
  }

  /** Carrega a lista de periféricos quando o bem pode tê-los (flag permite_ter_perifericos). */
  private carregarPerifericos(b: Bem): void {
    if (b.permite_ter_perifericos) {
      this.api.perifericos(b.id).subscribe((lista) => this.perifericos.set(lista));
    }
  }

  private carregarFotos(b: Bem): void {
    const atuais = this.urlsFotos();
    for (const f of b.fotos) {
      if (atuais[f.id]) continue;
      this.api.fotoBlob(b.id, f.id).subscribe((blob) => this.urlsFotos.update((m) => ({ ...m, [f.id]: URL.createObjectURL(blob) })));
    }
  }

  protected abrirAba(aba: Aba): void {
    this.aba.set(aba);
    if (aba === 'linha') this.api.historico(this.bemId()).subscribe((x) => this.eventos.set(x));
    if (aba === 'trajeto') this.api.trajeto(this.bemId()).subscribe((x) => this.trajeto.set(x));
    if (aba === 'chamados') this.api.chamadosDoBem(this.bemId()).subscribe((x) => this.chamadosBem.set(x));
  }

  protected historicoDoCampo(b: Bem, campo: string): void {
    if (this.campoAberto() === campo) { this.campoAberto.set(null); return; }
    this.campoAberto.set(campo);
    this.api.historico(b.id, campo).subscribe((x) => this.historicoCampo.set(x));
  }

  /** Linhas da aba Dados; `campo` liga o ícone de histórico daquele campo. */
  protected dadosVisiveis(b: Bem): { rotulo: string; valor: string; campo?: string }[] {
    const real = (v: string | null) => (v === null ? '' : Number(v).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' }));
    const data = (v: string | null) => (v ? new Date(v + 'T00:00:00').toLocaleDateString('pt-BR') : '');
    return [
      { rotulo: 'Chapa', valor: b.chapa ?? 'Sem patrimônio', campo: 'chapa' }, { rotulo: 'Descrição', valor: b.descricao, campo: 'descricao' },
      { rotulo: 'Sala', valor: b.sala_rotulo, campo: 'localizacao' }, { rotulo: 'Responsável', valor: b.responsavel_nome ?? '', campo: 'responsavel' },
      { rotulo: 'Conservação', valor: `${b.conservacao} · ${ROTULOS_CONSERVACAO[b.conservacao]}`, campo: 'conservacao' }, { rotulo: 'Situação', valor: ROTULOS_SITUACAO[b.situacao], campo: 'situacao' },
      { rotulo: 'Origem', valor: b.origem === 'proprio' ? 'Próprio' : 'De terceiros', campo: 'origem' }, { rotulo: 'Grupo de material', valor: b.grupo_nome ?? '', campo: 'grupo_id' },
      { rotulo: 'UGE', valor: b.uge ?? '', campo: 'uge' }, { rotulo: 'UA', valor: b.ua ?? '', campo: 'ua' }, { rotulo: 'Divisão', valor: b.divisao ?? '', campo: 'divisao' },
      { rotulo: 'Valor de aquisição', valor: real(b.valor_aquisicao), campo: 'valor_aquisicao' }, { rotulo: 'Valor atual', valor: real(b.valor_atual), campo: 'valor_atual' },
      { rotulo: 'Valor considerado nos painéis', valor: real(b.valor_efetivo) },
      { rotulo: 'Data de aquisição', valor: data(b.data_aquisicao), campo: 'data_aquisicao' }, { rotulo: 'Meses de garantia', valor: b.garantia_meses === null ? '' : String(b.garantia_meses), campo: 'garantia_meses' },
      { rotulo: 'Fim da garantia', valor: b.garantia_fim ? data(b.garantia_fim) : 'Indefinida' }, { rotulo: 'Garantia', valor: ROTULOS_GARANTIA[b.situacao_garantia] },
      { rotulo: 'Marca', valor: b.marca ?? '', campo: 'marca' }, { rotulo: 'Modelo', valor: b.modelo ?? '', campo: 'modelo' }, { rotulo: 'Número de série', valor: b.numero_serie ?? '', campo: 'numero_serie' },
      { rotulo: 'Nota fiscal', valor: b.nota_fiscal ?? '', campo: 'nota_fiscal' }, { rotulo: 'Fornecedor', valor: b.fornecedor ?? '', campo: 'fornecedor' }, { rotulo: 'Observações', valor: b.observacoes ?? '', campo: 'observacoes' },
    ];
  }

  /** Linhas da seção "Dados do SAM" (só leitura, vêm da importação da Visão Geral); `null` quando o bem não tem nenhum dado do SAM. */
  protected dadosSam(b: Bem): { rotulo: string; valor: string }[] | null {
    const s = b.sam;
    if (!s) return null;
    const real = (v: string | null) => (v === null ? '' : Number(v).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' }));
    const data = (v: string | null) => (v ? new Date(v + 'T00:00:00').toLocaleDateString('pt-BR') : '');
    const ref = (v: string | null) => (v ? `${v.slice(4, 6)}/${v.slice(0, 4)}` : '');
    return [
      { rotulo: 'Código do item', valor: s.item_codigo ?? '' }, { rotulo: 'Estado no SAM', valor: s.estado_sam ?? '' }, { rotulo: 'Responsável no SAM', valor: s.responsavel_sam ?? '' },
      { rotulo: 'UO', valor: s.uo ?? '' }, { rotulo: 'Destino UGE', valor: s.destino_uge ?? '' },
      { rotulo: 'Conta contábil', valor: s.conta_contabil ?? '' }, { rotulo: 'Conta de depreciação', valor: s.conta_depreciacao ?? '' },
      { rotulo: 'Depreciação acumulada', valor: real(s.depreciacao_acumulada) }, { rotulo: 'Depreciação mensal', valor: real(s.depreciacao_mensal) },
      { rotulo: 'Vida útil', valor: s.vida_util_meses === null ? '' : `${s.meses_depreciados ?? 0} de ${s.vida_util_meses} meses depreciados` },
      { rotulo: 'Última depreciação', valor: ref(s.ultima_depreciacao_ref) }, { rotulo: 'Data de incorporação', valor: data(s.data_incorporacao) },
      { rotulo: 'Empenho', valor: s.empenho ?? '' }, { rotulo: 'Número do documento', valor: s.numero_documento ?? '' },
      { rotulo: 'Último histórico', valor: s.ultimo_historico ? `${s.ultimo_historico}${s.data_ultimo_historico ? ' · ' + data(s.data_ultimo_historico) : ''}` : '' },
    ];
  }

  protected editar(b: Bem): void {
    this.e = {};
    for (const c of CAMPOS_EDITAVEIS) if (c !== 'chapa') this.e[c] = (b as unknown as Record<string, unknown>)[c] ?? null;
    // A chapa vira prefixo + número; chapa antiga, sem prefixo conhecido, fica inteira no número e "Sem prefixo"
    const partes = b.chapa ? separarChapa(b.chapa, this.estado.prefixos()) : null;
    this.prefixo = partes?.prefixo ?? '';
    this.numero = partes ? partes.numero : (b.chapa ?? '');
    // Ativa a seção TI se o bem já tem categoria TI cadastrada
    this.ehTIEditando.set(!!b.categoria_ti_id);
    // Inicializa os chips de RAM e armazenamento a partir dos valores já salvos
    if (b.ram_tipo) {
      const partes = b.ram_tipo.split(' ');
      // Formato "DDR4 3200 MHz": primeiro token é o tipo base, restante é o clock
      const tipoBase = E_RAM_TIPOS.find((t) => b.ram_tipo!.startsWith(t)) ?? partes[0];
      const clock = b.ram_tipo.replace(tipoBase, '').trim();
      this.eRamTipoBase.set(tipoBase);
      this.eRamClock.set(clock);
    } else {
      this.eRamTipoBase.set(''); this.eRamClock.set('');
    }
    this.eArmTipo.set(b.armazenamento_tipo ?? '');
    this.editando.set(true);
  }

  protected cancelarEdicao(): void {
    this.editando.set(false);
    this.ehTIEditando.set(false);
    this.lendo.set(null);
  }

  /** Alterna o modo TI na edição: ao desmarcar, limpa os campos exclusivos de TI. */
  protected alterarTIEditando(valor: boolean): void {
    this.ehTIEditando.set(valor);
    if (!valor) {
      this.e['categoria_ti_id'] = null; this.e['ip'] = null; this.e['mac'] = null;
      this.e['ram_tipo'] = null; this.e['ram_qtd'] = null; this.e['processador'] = null;
      this.e['armazenamento_tipo'] = null; this.e['armazenamento_qtd'] = null;
      this.eRamTipoBase.set(''); this.eRamClock.set(''); this.eArmTipo.set('');
      // Se a descrição foi preenchida automaticamente e não foi editada pelo analista, limpa
      if (String(this.e['descricao'] ?? '') === this._eDescricaoAutoPreenchida()) this.e['descricao'] = '';
      this._eDescricaoAutoPreenchida.set('');
    }
  }

  /** Ao trocar a categoria TI na edição: pré-preenche a descrição se ela estiver vazia ou igual ao auto-preenchimento anterior. */
  protected eAoTrocarCategoriaTI(id: string): void {
    this.e['categoria_ti_id'] = id;
    const cat = this.categoriasTI().find((c) => c.id === id);
    const descAtual = String(this.e['descricao'] ?? '');
    if (cat && (descAtual.trim() === '' || descAtual === this._eDescricaoAutoPreenchida())) {
      this.e['descricao'] = cat.nome;
      this._eDescricaoAutoPreenchida.set(cat.nome);
    }
  }

  /** Lê o arquivo .txt do inventario_v2.bat e preenche os campos de hardware na edição. */
  protected eImportarSpecs(evento: Event): void {
    const arquivo = (evento.target as HTMLInputElement).files?.[0];
    if (!arquivo) return;
    const leitor = new FileReader();
    leitor.onload = () => {
      this._eAplicarEspecificacoes(leitor.result as string);
      (evento.target as HTMLInputElement).value = '';
    };
    leitor.readAsText(arquivo, 'utf-8');
  }

  /** Parseia a saída do inventario_v2.bat e atualiza os campos e chips de hardware na edição. */
  private _eAplicarEspecificacoes(texto: string): void {
    const secao = (nome: string): string => {
      const re = new RegExp(`\\[${nome}\\][\\r\\n]+(.*?)(?=\\n\\[|$)`, 'si');
      return texto.match(re)?.[1]?.trim() ?? '';
    };
    const proc = secao('PROCESSADOR').split('\n')[0].trim();
    if (proc) this.e['processador'] = proc;
    const ram = secao('MEMORIA RAM');
    const tipoRam = ram.match(/Tipo:\s*(DDR\d+|LPDDR\d+)/i)?.[1]?.toUpperCase() ?? '';
    const clockRam = ram.match(/Velocidade:\s*(\d+)\s*MHz/i)?.[1] ?? '';
    const totalRam = ram.match(/Total:\s*(\d+)\s*GB/i)?.[1] ?? '';
    if (tipoRam && (E_RAM_TIPOS as readonly string[]).includes(tipoRam)) {
      this.eRamTipoBase.set(tipoRam);
      const clockCompleto = clockRam ? `${clockRam} MHz` : '';
      this.eRamClock.set(clockCompleto);
      this.e['ram_tipo'] = [tipoRam, clockCompleto].filter(Boolean).join(' ');
    }
    if (totalRam) {
      const gb = Number(totalRam);
      const pares: [number, string][] = [[4, '4 GB'], [8, '8 GB'], [16, '16 GB'], [32, '32 GB'], [64, '64 GB']];
      this.e['ram_qtd'] = pares.find(([v]) => gb <= v)?.[1] ?? '64 GB';
    }
    const arm = secao('ARMAZENAMENTO');
    const tipoArmRaw = arm.match(/Tipo:\s*([^\r\n|]+)/i)?.[1]?.trim() ?? '';
    let tipoArm = '';
    if (/nvme/i.test(tipoArmRaw)) tipoArm = 'SSD NVMe';
    else if (/ssd/i.test(tipoArmRaw)) tipoArm = 'SSD SATA';
    else if (/hdd/i.test(tipoArmRaw)) tipoArm = 'HDD';
    const gbArmStr = arm.match(/Tamanho:\s*([\d,]+)\s*GB/i)?.[1]?.replace(',', '.') ?? '';
    const gbArm = gbArmStr ? parseFloat(gbArmStr) : 0;
    if (tipoArm) {
      this.eArmTipo.set(tipoArm); this.e['armazenamento_tipo'] = tipoArm;
      const opcoes = E_ARM_QTDS[tipoArm] ?? [];
      const toGb = (s: string) => s.endsWith(' TB') ? parseFloat(s) * 1024 : parseFloat(s);
      this.e['armazenamento_qtd'] = opcoes.find((o) => toGb(o) >= gbArm) ?? opcoes[opcoes.length - 1] ?? '';
    }
    const rede = secao('REDE');
    const ip = rede.match(/IP:\s*([\d.]+)/i)?.[1] ?? '';
    const mac = rede.match(/MAC:\s*([0-9A-Fa-f:]+)/i)?.[1]?.toUpperCase() ?? '';
    if (ip) this.e['ip'] = ip;
    if (mac) this.e['mac'] = mac;
  }

  /** A chapa como o servidor vai gravar (prefixo + número com 6 dígitos). */
  protected chapaFinal(): string {
    return montarChapa(this.prefixo, this.numero);
  }

  /** Inservível e extraviado só mudam de situação pela reversão; os demais alternam entre Ativo e Em manutenção. */
  protected situacaoEditavel(b: Bem): boolean {
    return b.situacao === 'ativo' || b.situacao === 'em_manutencao';
  }

  /** Descrição obrigatória somente para bens não-TI; chapa ou número de série sempre obrigatório. */
  protected edicaoValida(): boolean {
    const temDescricao = !!String(this.e['descricao'] ?? '').trim();
    const temId = !!(this.numero.trim() || String(this.e['numero_serie'] ?? '').trim());
    return (this.ehTIEditando() || temDescricao) && temId;
  }

  /** Código lido pela câmera: vai para a chapa (separando o prefixo, se vier junto) ou para o número de série. */
  protected lerCodigo(campo: 'chapa' | 'serie', codigo: string): void {
    const valor = codigo.trim();
    if (campo === 'serie') { this.e['numero_serie'] = valor; return; }
    const partes = separarChapa(valor, this.estado.prefixos());
    if (partes) { this.prefixo = partes.prefixo; this.numero = partes.numero; } else this.numero = valor;
  }

  protected salvarEdicao(b: Bem): void {
    const alteracoes: Record<string, unknown> = {};
    const atual = b as unknown as Record<string, unknown>;
    for (const c of CAMPOS_EDITAVEIS) {
      if (c === 'chapa') continue;
      let novo = this.e[c];
      if (typeof novo === 'string') novo = novo.trim() === '' ? null : novo.trim().replace(/^(\d+),(\d+)$/, '$1.$2');
      if (c === 'garantia_meses' && novo !== null) novo = Number(novo);
      if (c === 'situacao' && (b.situacao === 'inservivel' || b.situacao === 'extraviado')) continue;
      if (novo !== (atual[c] ?? null) && String(novo ?? '') !== String(atual[c] ?? '')) alteracoes[c] = novo;
    }
    // Chapa: só vai se mudou; o servidor junta o prefixo ao número (e completa com zeros)
    if (this.chapaFinal() !== (b.chapa ?? '')) {
      alteracoes['chapa'] = this.numero.trim() || null;
      if (this.numero.trim() && this.prefixo) alteracoes['prefixo'] = this.prefixo;
    }
    if (!Object.keys(alteracoes).length) { this.editando.set(false); return; }
    this.api.alterarBem(b.id, alteracoes as Partial<DadosBem>).subscribe({
      next: (n) => { this.bem.set(n); this.editando.set(false); this.lendo.set(null); this.campoAberto.set(null); },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível salvar'),
    });
  }

  protected ajustarLocal(b: Bem): void {
    this.api.ajustarLocal(b.id, this.novaSala, this.motivoAjuste.trim()).subscribe({
      next: (n) => { this.bem.set(n); this.ajustando.set(false); this.novaSala = ''; this.motivoAjuste = ''; void this.estado.carregar(true); },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível ajustar o local'),
    });
  }

  protected reverter(b: Bem): void {
    this.api.reverter(b.id, this.justificativa.trim(), b.situacao === 'extraviado' ? this.novaSala : undefined).subscribe({
      next: (n) => { this.bem.set(n); this.revertendo.set(false); this.justificativa = ''; this.novaSala = ''; },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível devolver o bem a Ativo'),
    });
  }

  /** A foto do celular pode ter vários MB: reduz para até 1.280 px e JPEG antes de enviar. */
  protected async enviarFoto(b: Bem, evento: Event): Promise<void> {
    const arquivo = (evento.target as HTMLInputElement).files?.[0];
    (evento.target as HTMLInputElement).value = '';
    if (!arquivo) return;
    const reduzida = await this.reduzir(arquivo);
    this.api.adicionarFoto(b.id, reduzida, 'foto.jpg').subscribe({
      next: (n) => { this.bem.set(n); this.carregarFotos(n); },
      error: (e) => { this.dialogos.mostrarErro(e, 'Não foi possível enviar a foto'); },
    });
  }

  private async reduzir(arquivo: File): Promise<Blob> {
    try {
      const imagem = await createImageBitmap(arquivo);
      const escala = Math.min(1, 1280 / Math.max(imagem.width, imagem.height));
      const tela = document.createElement('canvas');
      tela.width = Math.round(imagem.width * escala);
      tela.height = Math.round(imagem.height * escala);
      tela.getContext('2d')?.drawImage(imagem, 0, 0, tela.width, tela.height);
      return await new Promise<Blob>((resolver) => tela.toBlob((x) => resolver(x ?? arquivo), 'image/jpeg', 0.82));
    } catch {
      return arquivo;
    }
  }

  protected removerFoto(b: Bem, fotoId: string): void {
    this.api.removerFoto(b.id, fotoId).subscribe({ next: (n) => this.bem.set(n), error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível remover a foto') });
  }

  // --- Chips de RAM e armazenamento (edição) ---

  protected eClocksDisponiveis(): string[] { return E_RAM_CLOCKS[this.eRamTipoBase()] ?? []; }

  protected eTamanhoArmDisponiveis(): string[] { return E_ARM_QTDS[this.eArmTipo()] ?? []; }

  /** Clique em um tipo de RAM: grava o tipo base e limpa o clock (o clock depende do tipo). */
  protected eSelecionarRamTipo(tipo: string): void {
    const mesmo = this.eRamTipoBase() === tipo;
    this.eRamTipoBase.set(mesmo ? '' : tipo);
    this.eRamClock.set('');
    this.e['ram_tipo'] = mesmo ? null : tipo;
  }

  /** Clique em um clock de RAM: combina tipo base + clock em ram_tipo. */
  protected eSelecionarRamClock(clock: string): void {
    const mesmo = this.eRamClock() === clock;
    this.eRamClock.set(mesmo ? '' : clock);
    this.e['ram_tipo'] = mesmo ? (this.eRamTipoBase() || null) : `${this.eRamTipoBase()} ${clock}`;
  }

  /** Clique em um tipo de armazenamento: limpa a capacidade (depende do tipo). */
  protected eSelecionarArmTipo(tipo: string): void {
    const mesmo = this.eArmTipo() === tipo;
    this.eArmTipo.set(mesmo ? '' : tipo);
    this.e['armazenamento_tipo'] = mesmo ? null : tipo;
    this.e['armazenamento_qtd'] = null;
  }

  // --- Autocompletar marca e modelo (edição) ---

  protected eDigitouMarca(valor: string): void {
    this.e['marca'] = valor;
    this.eDigitacaoMarca$.next(valor);
  }

  protected eDigitouModelo(valor: string): void {
    this.e['modelo'] = valor;
    this.eDigitacaoModelo$.next(valor);
  }

  /** Ao focar o campo Modelo: já abre as sugestões filtradas pela marca e categoria, sem precisar digitar nada. */
  protected eFocarModelo(): void {
    const marca = String(this.e['marca'] ?? '');
    const catId = String(this.e['categoria_ti_id'] ?? '');
    if (!marca && !catId) return;
    this.api.sugestoesModelo(String(this.e['modelo'] ?? ''), marca || undefined, catId || undefined)
      .pipe(catchError(() => of([])))
      .subscribe((lista) => this.eSugestoesModelo.set(lista.filter((s) => s.toLowerCase() !== String(this.e['modelo'] ?? '').toLowerCase())));
  }

  protected eUsarSugestao(campo: 'marca' | 'modelo', valor: string): void {
    this.e[campo] = valor;
    if (campo === 'marca') { this.eSugestoesMarca.set([]); this.eDigitacaoModelo$.next(''); }
    else this.eSugestoesModelo.set([]);
  }

  // --- Formatação automática do MAC (edição) ---

  protected formatarMacEdicao(evento: Event): void {
    const input = evento.target as HTMLInputElement;
    // Remove tudo que não é hex e insere ':' a cada 2 caracteres
    const limpo = input.value.replace(/[^0-9a-fA-F]/g, '').slice(0, 12);
    const formatado = limpo.match(/.{1,2}/g)?.join(':') ?? '';
    input.value = formatado;
    this.e['mac'] = formatado || null;
  }

  // --- Conectar este periférico a um host ---

  /** Busca o periférico pelo texto digitado (Enter ou clique em Adicionar). Se não encontrado, abre o formulário de cadastro rápido. */
  protected buscarPerifericoParaConectar(chapa: string): void {
    const c = chapa.trim();
    if (!c) return;
    this.api.bemPorChapa(c).subscribe({
      next: (b) => this.bemBuscado.set(b),
      error: (err) => {
        if ((err as { status?: number }).status === 404) {
          // Abre formulário para criar o periférico e já conectar
          this.novoPerifericoChapa = c;
          this.novoPerifericoDescricao = '';
          this.novoPerifericoCategoriaId = '';
          this.novoPerifericoAberto.set(true);
        } else {
          this.dialogos.mostrarErro(err, 'Não foi possível buscar o bem');
        }
      },
    });
  }

  /** Conecta o periférico ao bem principal; se já estiver conectado a outro, pede confirmação com timer de 5 s. */
  protected async conectar(principal: Bem, periferico: Bem): Promise<void> {
    if (periferico.bem_principal_id && periferico.bem_principal_id !== principal.id) {
      // Aviso: o periférico já está ligado a outro host — precisa confirmar antes de reconectar
      const ok = await this.dialogos.confirmar({
        titulo: 'Periférico já conectado',
        mensagem: `${periferico.rotulo} já está conectado a ${periferico.bem_principal_rotulo ?? 'outro equipamento'}. Deseja mover a conexão para ${principal.rotulo}?`,
        rotuloConfirmar: 'Reconectar',
        segundos: 5,
      });
      if (!ok) return;
      this.api.conectarPeriferico(periferico.id, principal.id, true).subscribe({
        next: () => this.depoisDeConectar(principal),
        error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível reconectar o periférico'),
      });
      return;
    }
    this.api.conectarPeriferico(periferico.id, principal.id).subscribe({
      next: () => this.depoisDeConectar(principal),
      error: (e) => {
        // O backend retorna 409 "ja_conectado" quando já está conectado e não veio flag de confirmação
        if (e?.error?.codigo === 'ja_conectado') void this.conectar(principal, { ...periferico, bem_principal_id: 'outro', bem_principal_rotulo: e.error?.detalhe ?? null });
        else this.dialogos.mostrarErro(e, 'Não foi possível conectar o periférico');
      },
    });
  }

  private depoisDeConectar(principal: Bem): void {
    // Fecha o painel, limpa a busca e recarrega periféricos e o bem (qtd_perifericos atualiza)
    this.conectandoPeriferico.set(false);
    this.bemBuscado.set(null);
    this.chapaBuscaPeriferico = '';
    this.carregar();
  }

  /** Desconecta este bem do seu principal; evento fica no histórico dos dois. */
  protected async desconectar(b: Bem): Promise<void> {
    const ok = await this.dialogos.confirmar({ titulo: 'Desconectar periférico', mensagem: `Desconectar ${b.rotulo} de ${b.bem_principal_rotulo ?? 'o host'}?`, rotuloConfirmar: 'Desconectar', segundos: 2 });
    if (!ok) return;
    this.api.desconectarPeriferico(b.id).subscribe({
      next: (n) => { this.bem.set(n); },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível desconectar'),
    });
  }

  /** Conecta este periférico a um host escolhido no combobox. */
  protected conectarAHost(periferico: Bem, host: Bem): void {
    void this.conectar(host, periferico);
    this.conectandoAHost.set(false);
    this.chapaBuscaHost = '';
    this.hostBuscado.set(null);
  }

  /** Cria um novo bem periférico com os dados do formulário rápido e já o conecta ao host principal. */
  protected criarEConectarPeriferico(principal: Bem): void {
    const dados: DadosBem = {
      descricao: this.novoPerifericoDescricao.trim(),
      chapa: this.novoPerifericoChapa || null,
      localizacao_id: principal.localizacao_id,
      conservacao: 3,
      situacao: 'ativo',
      origem: 'proprio',
      ...(this.novoPerifericoCategoriaId ? { categoria_ti_id: this.novoPerifericoCategoriaId } : {}),
    };
    this.api.cadastrarBem(dados).subscribe({
      next: (novo) => {
        this.novoPerifericoAberto.set(false);
        this.chapaBuscaPeriferico = '';
        void this.conectar(principal, novo);
      },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível criar o periférico'),
    });
  }

  // ── Inclusão de periféricos no formulário de edição (conecta imediatamente) ─

  /** Categorias TI que podem ser periférico, filtradas da lista já carregada. */
  private _categoriasTIPeriferico(): CategoriaTI[] {
    return this.categoriasTI().filter((c) => c.permite_ser_periferico);
  }

  /** Categoria selecionada no modal de edição: usada para mostrar/esconder campos. */
  protected eModalPerifCatObj(): CategoriaTI | null {
    return this._categoriasTIPeriferico().find((c) => c.id === this.eModalPerifCategoriaId) ?? null;
  }

  protected eModalPerifArmQtds(): string[] { return E_ARM_QTDS[this.eModalPerifArmTipo] ?? []; }

  protected eModalPerifCamposValidos(): boolean {
    const cat = this.eModalPerifCatObj();
    if (!cat) return true;
    if (cat.exige_marca && !this.eModalPerifMarca.trim()) return false;
    if (cat.exige_modelo && !this.eModalPerifModelo.trim()) return false;
    if (cat.exige_ip && !this.eModalPerifIp.trim()) return false;
    if (cat.exige_mac && !this.eModalPerifMac.trim()) return false;
    if (cat.exige_processador && !this.eModalPerifProcessador.trim()) return false;
    if (cat.exige_ram && (!this.eModalPerifRamTipo || !this.eModalPerifRamQtd)) return false;
    if (cat.exige_armazenamento && (!this.eModalPerifArmTipo || !this.eModalPerifArmQtd)) return false;
    return true;
  }

  private _eeLimparModalPerif(): void {
    this.eModalPerifMarca = this.eModalPerifModelo = this.eModalPerifIp = this.eModalPerifMac = '';
    this.eModalPerifProcessador = this.eModalPerifRamTipo = this.eModalPerifRamQtd = '';
    this.eModalPerifArmTipo = this.eModalPerifArmQtd = '';
  }

  protected eAoEscolherPeriferico(b: Bem, host: Bem): void {
    this.eBuscaPerif = '';
    if (!b.categoria_ti_id) {
      this.eModalPerifBemEncontrado.set(b);
      this.eModalPerifModo.set('categorizar');
      this.eModalPerifCategoriaId = '';
      // Pré-preenche com o que o bem já tem
      this.eModalPerifMarca = b.marca ?? '';
      this.eModalPerifModelo = b.modelo ?? '';
      this.eModalPerifIp = b.ip ?? '';
      this.eModalPerifMac = b.mac ?? '';
      this.eModalPerifProcessador = b.processador ?? '';
      this.eModalPerifRamTipo = b.ram_tipo ?? '';
      this.eModalPerifRamQtd = b.ram_qtd ?? '';
      this.eModalPerifArmTipo = b.armazenamento_tipo ?? '';
      this.eModalPerifArmQtd = b.armazenamento_qtd ?? '';
      this.eModalPerifAberto.set(true);
    } else {
      this._eConectarEAtualizar(b.id, host);
    }
  }

  protected eAoNaoEncontrarPeriferico(chapa: string, host: Bem): void {
    const c = chapa.trim();
    if (!c) return;
    this.api.bemPorChapa(c).subscribe({
      next: (b) => this.eAoEscolherPeriferico(b, host),
      error: (err) => {
        if ((err as { status?: number }).status === 404) {
          this.eModalPerifModo.set('criar');
          this.eModalPerifChapa = c;
          this.eModalPerifDescricao = '';
          this.eModalPerifCategoriaId = '';
          this._eeLimparModalPerif();
          this.eModalPerifAberto.set(true);
        } else {
          this.dialogos.mostrarErro(err, 'Não foi possível buscar o bem');
        }
      },
    });
  }

  protected eFecharModalPerif(): void {
    if (this.eSalvandoModalPerif()) return;
    this.eModalPerifAberto.set(false);
  }

  protected eConfirmarModalPerif(host: Bem): void {
    if (this.eSalvandoModalPerif()) return;
    if (this.eModalPerifModo() === 'categorizar') this._eCategorizarEConectar(host);
    else this._eCriarEConectar(host);
  }

  private _eCategorizarEConectar(host: Bem): void {
    const b = this.eModalPerifBemEncontrado()!;
    this.eSalvandoModalPerif.set(true);
    const t = (v: string) => v.trim() || null;
    this.api.alterarBem(b.id, {
      categoria_ti_id: this.eModalPerifCategoriaId,
      marca: t(this.eModalPerifMarca), modelo: t(this.eModalPerifModelo),
      ip: t(this.eModalPerifIp), mac: t(this.eModalPerifMac),
      processador: t(this.eModalPerifProcessador),
      ram_tipo: t(this.eModalPerifRamTipo), ram_qtd: t(this.eModalPerifRamQtd),
      armazenamento_tipo: t(this.eModalPerifArmTipo), armazenamento_qtd: t(this.eModalPerifArmQtd),
    }).subscribe({
      next: (atualizado) => { this.eSalvandoModalPerif.set(false); this.eModalPerifAberto.set(false); this._eConectarEAtualizar(atualizado.id, host); },
      error: (e) => { this.eSalvandoModalPerif.set(false); this.dialogos.mostrarErro(e, 'Não foi possível categorizar o bem'); },
    });
  }

  private _eCriarEConectar(host: Bem): void {
    const t = (v: string) => v.trim() || null;
    // descrição automática: nome da categoria TI (ex.: "Telefone IP", "Monitor")
    const descricaoAuto = this.eModalPerifCatObj()?.nome ?? this.eModalPerifCategoriaId;
    const dados: DadosBem = {
      chapa: this.eModalPerifChapa || null,
      descricao: descricaoAuto,
      localizacao_id: host.localizacao_id,
      conservacao: 3, situacao: 'ativo', origem: 'proprio',
      categoria_ti_id: this.eModalPerifCategoriaId || null,
      marca: t(this.eModalPerifMarca), modelo: t(this.eModalPerifModelo),
      ip: t(this.eModalPerifIp), mac: t(this.eModalPerifMac),
      processador: t(this.eModalPerifProcessador),
      ram_tipo: t(this.eModalPerifRamTipo), ram_qtd: t(this.eModalPerifRamQtd),
      armazenamento_tipo: t(this.eModalPerifArmTipo), armazenamento_qtd: t(this.eModalPerifArmQtd),
    };
    this.eSalvandoModalPerif.set(true);
    this.api.cadastrarBem(dados).subscribe({
      next: (novo) => { this.eSalvandoModalPerif.set(false); this.eModalPerifAberto.set(false); this._eConectarEAtualizar(novo.id, host); },
      error: (e) => { this.eSalvandoModalPerif.set(false); this.dialogos.mostrarErro(e, 'Não foi possível registrar o periférico'); },
    });
  }

  /** Conecta o periférico ao host e recarrega apenas a lista de periféricos (sem remontar o formulário de edição). */
  private _eConectarEAtualizar(periId: string, host: Bem): void {
    this.api.conectarPeriferico(periId, host.id).subscribe({
      next: () => this.api.perifericos(host.id).subscribe((lista) => { this.perifericos.set(lista); this.eBuscaPerif = ''; }),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível conectar o periférico'),
    });
  }

  /** Desconecta periférico durante a edição (recarrega só a lista). */
  protected async eDesconectarPeriferico(p: { id: string; rotulo: string }, host: Bem): Promise<void> {
    const ok = await this.dialogos.confirmar({ titulo: 'Remover periférico', mensagem: `Desconectar ${p.rotulo} de ${host.rotulo}?`, rotuloConfirmar: 'Desconectar', segundos: 2 });
    if (!ok) return;
    this.api.desconectarPeriferico(p.id).subscribe({
      next: () => this.api.perifericos(host.id).subscribe((lista) => this.perifericos.set(lista)),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível desconectar'),
    });
  }

  /** Exclui o bem permanentemente (ação irreversível; exige ACL). Timer de 5 s para confirmar. */
  protected async excluirBem(b: Bem): Promise<void> {
    const ok = await this.dialogos.confirmar({
      titulo: 'Excluir bem permanentemente',
      mensagem: `Esta ação apaga ${b.rotulo} e todo o seu histórico de forma irreversível. Confirme apenas para corrigir cadastros errados ou dados de teste.`,
      rotuloConfirmar: 'Excluir',
      segundos: 5,
    });
    if (!ok) return;
    this.api.excluirBem(b.id).subscribe({
      next: () => void this.roteador.navigate(['/patrimonio']),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir o bem'),
    });
  }
}
