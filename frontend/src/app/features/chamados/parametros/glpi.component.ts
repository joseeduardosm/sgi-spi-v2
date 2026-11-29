import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';

import { MigracaoGlpiComponent } from '../migracao-glpi.component';

@Component({
  selector: 'app-glpi-parametros',
  standalone: true,
  imports: [RouterLink, MigracaoGlpiComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros" class="link-voltar-params">← Parâmetros</a>
      </div>
      <app-migracao-glpi />
    </div>
  `,
})
export class GlpiComponent {}
