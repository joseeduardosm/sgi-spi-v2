import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';

import { CabecalhoChamadosComponent } from '../cabecalho-chamados.component';

// Cada item do hub: ícone, título, descrição e rota relativa
const CARDS = [
  { icone: '⚙️', titulo: 'Geral', descricao: 'Prazos de reabertura, cores de SLA e data de entrada', link: './geral' },
  { icone: '📋', titulo: 'Serviços', descricao: 'Catálogo de serviços, campos extras e marcadores', link: './servicos' },
  { icone: '🏷️', titulo: 'Categorias ITIL', descricao: 'Classificação técnica dos chamados', link: './itil' },
  { icone: '🔵', titulo: 'Status', descricao: 'Nomes, cores e sub-status', link: './status' },
  { icone: '⏱️', titulo: 'SLAs', descricao: 'Prazos de atendimento e solução', link: './slas' },
  { icone: '📅', titulo: 'Expedientes', descricao: 'Horários de trabalho', link: './expedientes' },
  { icone: '🏢', titulo: 'Setores', descricao: 'Visibilidade entre setores', link: './setores' },
  { icone: '🔄', titulo: 'Recorrentes', descricao: 'Chamados gerados automaticamente', link: './recorrentes' },
  { icone: '💬', titulo: 'Respostas prontas', descricao: 'Textos de uso rápido no atendimento', link: './respostas' },
  { icone: '⏸️', titulo: 'Motivos de pendência', descricao: 'Motivos para pôr chamado em espera', link: './motivos' },
  { icone: '📚', titulo: 'Base de Conhecimento', descricao: 'Artigos sugeridos ao solicitante ao digitar', link: './conhecimento' },
  { icone: '📺', titulo: 'Painel', descricao: 'Configuração do painel de TV', link: './painel' },
  { icone: '👤', titulo: 'RH', descricao: 'Chamados de Nomeação e Exoneração', link: './rh' },
  { icone: '📦', titulo: 'Migração GLPI', descricao: 'Importação de dados do GLPI', link: './glpi' },
  { icone: '🩺', titulo: 'Saúde', descricao: 'Tarefas automáticas e e-mails', link: './saude' },
];

@Component({
  selector: 'app-hub-parametros',
  standalone: true,
  imports: [RouterLink, CabecalhoChamadosComponent],
  template: `
    <div class="modulo-chamados">
      <app-cabecalho-chamados
        titulo="Parâmetros"
        descricao="Serviços, prazos e horários de trabalho. Nada disso fica no código: muda aqui e vale para os próximos chamados."
      />
      <div class="hub-parametros">
        @for (card of cards; track card.link) {
          <a [routerLink]="card.link" class="hub-card">
            <span class="hub-card-icone">{{ card.icone }}</span>
            <span class="hub-card-titulo">{{ card.titulo }}</span>
            <span class="hub-card-desc">{{ card.descricao }}</span>
          </a>
        }
      </div>
    </div>
  `,
})
export class HubParametrosComponent {
  protected readonly cards = CARDS;
}
