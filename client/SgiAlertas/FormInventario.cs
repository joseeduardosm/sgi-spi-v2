// ==============================================================================
// ARQUIVO: FormInventario.cs
// AUTOR: José Eduardo Santana Martins
//
// FINALIDADE:
// Formulário interativo da primeira execução do inventário: exibe o hardware
// detectado, pede a chapa do bem, resolve conflitos de MAC e gerencia a
// vinculação de periféricos (monitores e impressoras locais).
//
// RESUMO TÉCNICO:
// - FormInventario: Form 560×640, rolável, faixas de seção e campos dinâmicos.
// - Seção 1 (Hardware): exibe processador, RAM, disco, IP, MAC detectados.
// - Seção 2 (Busca): campo chapa + botão "Buscar no SGI".
//   · Caso A — chapa não encontrada: abre campos para criar (sala, descrição).
//   · Caso B — chapa encontrada, MAC igual: confirma e habilita "Registrar".
//   · Caso C — chapa encontrada, MAC diferente: aviso com dois botões de escolha.
// - Seção 3 (Periféricos): checkboxes dos periféricos detectados; campo chapa
//   para cada um marcado.
// - Botão "Registrar no SGI": chama API, chama InventarioPatrimonio.VincularBem().
//
// FINALIDADE DE NEGÓCIO:
// Substitui o cadastro manual do bem de TI: o analista informa só a chapa
// (que já está na etiqueta do equipamento) e o agente preenche o restante.
//
// CONTEXTO NO SISTEMA:
// Aberto por InventarioPatrimonio.AbrirFormularioOuStatus(). Usa ClienteApi.cs
// para buscar/criar bens e ColetorPerifericos.cs para listar periféricos.
// Após registrar, chama InventarioPatrimonio.VincularBem().
//
// ==============================================================================

using System.Drawing;

namespace SgiSpi.Alertas;

/// <summary>
/// Formulário de primeiro cadastro / reconciliação do bem no SGI.
/// Coleta o hardware, pede a chapa e gerencia os três casos possíveis.
/// </summary>
internal sealed class FormInventario : Form
{
    private static readonly Color Vermelho = Color.FromArgb(176, 34, 46);
    private static readonly Color CinzaClaro = Color.FromArgb(246, 247, 249);
    private static readonly Color CinzaTexto = Color.FromArgb(91, 101, 112);

    private readonly ClienteApi _api;
    private readonly InventarioPatrimonio _inventario;

    // --- Dados coletados ---
    private DadosHardware? _hardware;
    private List<LocalizacaoResumo>? _salas;
    private List<Periferico> _perifericos = [];
    private BemResumo? _bemEncontrado;

    // --- Controles da seção de hardware ---
    private readonly Label _lblProcessador = new() { AutoSize = false };
    private readonly Label _lblRam = new() { AutoSize = false };
    private readonly Label _lblDisco = new() { AutoSize = false };
    private readonly Label _lblIp = new() { AutoSize = false };
    private readonly Label _lblMac = new() { AutoSize = false };
    private readonly Label _lblCarregandoHw = new() { ForeColor = CinzaTexto };

    // --- Controles da seção de busca ---
    private readonly TextBox _txtChapa = new();
    private readonly Button _btnBuscar = new() { Text = "Buscar no SGI" };
    private readonly Label _lblResultado = new() { AutoSize = false, ForeColor = CinzaTexto };
    private readonly Panel _panelCriar = new() { Visible = false }; // Campos de criação (Caso A)
    private readonly Panel _panelConflito = new() { Visible = false }; // Aviso MAC diferente (Caso C)
    private ComboBox? _cmbSala;
    private TextBox? _txtDescricao;

    // --- Controles dos periféricos ---
    private readonly Panel _panelPerifericos = new() { Visible = false };
    private readonly FlowLayoutPanel _listaPerif = new() { AutoSize = true };

    // --- Botão final ---
    private readonly Button _btnRegistrar = new() { Text = "Registrar no SGI", Enabled = false };
    private readonly Button _btnCancelar = new() { Text = "Cancelar" };
    private readonly Label _lblErroFinal = new() { ForeColor = Vermelho, AutoSize = false };


    public FormInventario(ClienteApi api, InventarioPatrimonio inventario)
    {
        _api = api;
        _inventario = inventario;

        Text = "SGI SPI · Inventário de Patrimônio";
        Font = new Font("Segoe UI", 9.5f);
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        MinimizeBox = false;
        BackColor = Color.White;
        ClientSize = new Size(560, 660);
        try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { /* sem ícone */ }

        ConstruirLayout();
        Load += async (_, _) => await CarregarDadosAsync();
    }

    private void ConstruirLayout()
    {
        var faixa = new Panel { Dock = DockStyle.Top, Height = 6, BackColor = Vermelho };
        var titulo = new Label
        {
            Text = "Inventário de Patrimônio", Font = new Font("Segoe UI", 14f, FontStyle.Bold),
            Left = 24, Top = 16, Width = 512, Height = 28,
        };
        var subtitulo = new Label
        {
            Text = "Preencha a chapa do bem para registrar ou atualizar os dados de hardware no SGI.",
            ForeColor = CinzaTexto, Left = 24, Top = 46, Width = 512, Height = 36,
        };

        // === Seção: Hardware detectado ===
        var secHw = CriarRotuloSecao("Hardware detectado", 90);
        _lblCarregandoHw.SetBounds(24, 112, 512, 20);
        _lblCarregandoHw.Text = "Detectando hardware…";

        _lblProcessador.SetBounds(24, 112, 512, 20);
        _lblRam.SetBounds(24, 136, 512, 20);
        _lblDisco.SetBounds(24, 160, 512, 20);
        _lblIp.SetBounds(24, 184, 512, 20);
        _lblMac.SetBounds(24, 208, 512, 20);
        foreach (var l in new[] { _lblProcessador, _lblRam, _lblDisco, _lblIp, _lblMac })
        { l.Visible = false; l.ForeColor = Color.FromArgb(31, 38, 45); }

        // === Seção: Chapa ===
        var secChapa = CriarRotuloSecao("Chapa do patrimônio", 240);
        var rotuloChapa = new Label { Text = "Chapa", Left = 24, Top = 262, Width = 100, Height = 20 };
        _txtChapa.SetBounds(24, 284, 300, 27);
        _txtChapa.PlaceholderText = "SPI-00001";
        _txtChapa.CharacterCasing = CharacterCasing.Upper;
        _btnBuscar.SetBounds(332, 284, 110, 27);
        _btnBuscar.BackColor = Color.FromArgb(240, 241, 243);
        _btnBuscar.FlatStyle = FlatStyle.Flat;
        _btnBuscar.FlatAppearance.BorderColor = Color.FromArgb(205, 210, 216);
        _btnBuscar.Click += async (_, _) => await BuscarBemAsync();
        _lblResultado.SetBounds(24, 318, 512, 36);

        // --- Painel de criação (Caso A: chapa não encontrada) ---
        _panelCriar.SetBounds(24, 360, 512, 120);
        var lblSala = new Label { Text = "Sala / Localização", Left = 0, Top = 0, Width = 240, Height = 20 };
        _cmbSala = new ComboBox { Left = 0, Top = 22, Width = 240, Height = 27, DropDownStyle = ComboBoxStyle.DropDownList };
        var lblDesc = new Label { Text = "Descrição do bem", Left = 0, Top = 54, Width = 512, Height = 20 };
        _txtDescricao = new TextBox { Left = 0, Top = 76, Width = 512, Height = 27 };
        _txtDescricao.PlaceholderText = "Ex.: Notebook Dell Latitude 5420";
        _panelCriar.Controls.AddRange([lblSala, _cmbSala, lblDesc, _txtDescricao]);

        // --- Painel de conflito (Caso C: MAC diferente) ---
        _panelConflito.SetBounds(24, 360, 512, 90);
        var iconConflito = new Label
        {
            Text = "⚠ Este bem está cadastrado com outro endereço MAC.",
            ForeColor = Color.FromArgb(154, 100, 0), Left = 0, Top = 0, Width = 512, Height = 20,
        };
        var btnAtualizarMac = new Button { Text = "Atualizar MAC para esta máquina", Left = 0, Top = 28, Width = 240, Height = 27 };
        btnAtualizarMac.FlatStyle = FlatStyle.Flat;
        btnAtualizarMac.FlatAppearance.BorderColor = Color.FromArgb(205, 210, 216);
        btnAtualizarMac.Click += (_, _) =>
        {
            // Aceita o bem com o MAC atual e habilita o registro
            _lblResultado.ForeColor = CinzaTexto;
            _lblResultado.Text = $"Bem encontrado: {_bemEncontrado?.Descricao ?? ""} · {_bemEncontrado?.SalaRotulo ?? ""}";
            _panelConflito.Visible = false;
            _btnRegistrar.Enabled = true;
        };
        var btnReverChapa = new Button { Text = "Rever a chapa digitada", Left = 248, Top = 28, Width = 200, Height = 27 };
        btnReverChapa.FlatStyle = FlatStyle.Flat;
        btnReverChapa.FlatAppearance.BorderColor = Color.FromArgb(205, 210, 216);
        btnReverChapa.Click += (_, _) =>
        {
            _panelConflito.Visible = false;
            _bemEncontrado = null;
            _lblResultado.Text = "";
            _txtChapa.Focus();
        };
        _panelConflito.Controls.AddRange([iconConflito, btnAtualizarMac, btnReverChapa]);

        // === Seção: Periféricos ===
        var secPerif = CriarRotuloSecao("Periféricos detectados", 490);
        _panelPerifericos.SetBounds(24, 512, 512, 100);
        _listaPerif.SetBounds(0, 0, 512, 100);
        _listaPerif.FlowDirection = FlowDirection.TopDown;
        _listaPerif.WrapContents = false;
        _panelPerifericos.Controls.Add(_listaPerif);

        // === Rodapé com botões ===
        _lblErroFinal.SetBounds(24, 620, 400, 28);
        _btnCancelar.SetBounds(362, 622, 80, 28);
        _btnCancelar.FlatStyle = FlatStyle.Flat;
        _btnCancelar.FlatAppearance.BorderColor = Color.FromArgb(205, 210, 216);
        _btnCancelar.DialogResult = DialogResult.Cancel;
        _btnRegistrar.SetBounds(450, 622, 86, 28);
        _btnRegistrar.BackColor = Vermelho;
        _btnRegistrar.ForeColor = Color.White;
        _btnRegistrar.FlatStyle = FlatStyle.Flat;
        _btnRegistrar.FlatAppearance.BorderSize = 0;
        _btnRegistrar.Click += async (_, _) => await RegistrarAsync();

        Controls.AddRange([
            faixa, titulo, subtitulo, secHw, _lblCarregandoHw,
            _lblProcessador, _lblRam, _lblDisco, _lblIp, _lblMac,
            secChapa, rotuloChapa, _txtChapa, _btnBuscar, _lblResultado,
            _panelCriar, _panelConflito,
            secPerif, _panelPerifericos,
            _lblErroFinal, _btnCancelar, _btnRegistrar,
        ]);
        CancelButton = _btnCancelar;
    }

    private async Task CarregarDadosAsync()
    {
        // Coleta hardware e salas em paralelo em thread de fundo
        var hwTask = Task.Run(ColetorHardware.Coletar);
        var perTask = Task.Run(ColetorPerifericos.Coletar);
        var salasTask = _api.ListarLocalizacoesAsync();

        await Task.WhenAll(hwTask, perTask, salasTask);
        _hardware = hwTask.Result;
        _perifericos = perTask.Result;
        _salas = salasTask.Result?.Where(l => l.Tipo == "sala" && l.Ativo).OrderBy(l => l.Rotulo).ToList() ?? [];

        // Atualiza os labels de hardware na thread da UI
        _lblCarregandoHw.Visible = false;
        _lblProcessador.Text = $"Processador: {_hardware.Processador ?? "não detectado"}"; _lblProcessador.Visible = true;
        _lblRam.Text = $"RAM: {CombinarRam(_hardware.RamQtd, _hardware.RamTipo)}"; _lblRam.Visible = true;
        _lblDisco.Text = $"Disco: {CombinarDisco(_hardware.ArmazenamentoQtd, _hardware.ArmazenamentoTipo)}"; _lblDisco.Visible = true;
        _lblIp.Text = $"IP: {_hardware.Ip ?? "não detectado"}"; _lblIp.Visible = true;
        _lblMac.Text = $"MAC: {_hardware.Mac ?? "não detectado"}"; _lblMac.Visible = true;

        // Preenche o combo de salas
        if (_cmbSala is not null)
        {
            _cmbSala.Items.Clear();
            foreach (var s in _salas) _cmbSala.Items.Add(new ItemSala(s));
            if (_cmbSala.Items.Count > 0) _cmbSala.SelectedIndex = 0;
        }

        // Lista os periféricos detectados com checkboxes
        PreencherPerifericos();
    }

    private void PreencherPerifericos()
    {
        _listaPerif.Controls.Clear();
        if (_perifericos.Count == 0)
        {
            var nenhum = new Label { Text = "Nenhum periférico detectado.", ForeColor = CinzaTexto, Width = 400, Height = 20 };
            _listaPerif.Controls.Add(nenhum);
        }
        else
        {
            foreach (var p in _perifericos)
            {
                var linha = new Panel { Width = 500, Height = 28 };
                var chk = new CheckBox { Text = $"{p.Nome} ({p.Tipo})", Left = 0, Top = 4, Width = 300, Height = 20 };
                var lblChapa = new Label { Text = "Chapa:", Left = 304, Top = 6, Width = 44, Height = 18 };
                var txtChapa = new TextBox { Left = 352, Top = 2, Width = 100, Height = 24, CharacterCasing = CharacterCasing.Upper };
                txtChapa.PlaceholderText = "SPI-00000";
                txtChapa.Enabled = false;
                chk.CheckedChanged += (_, _) => txtChapa.Enabled = chk.Checked;
                linha.Controls.AddRange([chk, lblChapa, txtChapa]);
                // Guardamos referências para usar no Registrar
                linha.Tag = (p, chk, txtChapa);
                _listaPerif.Controls.Add(linha);
            }
        }
        _panelPerifericos.Visible = true;
    }

    private async Task BuscarBemAsync()
    {
        var chapa = _txtChapa.Text.Trim();
        if (string.IsNullOrEmpty(chapa))
        {
            _lblResultado.ForeColor = Vermelho;
            _lblResultado.Text = "Informe a chapa antes de buscar.";
            return;
        }
        _btnBuscar.Enabled = false;
        _btnRegistrar.Enabled = false;
        _panelCriar.Visible = false;
        _panelConflito.Visible = false;
        _lblResultado.ForeColor = CinzaTexto;
        _lblResultado.Text = "Buscando…";
        try
        {
            _bemEncontrado = await _api.BuscarBemPorChapaAsync(chapa);
            if (_bemEncontrado is null)
            {
                // Caso A: chapa não encontrada → oferecer criação
                _lblResultado.ForeColor = CinzaTexto;
                _lblResultado.Text = "Chapa não cadastrada no SGI. Preencha os dados abaixo para criar:";
                _panelCriar.Visible = true;
                _btnRegistrar.Enabled = true;
            }
            else if (MacsIguais(_bemEncontrado.Mac, _hardware?.Mac))
            {
                // Caso B: chapa existe, MAC igual → confirmar atualização
                _lblResultado.ForeColor = CinzaTexto;
                _lblResultado.Text = $"Bem encontrado: {_bemEncontrado.Descricao} · {_bemEncontrado.SalaRotulo}";
                _btnRegistrar.Enabled = true;
            }
            else
            {
                // Caso C: chapa existe, MAC diferente → aviso de conflito
                _lblResultado.ForeColor = Color.FromArgb(154, 100, 0);
                _lblResultado.Text = $"MAC no SGI: {_bemEncontrado.Mac ?? "—"} · MAC desta máquina: {_hardware?.Mac ?? "—"}";
                // Preenche o texto do aviso no painel de conflito
                if (_panelConflito.Controls[0] is Label lbl)
                    lbl.Text = $"⚠ {_bemEncontrado.Descricao} está cadastrado com outro endereço MAC.";
                _panelConflito.Visible = true;
            }
        }
        catch (SemConexaoException erro)
        {
            _lblResultado.ForeColor = Vermelho;
            _lblResultado.Text = erro.Message;
        }
        finally
        {
            _btnBuscar.Enabled = true;
        }
    }

    private async Task RegistrarAsync()
    {
        _btnRegistrar.Enabled = false;
        _lblErroFinal.Text = "";
        try
        {
            BemResumo? bemFinal;
            if (_bemEncontrado is null)
            {
                // Caso A: criar bem novo
                if (_cmbSala?.SelectedItem is not ItemSala sala || _txtDescricao is null || string.IsNullOrWhiteSpace(_txtDescricao.Text))
                {
                    _lblErroFinal.Text = "Selecione a sala e preencha a descrição.";
                    _btnRegistrar.Enabled = true;
                    return;
                }
                var chapa = _txtChapa.Text.Trim();
                var mac = _hardware?.Mac ?? "";
                var gravacao = new GravacaoBemAgente(
                    Chapa: chapa, Descricao: _txtDescricao.Text.Trim(),
                    LocalizacaoId: sala.Id, Ip: _hardware?.Ip, Mac: _hardware?.Mac,
                    Processador: _hardware?.Processador, RamTipo: _hardware?.RamTipo, RamQtd: _hardware?.RamQtd,
                    ArmazenamentoTipo: _hardware?.ArmazenamentoTipo, ArmazenamentoQtd: _hardware?.ArmazenamentoQtd,
                    IdCliente: $"agente:{mac}");
                bemFinal = await _api.CriarBemAgenteAsync(gravacao);
            }
            else
            {
                // Caso B ou C (após aceitar conflito): atualizar bem existente
                var atualizacao = new AtualizacaoBemAgente(
                    _hardware?.Ip, _hardware?.Mac, _hardware?.Processador,
                    _hardware?.RamTipo, _hardware?.RamQtd, _hardware?.ArmazenamentoTipo, _hardware?.ArmazenamentoQtd);
                bemFinal = await _api.AtualizarBemAgenteAsync(_bemEncontrado.Id, atualizacao);
            }

            if (bemFinal is null) { _lblErroFinal.Text = "Resposta inesperada do SGI."; _btnRegistrar.Enabled = true; return; }

            // Vincula os periféricos marcados
            await VincularPerifericosAsync(bemFinal.Id);

            // Registra o vínculo localmente e fecha o formulário
            _inventario.VincularBem(bemFinal.Id, bemFinal.Chapa ?? "", bemFinal.Descricao);
            MessageBox.Show($"Bem registrado com sucesso!\n{bemFinal.Descricao} · {bemFinal.SalaRotulo}",
                "SGI SPI · Inventário", MessageBoxButtons.OK, MessageBoxIcon.Information);
            DialogResult = DialogResult.OK;
        }
        catch (SemConexaoException erro)
        {
            _lblErroFinal.Text = erro.Message;
            _btnRegistrar.Enabled = true;
        }
    }

    /// <summary>
    /// Vincula ao bem os periféricos cujos checkboxes foram marcados e cujas
    /// chapas foram preenchidas. Falhas individuais não cancelam os demais.
    /// </summary>
    private async Task VincularPerifericosAsync(string bemPrincipalId)
    {
        foreach (Panel linha in _listaPerif.Controls.OfType<Panel>())
        {
            if (linha.Tag is not (Periferico, CheckBox chk, TextBox txtChapa)) continue;
            if (!chk.Checked || string.IsNullOrWhiteSpace(txtChapa.Text)) continue;
            try
            {
                var perifeD = await _api.BuscarBemPorChapaAsync(txtChapa.Text.Trim());
                if (perifeD is null) continue;
                // POST /patrimonio/bens/{id}/conectar com X-Canal: agente
                await _api.ConectarPerifericoAgenteAsync(perifeD.Id, bemPrincipalId);
            }
            catch { /* Falha num periférico não impede os outros */ }
        }
    }

    // --- Helpers visuais ---

    private Label CriarRotuloSecao(string texto, int top)
    {
        var linha = new Panel
        {
            Left = 0, Top = top, Width = 560, Height = 1,
            BackColor = Color.FromArgb(229, 231, 235),
        };
        Controls.Add(linha);
        return new Label
        {
            Text = texto.ToUpperInvariant(),
            Font = new Font("Segoe UI", 8f, FontStyle.Bold),
            ForeColor = CinzaTexto, Left = 24, Top = top + 8, Width = 512, Height = 20,
        };
    }

    private static string CombinarRam(string? qtd, string? tipo) =>
        (qtd, tipo) switch
        {
            (null, null) => "não detectada",
            (var q, null) => q!,
            (null, var t) => t!,
            (var q, var t) => $"{q} {t}",
        };

    private static string CombinarDisco(string? qtd, string? tipo) =>
        (qtd, tipo) switch
        {
            (null, null) => "não detectado",
            (var q, null) => q!,
            (null, var t) => t!,
            (var q, var t) => $"{tipo} {qtd}",
        };

    private static bool MacsIguais(string? macSgi, string? macLocal) =>
        !string.IsNullOrEmpty(macSgi) && !string.IsNullOrEmpty(macLocal) &&
        macSgi.Replace(":", "").Equals(macLocal.Replace(":", ""), StringComparison.OrdinalIgnoreCase);

    /// <summary>Wrapper de item para o ComboBox de salas, mostrando o rótulo legível.</summary>
    private sealed class ItemSala(LocalizacaoResumo sala)
    {
        public string Id => sala.Id;
        public override string ToString() => sala.Rotulo;
    }
}
