// Criado por José Eduardo Santana Martins
// Este arquivo serve para comunicar o frontend com os endpoints do módulo Releases.

import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';

import { ambiente } from '../../../environments/ambiente';
import { AutenticacaoService } from '../../core/autenticacao/autenticacao.service';
import { EventoHistoricoRelease, LogOperacao, OperacaoEmAndamento, OperacaoRelease, Release } from './releases.models';

@Injectable({ providedIn: 'root' })
export class ReleasesApiService {
  private readonly http = inject(HttpClient);
  private readonly auth = inject(AutenticacaoService);
  private readonly base = `${ambiente.urlApi}/releases`;

  listar() {
    return this.http.get<Release[]>(this.base);
  }

  obter(id: string) {
    return this.http.get<Release>(`${this.base}/${id}`);
  }

  criar(dados: { nome: string; ramo: string; descricao?: string }) {
    return this.http.post<Release>(this.base, dados);
  }

  /** Histórico da aprovação (todas as rodadas). */
  historico(id: string) {
    return this.http.get<EventoHistoricoRelease[]>(`${this.base}/${id}/historico`);
  }

  /** Reenvia o convite ao aprovador pendente. */
  cobrar(id: string, aprovadorId: string) {
    return this.http.post<Release>(`${this.base}/${id}/aprovadores/${aprovadorId}/cobrar`, {});
  }

  /** Troca o aprovador pendente por outro usuário. */
  trocarAprovador(id: string, aprovadorId: string, usuarioId: number) {
    return this.http.post<Release>(`${this.base}/${id}/aprovadores/${aprovadorId}/trocar`, { usuario_id: usuarioId });
  }

  /** Prazo vencido: o root aprova no lugar do aprovador, com justificativa. */
  aprovarEmNome(id: string, aprovadorId: string, justificativa: string) {
    return this.http.post<Release>(`${this.base}/${id}/aprovadores/${aprovadorId}/aprovar-em-nome`, { justificativa });
  }

  obterLog(id: string, operacao: OperacaoRelease) {
    return this.http.get<LogOperacao>(`${this.base}/${id}/log/${operacao}`);
  }

  /** Provisionamento ou deploy rodando agora (em qualquer release), ou null. */
  operacaoEmAndamento() {
    return this.http.get<OperacaoEmAndamento | null>(`${this.base}/operacao-em-andamento`);
  }

  /**
   * Inicia uma operação (ela roda no servidor em segundo plano) e acompanha o log via SSE.
   * Fechar a página não interrompe a operação: dá para retomar com `acompanhar`.
   */
  iniciarStream(
    rota: 'provisionar-holog' | 'deploy-prod' | 'producao-direta' | 'commit-push',
    releaseId: string,
    aoLinha: (linha: string) => void,
    aoFim: () => void,
    aoErro: (msg: string) => void,
    corpo: Record<string, unknown> = {},
  ): () => void {
    return this.lerSse(`${this.base}/${releaseId}/${rota}`, 'POST', aoLinha, aoFim, aoErro, corpo);
  }

  /** Retoma o acompanhamento do log de uma operação em andamento. */
  acompanhar(
    releaseId: string,
    operacao: OperacaoRelease,
    aoLinha: (linha: string) => void,
    aoFim: () => void,
    aoErro: (msg: string) => void,
  ): () => void {
    return this.lerSse(`${this.base}/${releaseId}/acompanhar/${operacao}`, 'GET', aoLinha, aoFim, aoErro);
  }

  /**
   * Lê um stream SSE via fetch (EventSource não envia Authorization).
   * Chama `aoLinha` para cada linha recebida e `aoFim` ao terminar.
   * Retorna a função que cancela o stream.
   */
  private lerSse(
    url: string,
    metodo: 'GET' | 'POST',
    aoLinha: (linha: string) => void,
    aoFim: () => void,
    aoErro: (msg: string) => void,
    corpo?: Record<string, unknown>,
  ): () => void {
    const token = this.auth.token;
    const controle = new AbortController();

    const executar = async () => {
      try {
        const resposta = await fetch(url, {
          method: metodo,
          headers: {
            Authorization: token ? `Bearer ${token}` : '',
            Accept: 'text/event-stream',
            'Content-Type': 'application/json',
          },
          body: metodo === 'POST' ? JSON.stringify(corpo ?? {}) : undefined,
          signal: controle.signal,
          cache: 'no-store',
        });

        if (!resposta.ok || !resposta.body) {
          let detalhe = `Erro HTTP ${resposta.status}`;
          try { detalhe = (await resposta.json())?.detalhe ?? detalhe; } catch { /* corpo não é JSON */ }
          aoErro(detalhe);
          return;
        }

        const leitor = resposta.body.getReader();
        const decoder = new TextDecoder();
        let acumulado = '';

        for (;;) {
          const { value, done } = await leitor.read();
          if (done) break;
          acumulado += decoder.decode(value, { stream: true });
          let fim: number;
          while ((fim = acumulado.indexOf('\n\n')) >= 0) {
            const bloco = acumulado.slice(0, fim);
            acumulado = acumulado.slice(fim + 2);
            for (const linha of bloco.split('\n')) {
              if (linha.startsWith('data: ')) {
                const conteudo = linha.slice(6).trim();
                if (conteudo === '__fim__') {
                  aoFim();
                  return;
                }
                if (conteudo) aoLinha(conteudo);
              }
            }
          }
        }
        aoFim();
      } catch (err) {
        if ((err as Error)?.name !== 'AbortError') {
          aoErro('Conexão interrompida.');
        }
      }
    };

    void executar();
    return () => controle.abort();
  }
}
