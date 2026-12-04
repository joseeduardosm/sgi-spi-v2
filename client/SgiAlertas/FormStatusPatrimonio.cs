// ==============================================================================
// ARQUIVO: FormStatusPatrimonio.cs
// AUTOR: José Eduardo Santana Martins
//
// FINALIDADE:
// Exibe o status atual do inventário desta máquina: qual bem está vinculado,
// quando foi a última sincronização e um link para abrir o bem no SGI.
// Também oferece o botão "Desvincular" para corrigir a chapa registrada.
//
// RESUMO TÉCNICO:
// - FormStatusPatrimonio: Form fixo, 400×280 px.
// - Exibe: chapa, descrição, data/hora da última sync completa e de rede.
// - Botão "Abrir no SGI": abre o bem no navegador padrão.
// - Botão "Desvincular": retorna DialogResult.Retry (InventarioPatrimonio
//   interpreta como solicitação de novo cadastro).
// - Botão "Fechar": fecha sem alterações.
//
// FINALIDADE DE NEGÓCIO:
// Permite ao analista confirmar se esta máquina está registrada corretamente
// no SGI e quando os dados foram atualizados pela última vez.
//
// CONTEXTO NO SISTEMA:
// Aberto por InventarioPatrimonio.AbrirFormularioOuStatus() quando o
// estado local já tem um BemId. Recebe EstadoInventarioLocal e
// ConfiguracaoPatrimonio para montar o resumo.
//
// ==============================================================================

using System.Diagnostics;
using System.Drawing;

namespace SgiSpi.Alertas;

/// <summary>
/// Janela de status do inventário: mostra o bem vinculado e as datas de sync.
/// </summary>
internal sealed class FormStatusPatrimonio : Form
{
    private static readonly Color Vermelho = Color.FromArgb(176, 34, 46);
    private static readonly Color CinzaTexto = Color.FromArgb(91, 101, 112);

    private readonly EstadoInventarioLocal _estado;
    private readonly ConfiguracaoPatrimonio _config;

    public FormStatusPatrimonio(EstadoInventarioLocal estado, ConfiguracaoPatrimonio config)
    {
        _estado = estado;
        _config = config;

        Text = "SGI SPI · Status do Inventário";
        Font = new Font("Segoe UI", 9.5f);
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = MinimizeBox = false;
        BackColor = Color.White;
        ClientSize = new Size(400, 280);
        try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { /* sem ícone */ }

        ConstruirLayout();
    }

    private void ConstruirLayout()
    {
        var faixa = new Panel { Dock = DockStyle.Top, Height = 6, BackColor = Vermelho };
        var titulo = new Label
        {
            Text = "Inventário Patrimônio", Font = new Font("Segoe UI", 13f, FontStyle.Bold),
            Left = 24, Top = 20, Width = 352, Height = 26,
        };

        // Chapa e descrição do bem vinculado
        var lblChapa = new Label
        {
            Text = $"Bem: {_estado.Chapa ?? "—"}", Font = new Font("Segoe UI", 9.5f, FontStyle.Bold),
            Left = 24, Top = 56, Width = 352, Height = 20, ForeColor = Color.FromArgb(31, 38, 45),
        };
        var lblDesc = new Label
        {
            Text = _estado.Descricao ?? "—",
            Left = 24, Top = 78, Width = 352, Height = 20, ForeColor = CinzaTexto,
        };

        // Datas de sincronização
        var lblSincCompleta = new Label
        {
            Text = $"Última sync completa: {FormatarData(_estado.UltimaSincCompleta)}",
            Left = 24, Top = 110, Width = 352, Height = 20, ForeColor = CinzaTexto,
        };
        var lblSincRede = new Label
        {
            Text = $"Última sync de rede: {FormatarData(_estado.UltimaSincRede)}",
            Left = 24, Top = 132, Width = 352, Height = 20, ForeColor = CinzaTexto,
        };
        var lblCadencia = new Label
        {
            Text = $"Sync de rede a cada {_config.SincronizacaoRedeHoras}h · sync completa a cada {_config.SincronizacaoCompletaHoras}h",
            Left = 24, Top = 156, Width = 352, Height = 20, ForeColor = CinzaTexto,
            Font = new Font("Segoe UI", 8.5f),
        };

        // Botões
        var btnAbrir = new Button
        {
            Text = "Abrir no SGI",
            Left = 24, Top = 232, Width = 110, Height = 28,
            FlatStyle = FlatStyle.Flat,
        };
        btnAbrir.FlatAppearance.BorderColor = Color.FromArgb(205, 210, 216);
        btnAbrir.Click += (_, _) =>
        {
            if (!string.IsNullOrEmpty(_estado.BemId))
                try { Process.Start(new ProcessStartInfo($"https://portal.spi.sp.gov.br/patrimonio/bens/{_estado.BemId}") { UseShellExecute = true }); } catch { /* sem navegador */ }
        };

        // Desvincular: retorna DialogResult.Retry (InventarioPatrimonio reconhece como "recadastrar")
        var btnDesvincular = new Button
        {
            Text = "Desvincular",
            Left = 206, Top = 232, Width = 80, Height = 28,
            FlatStyle = FlatStyle.Flat,
            ForeColor = Vermelho,
        };
        btnDesvincular.FlatAppearance.BorderColor = Color.FromArgb(205, 210, 216);
        btnDesvincular.Click += (_, _) =>
        {
            if (MessageBox.Show("Desvincular esta máquina do bem no SGI?\nVocê poderá cadastrá-la novamente em seguida.",
                    "Desvincular", MessageBoxButtons.YesNo, MessageBoxIcon.Question) == DialogResult.Yes)
                DialogResult = DialogResult.Retry;
        };

        var btnFechar = new Button
        {
            Text = "Fechar", Left = 294, Top = 232, Width = 80, Height = 28,
            FlatStyle = FlatStyle.Flat,
        };
        btnFechar.FlatAppearance.BorderColor = Color.FromArgb(205, 210, 216);
        btnFechar.DialogResult = DialogResult.Cancel;

        Controls.AddRange([faixa, titulo, lblChapa, lblDesc, lblSincCompleta, lblSincRede, lblCadencia, btnAbrir, btnDesvincular, btnFechar]);
        CancelButton = btnFechar;
    }

    /// <summary>Formata DateTime UTC para exibição local no formato "dd/MM/yyyy HH:mm".</summary>
    private static string FormatarData(DateTime? dt) =>
        dt.HasValue ? dt.Value.ToLocalTime().ToString("dd/MM/yyyy HH:mm") : "nunca";
}
