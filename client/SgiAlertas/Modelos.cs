// ==============================================================================
// ARQUIVO: Modelos.cs
// AUTOR: José Eduardo Santana Martins
//
// FINALIDADE:
// Define os tipos de dados (records) que representam as respostas e os
// corpos de requisição da API do SGI para alertas e inventário.
//
// RESUMO TÉCNICO:
// - MensagemResumo, PaginaMensagens, ResumoCaixa: retornados por /api/mensagens.
// - UsuarioLogado: guardado em memória após o login.
// - BemResumo: campos relevantes de /patrimonio/bens/{id} usados pelo agente.
// - LocalizacaoResumo: sala/andar de /patrimonio/localizacoes (para o picker).
// - GravacaoBemAgente: corpo do POST /patrimonio/bens ao criar pelo agente.
// - AtualizacaoBemAgente: corpo do PUT /patrimonio/bens/{id} na sincronização.
// - EstadoInventarioLocal: dados persistidos em patrimonio.json no disco.
//
// FINALIDADE DE NEGÓCIO:
// Tipagem forte dos dados trocados com a API do SGI, evitando erros de
// campo errado ou ausente na comunicação.
//
// CONTEXTO NO SISTEMA:
// Usado por ClienteApi.cs, InventarioPatrimonio.cs e pelos formulários
// de inventário. Os nomes dos campos (JsonPropertyName) correspondem ao
// contrato da API do backend em pt-BR.
//
// ==============================================================================

using System.Text.Json.Serialization;

namespace SgiSpi.Alertas;

/// <summary>Mensagem da caixa de entrada (<c>GET /api/mensagens</c>).</summary>
internal sealed record MensagemResumo(
    [property: JsonPropertyName("id")] string Id,
    [property: JsonPropertyName("assunto")] string Assunto,
    [property: JsonPropertyName("prioridade")] string Prioridade,
    [property: JsonPropertyName("categoria")] string Categoria,
    [property: JsonPropertyName("autor_nome")] string AutorNome,
    [property: JsonPropertyName("link")] string? Link);

internal sealed record PaginaMensagens(
    [property: JsonPropertyName("itens")] List<MensagemResumo> Itens,
    [property: JsonPropertyName("total")] int Total);

/// <summary>Aviso que o sistema manda abrir em janela (<c>janela</c> do resumo da caixa).</summary>
internal sealed record JanelaAviso(
    [property: JsonPropertyName("id")] string Id);

internal sealed record ResumoCaixa(
    [property: JsonPropertyName("pendentes")] int Pendentes,
    [property: JsonPropertyName("nao_lidas")] int NaoLidas,
    [property: JsonPropertyName("janela")] JanelaAviso? Janela);

internal sealed record UsuarioLogado(string Login, string Nome);

// --- Patrimônio ---

/// <summary>
/// Campos essenciais de um bem, retornados por GET /patrimonio/bens/{id},
/// GET /patrimonio/bens/chapa/{chapa} e GET /patrimonio/bens/por-mac/{mac}.
/// Usados pelo agente para identificar o bem e comparar hardware.
/// </summary>
internal sealed record BemResumo(
    [property: JsonPropertyName("id")] string Id,
    [property: JsonPropertyName("chapa")] string? Chapa,
    [property: JsonPropertyName("descricao")] string Descricao,
    [property: JsonPropertyName("localizacao_id")] string LocalizacaoId,
    [property: JsonPropertyName("sala_rotulo")] string SalaRotulo,
    [property: JsonPropertyName("ip")] string? Ip,
    [property: JsonPropertyName("mac")] string? Mac,
    [property: JsonPropertyName("processador")] string? Processador,
    [property: JsonPropertyName("ram_tipo")] string? RamTipo,
    [property: JsonPropertyName("ram_qtd")] string? RamQtd,
    [property: JsonPropertyName("armazenamento_tipo")] string? ArmazenamentoTipo,
    [property: JsonPropertyName("armazenamento_qtd")] string? ArmazenamentoQtd,
    [property: JsonPropertyName("categoria_ti_id")] string? CategoriaTiId,
    [property: JsonPropertyName("categoria_ti_nome")] string? CategoriaTiNome);

/// <summary>
/// Localização (prédio / andar / lado / sala) retornada por
/// GET /patrimonio/localizacoes. O agente usa só as salas para o picker.
/// </summary>
internal sealed record LocalizacaoResumo(
    [property: JsonPropertyName("id")] string Id,
    [property: JsonPropertyName("tipo")] string Tipo,
    [property: JsonPropertyName("nome")] string Nome,
    [property: JsonPropertyName("codigo")] string? Codigo,
    [property: JsonPropertyName("rotulo")] string Rotulo,
    [property: JsonPropertyName("ativo")] bool Ativo);

/// <summary>
/// Corpo enviado ao POST /patrimonio/bens quando o agente cria um novo bem.
/// id_cliente = "agente:{mac}" garante idempotência em reinstalações.
/// </summary>
internal sealed record GravacaoBemAgente(
    [property: JsonPropertyName("chapa")] string Chapa,
    [property: JsonPropertyName("descricao")] string Descricao,
    [property: JsonPropertyName("localizacao_id")] string LocalizacaoId,
    [property: JsonPropertyName("ip")] string? Ip,
    [property: JsonPropertyName("mac")] string? Mac,
    [property: JsonPropertyName("processador")] string? Processador,
    [property: JsonPropertyName("ram_tipo")] string? RamTipo,
    [property: JsonPropertyName("ram_qtd")] string? RamQtd,
    [property: JsonPropertyName("armazenamento_tipo")] string? ArmazenamentoTipo,
    [property: JsonPropertyName("armazenamento_qtd")] string? ArmazenamentoQtd,
    [property: JsonPropertyName("id_cliente")] string IdCliente);

/// <summary>
/// Corpo enviado ao PUT /patrimonio/bens/{id} na sincronização periódica.
/// Envia só os campos de hardware; o backend usa exclude_unset=True e
/// não sobrescreve sala, chapa ou outros dados.
/// </summary>
internal sealed record AtualizacaoBemAgente(
    [property: JsonPropertyName("ip")] string? Ip,
    [property: JsonPropertyName("mac")] string? Mac,
    [property: JsonPropertyName("processador")] string? Processador,
    [property: JsonPropertyName("ram_tipo")] string? RamTipo,
    [property: JsonPropertyName("ram_qtd")] string? RamQtd,
    [property: JsonPropertyName("armazenamento_tipo")] string? ArmazenamentoTipo,
    [property: JsonPropertyName("armazenamento_qtd")] string? ArmazenamentoQtd);

/// <summary>
/// Estado local do inventário, gravado em %LOCALAPPDATA%\SgiSpiAlertas\patrimonio.json.
/// Permite saber se esta máquina já foi registrada no SGI e quando foi a última sync.
/// </summary>
internal sealed class EstadoInventarioLocal
{
    [JsonPropertyName("bem_id")] public string? BemId { get; set; }
    [JsonPropertyName("chapa")] public string? Chapa { get; set; }
    [JsonPropertyName("descricao")] public string? Descricao { get; set; }
    [JsonPropertyName("ultima_sinc_completa")] public DateTime? UltimaSincCompleta { get; set; }
    [JsonPropertyName("ultima_sinc_rede")] public DateTime? UltimaSincRede { get; set; }
}
