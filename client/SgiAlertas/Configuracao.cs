// ==============================================================================
// ARQUIVO: Configuracao.cs
// AUTOR: José Eduardo Santana Martins
//
// FINALIDADE:
// Lê as configurações do aplicativo do arquivo appsettings.json que fica ao
// lado do .exe e fornece valores padrão quando o arquivo não existe ou algum
// campo estiver ausente.
//
// RESUMO TÉCNICO:
// - Configuracao: classe com propriedades para alertas e inventário.
// - ConfiguracaoPatrimonio: subclasse com intervalos de sincronização.
// - Carregar(): lê e desserializa o JSON; aplica clamp nos intervalos.
// - JsonSerializerOptions com PropertyNameCaseInsensitive para aceitar
//   tanto "Servidor" quanto "servidor" no JSON.
//
// FINALIDADE DE NEGÓCIO:
// Permite ajustar servidor, intervalo de alertas e cadência de inventário
// sem recompilar o aplicativo — basta editar o appsettings.json.
//
// CONTEXTO NO SISTEMA:
// Carregado uma vez em AplicativoBandeja.cs e passado para ClienteApi.cs
// e InventarioPatrimonio.cs. Arquivo: appsettings.json ao lado do .exe.
//
// ==============================================================================

using System.Text.Json;

namespace SgiSpi.Alertas;

/// <summary>Configurações do módulo de inventário de patrimônio.</summary>
internal sealed class ConfiguracaoPatrimonio
{
    /// <summary>A cada quantas horas atualiza só IP e MAC (sincronização de rede).</summary>
    public int SincronizacaoRedeHoras { get; set; } = 1;

    /// <summary>A cada quantas horas atualiza todos os dados de hardware (sincronização completa).</summary>
    public int SincronizacaoCompletaHoras { get; set; } = 24;
}

/// <summary>Configurações do cliente. Os valores padrão valem se o arquivo não existir.</summary>
internal sealed class Configuracao
{
    /// <summary>Nome DNS do portal (HTTPS).</summary>
    public string Servidor { get; set; } = "portal.spi.sp.gov.br";

    /// <summary>IP usado só para conectar quando o DNS falha; o certificado continua sendo conferido pelo nome do portal.</summary>
    public string? IpAlternativo { get; set; } = "10.23.0.254";

    /// <summary>De quantos em quantos segundos consulta as mensagens.</summary>
    public int IntervaloSegundos { get; set; } = 60;

    /// <summary>Por quantos segundos um alerta comum fica na tela.</summary>
    public int SegundosAlerta { get; set; } = 15;

    /// <summary>Configurações do módulo de inventário do Patrimônio.</summary>
    public ConfiguracaoPatrimonio Patrimonio { get; set; } = new();

    public string UrlBase => $"https://{Servidor}";

    public static Configuracao Carregar()
    {
        try
        {
            var caminho = Path.Combine(AppContext.BaseDirectory, "appsettings.json");
            if (File.Exists(caminho))
            {
                var lida = JsonSerializer.Deserialize<Configuracao>(File.ReadAllText(caminho), new JsonSerializerOptions { PropertyNameCaseInsensitive = true });
                if (lida is not null)
                {
                    lida.IntervaloSegundos = Math.Clamp(lida.IntervaloSegundos, 10, 600);
                    lida.SegundosAlerta = Math.Clamp(lida.SegundosAlerta, 5, 120);
                    // Clamp nos intervalos de patrimônio para evitar sincronia muito agressiva
                    lida.Patrimonio.SincronizacaoRedeHoras = Math.Clamp(lida.Patrimonio.SincronizacaoRedeHoras, 1, 24);
                    lida.Patrimonio.SincronizacaoCompletaHoras = Math.Clamp(lida.Patrimonio.SincronizacaoCompletaHoras, 1, 168);
                    return lida;
                }
            }
        }
        catch
        {
            // Arquivo ilegível: segue com os padrões
        }
        return new Configuracao();
    }
}
