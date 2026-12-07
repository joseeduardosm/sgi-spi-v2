// Criado por José Eduardo Santana Martins
// Este arquivo serve para comunicar a tela dos aprovadores de release com a API (lista, detalhe, aprovar e reprovar).

import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';

import { ambiente } from '../../../environments/ambiente';
import { AprovacaoRelease } from '../releases/releases.models';

@Injectable({ providedIn: 'root' })
export class AprovacoesApiService {
  private readonly http = inject(HttpClient);
  private readonly base = `${ambiente.urlApi}/aprovacoes/releases`;

  /** Releases em que o usuário logado é aprovador na rodada atual. */
  listar() {
    return this.http.get<AprovacaoRelease[]>(this.base);
  }

  obter(id: string) {
    return this.http.get<AprovacaoRelease>(`${this.base}/${id}`);
  }

  aprovar(id: string) {
    return this.http.post<AprovacaoRelease>(`${this.base}/${id}/aprovar`, {});
  }

  /** Reprova (justificativa obrigatória): a rodada termina na hora e a release volta ao desenvolvimento. */
  reprovar(id: string, justificativa: string) {
    return this.http.post<AprovacaoRelease>(`${this.base}/${id}/reprovar`, { justificativa });
  }
}
