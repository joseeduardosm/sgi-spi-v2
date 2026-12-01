// Criado por José Eduardo Santana Martins
// Este arquivo serve para chamar a API do plano de face da rede (/api/rede).

import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { ambiente } from '../../../environments/ambiente';
import {
  BemResumo, CaminhoRede, EquipamentoDetalhe, EquipamentoResumo, GravacaoEquipamento, GravacaoModelo, GravacaoPonto, GravacaoPorta, GravacaoRack, ModeloFace, PontoRede, PortaDetalhe,
  ParametrosRede, PortaDoBem, Rack, SalaResumo, TopologiaFaces, TopologiaRede, Vlan,
  AplicacaoLeitura, CriacaoEquipamento, DestinoCadastro, FuncaoEquipamento, IndicadoresRede, LadoPatch, PortaListada, ResultadoTesteLeitura, ResumoLeitura, TipoEquipamento,
  ResultadoScanMac,
} from './rede.models';

@Injectable({ providedIn: 'root' })
export class RedeApiService {
  private readonly http = inject(HttpClient);
  private readonly base = `${ambiente.urlApi}/rede`;

  /** Passo Conexão do cadastro: só os equipamentos (e as portas) elegíveis para ficar acima de um novo deste tipo e função. */
  destinosCadastro(tipo: TipoEquipamento, funcao: FuncaoEquipamento | null): Observable<DestinoCadastro[]> {
    let params = new HttpParams().set('tipo', tipo);
    if (funcao) params = params.set('funcao', funcao);
    return this.http.get<DestinoCadastro[]>(`${this.base}/equipamentos/destinos-cadastro`, { params });
  }

  equipamentos(busca = '', tipo = ''): Observable<EquipamentoResumo[]> {
    let params = new HttpParams().set('busca', busca);
    if (tipo) params = params.set('tipo', tipo);
    return this.http.get<EquipamentoResumo[]>(`${this.base}/equipamentos`, { params });
  }

  /** Árvore da rede montada pelas conexões, sempre com o core no topo (o "Focar em" recorta na própria tela). */
  topologia(): Observable<TopologiaRede> {
    return this.http.get<TopologiaRede>(`${this.base}/topologia`);
  }

  /** Topologia v2: a mesma árvore, com a face de cada equipamento e todos os cabos porta a porta. */
  topologiaFaces(): Observable<TopologiaFaces> {
    return this.http.get<TopologiaFaces>(`${this.base}/topologia/faces`);
  }

  /** Parâmetros do módulo (intervalo do ping); só Controle total. */
  parametros(): Observable<ParametrosRede> {
    return this.http.get<ParametrosRede>(`${this.base}/parametros`);
  }

  salvarParametros(dados: ParametrosRede): Observable<ParametrosRede> {
    return this.http.put<ParametrosRede>(`${this.base}/parametros`, dados);
  }

  equipamento(id: string): Observable<EquipamentoDetalhe> {
    return this.http.get<EquipamentoDetalhe>(`${this.base}/equipamentos/${id}`);
  }

  /** Cria (com o cabo do cadastro em cadeia, `ligacao`) ou altera um equipamento (na alteração, a ligação não vai). */
  salvarEquipamento(id: string | null, dados: GravacaoEquipamento | CriacaoEquipamento): Observable<EquipamentoDetalhe> {
    return id ? this.http.put<EquipamentoDetalhe>(`${this.base}/equipamentos/${id}`, dados) : this.http.post<EquipamentoDetalhe>(`${this.base}/equipamentos`, dados);
  }

  /** Entra por SSH só leitura num equipamento ainda não cadastrado e devolve o que leu (nada é gravado). */
  testarLeitura(dados: { ip: string; usuario: string; senha: string; porta: number; modelo_face_id: string | null; tipo: string; funcao: string | null }):
    Observable<ResultadoTesteLeitura> {
    return this.http.post<ResultadoTesteLeitura>(`${this.base}/leitura/testar`, dados);
  }

  /** Lê o equipamento (com o acesso gravado), liga sozinho os vizinhos LLDP e devolve o resumo do resto. */
  lerEquipamento(id: string): Observable<ResumoLeitura> {
    return this.http.post<ResumoLeitura>(`${this.base}/equipamentos/${id}/leitura`, {});
  }

  ultimaLeitura(id: string): Observable<ResumoLeitura | null> {
    return this.http.get<ResumoLeitura | null>(`${this.base}/equipamentos/${id}/leitura`);
  }

  aplicarLeitura(id: string, dados: AplicacaoLeitura): Observable<EquipamentoDetalhe> {
    return this.http.post<EquipamentoDetalhe>(`${this.base}/equipamentos/${id}/leitura/aplicar`, dados);
  }

  excluirEquipamento(id: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/equipamentos/${id}`);
  }

  porta(id: string): Observable<PortaDetalhe> {
    return this.http.get<PortaDetalhe>(`${this.base}/portas/${id}`);
  }

  configurarPorta(id: string, dados: GravacaoPorta): Observable<PortaDetalhe> {
    return this.http.put<PortaDetalhe>(`${this.base}/portas/${id}`, dados);
  }

  /** Liga a porta (no patch panel, o `lado`) a outra porta (com `outro_lado` se ela for de patch panel), a um bem ou a uma descrição. */
  ligar(id: string, dados: { lado?: LadoPatch | null; porta_id?: string | null; outro_lado?: LadoPatch | null; bem_id?: string | null; descricao?: string }): Observable<PortaDetalhe> {
    return this.http.post<PortaDetalhe>(`${this.base}/portas/${id}/conexao`, dados);
  }

  /** Troca o que está ligado na porta (ou no lado) numa operação só; `religar_antigo` põe um patch panel no meio do cabo. */
  trocar(id: string, dados: { lado?: LadoPatch | null; porta_id?: string | null; outro_lado?: LadoPatch | null; bem_id?: string | null; descricao?: string;
    religar_antigo?: boolean }): Observable<PortaDetalhe> {
    return this.http.post<PortaDetalhe>(`${this.base}/portas/${id}/conexao/trocar`, dados);
  }

  desligar(id: string, lado: LadoPatch | null = null): Observable<PortaDetalhe> {
    return this.http.delete<PortaDetalhe>(`${this.base}/portas/${id}/conexao`, lado ? { params: { lado } } : {});
  }

  /** Põe um dispositivo atrás do último da porta (ex.: o PC ligado no telefone IP). */
  adicionarAtras(id: string, dados: { lado?: LadoPatch | null; bem_id?: string | null; descricao?: string }): Observable<PortaDetalhe> {
    return this.http.post<PortaDetalhe>(`${this.base}/portas/${id}/conexao/atras`, dados);
  }

  removerAtras(id: string, dispositivoId: string): Observable<PortaDetalhe> {
    return this.http.delete<PortaDetalhe>(`${this.base}/portas/${id}/conexao/atras/${dispositivoId}`);
  }

  modelos(): Observable<ModeloFace[]> {
    return this.http.get<ModeloFace[]>(`${this.base}/modelos`);
  }

  salvarModelo(id: string | null, dados: GravacaoModelo): Observable<ModeloFace> {
    return id ? this.http.put<ModeloFace>(`${this.base}/modelos/${id}`, dados) : this.http.post<ModeloFace>(`${this.base}/modelos`, dados);
  }

  excluirModelo(id: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/modelos/${id}`);
  }

  vlans(): Observable<Vlan[]> {
    return this.http.get<Vlan[]>(`${this.base}/vlans`);
  }

  /** Cria ou altera a VLAN; sem `cor_indice`, a cor atual fica (na criação, a API sorteia uma). */
  salvarVlan(id: string | null, dados: { numero: number; nome: string; descricao: string; cor_indice?: number | null }): Observable<Vlan> {
    return id ? this.http.put<Vlan>(`${this.base}/vlans/${id}`, dados) : this.http.post<Vlan>(`${this.base}/vlans`, dados);
  }

  excluirVlan(id: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/vlans/${id}`);
  }

  pontos(busca = ''): Observable<PontoRede[]> {
    return this.http.get<PontoRede[]>(`${this.base}/pontos`, { params: { busca } });
  }

  salvarPonto(id: string | null, dados: GravacaoPonto): Observable<PontoRede> {
    return id ? this.http.put<PontoRede>(`${this.base}/pontos/${id}`, dados) : this.http.post<PontoRede>(`${this.base}/pontos`, dados);
  }

  excluirPonto(id: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/pontos/${id}`);
  }

  racks(): Observable<Rack[]> {
    return this.http.get<Rack[]>(`${this.base}/racks`);
  }

  salvarRack(id: string | null, dados: GravacaoRack): Observable<Rack> {
    return id ? this.http.put<Rack>(`${this.base}/racks/${id}`, dados) : this.http.post<Rack>(`${this.base}/racks`, dados);
  }

  excluirRack(id: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/racks/${id}`);
  }

  salas(busca: string, todas = false): Observable<SalaResumo[]> {
    return this.http.get<SalaResumo[]>(`${this.base}/salas`, { params: { busca, todas } });
  }

  bens(busca: string): Observable<BemResumo[]> {
    return this.http.get<BemResumo[]>(`${this.base}/bens`, { params: { busca } });
  }

  /** Do core até a porta e o que está nela (equipamentos, cabos, patch panel, ponto e dispositivos em cascata). */
  caminho(portaId: string): Observable<CaminhoRede> {
    return this.http.get<CaminhoRede>(`${this.base}/portas/${portaId}/caminho`);
  }

  portasDoBem(bemId: string): Observable<PortaDoBem[]> {
    return this.http.get<PortaDoBem[]>(`${this.base}/bens/${bemId}/portas`);
  }

  /** Cards do topo da Rede: portas alteradas nos últimos 7 dias e portas de patch panel com um lado só. */
  indicadores(): Observable<IndicadoresRede> {
    return this.http.get<IndicadoresRede>(`${this.base}/indicadores`);
  }

  /** Lista de um card: `alteradas` (últimos 7 dias) ou `patch-um-lado` (portas de patch panel com um lado só ligado). */
  portasListadas(filtro: 'alteradas' | 'patch-um-lado'): Observable<PortaListada[]> {
    return this.http.get<PortaListada[]>(`${this.base}/${filtro === 'alteradas' ? 'portas-alteradas' : 'portas-patch-um-lado'}`);
  }

  /** Atualiza as credenciais SSH do equipamento (senha em texto, cifrada no backend; vazia = mantém a gravada). */
  atualizarAcessoSsh(id: string, dados: { acesso_usuario: string; acesso_senha?: string | null; acesso_porta: number }): Observable<EquipamentoResumo> {
    return this.http.put<EquipamentoResumo>(`${this.base}/equipamentos/${id}/acesso-ssh`, dados);
  }

  /** Lê a tabela MAC do switch por SSH e devolve propostas e conflitos (somente leitura, nada é gravado). */
  scanMac(id: string): Observable<ResultadoScanMac> {
    return this.http.post<ResultadoScanMac>(`${this.base}/equipamentos/${id}/scan-mac`, {});
  }

  /** Confirma as propostas selecionadas (cria ligações porta ↔ bem). `portaBem` mapeia porta_id → bem_id. */
  aplicarScanMac(id: string, portaBem: Record<string, string>): Observable<EquipamentoDetalhe> {
    return this.http.post<EquipamentoDetalhe>(`${this.base}/equipamentos/${id}/scan-mac/aplicar`, { porta_bem: portaBem });
  }
}
