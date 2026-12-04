// ==============================================================================
// ARQUIVO: ClienteApi.cs
// AUTOR: José Eduardo Santana Martins
//
// FINALIDADE:
// Centraliza toda a comunicação HTTP com a API do SGI: autenticação,
// renovação de token e métodos para alertas e inventário de patrimônio.
//
// RESUMO TÉCNICO:
// - ClienteApi: wraper do HttpClient com DNS primário + IP alternativo.
// - EntrarAsync(): POST /api/autenticacao/login, guarda token em memória.
// - ObterAsync<T>(): GET autenticado com renovação via X-Token-Renovado.
// - EnviarAsync<T>(): POST/PUT autenticado; aceita cabeçalho X-Canal.
// - Métodos de patrimônio: BuscarBemPorMacAsync, BuscarBemPorChapaAsync,
//   CriarBemAgenteAsync, AtualizarBemAgenteAsync, ListarLocalizacoesAsync.
//   Todos enviam X-Canal: agente para que o backend registre a origem
//   corretamente na linha do tempo do bem.
// - SessaoExpirada: evento disparado quando o servidor retorna 401.
//
// FINALIDADE DE NEGÓCIO:
// Permite que o agente autentique com a conta de serviço e atualize os
// dados do bem (IP, MAC, hardware) no SGI de forma segura e rastreável,
// aparecendo como "via agente" na linha do tempo do bem.
//
// CONTEXTO NO SISTEMA:
// Usado por AplicativoBandeja.cs (módulo de alertas) e por
// InventarioPatrimonio.cs (módulo de inventário). Endpoints consumidos:
// POST /api/autenticacao/login, GET/POST/PUT /patrimonio/bens/*, GET /patrimonio/localizacoes.
//
// ==============================================================================

using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Net.Sockets;
using System.Text.Json;

namespace SgiSpi.Alertas;

/// <summary>Não foi possível chegar ao servidor (rede, DNS e IP alternativo falharam).</summary>
internal sealed class SemConexaoException(string mensagem, Exception? interna = null) : Exception(mensagem, interna);

/// <summary>Login recusado ou erro do servidor.</summary>
internal sealed class LoginRecusadoException(string mensagem) : Exception(mensagem);

internal sealed class ClienteApi : IDisposable
{
    private static readonly JsonSerializerOptions OpcoesJson = new() { PropertyNameCaseInsensitive = true };

    private readonly Configuracao _configuracao;
    private readonly HttpClient _http;
    private string? _token;

    /// <summary>O servidor recusou o token (expirou ou foi invalidado): é preciso entrar de novo.</summary>
    public event Action? SessaoExpirada;

    public UsuarioLogado? Usuario { get; private set; }
    public bool Autenticado => _token is not null;

    public ClienteApi(Configuracao configuracao)
    {
        _configuracao = configuracao;
        var manipulador = new SocketsHttpHandler
        {
            ConnectTimeout = TimeSpan.FromSeconds(20),
            PooledConnectionLifetime = TimeSpan.FromMinutes(5),
            // A conexão TCP tenta o DNS e, só se falhar, o IP alternativo. O HTTPS é negociado depois, sempre com o nome do
            // portal (SNI e certificado), então o IP alternativo não enfraquece a verificação do certificado.
            ConnectCallback = ConectarAsync,
        };
        _http = new HttpClient(manipulador) { BaseAddress = new Uri(configuracao.UrlBase), Timeout = TimeSpan.FromSeconds(25) };
        _http.DefaultRequestHeaders.UserAgent.ParseAdd("SgiSpiAlertas/1.0");
    }

    private async ValueTask<Stream> ConectarAsync(SocketsHttpConnectionContext contexto, CancellationToken cancelamento)
    {
        var destino = contexto.DnsEndPoint;
        try
        {
            using var limite = CancellationTokenSource.CreateLinkedTokenSource(cancelamento);
            limite.CancelAfter(TimeSpan.FromSeconds(6));
            return await AbrirAsync(destino.Host, destino.Port, limite.Token);
        }
        catch (Exception) when (!cancelamento.IsCancellationRequested
                                && !string.IsNullOrWhiteSpace(_configuracao.IpAlternativo)
                                && destino.Host.Equals(_configuracao.Servidor, StringComparison.OrdinalIgnoreCase))
        {
            return await AbrirAsync(_configuracao.IpAlternativo!, destino.Port, cancelamento);
        }
    }

    private static async Task<Stream> AbrirAsync(string host, int porta, CancellationToken cancelamento)
    {
        var soquete = new Socket(SocketType.Stream, ProtocolType.Tcp) { NoDelay = true };
        try
        {
            await soquete.ConnectAsync(host, porta, cancelamento);
            return new NetworkStream(soquete, ownsSocket: true);
        }
        catch
        {
            soquete.Dispose();
            throw;
        }
    }

    /// <summary>Entra com login e senha (a senha não é guardada; só o token fica em memória).</summary>
    public async Task EntrarAsync(string login, string senha, CancellationToken cancelamento = default)
    {
        HttpResponseMessage resposta;
        try
        {
            resposta = await _http.PostAsJsonAsync("/api/autenticacao/login", new { login, senha }, cancelamento);
        }
        catch (Exception erro) when (erro is HttpRequestException or TaskCanceledException or IOException)
        {
            throw new SemConexaoException("Não foi possível conectar ao SGI. Verifique a rede e tente de novo.", erro);
        }

        using (resposta)
        {
            if (resposta.StatusCode == HttpStatusCode.Unauthorized)
                throw new LoginRecusadoException("Usuário ou senha inválidos.");
            if (resposta.StatusCode == HttpStatusCode.TooManyRequests)
                throw new LoginRecusadoException("Muitas tentativas. Aguarde um pouco e tente de novo.");
            if (!resposta.IsSuccessStatusCode)
                throw new LoginRecusadoException($"O SGI recusou o login (código {(int)resposta.StatusCode}).");

            using var documento = JsonDocument.Parse(await resposta.Content.ReadAsStringAsync(cancelamento));
            var raiz = documento.RootElement;
            _token = raiz.GetProperty("token_acesso").GetString();
            var usuario = raiz.GetProperty("usuario");
            var loginSessao = usuario.TryGetProperty("login", out var l) ? l.GetString() ?? login : login;
            var nome = usuario.TryGetProperty("nome_completo", out var n) && n.ValueKind == JsonValueKind.String ? n.GetString() ?? loginSessao : loginSessao;
            Usuario = new UsuarioLogado(loginSessao, nome);
        }
    }

    public void Sair()
    {
        _token = null;
        Usuario = null;
    }

    public Task<ResumoCaixa?> ResumoAsync(CancellationToken cancelamento = default) =>
        ObterAsync<ResumoCaixa>("/api/mensagens/resumo", cancelamento);

    public Task<PaginaMensagens?> PendentesAsync(CancellationToken cancelamento = default) =>
        ObterAsync<PaginaMensagens>("/api/mensagens?estado=pendentes&pagina=1&tamanho_pagina=30", cancelamento);

    // --- Patrimônio: busca (GET) ---

    /// <summary>Localiza um bem pelo endereço MAC. Retorna null se não encontrado (404).</summary>
    public Task<BemResumo?> BuscarBemPorMacAsync(string mac, CancellationToken cancelamento = default) =>
        ObterAsync<BemResumo>($"/api/patrimonio/bens/por-mac/{Uri.EscapeDataString(mac)}", cancelamento, tolerarNaoEncontrado: true);

    /// <summary>Localiza um bem pela chapa (ou número de série). Retorna null se não encontrado (404).</summary>
    public Task<BemResumo?> BuscarBemPorChapaAsync(string chapa, CancellationToken cancelamento = default) =>
        ObterAsync<BemResumo>($"/api/patrimonio/bens/chapa/{Uri.EscapeDataString(chapa)}", cancelamento, tolerarNaoEncontrado: true);

    /// <summary>Lista todas as localizações (prédios, andares, lados, salas). Usado no picker de sala ao criar um bem.</summary>
    public Task<List<LocalizacaoResumo>?> ListarLocalizacoesAsync(CancellationToken cancelamento = default) =>
        ObterAsync<List<LocalizacaoResumo>>("/api/patrimonio/localizacoes", cancelamento);

    // --- Patrimônio: escrita (POST/PUT) ---

    /// <summary>
    /// Cria um bem novo no SGI. Envia X-Canal: agente para que a linha do tempo
    /// registre "Cadastrou … via agente".
    /// </summary>
    public Task<BemResumo?> CriarBemAgenteAsync(GravacaoBemAgente dados, CancellationToken cancelamento = default) =>
        EnviarAsync<GravacaoBemAgente, BemResumo>(HttpMethod.Post, "/api/patrimonio/bens", dados, canal: "agente", cancelamento: cancelamento);

    /// <summary>
    /// Atualiza o hardware/rede de um bem existente. Usa PUT com exclude_unset=True no
    /// backend: só os campos enviados são alterados (sala, chapa etc. ficam intactos).
    /// Envia X-Canal: agente para a linha do tempo registrar "Alterou … via agente".
    /// </summary>
    public Task<BemResumo?> AtualizarBemAgenteAsync(string bemId, AtualizacaoBemAgente dados, CancellationToken cancelamento = default) =>
        EnviarAsync<AtualizacaoBemAgente, BemResumo>(HttpMethod.Put, $"/api/patrimonio/bens/{bemId}", dados, canal: "agente", cancelamento: cancelamento);

    /// <summary>
    /// Vincula um periférico ao bem principal via POST /patrimonio/bens/{id}/conectar.
    /// Envia X-Canal: agente para a linha do tempo registrar "Alterou periféricos … via agente".
    /// </summary>
    public Task<BemResumo?> ConectarPerifericoAgenteAsync(string periId, string principalId, CancellationToken cancelamento = default) =>
        EnviarAsync<object, BemResumo>(HttpMethod.Post, $"/api/patrimonio/bens/{periId}/conectar",
            new { bem_principal_id = principalId }, canal: "agente", cancelamento: cancelamento);

    // --- Métodos internos de HTTP ---

    private async Task<T?> ObterAsync<T>(string caminho, CancellationToken cancelamento, bool tolerarNaoEncontrado = false)
    {
        if (_token is null) throw new InvalidOperationException("Não autenticado.");
        using var pedido = new HttpRequestMessage(HttpMethod.Get, caminho);
        pedido.Headers.Authorization = new AuthenticationHeaderValue("Bearer", _token);
        HttpResponseMessage resposta;
        try
        {
            resposta = await _http.SendAsync(pedido, cancelamento);
        }
        catch (Exception erro) when (erro is HttpRequestException or TaskCanceledException or IOException)
        {
            throw new SemConexaoException("Sem conexão com o SGI.", erro);
        }

        using (resposta)
        {
            if (resposta.StatusCode == HttpStatusCode.Unauthorized)
            {
                Sair();
                SessaoExpirada?.Invoke();
                return default;
            }
            // 404 tolerado (usado em busca por MAC e por chapa: retorna null sem lançar exceção)
            if (tolerarNaoEncontrado && resposta.StatusCode == HttpStatusCode.NotFound)
                return default;
            if (!resposta.IsSuccessStatusCode)
                throw new SemConexaoException($"O SGI respondeu com erro {(int)resposta.StatusCode}.");

            // Renovação deslizante: o servidor manda um token novo quando o atual está perto de vencer
            if (resposta.Headers.TryGetValues("X-Token-Renovado", out var renovado) && renovado.FirstOrDefault() is { Length: > 0 } novo)
                _token = novo;
            return await resposta.Content.ReadFromJsonAsync<T>(OpcoesJson, cancelamento);
        }
    }

    /// <summary>
    /// Envia um POST ou PUT com corpo JSON. O parâmetro canal, quando informado,
    /// é enviado no cabeçalho X-Canal (usado pelo backend para registrar a origem
    /// na linha do tempo do bem, ex.: "10.23.1.5 · agente").
    /// </summary>
    private async Task<TResp?> EnviarAsync<TReq, TResp>(HttpMethod metodo, string caminho, TReq corpo,
        string? canal = null, CancellationToken cancelamento = default)
    {
        if (_token is null) throw new InvalidOperationException("Não autenticado.");
        using var pedido = new HttpRequestMessage(metodo, caminho);
        pedido.Headers.Authorization = new AuthenticationHeaderValue("Bearer", _token);
        // X-Canal identifica a origem da mudança no histórico do bem
        if (!string.IsNullOrEmpty(canal)) pedido.Headers.Add("X-Canal", canal);
        // Usa o tipo real (runtime) para serializar corretamente tipos anônimos e object
        pedido.Content = JsonContent.Create(corpo, corpo?.GetType() ?? typeof(TReq));
        HttpResponseMessage resposta;
        try
        {
            resposta = await _http.SendAsync(pedido, cancelamento);
        }
        catch (Exception erro) when (erro is HttpRequestException or TaskCanceledException or IOException)
        {
            throw new SemConexaoException("Sem conexão com o SGI.", erro);
        }

        using (resposta)
        {
            if (resposta.StatusCode == HttpStatusCode.Unauthorized)
            {
                Sair();
                SessaoExpirada?.Invoke();
                return default;
            }
            if (!resposta.IsSuccessStatusCode)
            {
                // Tenta ler a mensagem de erro do backend (campo "detalhe")
                string detalhe;
                try
                {
                    using var doc = JsonDocument.Parse(await resposta.Content.ReadAsStringAsync(cancelamento));
                    detalhe = doc.RootElement.TryGetProperty("detalhe", out var d) ? d.GetString() ?? "" : "";
                }
                catch { detalhe = ""; }
                throw new SemConexaoException(string.IsNullOrEmpty(detalhe)
                    ? $"O SGI respondeu com erro {(int)resposta.StatusCode}."
                    : detalhe);
            }
            if (resposta.Headers.TryGetValues("X-Token-Renovado", out var renovado) && renovado.FirstOrDefault() is { Length: > 0 } novo)
                _token = novo;
            return await resposta.Content.ReadFromJsonAsync<TResp>(OpcoesJson, cancelamento);
        }
    }

    public void Dispose() => _http.Dispose();
}
