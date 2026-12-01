// Criado por José Eduardo Santana Martins
// Este arquivo serve para cadastrar bens (avulso ou em lote), com os campos obrigatórios no topo e o restante em "Mais dados".
import { Component, computed, inject, input, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { catchError, debounceTime, forkJoin, of, Subject, switchMap } from 'rxjs';

// Opções rápidas para campos de hardware — usadas nos grupos de botões do formulário
const RAM_TIPOS = ['DDR3', 'DDR4', 'DDR5', 'LPDDR4', 'LPDDR5'] as const;
const RAM_CLOCKS: Record<string, string[]> = {
  DDR3: ['1333 MHz', '1600 MHz', '1866 MHz', '2133 MHz'],
  DDR4: ['2133 MHz', '2400 MHz', '2666 MHz', '3200 MHz', '3600 MHz', '4000 MHz'],
  DDR5: ['4800 MHz', '5200 MHz', '5600 MHz', '6000 MHz', '6400 MHz'],
  LPDDR4: ['2133 MHz', '2400 MHz', '3200 MHz', '4267 MHz'],
  LPDDR5: ['5500 MHz', '6400 MHz', '7500 MHz'],
};
const RAM_QTDS = ['4 GB', '8 GB', '16 GB', '32 GB', '64 GB'];
const ARM_TIPOS = ['HDD', 'SSD SATA', 'SSD NVMe'] as const;
const ARM_QTDS: Record<string, string[]> = {
  HDD: ['500 GB', '1 TB', '2 TB', '4 TB', '6 TB', '8 TB'],
  'SSD SATA': ['120 GB', '240 GB', '480 GB', '960 GB', '2 TB'],
  'SSD NVMe': ['256 GB', '512 GB', '1 TB', '2 TB', '4 TB'],
};

import { OpcaoUsuario } from '../../core/modelos/usuario.model';
import { SeletorUsuariosComponent } from '../../shared/componentes/seletor-usuarios/seletor-usuarios.component';
import { DialogosService } from '../../shared/servicos/dialogos.service';
import { CabecalhoPatrimonioComponent } from './cabecalho-patrimonio.component';
import { FilaOfflineService } from './fila-offline.service';
import { montarChapa, separarChapa } from './chapa-prefixo';
import { LeitorCodigoComponent } from './leitor-codigo.component';
import { PatrimonioApiService } from './patrimonio-api.service';
import { PatrimonioEstadoService } from './patrimonio-estado.service';
import { Bem, CategoriaTI, DadosBem, ROTULOS_CONSERVACAO } from './patrimonio.models';
import { SeletorSalaComponent } from './seletor-sala.component';
import { BuscaBemComponent } from './busca-bem.component';

/** Modelo do formulário (campos em texto: a conversão acontece ao enviar). */
interface Formulario {
  prefixo: string; chapa: string; descricao: string; localizacao_id: string; conservacao: number; situacao: 'ativo' | 'em_manutencao'; origem: 'proprio' | 'terceiros'; grupo_id: string;
  uge: string; ua: string; divisao: string; valor_aquisicao: string; valor_atual: string; data_aquisicao: string; garantia_meses: string;
  marca: string; modelo: string; numero_serie: string; nota_fiscal: string; fornecedor: string; observacoes: string;
  // Campos de TI: só preenchidos quando o bem tem uma categoria TI
  categoria_ti_id: string; ip: string; mac: string;
  ram_tipo: string; ram_qtd: string; processador: string; armazenamento_tipo: string; armazenamento_qtd: string;
}

const VAZIO: Formulario = {
  prefixo: '', chapa: '', descricao: '', localizacao_id: '', conservacao: 4, situacao: 'ativo', origem: 'proprio', grupo_id: '', uge: '', ua: '', divisao: '', valor_aquisicao: '', valor_atual: '',
  data_aquisicao: '', garantia_meses: '', marca: '', modelo: '', numero_serie: '', nota_fiscal: '', fornecedor: '', observacoes: '',
  categoria_ti_id: '', ip: '', mac: '', ram_tipo: '', ram_qtd: '', processador: '', armazenamento_tipo: '', armazenamento_qtd: '',
};

/**
 * `/patrimonio/bens/novo` (avulso: a sala é escolhida no formulário) e `/patrimonio/bens/lote` (a sala é pedida uma vez e tudo o que for cadastrado vai
 * para ela, até trocar de sala ou encerrar o lote; dá para repetir os dados do último bem mudando só a chapa). Sem sinal, o cadastro vai para a fila do aparelho.
 */
@Component({
  selector: 'app-cadastro-bem',
  imports: [FormsModule, RouterLink, CabecalhoPatrimonioComponent, SeletorSalaComponent, LeitorCodigoComponent, SeletorUsuariosComponent, BuscaBemComponent],
  template: `
    <app-cabecalho-patrimonio [titulo]="lote() ? 'Cadastro em lote' : 'Adicionar bem'" [descricao]="lote() ? 'Escolha a sala uma vez; tudo o que cadastrar vai para ela.' : 'Os campos obrigatórios ficam no topo; o restante em \\'Mais dados\\'.'" />
    <form class="painel-gestao patrimonio pat-formulario pat-compacto" (ngSubmit)="salvar()">
      @if (mensagem()) { <p class="pat-sucesso" role="status">{{ mensagem() }}</p> }
      @if (lote() && cadastrados() > 0) { <p class="pat-resumo-lote">{{ cadastrados() }} bem(ns) cadastrado(s) neste lote na sala {{ rotuloSala() }}.</p> }

      <div class="grade-formulario">
        <div class="ocupa-duas"><label for="cb-sala">Sala *</label>
          <app-seletor-sala idCampo="cb-sala" nome="sala" rotulo="Sala" [leitor]="true" [(valor)]="f.localizacao_id" (valorChange)="aoTrocarSala($event)" /></div>
        @if (precisaDadosSala()) {
          <div class="ocupa-duas pat-painel-sala" role="group" aria-label="Setor e responsável da sala">
            <strong>A sala {{ rotuloSala() }} ainda não tem setor e responsável.</strong>
            <p>Informe-os aqui: valem para todos os bens da sala e são salvos junto com este bem.</p>
            <div class="grade-formulario">
              <div><label for="cb-setor">Setor *</label>
                <select id="cb-setor" name="setor" [(ngModel)]="setorId"><option [ngValue]="null">Escolha o setor</option>
                  @for (s of setores(); track s.id) { <option [ngValue]="s.id">{{ s.nome }}</option> }</select></div>
              <div><label>Responsável *</label>
                <app-seletor-usuarios [fonte]="fonteUsuarios" [multiplo]="false" [(selecionados)]="responsavel" textoAjuda="Pesquisar por nome ou login" idCampo="cb-responsavel" /></div>
            </div>
            @if (!fila.online()) { <p class="pat-aviso">Sem conexão: para cadastrar nesta sala é preciso informar o setor e o responsável, e isso exige internet.</p> }
          </div>
        }


        <!-- Equipamento de TI: aparece antes de Identificação para o analista saber logo se é TI -->
        <div class="ocupa-duas linha-caixas">
          <label><input type="checkbox" name="equipamento_ti" [ngModel]="ehTI()" (ngModelChange)="alterarTI($event)" /> Equipamento de TI</label>
        </div>
        @if (ehTI()) {
          <div class="ocupa-duas"><label for="cb-cateti">Categoria TI *</label>
            <select id="cb-cateti" name="categoria_ti_id" [ngModel]="f.categoria_ti_id" (ngModelChange)="aoTrocarCategoriaTI($event)" required>
              <option value="">Escolha a categoria</option>
              @for (c of categoriasTI(); track c.id) { <option [value]="c.id">{{ c.nome }}</option> }
            </select></div>
          @if (categoriaTISelecionada(); as cat) {
            @if (cat.exige_specs_txt) {
              <div class="ocupa-duas">
                <a class="acao-secundaria acao-pequena" href="/assets/inventario_v2.bat" download="inventario_v2.bat">Baixar .bat</a>
                <input #inputSpecs type="file" accept=".txt" hidden (change)="importarSpecs($event)" />
                <button type="button" class="acao-secundaria acao-pequena" (click)="inputSpecs.click()">Importar especificações (.txt)</button>
                <small class="dica">Execute o .bat no computador inventariado, depois importe o arquivo .txt gerado.</small>
              </div>
            }
            @if (cat.exige_marca || cat.exige_modelo) {
              <div><label for="cb-marca">Marca{{ cat.exige_marca ? ' *' : '' }}</label>
                <div class="pat-seletor-sala">
                  <input id="cb-marca" name="marca" maxlength="80" autocomplete="off" [ngModel]="f.marca" (ngModelChange)="digitouMarca($event)" (blur)="sugestoesMarca.set([])" />
                  @if (sugestoesMarca().length) {
                    <ul class="pat-opcoes-sala" role="listbox" aria-label="Marcas já cadastradas">
                      @for (s of sugestoesMarca(); track s) { <li role="option" (mousedown)="$event.preventDefault()" (click)="usarSugestaoCampo('marca', s)">{{ s }}</li> }
                    </ul>
                  }
                </div></div>
              <div><label for="cb-modelo">Modelo{{ cat.exige_modelo ? ' *' : '' }}</label>
                <div class="pat-seletor-sala">
                  <input id="cb-modelo" name="modelo" maxlength="80" autocomplete="off" [ngModel]="f.modelo" (ngModelChange)="digitouModelo($event)" (focus)="focarModelo()" (blur)="sugestoesModelo.set([])" />
                  @if (sugestoesModelo().length) {
                    <ul class="pat-opcoes-sala" role="listbox" aria-label="Modelos já cadastrados">
                      @for (s of sugestoesModelo(); track s) { <li role="option" (mousedown)="$event.preventDefault()" (click)="usarSugestaoCampo('modelo', s)">{{ s }}</li> }
                    </ul>
                  }
                </div></div>
            }
            @if (cat.exige_ip) {
              <div><label for="cb-ip">Endereço IP *</label>
                <input id="cb-ip" name="ip" maxlength="45" inputmode="text" autocomplete="off" placeholder="Ex.: 192.168.1.100" [(ngModel)]="f.ip" /></div>
            }
            @if (cat.exige_mac) {
              <div><label for="cb-mac">Endereço MAC *</label>
                <input id="cb-mac" name="mac" maxlength="17" inputmode="text" autocomplete="off" placeholder="AA:BB:CC:DD:EE:FF" [ngModel]="f.mac" (input)="formatarMac($event)" /></div>
            }
            @if (cat.exige_ram) {
              <div class="ocupa-duas"><label>Tipo de RAM *</label>
                <div class="pat-segmentado cinco" role="group" aria-label="Tipo de RAM">
                  @for (t of ramTipos; track t) {
                    <button type="button" [class.ativo]="ramTipoBase() === t" (click)="selecionarRamTipo(t)">{{ t }}</button>
                  }
                </div>
                @if (ramTipoBase()) {
                  <div class="pat-segmentado secundario envolve" role="group" [attr.aria-label]="'Clock ' + ramTipoBase()">
                    @for (c of clocksDisponiveis(); track c) {
                      <button type="button" [class.ativo]="ramClock() === c" (click)="selecionarRamClock(c)">{{ c }}</button>
                    }
                  </div>
                }
              </div>
              <div><label>Quantidade de RAM *</label>
                <div class="pat-segmentado cinco" role="group" aria-label="Quantidade de RAM">
                  @for (q of ramQtds; track q) {
                    <button type="button" [class.ativo]="f.ram_qtd === q" (click)="f.ram_qtd = q">{{ q }}</button>
                  }
                </div>
              </div>
            }
            @if (cat.exige_processador) {
              <div class="ocupa-duas"><label for="cb-processador">Processador *</label>
                <input id="cb-processador" name="processador" maxlength="120" placeholder="Ex.: Intel Core i5-12400" [(ngModel)]="f.processador" /></div>
            }
            @if (cat.exige_armazenamento) {
              <div class="ocupa-duas"><label>Tipo de armazenamento *</label>
                <div class="pat-segmentado" role="group" aria-label="Tipo de armazenamento">
                  @for (t of armTipos; track t) {
                    <button type="button" [class.ativo]="armTipo() === t" (click)="selecionarArmTipo(t)">{{ t }}</button>
                  }
                </div>
                @if (armTipo() && tamanhoArmDisponiveis().length) {
                  <div class="pat-segmentado secundario envolve" role="group" [attr.aria-label]="'Tamanho ' + armTipo()">
                    @for (s of tamanhoArmDisponiveis(); track s) {
                      <button type="button" [class.ativo]="f.armazenamento_qtd === s" (click)="f.armazenamento_qtd = s">{{ s }}</button>
                    }
                  </div>
                }
              </div>
              <div></div>
            }
          }
        }

        <fieldset class="ocupa-duas pat-identificacao">
          <legend>Identificação * <small>(chapa <b>ou</b> série)</small></legend>
          <div class="pat-identificacao-campos">
            <div><label for="cb-chapa">Chapa</label>
              <div class="pat-entrada-com-acao">
                @if (estado.prefixos().length) {
                  <select name="prefixo" aria-label="Prefixo da chapa" class="pat-prefixo" [(ngModel)]="f.prefixo" (ngModelChange)="conferirChapa()">
                    @for (p of estado.prefixos(); track p.id) { <option [value]="p.codigo">{{ p.codigo }}</option> }
                  </select>
                }
                <input id="cb-chapa" name="chapa" maxlength="60" autocomplete="off" inputmode="text" placeholder="Número (ex.: 231)" [(ngModel)]="f.chapa" [required]="!f.numero_serie.trim()" (change)="conferirChapa()" />
                <button type="button" class="pat-leitor" aria-label="Ler o código da chapa com a câmera" title="Ler código com a câmera" (click)="lendo.set('chapa')">
                  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2M7 12h10" /></svg></button>
              </div>
              @if (chapaFinal() && chapaFinal() !== f.chapa.trim()) { <small class="dica">A chapa ficará <b>{{ chapaFinal() }}</b>.</small> }</div>
            <div><label for="cb-serie">Número de série</label>
              <div class="pat-entrada-com-acao">
                <input id="cb-serie" name="numero_serie" maxlength="80" autocomplete="off" placeholder="Digite ou leia o código" [(ngModel)]="f.numero_serie" [required]="!f.chapa.trim()" />
                <button type="button" class="pat-leitor" aria-label="Ler o código do número de série com a câmera" title="Ler código com a câmera" (click)="lendo.set('serie')">
                  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2M7 12h10" /></svg></button>
              </div></div>
          </div>
          @if (existente(); as e) { <small class="dica" role="status">{{ e.sala_codigo === 'ATUALIZAR' ? 'Este patrimônio já existe e ainda está sem local: escolha a sala onde ele está e salve.' : 'Este patrimônio já existe no sistema (sala ' + e.sala_rotulo + '): os dados do bem foram carregados.' }}</small> }
        </fieldset>

        <div class="ocupa-duas"><label for="cb-descricao">Descrição do material{{ ehTI() ? '' : ' *' }}</label>
          <div class="pat-seletor-sala">
            <input id="cb-descricao" name="descricao" maxlength="300" autocomplete="off" [ngModel]="f.descricao" (ngModelChange)="digitouDescricao($event)" (blur)="sugestoes.set([])" [required]="!ehTI()" />
            @if (sugestoes().length) {
              <ul class="pat-opcoes-sala" role="listbox" aria-label="Descrições já cadastradas">
                @for (s of sugestoes(); track s) { <li role="option" (mousedown)="$event.preventDefault()" (click)="usarSugestao(s)">{{ s }}</li> }
              </ul>
            }
          </div></div>

        <div class="ocupa-duas"><label id="cb-conservacao-rotulo">Estado de conservação *</label>
          <div class="pat-segmentado cinco" role="radiogroup" aria-labelledby="cb-conservacao-rotulo">
            @for (c of conservacoes; track c[0]) {
              <button type="button" role="radio" [class.ativo]="f.conservacao === +c[0]" [attr.aria-checked]="f.conservacao === +c[0]" (click)="f.conservacao = +c[0]"><b>{{ c[0] }}</b><small>{{ c[1] }}</small></button>
            }
          </div></div>
        <div><label id="cb-situacao-rotulo">Situação *</label>
          <div class="pat-segmentado" role="radiogroup" aria-labelledby="cb-situacao-rotulo">
            <button type="button" role="radio" [class.ativo]="f.situacao === 'ativo'" [attr.aria-checked]="f.situacao === 'ativo'" (click)="f.situacao = 'ativo'">Ativo</button>
            <button type="button" role="radio" [class.ativo]="f.situacao === 'em_manutencao'" [attr.aria-checked]="f.situacao === 'em_manutencao'" (click)="f.situacao = 'em_manutencao'">Manutenção</button>
          </div></div>
        <div><label id="cb-origem-rotulo">Origem *</label>
          <div class="pat-segmentado" role="radiogroup" aria-labelledby="cb-origem-rotulo">
            <button type="button" role="radio" [class.ativo]="f.origem === 'proprio'" [attr.aria-checked]="f.origem === 'proprio'" (click)="f.origem = 'proprio'">Próprio</button>
            <button type="button" role="radio" [class.ativo]="f.origem === 'terceiros'" [attr.aria-checked]="f.origem === 'terceiros'" (click)="f.origem = 'terceiros'">Terceiros</button>
          </div></div>
      </div>

      @if (ehTI() && categoriaTISelecionada()?.permite_ter_perifericos) {
        <div class="pat-secao-perifericos">
          <h4>Incluir periféricos</h4>
          <div class="pat-busca-periferico">
            <app-busca-bem [(texto)]="buscaPerif" nome="perif-cad" placeholder="Chapa ou número de série do periférico" (escolhido)="aoEscolherPeriferico($event)" (enviar)="aoNaoEncontrarPeriferico($event)" />
          </div>
          @if (periferosAConectar().length) {
            <ul class="pat-fila-perifericos">
              @for (p of periferosAConectar(); track p.id) {
                <li>
                  <span><strong class="texto-codigo">{{ p.rotulo }}</strong> · {{ p.descricao }}</span>
                  <button type="button" class="acao-recusar acao-pequena" (click)="removerDaFila(p.id)">Remover</button>
                </li>
              }
            </ul>
          } @else {
            <p class="estado-vazio" style="font-size:.8rem;margin-top:6px">Nenhum periférico incluído ainda. Busque pela chapa ou número de série.</p>
          }
        </div>
      }

      <details class="pat-mais-dados" [open]="maisDados()" (toggle)="maisDados.set($any($event.target).open)">
        <summary>Mais dados (opcionais)</summary>
        <div class="grade-formulario">
          <div><label for="cb-grupo">Grupo de material</label>
            <select id="cb-grupo" name="grupo" [(ngModel)]="f.grupo_id"><option value="">Sem grupo</option>
              @for (g of estado.grupos(); track g.id) { <option [value]="g.id">{{ g.nome }}</option> }</select></div>
          <div><label for="cb-uge">UGE</label><input id="cb-uge" name="uge" maxlength="40" [(ngModel)]="f.uge" /></div>
          <div><label for="cb-ua">UA</label><input id="cb-ua" name="ua" maxlength="40" [(ngModel)]="f.ua" /></div>
          <div><label for="cb-divisao">Divisão</label><input id="cb-divisao" name="divisao" maxlength="80" [(ngModel)]="f.divisao" /></div>
          <div><label for="cb-aquisicao">Valor de aquisição (R$)</label><input id="cb-aquisicao" name="valor_aquisicao" inputmode="decimal" placeholder="0,00" [(ngModel)]="f.valor_aquisicao" /></div>
          <div><label for="cb-atual">Valor atual (R$)</label><input id="cb-atual" name="valor_atual" inputmode="decimal" placeholder="0,00" [(ngModel)]="f.valor_atual" /></div>
          <div><label for="cb-data">Data de aquisição</label><input id="cb-data" name="data_aquisicao" type="date" [(ngModel)]="f.data_aquisicao" /></div>
          <div><label for="cb-garantia">Meses de garantia</label><input id="cb-garantia" name="garantia_meses" type="number" inputmode="numeric" min="0" [(ngModel)]="f.garantia_meses" />
            <small class="dica">{{ fimGarantia() }}</small></div>
          <!-- Marca/Modelo ficam aqui somente para bens não-TI; quando TI está ativo aparecem na seção acima -->
          @if (!ehTI()) {
            <div><label for="cb-marca">Marca</label><input id="cb-marca" name="marca" maxlength="80" [(ngModel)]="f.marca" /></div>
            <div><label for="cb-modelo">Modelo</label><input id="cb-modelo" name="modelo" maxlength="80" [(ngModel)]="f.modelo" /></div>
          }
          <div><label for="cb-nf">Nota fiscal</label><input id="cb-nf" name="nota_fiscal" maxlength="60" [(ngModel)]="f.nota_fiscal" /></div>
          <div class="ocupa-duas"><label for="cb-fornecedor">Fornecedor</label><input id="cb-fornecedor" name="fornecedor" maxlength="200" [(ngModel)]="f.fornecedor" /></div>
          <div class="ocupa-duas"><label for="cb-obs">Observações</label><textarea id="cb-obs" name="observacoes" rows="3" [(ngModel)]="f.observacoes"></textarea></div>
        </div>
        <small class="dica">As fotos (até três) entram na página do bem, depois do cadastro. O responsável vem da sala.</small>
      </details>

      <div class="pat-barra-inferior">
        @if (lote()) {
          <label class="pat-marca"><input type="checkbox" name="repetir" [(ngModel)]="repetir" /> Repetir os demais dados do último bem (chapa, número de série e descrição sempre voltam em branco)</label>
          <a class="acao-secundaria" routerLink="/patrimonio">Encerrar lote</a>
        } @else { <a class="acao-secundaria" routerLink="/patrimonio">Cancelar</a> }
        <button [class.carregando]="salvando()" type="submit" class="acao-primaria" [disabled]="salvando() || !valido()">{{ salvando() ? 'Salvando…' : lote() ? 'Cadastrar e próximo' : 'Salvar' }}</button>
      </div>
    </form>

    @if (lendo(); as campo) {
      <app-leitor-codigo [mensagem]="campo === 'serie' ? 'Aponte a câmera para o código de barras do número de série' : 'Aponte a câmera para o QR code ou código de barras da chapa'"
                         (lido)="lerCodigo(campo, $event)" (fechar)="lendo.set(null)" />
    }

    @if (modalPerifAberto()) {
      <div class="fundo-modal" (click)="fecharModalPerif()" animate.leave="mov-fundo-sai"></div>
      <div class="modal-portal modal-periferico" role="dialog" aria-modal="true" animate.leave="mov-modal-sai">
        <header>
          <h2>{{ modalPerifModo() === 'categorizar' ? 'Definir categoria do periférico' : 'Registrar periférico' }}</h2>
          <p>{{ modalPerifModo() === 'categorizar' ? 'Este bem ainda não tem categoria TI definida.' : 'Bem não encontrado. Informe os dados para criá-lo.' }}</p>
        </header>
        <div class="grade-formulario">
          @if (modalPerifModo() !== 'criar') {
            <div class="ocupa-duas">
              <p style="margin:0;font-size:.875rem"><strong class="texto-codigo">{{ modalPerifBemEncontrado()?.rotulo }}</strong> · {{ modalPerifBemEncontrado()?.descricao }}</p>
            </div>
          }
          <div class="ocupa-duas">
            <label for="mp-cat">Categoria TI *</label>
            <select id="mp-cat" name="mp_categoria" [(ngModel)]="modalPerifCategoriaId" (ngModelChange)="modalPerifArmQtd = ''">
              <option value="">Escolha a categoria</option>
              @for (c of categoriasTIPeriferico(); track c.id) { <option [value]="c.id">{{ c.nome }}</option> }
            </select>
          </div>
          @if (modalPerifCatObj(); as cat) {
            @if (cat.exige_marca || cat.exige_modelo) {
              <div>
                <label for="mp-marca">Marca{{ cat.exige_marca ? ' *' : '' }}</label>
                <input id="mp-marca" name="mp_marca" maxlength="80" autocomplete="off" [(ngModel)]="modalPerifMarca" />
              </div>
              <div>
                <label for="mp-modelo">Modelo{{ cat.exige_modelo ? ' *' : '' }}</label>
                <input id="mp-modelo" name="mp_modelo" maxlength="80" autocomplete="off" [(ngModel)]="modalPerifModelo" />
              </div>
            }
            @if (cat.exige_ip) {
              <div class="ocupa-duas">
                <label for="mp-ip">Endereço IP *</label>
                <input id="mp-ip" name="mp_ip" maxlength="45" autocomplete="off" placeholder="192.168.1.100" [(ngModel)]="modalPerifIp" />
              </div>
            }
            @if (cat.exige_mac) {
              <div class="ocupa-duas">
                <label for="mp-mac">Endereço MAC *</label>
                <input id="mp-mac" name="mp_mac" maxlength="17" autocomplete="off" placeholder="AA:BB:CC:DD:EE:FF" [(ngModel)]="modalPerifMac" />
              </div>
            }
            @if (cat.exige_processador) {
              <div class="ocupa-duas">
                <label for="mp-proc">Processador *</label>
                <input id="mp-proc" name="mp_proc" maxlength="120" placeholder="Ex.: Intel Core i5-12400" [(ngModel)]="modalPerifProcessador" />
              </div>
            }
            @if (cat.exige_ram) {
              <div>
                <label for="mp-ram-tipo">Tipo de RAM *</label>
                <select id="mp-ram-tipo" name="mp_ram_tipo" [(ngModel)]="modalPerifRamTipo">
                  <option value="">Escolha</option>
                  @for (t of ramTipos; track t) { <option [value]="t">{{ t }}</option> }
                </select>
              </div>
              <div>
                <label for="mp-ram-qtd">Quantidade de RAM *</label>
                <select id="mp-ram-qtd" name="mp_ram_qtd" [(ngModel)]="modalPerifRamQtd">
                  <option value="">Escolha</option>
                  @for (q of ramQtds; track q) { <option [value]="q">{{ q }}</option> }
                </select>
              </div>
            }
            @if (cat.exige_armazenamento) {
              <div>
                <label for="mp-arm-tipo">Tipo de armazenamento *</label>
                <select id="mp-arm-tipo" name="mp_arm_tipo" [(ngModel)]="modalPerifArmTipo" (ngModelChange)="modalPerifArmQtd = ''">
                  <option value="">Escolha</option>
                  @for (t of armTipos; track t) { <option [value]="t">{{ t }}</option> }
                </select>
              </div>
              <div>
                <label for="mp-arm-qtd">Capacidade *</label>
                <select id="mp-arm-qtd" name="mp_arm_qtd" [(ngModel)]="modalPerifArmQtd">
                  <option value="">Escolha</option>
                  @for (s of modalPerifArmQtds(); track s) { <option [value]="s">{{ s }}</option> }
                </select>
              </div>
            }
          }
        </div>
        <footer class="acoes-formulario">
          <button type="button" class="acao-secundaria" [disabled]="salvandoModalPerif()" (click)="fecharModalPerif()">Cancelar</button>
          <button type="button" class="acao-primaria" [class.carregando]="salvandoModalPerif()" [disabled]="salvandoModalPerif() || !modalPerifCategoriaId || !modalPerifCamposValidos()" (click)="confirmarModalPerif()">
            {{ salvandoModalPerif() ? 'Salvando…' : 'Salvar e adicionar' }}
          </button>
        </footer>
      </div>
    }
  `,
})
export class CadastroBemComponent implements OnInit {
  private readonly api = inject(PatrimonioApiService);
  protected readonly fila = inject(FilaOfflineService);
  private readonly roteador = inject(Router);
  private readonly dialogos = inject(DialogosService);
  protected readonly estado = inject(PatrimonioEstadoService);

  /** Rota `/bens/lote` liga o modo em lote; `?chapa=` preenche a chapa (vem da leitura de um código que não existe). */
  readonly modo = input<string>('', { alias: 'modo' });
  readonly chapa = input<string>('');
  protected readonly lote = computed(() => this.roteador.url.includes('/bens/lote'));

  protected f: Formulario = { ...VAZIO };
  protected readonly conservacoes = Object.entries(ROTULOS_CONSERVACAO);
  protected readonly salvando = signal(false);
  /** Campo cuja leitura de código (câmera) está aberta: a chapa ou o número de série. */
  protected readonly lendo = signal<'chapa' | 'serie' | null>(null);
  protected readonly maisDados = signal(false);
  protected readonly cadastrados = signal(0);
  protected readonly mensagem = signal('');
  /** Bem que já tem a chapa digitada (os dados dele são carregados no formulário e salvar passa a oferecer a movimentação). */
  protected readonly existente = signal<Bem | null>(null);
  protected repetir = true;
  /** Id da sala escolhida (espelha `f.localizacao_id` para o `computed` enxergar a mudança). */
  protected readonly salaId = signal('');
  /** O servidor recusou por sala sem responsável (os dados do aparelho estavam desatualizados): força o painel. */
  private readonly painelForcado = signal(false);
  /** Painel de setor e responsável: aparece na própria tela assim que a sala escolhida não tem esses dados. */
  protected readonly precisaDadosSala = computed(() => this.painelForcado() || !!this.estado.salas().find((s) => s.id === this.salaId() && s.semResponsavel));
  protected readonly sugestoes = signal<string[]>([]);
  private readonly digitacao$ = new Subject<string>();
  protected readonly setores = signal<{ id: number; nome: string }[]>([]);
  protected setorId: number | null = null;
  protected readonly responsavel = signal<OpcaoUsuario[]>([]);
  protected readonly fonteUsuarios = (busca: string) => this.api.opcoesUsuarios(busca);
  // Categorias TI carregadas para o seletor
  protected readonly categoriasTI = signal<CategoriaTI[]>([]);
  protected categoriaTISelecionada(): CategoriaTI | null {
    return this.categoriasTI().find((c) => c.id === this.f.categoria_ti_id) ?? null;
  }
  protected readonly ehTI = signal(false);

  // Hardware chips — expostos para o template
  protected readonly ramTipos = RAM_TIPOS;
  protected readonly ramQtds = RAM_QTDS;
  protected readonly armTipos = ARM_TIPOS;
  // Parte do tipo (DDR4) e do clock (3200 MHz) separados para os chips; f.ram_tipo guarda o valor combinado
  protected readonly ramTipoBase = signal('');
  protected readonly ramClock = signal('');
  // Tipo de armazenamento selecionado; f.armazenamento_tipo guarda o mesmo valor
  protected readonly armTipo = signal('');
  // Valor que foi automaticamente preenchido na descrição ao selecionar a categoria TI; usado para detectar edição manual
  private readonly _descricaoAutoPreenchida = signal('');

  // Estado da seção e modal de inclusão de periféricos
  protected readonly periferosAConectar = signal<Bem[]>([]);
  protected buscaPerif = '';
  protected readonly modalPerifAberto = signal(false);
  protected readonly modalPerifModo = signal<'categorizar' | 'criar'>('criar');
  /** Bem encontrado sem categoria TI (modo categorizar). */
  protected readonly modalPerifBemEncontrado = signal<Bem | null>(null);
  /** Chapa digitada quando o bem não foi encontrado (modo criar). */
  protected modalPerifChapa = '';
  protected modalPerifDescricao = '';
  protected modalPerifCategoriaId = '';
  // Campos de hardware do periférico (aparecem conforme exige_* da categoria selecionada)
  protected modalPerifMarca = '';
  protected modalPerifModelo = '';
  protected modalPerifIp = '';
  protected modalPerifMac = '';
  protected modalPerifProcessador = '';
  protected modalPerifRamTipo = '';
  protected modalPerifRamQtd = '';
  protected modalPerifArmTipo = '';
  protected modalPerifArmQtd = '';
  protected readonly salvandoModalPerif = signal(false);
  /** Categorias TI que podem ser periférico (aparecem no seletor do modal). */
  protected readonly categoriasTIPeriferico = computed(() => this.categoriasTI().filter((c) => c.permite_ser_periferico));

  // Autocomplete de marca e modelo
  protected readonly sugestoesMarca = signal<string[]>([]);
  protected readonly sugestoesModelo = signal<string[]>([]);
  private readonly digitacaoMarca$ = new Subject<string>();
  private readonly digitacaoModelo$ = new Subject<string>();

  protected readonly rotuloSala = () => this.estado.rotuloDaSala(this.f.localizacao_id);
  protected readonly valido = () => {
    if (!(this.f.chapa.trim() || this.f.numero_serie.trim()) || (!this.ehTI() && !this.f.descricao.trim()) || !this.f.localizacao_id) return false;
    if (this.precisaDadosSala() && (!this.setorId || !this.responsavel().length || !this.fila.online())) return false;
    if (this.ehTI()) {
      const cat = this.categoriaTISelecionada();
      if (!cat) return false;
      if (cat.exige_marca && !this.f.marca.trim()) return false;
      if (cat.exige_modelo && !this.f.modelo.trim()) return false;
      if (cat.exige_ip && !this.f.ip.trim()) return false;
      if (cat.exige_mac && !this.f.mac.trim()) return false;
      if (cat.exige_ram && (!this.ramTipoBase() || !this.f.ram_qtd)) return false;
      if (cat.exige_processador && !this.f.processador.trim()) return false;
      if (cat.exige_armazenamento && (!this.armTipo() || !this.f.armazenamento_qtd)) return false;
    }
    return true;
  };

  constructor() {
    this.digitacao$.pipe(
      debounceTime(250),
      switchMap((texto) => (texto.trim().length < 2 ? of([]) : this.api.sugestoesDescricao(texto).pipe(catchError(() => of([]))))),
      takeUntilDestroyed(),
    ).subscribe((lista) => this.sugestoes.set(lista.filter((s) => s.trim().toLowerCase() !== this.f.descricao.trim().toLowerCase())));

    // Autocomplete de marca: filtra pela categoria TI selecionada
    this.digitacaoMarca$.pipe(
      debounceTime(250),
      switchMap((t) => t.trim().length < 2 ? of([]) : this.api.sugestoesMarca(t, this.f.categoria_ti_id || undefined).pipe(catchError(() => of([])))),
      takeUntilDestroyed(),
    ).subscribe((lista) => this.sugestoesMarca.set(lista.filter((s) => s.toLowerCase() !== this.f.marca.toLowerCase())));

    // Autocomplete de modelo: filtra pela marca e categoria TI selecionadas
    this.digitacaoModelo$.pipe(
      debounceTime(250),
      switchMap((t) => t.trim().length < 2 ? of([]) : this.api.sugestoesModelo(t, this.f.marca || undefined, this.f.categoria_ti_id || undefined).pipe(catchError(() => of([])))),
      takeUntilDestroyed(),
    ).subscribe((lista) => this.sugestoesModelo.set(lista.filter((s) => s.toLowerCase() !== this.f.modelo.toLowerCase())));
  }

  ngOnInit(): void {
    void this.estado.carregar().then(() => this.definirPrefixoPadrao());
    if (this.chapa()) this.aplicarCodigo(this.chapa());
    // Carrega as categorias TI ativas para o seletor do formulário
    this.api.categoriasTI().subscribe((c) => this.categoriasTI.set(c));
  }

  /** O prefixo padrão (SPI) vem selecionado; no lote ele só é posto uma vez, e o que a pessoa escolher depois permanece. */
  private definirPrefixoPadrao(): void {
    if (!this.f.prefixo) this.f.prefixo = this.estado.prefixoPadrao();
  }

  private aplicarCodigo(codigo: string): void {
    const partes = separarChapa(codigo, this.estado.prefixos());
    if (partes) { this.f.prefixo = partes.prefixo; this.f.chapa = partes.numero; } else this.f.chapa = codigo.trim();
  }

  /** A chapa como o servidor vai gravar (prefixo + número com 6 dígitos). */
  protected chapaFinal(): string {
    return montarChapa(this.f.prefixo, this.f.chapa);
  }

  protected aoTrocarSala(id: string): void {
    this.salaId.set(id);
    this.painelForcado.set(false);
    this.setorId = null;
    this.responsavel.set([]);
    if (this.precisaDadosSala() && !this.setores().length) this.api.opcoesSetores().subscribe((s) => this.setores.set(s));
  }

  /** Mostra o fim da garantia (aquisição + meses) enquanto a pessoa digita; sem a data de aquisição, "indefinida". */
  protected fimGarantia(): string {
    if (!this.f.data_aquisicao || this.f.garantia_meses === '') return 'Garantia indefinida (falta a data de aquisição ou os meses).';
    const [a, m, d] = this.f.data_aquisicao.split('-').map(Number);
    const fim = new Date(a, m - 1 + Number(this.f.garantia_meses), d);
    return `Fim da garantia: ${fim.toLocaleDateString('pt-BR')}`;
  }

  private corpo(): DadosBem {
    const f = this.f;
    const texto = (v: string) => v.trim() || null;
    const numero = (v: string) => (v.trim() ? v.trim().replace(',', '.') : null);
    return {
      id_cliente: crypto.randomUUID(), prefixo: f.prefixo || null, chapa: f.chapa.trim(), descricao: f.descricao.trim(), localizacao_id: f.localizacao_id, conservacao: f.conservacao, situacao: f.situacao, origem: f.origem,
      grupo_id: f.grupo_id || null, uge: texto(f.uge), ua: texto(f.ua), divisao: texto(f.divisao), valor_aquisicao: numero(f.valor_aquisicao), valor_atual: numero(f.valor_atual),
      data_aquisicao: f.data_aquisicao || null, garantia_meses: f.garantia_meses === '' ? null : Number(f.garantia_meses), marca: texto(f.marca), modelo: texto(f.modelo),
      numero_serie: texto(f.numero_serie), nota_fiscal: texto(f.nota_fiscal), fornecedor: texto(f.fornecedor), observacoes: texto(f.observacoes),
      categoria_ti_id: f.categoria_ti_id || null, ip: texto(f.ip), mac: texto(f.mac),
      ram_tipo: texto(f.ram_tipo), ram_qtd: texto(f.ram_qtd), processador: texto(f.processador),
      armazenamento_tipo: texto(f.armazenamento_tipo), armazenamento_qtd: texto(f.armazenamento_qtd),
    };
  }

  /** Código lido pela câmera: vai para a chapa (e confere se o bem já existe) ou para o número de série. */
  protected lerCodigo(campo: 'chapa' | 'serie', codigo: string): void {
    const valor = codigo.trim();
    if (campo === 'serie') {
      this.f.numero_serie = valor;
      return;
    }
    this.aplicarCodigo(valor);
    this.conferirChapa();
  }

  /** Ao terminar de digitar (ou ler) a chapa: se o bem já existe, carrega os dados dele; a sala escolhida (destino) é mantida. */
  protected conferirChapa(): void {
    const chapa = this.chapaFinal();
    this.existente.set(null);
    if (!chapa || !this.fila.online()) return;
    this.api.bemPorChapa(chapa).subscribe({ next: (bem) => this.carregarExistente(bem), error: () => undefined });
  }

  private carregarExistente(bem: Bem): void {
    const texto = (v: string | number | null) => (v === null || v === undefined ? '' : String(v));
    const sala = this.f.localizacao_id || bem.localizacao_id;
    this.f = {
      prefixo: this.f.prefixo, chapa: bem.chapa ?? this.f.chapa, descricao: bem.descricao, localizacao_id: sala, conservacao: bem.conservacao,
      situacao: bem.situacao === 'em_manutencao' ? 'em_manutencao' : 'ativo', origem: bem.origem, grupo_id: texto(bem.grupo_id), uge: texto(bem.uge), ua: texto(bem.ua),
      divisao: texto(bem.divisao), valor_aquisicao: texto(bem.valor_aquisicao), valor_atual: texto(bem.valor_atual), data_aquisicao: texto(bem.data_aquisicao),
      garantia_meses: texto(bem.garantia_meses), marca: texto(bem.marca), modelo: texto(bem.modelo), numero_serie: texto(bem.numero_serie),
      nota_fiscal: texto(bem.nota_fiscal), fornecedor: texto(bem.fornecedor), observacoes: texto(bem.observacoes),
      categoria_ti_id: texto(bem.categoria_ti_id), ip: texto(bem.ip), mac: texto(bem.mac),
      ram_tipo: texto(bem.ram_tipo), ram_qtd: texto(bem.ram_qtd), processador: texto(bem.processador),
      armazenamento_tipo: texto(bem.armazenamento_tipo), armazenamento_qtd: texto(bem.armazenamento_qtd),
    };
    if (bem.chapa) this.aplicarCodigo(bem.chapa);
    this.salaId.set(sala);
    this.existente.set(bem);
    this.ehTI.set(!!bem.categoria_ti_id);
    // Inicializa os chips de hardware com base nos valores do bem existente
    this._parsearRamTipo(texto(bem.ram_tipo));
    this.armTipo.set(texto(bem.armazenamento_tipo));
  }

  /** Separa "DDR4 3200 MHz" em base "DDR4" e clock "3200 MHz" para selecionar os chips corretos. */
  private _parsearRamTipo(valor: string): void {
    const partes = valor.trim().split(' ');
    if (partes.length >= 1 && (RAM_TIPOS as readonly string[]).includes(partes[0])) {
      this.ramTipoBase.set(partes[0]);
      this.ramClock.set(partes.slice(1).join(' '));
    } else {
      this.ramTipoBase.set('');
      this.ramClock.set('');
    }
  }

  /** Bem que já existe: em vez de cadastrar de novo, pergunta se é para registrar a movimentação (a sala escolhida vira o destino). */
  private async perguntarMovimentacao(bem: Bem): Promise<void> {
    const ok = await this.dialogos.confirmar({
      titulo: 'Bem já cadastrado', mensagem: 'Esse bem já existe no sistema. Registrar movimentação?', rotuloConfirmar: 'Sim, registrar movimentação',
    });
    if (!ok) return;
    const destino = this.f.localizacao_id && this.f.localizacao_id !== bem.localizacao_id ? { destino: this.f.localizacao_id } : {};
    void this.roteador.navigate(['/patrimonio/movimentacoes/nova'], { queryParams: { bem: bem.id, ...destino } });
  }

  /** Bem que já existe e ainda está sem local (levantamento inicial): confirma a sala escolhida e grava na hora, sem movimentação. */
  private async perguntarLocalizacao(bem: Bem): Promise<void> {
    const ok = await this.dialogos.confirmar({
      titulo: 'Bem já cadastrado', mensagem: `Esse bem já está no sistema. Confirmar que ele está na sala ${this.rotuloSala()}?`, rotuloConfirmar: 'Sim, está nesta sala',
    });
    if (!ok) return;
    this.salvando.set(true);
    this.api.localizarBem(bem.id, this.f.localizacao_id).subscribe({
      next: () => {
        this.salvando.set(false);
        this.existente.set(null);
        if (!this.lote()) { void this.roteador.navigate(['/patrimonio/bens', bem.id]); return; }
        // No lote segue para o próximo bem, na mesma sala
        this.cadastrados.update((n) => n + 1);
        this.mensagem.set(`Bem ${bem.rotulo} localizado na sala ${this.rotuloSala()}. Pronto para o próximo.`);
        this.f = { ...VAZIO, localizacao_id: this.f.localizacao_id };
      },
      error: (e) => { this.salvando.set(false); this.dialogos.mostrarErro(e, 'Não foi possível localizar o bem'); },
    });
  }

  /** O que fazer com um bem que já existe: sem local, confirma a sala; em outra sala, oferece a movimentação; na mesma sala, só avisa. */
  private tratarExistente(bem: Bem): void {
    if (bem.sala_codigo === 'ATUALIZAR') void this.perguntarLocalizacao(bem);
    else if (this.f.localizacao_id === bem.localizacao_id) this.dialogos.avisar('Mesma sala', 'Esse bem já está registrado nesta sala.');
    else void this.perguntarMovimentacao(bem);
  }

  protected salvar(): void {
    if (!this.valido() || this.salvando()) return;
    const existente = this.existente();
    const seguir = () => (existente ? this.tratarExistente(existente) : this.enviarBem());
    // Sala sem setor e responsável: salva esses dados primeiro (também para localizar um bem sem local) e, em seguida, segue
    const precisaSala = this.precisaDadosSala() && (!existente || existente.sala_codigo === 'ATUALIZAR');
    if (precisaSala) {
      this.salvando.set(true);
      this.api.dadosSala(this.f.localizacao_id, this.setorId!, this.responsavel()[0].id).subscribe({
        next: () => { this.painelForcado.set(false); void this.estado.carregar(true).then(() => { this.salvando.set(false); seguir(); }); },
        error: (e) => { this.salvando.set(false); this.dialogos.mostrarErro(e, 'Não foi possível salvar os dados da sala'); },
      });
      return;
    }
    seguir();
  }

  private enviarBem(): void {
    const corpo = this.corpo();
    // Sem sinal: guarda no aparelho (o `id_cliente` evita duplicar no reenvio) e segue para o próximo
    if (!this.fila.online()) {
      void this.fila.enfileirar({ tipo: 'cadastro_bem', corpo }, `Cadastro do bem ${corpo.chapa || corpo.numero_serie}`).then(() => this.depoisDeSalvar(true));
      return;
    }
    this.salvando.set(true);
    this.api.cadastrarBem(corpo).subscribe({
      next: (bem) => {
        // Conecta periféricos enfileirados em paralelo (erros não bloqueiam o cadastro)
        const fila = this.periferosAConectar();
        if (!fila.length) { this.depoisDeSalvar(false, bem.id); return; }
        forkJoin(fila.map((p) => this.api.conectarPeriferico(p.id, bem.id).pipe(catchError(() => of(null))))).subscribe(() => this.depoisDeSalvar(false, bem.id));
      },
      error: (e) => {
        this.salvando.set(false);
        if (e?.status === 0) { void this.fila.enfileirar({ tipo: 'cadastro_bem', corpo }, `Cadastro do bem ${corpo.chapa || corpo.numero_serie}`).then(() => this.depoisDeSalvar(true)); return; }
        // A sala ainda não tem setor e responsável: o sistema pede antes de salvar
        if (e?.error?.codigo === 'sala_sem_responsavel') { this.pedirDadosSala(); return; }
        if (e?.error?.codigo === 'conflito' && corpo.chapa) {
          this.api.bemPorChapa(corpo.chapa).subscribe({ next: (bem) => { this.carregarExistente(bem); this.tratarExistente(bem); }, error: () => this.dialogos.mostrarErro(e, 'Não foi possível cadastrar o bem') });
          return;
        }
        this.dialogos.mostrarErro(e, 'Não foi possível cadastrar o bem');
      },
    });
  }

  private pedirDadosSala(): void {
    this.painelForcado.set(true);
    this.api.opcoesSetores().subscribe((s) => this.setores.set(s));
  }

  /** Ao digitar a descrição, busca (depois de uma pausa) o que já foi cadastrado para sugerir e padronizar. */
  protected digitouDescricao(texto: string): void {
    this.f.descricao = texto;
    this.digitacao$.next(texto);
  }

  protected usarSugestao(descricao: string): void {
    this.f.descricao = descricao;
    this.sugestoes.set([]);
  }

  protected alterarTI(valor: boolean): void {
    this.ehTI.set(valor);
    if (!valor) {
      this.f.categoria_ti_id = ''; this.f.ip = ''; this.f.mac = '';
      this.f.ram_tipo = ''; this.f.ram_qtd = ''; this.f.processador = '';
      this.f.armazenamento_tipo = ''; this.f.armazenamento_qtd = '';
      this.ramTipoBase.set(''); this.ramClock.set(''); this.armTipo.set('');
      // Se a descrição foi preenchida automaticamente e não foi editada pelo analista, limpa
      if (this.f.descricao === this._descricaoAutoPreenchida()) this.f.descricao = '';
      this._descricaoAutoPreenchida.set('');
    }
  }

  /** Ao trocar a categoria TI: pré-preenche a descrição com o nome da categoria se ela estiver vazia ou igual ao auto-preenchimento anterior. */
  protected aoTrocarCategoriaTI(id: string): void {
    this.f.categoria_ti_id = id;
    const cat = this.categoriasTI().find((c) => c.id === id);
    if (cat && (this.f.descricao.trim() === '' || this.f.descricao === this._descricaoAutoPreenchida())) {
      this.f.descricao = cat.nome;
      this._descricaoAutoPreenchida.set(cat.nome);
    }
  }

  /** Lê o arquivo .txt do inventario_v2.bat e preenche os campos de hardware. */
  protected importarSpecs(evento: Event): void {
    const arquivo = (evento.target as HTMLInputElement).files?.[0];
    if (!arquivo) return;
    const leitor = new FileReader();
    leitor.onload = () => {
      this._aplicarEspecificacoes(leitor.result as string);
      (evento.target as HTMLInputElement).value = '';
    };
    leitor.readAsText(arquivo, 'utf-8');
  }

  /** Parseia a saída do inventario_v2.bat e atualiza os campos e chips de hardware. */
  private _aplicarEspecificacoes(texto: string): void {
    const secao = (nome: string): string => {
      const re = new RegExp(`\\[${nome}\\][\\r\\n]+(.*?)(?=\\n\\[|$)`, 'si');
      return texto.match(re)?.[1]?.trim() ?? '';
    };
    // Processador: primeira linha da seção
    const proc = secao('PROCESSADOR').split('\n')[0].trim();
    if (proc) this.f.processador = proc;
    // RAM: tipo, clock e total
    const ram = secao('MEMORIA RAM');
    const tipoRam = ram.match(/Tipo:\s*(DDR\d+|LPDDR\d+)/i)?.[1]?.toUpperCase() ?? '';
    const clockRam = ram.match(/Velocidade:\s*(\d+)\s*MHz/i)?.[1] ?? '';
    const totalRam = ram.match(/Total:\s*(\d+)\s*GB/i)?.[1] ?? '';
    if (tipoRam && (RAM_TIPOS as readonly string[]).includes(tipoRam)) {
      this.ramTipoBase.set(tipoRam);
      const clockCompleto = clockRam ? `${clockRam} MHz` : '';
      this.ramClock.set(clockCompleto);
      this.f.ram_tipo = [tipoRam, clockCompleto].filter(Boolean).join(' ');
    }
    if (totalRam) {
      const gb = Number(totalRam);
      const pares: [number, string][] = [[4, '4 GB'], [8, '8 GB'], [16, '16 GB'], [32, '32 GB'], [64, '64 GB']];
      this.f.ram_qtd = pares.find(([v]) => gb <= v)?.[1] ?? '64 GB';
    }
    // Armazenamento: tipo e tamanho (arredondado para a opção mais próxima)
    const arm = secao('ARMAZENAMENTO');
    const tipoArmRaw = arm.match(/Tipo:\s*([^\r\n|]+)/i)?.[1]?.trim() ?? '';
    let tipoArm = '';
    if (/nvme/i.test(tipoArmRaw)) tipoArm = 'SSD NVMe';
    else if (/ssd/i.test(tipoArmRaw)) tipoArm = 'SSD SATA';
    else if (/hdd/i.test(tipoArmRaw)) tipoArm = 'HDD';
    const gbArmStr = arm.match(/Tamanho:\s*([\d,]+)\s*GB/i)?.[1]?.replace(',', '.') ?? '';
    const gbArm = gbArmStr ? parseFloat(gbArmStr) : 0;
    if (tipoArm) {
      this.armTipo.set(tipoArm); this.f.armazenamento_tipo = tipoArm;
      const opcoes = ARM_QTDS[tipoArm] ?? [];
      const toGb = (s: string) => s.endsWith(' TB') ? parseFloat(s) * 1024 : parseFloat(s);
      this.f.armazenamento_qtd = opcoes.find((o) => toGb(o) >= gbArm) ?? opcoes[opcoes.length - 1] ?? '';
    }
    // Rede: IP e MAC
    const rede = secao('REDE');
    const ip = rede.match(/IP:\s*([\d.]+)/i)?.[1] ?? '';
    const mac = rede.match(/MAC:\s*([0-9A-Fa-f:]+)/i)?.[1]?.toUpperCase() ?? '';
    if (ip) this.f.ip = ip;
    if (mac) this.f.mac = mac;
  }

  // ── Chips de hardware ──────────────────────────────────────────────────────

  protected clocksDisponiveis(): string[] { return RAM_CLOCKS[this.ramTipoBase()] ?? []; }
  protected tamanhoArmDisponiveis(): string[] { return ARM_QTDS[this.armTipo()] ?? []; }

  protected selecionarRamTipo(tipo: string): void {
    this.ramTipoBase.set(tipo); this.ramClock.set('');
    this.f.ram_tipo = tipo;
  }

  protected selecionarRamClock(clock: string): void {
    this.ramClock.set(clock);
    this.f.ram_tipo = [this.ramTipoBase(), clock].filter(Boolean).join(' ');
  }

  protected selecionarArmTipo(tipo: string): void {
    this.armTipo.set(tipo); this.f.armazenamento_tipo = tipo; this.f.armazenamento_qtd = '';
  }

  /** Auto-formata o MAC enquanto o usuário digita: só aceita hex e insere ':' a cada 2 caracteres. */
  protected formatarMac(evento: Event): void {
    const input = evento.target as HTMLInputElement;
    const hex = input.value.replace(/[^0-9A-Fa-f]/g, '').toUpperCase().slice(0, 12);
    const mac = hex.match(/.{1,2}/g)?.join(':') ?? hex;
    this.f.mac = mac;
    input.value = mac;
  }

  // ── Autocomplete de marca e modelo ────────────────────────────────────────

  protected digitouMarca(texto: string): void { this.f.marca = texto; this.digitacaoMarca$.next(texto); }
  protected digitouModelo(texto: string): void { this.f.modelo = texto; this.digitacaoModelo$.next(texto); }

  /** Ao focar o campo Modelo: já abre as sugestões filtradas pela marca e categoria, sem precisar digitar nada. */
  protected focarModelo(): void {
    if (!this.f.marca && !this.f.categoria_ti_id) return;
    this.api.sugestoesModelo(this.f.modelo, this.f.marca || undefined, this.f.categoria_ti_id || undefined)
      .pipe(catchError(() => of([])))
      .subscribe((lista) => this.sugestoesModelo.set(lista.filter((s) => s.toLowerCase() !== this.f.modelo.toLowerCase())));
  }

  protected usarSugestaoCampo(campo: 'marca' | 'modelo', valor: string): void {
    this.f[campo] = valor;
    if (campo === 'marca') this.sugestoesMarca.set([]);
    else this.sugestoesModelo.set([]);
  }

  // ── Inclusão de periféricos na fila (cadastro) ───────────────────────────

  /** Categoria TI selecionada no modal de periférico: usada para mostrar/esconder campos. */
  protected modalPerifCatObj(): CategoriaTI | null {
    return this.categoriasTIPeriferico().find((c) => c.id === this.modalPerifCategoriaId) ?? null;
  }

  /** Opções de tamanho de armazenamento do tipo selecionado no modal. */
  protected modalPerifArmQtds(): string[] { return ARM_QTDS[this.modalPerifArmTipo] ?? []; }

  /** Verifica se todos os campos obrigatórios da categoria selecionada estão preenchidos. */
  protected modalPerifCamposValidos(): boolean {
    const cat = this.modalPerifCatObj();
    if (!cat) return true;
    if (cat.exige_marca && !this.modalPerifMarca.trim()) return false;
    if (cat.exige_modelo && !this.modalPerifModelo.trim()) return false;
    if (cat.exige_ip && !this.modalPerifIp.trim()) return false;
    if (cat.exige_mac && !this.modalPerifMac.trim()) return false;
    if (cat.exige_processador && !this.modalPerifProcessador.trim()) return false;
    if (cat.exige_ram && (!this.modalPerifRamTipo || !this.modalPerifRamQtd)) return false;
    if (cat.exige_armazenamento && (!this.modalPerifArmTipo || !this.modalPerifArmQtd)) return false;
    return true;
  }

  /** Limpa todos os campos do modal de periférico. */
  private _limparModalPerif(): void {
    this.modalPerifMarca = this.modalPerifModelo = this.modalPerifIp = this.modalPerifMac = '';
    this.modalPerifProcessador = this.modalPerifRamTipo = this.modalPerifRamQtd = '';
    this.modalPerifArmTipo = this.modalPerifArmQtd = '';
  }

  /** Bem escolhido no combobox: se não tem categoria TI, abre modal para definir; caso contrário enfileira direto. */
  protected aoEscolherPeriferico(b: Bem): void {
    this.buscaPerif = '';
    if (!b.categoria_ti_id) {
      this.modalPerifBemEncontrado.set(b);
      this.modalPerifModo.set('categorizar');
      this.modalPerifCategoriaId = '';
      // Pré-preenche os campos de hardware com o que já existe no bem
      this.modalPerifMarca = b.marca ?? '';
      this.modalPerifModelo = b.modelo ?? '';
      this.modalPerifIp = b.ip ?? '';
      this.modalPerifMac = b.mac ?? '';
      this.modalPerifProcessador = b.processador ?? '';
      this.modalPerifRamTipo = b.ram_tipo ?? '';
      this.modalPerifRamQtd = b.ram_qtd ?? '';
      this.modalPerifArmTipo = b.armazenamento_tipo ?? '';
      this.modalPerifArmQtd = b.armazenamento_qtd ?? '';
      this.modalPerifAberto.set(true);
    } else {
      this._adicionarNaFila(b);
    }
  }

  /** Enter no campo de busca sem selecionar sugestão: busca pela chapa e, se não achar, abre modal para criar. */
  protected aoNaoEncontrarPeriferico(chapa: string): void {
    const c = chapa.trim();
    if (!c) return;
    this.api.bemPorChapa(c).subscribe({
      next: (b) => this.aoEscolherPeriferico(b),
      error: (err) => {
        if ((err as { status?: number }).status === 404) {
          this.modalPerifModo.set('criar');
          this.modalPerifChapa = c;
          this.modalPerifDescricao = '';
          this.modalPerifCategoriaId = '';
          this._limparModalPerif();
          this.modalPerifAberto.set(true);
        } else {
          this.dialogos.mostrarErro(err, 'Não foi possível buscar o bem');
        }
      },
    });
  }

  protected fecharModalPerif(): void {
    if (this.salvandoModalPerif()) return;
    this.modalPerifAberto.set(false);
  }

  protected confirmarModalPerif(): void {
    if (this.salvandoModalPerif()) return;
    if (this.modalPerifModo() === 'categorizar') this._categorizarEAdicionar();
    else this._criarEAdicionar();
  }

  /** Salva a categoria (e campos de hardware) no bem existente e o adiciona à fila. */
  private _categorizarEAdicionar(): void {
    const b = this.modalPerifBemEncontrado()!;
    this.salvandoModalPerif.set(true);
    const t = (v: string) => v.trim() || null;
    this.api.alterarBem(b.id, {
      categoria_ti_id: this.modalPerifCategoriaId,
      marca: t(this.modalPerifMarca), modelo: t(this.modalPerifModelo),
      ip: t(this.modalPerifIp), mac: t(this.modalPerifMac),
      processador: t(this.modalPerifProcessador),
      ram_tipo: t(this.modalPerifRamTipo), ram_qtd: t(this.modalPerifRamQtd),
      armazenamento_tipo: t(this.modalPerifArmTipo), armazenamento_qtd: t(this.modalPerifArmQtd),
    }).subscribe({
      next: (atualizado) => { this.salvandoModalPerif.set(false); this.modalPerifAberto.set(false); this._adicionarNaFila(atualizado); },
      error: (e) => { this.salvandoModalPerif.set(false); this.dialogos.mostrarErro(e, 'Não foi possível categorizar o bem'); },
    });
  }

  /** Cria o bem periférico (com os campos da categoria) e o adiciona à fila. */
  private _criarEAdicionar(): void {
    const t = (v: string) => v.trim() || null;
    // descrição automática: nome da categoria TI (ex.: "Telefone IP", "Monitor")
    const descricaoAuto = this.modalPerifCatObj()?.nome ?? this.modalPerifCategoriaId;
    const dados: DadosBem = {
      chapa: this.modalPerifChapa || null,
      descricao: descricaoAuto,
      localizacao_id: this.f.localizacao_id,
      conservacao: 3, situacao: 'ativo', origem: 'proprio',
      categoria_ti_id: this.modalPerifCategoriaId || null,
      marca: t(this.modalPerifMarca), modelo: t(this.modalPerifModelo),
      ip: t(this.modalPerifIp), mac: t(this.modalPerifMac),
      processador: t(this.modalPerifProcessador),
      ram_tipo: t(this.modalPerifRamTipo), ram_qtd: t(this.modalPerifRamQtd),
      armazenamento_tipo: t(this.modalPerifArmTipo), armazenamento_qtd: t(this.modalPerifArmQtd),
    };
    this.salvandoModalPerif.set(true);
    this.api.cadastrarBem(dados).subscribe({
      next: (novo) => { this.salvandoModalPerif.set(false); this.modalPerifAberto.set(false); this._adicionarNaFila(novo); },
      error: (e) => { this.salvandoModalPerif.set(false); this.dialogos.mostrarErro(e, 'Não foi possível registrar o periférico'); },
    });
  }

  private _adicionarNaFila(b: Bem): void {
    if (this.periferosAConectar().some((p) => p.id === b.id)) return;
    this.periferosAConectar.update((lista) => [...lista, b]);
  }

  protected removerDaFila(id: string): void {
    this.periferosAConectar.update((lista) => lista.filter((p) => p.id !== id));
  }

  private depoisDeSalvar(naFila: boolean, bemId?: string): void {
    this.salvando.set(false);
    if (this.lote()) {
      this.cadastrados.update((n) => n + 1);
      // Mantém a sala; a chapa, o número de série e a descrição são sempre limpos; os demais dados se repetem ou também são limpos, conforme a opção
      this.existente.set(null);
      // O prefixo escolhido permanece de um bem para o outro (a pessoa pode trocá-lo no meio do lote)
      this.f = this.repetir ? { ...this.f, chapa: '', numero_serie: '', descricao: '' } : { ...VAZIO, localizacao_id: this.f.localizacao_id, prefixo: this.f.prefixo };
      this.sugestoes.set([]);
      this.periferosAConectar.set([]);
      this.mensagem.set(naFila ? 'Guardado no aparelho: será enviado quando o sinal voltar.' : 'Bem cadastrado. Pronto para o próximo.');
      return;
    }
    if (naFila) { this.dialogos.avisar('Guardado no aparelho', 'Sem conexão: o cadastro será enviado quando o sinal voltar.'); void this.roteador.navigate(['/patrimonio']); return; }
    void this.roteador.navigate(['/patrimonio/bens', bemId]);
  }
}
