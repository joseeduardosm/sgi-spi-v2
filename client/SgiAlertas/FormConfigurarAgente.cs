// ==============================================================================
// ARQUIVO: FormConfigurarAgente.cs
// AUTOR: José Eduardo Santana Martins
//
// FINALIDADE:
// Formulário que solicita, uma única vez ao administrador, as credenciais
// da conta de serviço do agente de inventário (ex.: agente.inventario).
// As credenciais são salvas cifradas com DPAPI por CredencialAgente.Salvar().
//
// RESUMO TÉCNICO:
// - FormConfigurarAgente: Form fixo, 380×280 px, centralizado.
// - Login e Senha: TextBox; Senha com UseSystemPasswordChar.
// - Propriedades Login e Senha: lidas pelo chamador após DialogResult.OK.
// - Validação básica: campos não podem estar vazios.
//
// FINALIDADE DE NEGÓCIO:
// Permite que o administrador configure a conta de serviço do agente sem
// que a senha apareça em qualquer log, arquivo de configuração ou linha de
// comando — fica somente no DPAPI da máquina.
//
// CONTEXTO NO SISTEMA:
// Aberto por InventarioPatrimonio.AbrirFormulario() quando não há credenciais
// salvas. Após OK, InventarioPatrimonio chama CredencialAgente.Salvar().
//
// ==============================================================================

using System.Drawing;

namespace SgiSpi.Alertas;

/// <summary>
/// Pede login e senha da conta de serviço do agente de inventário.
/// Exibido apenas uma vez, quando as credenciais ainda não estão no DPAPI.
/// </summary>
internal sealed class FormConfigurarAgente : Form
{
    private static readonly Color Vermelho = Color.FromArgb(176, 34, 46);

    private readonly TextBox _login = new();
    private readonly TextBox _senha = new() { UseSystemPasswordChar = true };
    private readonly Button _confirmar = new() { Text = "Salvar" };
    private readonly Button _cancelar = new() { Text = "Cancelar" };
    private readonly Label _aviso = new() { ForeColor = Vermelho, AutoSize = false };

    /// <summary>Login digitado (disponível após DialogResult.OK).</summary>
    public string Login => _login.Text.Trim();
    /// <summary>Senha digitada (disponível após DialogResult.OK; não persiste em memória além do necessário).</summary>
    public string Senha => _senha.Text;

    public FormConfigurarAgente()
    {
        Text = "SGI SPI · Configurar agente de inventário";
        Font = new Font("Segoe UI", 9.5f);
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = MinimizeBox = false;
        TopMost = true;
        ClientSize = new Size(380, 280);
        BackColor = Color.White;
        try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { /* sem ícone */ }

        var faixa = new Panel { Dock = DockStyle.Top, Height = 6, BackColor = Vermelho };
        var titulo = new Label
        {
            Text = "SGI SPI · Agente de Inventário", Font = new Font("Segoe UI", 13f, FontStyle.Bold),
            Left = 24, Top = 20, Width = 332, Height = 28,
        };
        var subtitulo = new Label
        {
            Text = "Informe a conta de serviço usada pelo agente para registrar e atualizar bens no Patrimônio.",
            ForeColor = Color.FromArgb(91, 101, 112), Left = 24, Top = 50, Width = 332, Height = 38,
        };
        var rotuloLogin = new Label { Text = "Login da conta de serviço", Left = 24, Top = 96, Width = 332, Height = 20 };
        _login.SetBounds(24, 118, 332, 27);
        _login.PlaceholderText = "agente.inventario";
        var rotuloSenha = new Label { Text = "Senha", Left = 24, Top = 152, Width = 332, Height = 20 };
        _senha.SetBounds(24, 174, 332, 27);
        _aviso.SetBounds(24, 206, 332, 30);

        _confirmar.SetBounds(188, 240, 80, 28);
        _confirmar.BackColor = Vermelho;
        _confirmar.ForeColor = Color.White;
        _confirmar.FlatStyle = FlatStyle.Flat;
        _confirmar.FlatAppearance.BorderSize = 0;

        _cancelar.SetBounds(276, 240, 80, 28);

        Controls.AddRange([faixa, titulo, subtitulo, rotuloLogin, _login, rotuloSenha, _senha, _aviso, _confirmar, _cancelar]);
        AcceptButton = _confirmar;
        CancelButton = _cancelar;
        _cancelar.DialogResult = DialogResult.Cancel;
        _confirmar.Click += Confirmar;

        Shown += (_, _) => (_login.Text.Length > 0 ? _senha : _login).Focus();
    }

    private void Confirmar(object? sender, EventArgs e)
    {
        if (_login.Text.Trim().Length == 0 || _senha.Text.Length == 0)
        {
            _aviso.Text = "Informe o login e a senha da conta de serviço.";
            return;
        }
        DialogResult = DialogResult.OK;
    }
}
