// ==============================================================================
// ARQUIVO: InventarioPatrimonio.cs
// AUTOR: José Eduardo Santana Martins
//
// FINALIDADE:
// Orquestra o módulo de inventário de patrimônio: autentica a conta de
// serviço, gerencia o estado local (bem vinculado, datas de sync) e dispara
// a sincronização periódica em segundo plano.
//
// RESUMO TÉCNICO:
// - CredencialAgente: armazena login e senha da conta de serviço criptografada
//   com Windows DPAPI (ProtectedData.Protect, DataProtectionScope.LocalMachine).
// - EstadoSync: enum NaoConfigurado / Autenticando / Pronto / Sincronizando / Erro.
// - CarregarEstado() / SalvarEstado(): lê e grava patrimonio.json em %LOCALAPPDATA%.
// - IniciarAsync(): autentica a conta de serviço e agenda os timers de sync.
// - SincronizarAsync(completa): coleta hardware via ColetorHardware e chama
//   ClienteApi.AtualizarBemAgenteAsync() com X-Canal: agente.
// - AbrirFormularioOuStatus(): abre FormInventario (1ª vez) ou FormStatusPatrimonio
//   (já configurado).
//
// FINALIDADE DE NEGÓCIO:
// Mantém os dados de hardware do bem no SGI atualizados automaticamente,
// sem intervenção manual, registrando cada atualização como "via agente"
// na linha do tempo do bem.
//
// CONTEXTO NO SISTEMA:
// Instanciado por AplicativoBandeja.cs. Usa ClienteApi.cs (HTTP),
// ColetorHardware.cs (WMI), FormInventario.cs (UI primeira vez),
// FormStatusPatrimonio.cs (UI status). Persiste estado em
// %LOCALAPPDATA%\SgiSpiAlertas\patrimonio.json e credenciais em agente.dat.
//
// ==============================================================================

using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace SgiSpi.Alertas;

/// <summary>Estado atual do módulo de inventário.</summary>
internal enum EstadoSync
{
    NaoConfigurado,  // Sem credencial ou sem bem vinculado
    Autenticando,    // Tentando entrar com a conta de serviço
    Pronto,          // Autenticado e bem vinculado; aguardando próxima sync
    Sincronizando,   // Executando coleta e envio de dados agora
    Erro,            // Falhou na última tentativa (tenta de novo no próximo ciclo)
}

/// <summary>
/// Gerencia as credenciais da conta de serviço do agente.
/// A senha nunca aparece em log nem em texto puro em disco: o DPAPI
/// cifra com a chave da máquina (qualquer usuário do domínio pode decifrar).
/// </summary>
internal static class CredencialAgente
{
    private static readonly string CaminhoDat = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "SgiSpiAlertas", "agente.dat");

    /// <summary>
    /// Salva login e senha cifrados com DPAPI.
    /// DataProtectionScope.LocalMachine = qualquer usuário desta máquina pode decifrar
    /// (necessário em ambientes de domínio onde vários usuários usam o mesmo PC).
    /// </summary>
    public static void Salvar(string login, string senha)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(CaminhoDat)!);
        // Formato simples "login:senha"; o separador ':' pode estar no login (ex.: dominio\usuario)
        // mas não na senha — usamos a primeira ocorrência de ':' como separador
        var texto = $"{login}:{senha}";
        var bytes = ProtectedData.Protect(Encoding.UTF8.GetBytes(texto), null, DataProtectionScope.LocalMachine);
        File.WriteAllBytes(CaminhoDat, bytes);
    }

    /// <summary>
    /// Carrega as credenciais do disco. Retorna null se o arquivo não existir
    /// ou se a decifragem falhar (máquina diferente, arquivo corrompido).
    /// </summary>
    public static (string Login, string Senha)? Carregar()
    {
        try
        {
            if (!File.Exists(CaminhoDat)) return null;
            var bytes = File.ReadAllBytes(CaminhoDat);
            var texto = Encoding.UTF8.GetString(ProtectedData.Unprotect(bytes, null, DataProtectionScope.LocalMachine));
            var idx = texto.IndexOf(':');
            if (idx <= 0) return null;
            return (texto[..idx], texto[(idx + 1)..]);
        }
        catch { return null; }
    }

    /// <summary>Remove o arquivo de credenciais (usado ao redefinir o agente).</summary>
    public static void Remover()
    {
        try { if (File.Exists(CaminhoDat)) File.Delete(CaminhoDat); } catch { /* sem permissão: ignora */ }
    }
}

/// <summary>
/// Orquestrador do módulo de inventário de patrimônio.
/// Deve ser criado na thread da UI (AplicativoBandeja) e usará BeginInvoke
/// para interagir com os formulários.
/// </summary>
internal sealed class InventarioPatrimonio : IDisposable
{
    private static readonly string CaminhoEstado = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "SgiSpiAlertas", "patrimonio.json");

    private static readonly JsonSerializerOptions OpcoesJson = new() { PropertyNameCaseInsensitive = true, WriteIndented = true };

    private readonly ClienteApi _api;
    private readonly ConfiguracaoPatrimonio _config;
    // Timer do WinForms: só dispara na thread da UI; usa BeginInvoke p/ não bloquear
    private readonly System.Windows.Forms.Timer _timerSync = new();

    private EstadoSync _estado = EstadoSync.NaoConfigurado;
    private EstadoInventarioLocal _estadoLocal = new();
    private bool _sincronizando;

    public EstadoSync Estado => _estado;
    public EstadoInventarioLocal EstadoLocal => _estadoLocal;

    public InventarioPatrimonio(Configuracao config)
    {
        // Instância própria de ClienteApi: autentica com a conta de serviço,
        // independente do usuário logado no módulo de alertas
        _api = new ClienteApi(config);
        _config = config.Patrimonio;
        _timerSync.Interval = 60 * 1000; // Verifica a cada 1 min se é hora de sincronizar
        _timerSync.Tick += async (_, _) => await VerificarSyncAsync();
        CarregarEstado();
    }

    /// <summary>
    /// Inicia o módulo: autentica a conta de serviço e liga o timer de sincronização.
    /// Se as credenciais não estiverem configuradas, apenas define estado NaoConfigurado.
    /// </summary>
    public async Task IniciarAsync()
    {
        var cred = CredencialAgente.Carregar();
        if (cred is null)
        {
            _estado = EstadoSync.NaoConfigurado;
            return;
        }
        _estado = EstadoSync.Autenticando;
        try
        {
            await _api.EntrarAsync(cred.Value.Login, cred.Value.Senha);
            _estado = string.IsNullOrEmpty(_estadoLocal.BemId) ? EstadoSync.NaoConfigurado : EstadoSync.Pronto;
            _timerSync.Start();
        }
        catch (SemConexaoException)
        {
            // Sem rede: define erro, tenta de novo no próximo ciclo do timer
            _estado = EstadoSync.Erro;
            _timerSync.Start();
        }
        catch (LoginRecusadoException)
        {
            // Credenciais inválidas: remove o arquivo para forçar reconfiguração
            CredencialAgente.Remover();
            _estado = EstadoSync.NaoConfigurado;
        }
    }

    /// <summary>
    /// Verifica se é hora de sincronizar e dispara a sync apropriada.
    /// Chamado pelo timer a cada 1 minuto.
    /// </summary>
    private async Task VerificarSyncAsync()
    {
        if (_sincronizando || string.IsNullOrEmpty(_estadoLocal.BemId)) return;
        if (!_api.Autenticado) { await IniciarAsync(); return; }

        var agora = DateTime.UtcNow;
        // Sincronização completa (hardware + rede): a cada SincronizacaoCompletaHoras
        if (_estadoLocal.UltimaSincCompleta is null
            || (agora - _estadoLocal.UltimaSincCompleta.Value).TotalHours >= _config.SincronizacaoCompletaHoras)
        {
            await SincronizarAsync(completa: true);
        }
        // Sincronização de rede (só IP e MAC): a cada SincronizacaoRedeHoras
        else if (_estadoLocal.UltimaSincRede is null
            || (agora - _estadoLocal.UltimaSincRede.Value).TotalHours >= _config.SincronizacaoRedeHoras)
        {
            await SincronizarAsync(completa: false);
        }
    }

    /// <summary>
    /// Coleta dados de hardware e envia para o SGI via PUT /patrimonio/bens/{id}.
    /// O backend recebe X-Canal: agente e grava "Alterou … via agente" na linha do tempo.
    /// </summary>
    public async Task SincronizarAsync(bool completa)
    {
        if (_sincronizando || string.IsNullOrEmpty(_estadoLocal.BemId)) return;
        _sincronizando = true;
        _estado = EstadoSync.Sincronizando;
        try
        {
            // WMI pode ser lento (1-3s): roda em thread de fundo para não travar a UI
            var hw = await Task.Run(ColetorHardware.Coletar);

            AtualizacaoBemAgente atualizacao;
            if (completa)
            {
                // Sync completa: envia todos os campos de hardware
                atualizacao = new AtualizacaoBemAgente(hw.Ip, hw.Mac, hw.Processador, hw.RamTipo, hw.RamQtd, hw.ArmazenamentoTipo, hw.ArmazenamentoQtd);
            }
            else
            {
                // Sync de rede: envia só IP e MAC (mais rápido, não precisa de WMI completa)
                atualizacao = new AtualizacaoBemAgente(hw.Ip, hw.Mac, null, null, null, null, null);
            }

            await _api.AtualizarBemAgenteAsync(_estadoLocal.BemId, atualizacao);

            // Registra a data da última sync bem-sucedida
            if (completa) _estadoLocal.UltimaSincCompleta = DateTime.UtcNow;
            _estadoLocal.UltimaSincRede = DateTime.UtcNow;
            SalvarEstado();
            _estado = EstadoSync.Pronto;
        }
        catch (SemConexaoException)
        {
            _estado = EstadoSync.Erro;
        }
        catch (Exception)
        {
            _estado = EstadoSync.Erro;
        }
        finally
        {
            _sincronizando = false;
        }
    }

    /// <summary>
    /// Abre o formulário de inventário se a máquina ainda não foi registrada,
    /// ou o formulário de status se já tiver um bem vinculado.
    /// </summary>
    public void AbrirFormularioOuStatus()
    {
        if (string.IsNullOrEmpty(_estadoLocal.BemId))
            AbrirFormulario();
        else
            AbrirStatus();
    }

    private void AbrirFormulario()
    {
        // Verifica se as credenciais estão configuradas antes de abrir o formulário
        if (CredencialAgente.Carregar() is null)
        {
            using var conf = new FormConfigurarAgente();
            if (conf.ShowDialog() != DialogResult.OK) return;
            // Salva as credenciais recém-digitadas e tenta autenticar
            CredencialAgente.Salvar(conf.Login, conf.Senha);
            _ = IniciarAsync();
            if (!_api.Autenticado)
            {
                MessageBox.Show("Não foi possível autenticar a conta de serviço. Verifique as credenciais.",
                    "SGI SPI · Inventário", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
        }

        using var form = new FormInventario(_api, this);
        form.ShowDialog();
    }

    private void AbrirStatus()
    {
        using var form = new FormStatusPatrimonio(_estadoLocal, _config);
        if (form.ShowDialog() == DialogResult.Retry)
            // O usuário clicou "Desvincular": limpa o estado e reabre o formulário
            Desvincular();
    }

    /// <summary>
    /// Vincula o resultado do FormInventario: salva o ID do bem e agenda a próxima sync.
    /// Chamado por FormInventario após o registro bem-sucedido.
    /// </summary>
    public void VincularBem(string bemId, string chapa, string descricao)
    {
        _estadoLocal.BemId = bemId;
        _estadoLocal.Chapa = chapa;
        _estadoLocal.Descricao = descricao;
        _estadoLocal.UltimaSincCompleta = DateTime.UtcNow;
        _estadoLocal.UltimaSincRede = DateTime.UtcNow;
        SalvarEstado();
        _estado = EstadoSync.Pronto;
        if (!_timerSync.Enabled) _timerSync.Start();
    }

    /// <summary>Remove o vínculo com o bem (permite cadastrar novamente ou corrigir a chapa).</summary>
    public void Desvincular()
    {
        _estadoLocal = new EstadoInventarioLocal();
        SalvarEstado();
        _estado = EstadoSync.NaoConfigurado;
        AbrirFormulario();
    }

    private void CarregarEstado()
    {
        try
        {
            if (File.Exists(CaminhoEstado))
            {
                var lido = JsonSerializer.Deserialize<EstadoInventarioLocal>(File.ReadAllText(CaminhoEstado), OpcoesJson);
                if (lido is not null) _estadoLocal = lido;
            }
        }
        catch { /* arquivo corrompido: começa do zero */ }
    }

    private void SalvarEstado()
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(CaminhoEstado)!);
            File.WriteAllText(CaminhoEstado, JsonSerializer.Serialize(_estadoLocal, OpcoesJson));
        }
        catch { /* sem permissão de escrita: a próxima sync tentará de novo */ }
    }

    public void Dispose()
    {
        _timerSync.Dispose();
        _api.Dispose();
    }
}
