// ==============================================================================
// ARQUIVO: ColetorHardware.cs
// AUTOR: José Eduardo Santana Martins
//
// FINALIDADE:
// Coleta as informações de hardware desta máquina via WMI (Windows Management
// Instrumentation) para preencher o cadastro do bem no SGI.
//
// RESUMO TÉCNICO:
// - DadosHardware: record com todos os campos coletados.
// - ColetorHardware.Coletar(): método estático que executa as queries WMI
//   e retorna um DadosHardware preenchido.
// - Coletas: processador (Win32_Processor), RAM (Win32_PhysicalMemory),
//   disco (Win32_DiskDrive), rede/IP/MAC (Win32_NetworkAdapterConfiguration).
// - Todos os campos são nullable: se a query falhar ou o campo não existir,
//   o valor fica nulo e o agente ainda funciona.
//
// FINALIDADE DE NEGÓCIO:
// Elimina o preenchimento manual dos dados de hardware no cadastro do bem:
// o analista não precisa abrir o gerenciador de dispositivos nem digitar
// processador, RAM ou endereço MAC à mão.
//
// CONTEXTO NO SISTEMA:
// Usado por InventarioPatrimonio.cs na primeira execução (formulário) e
// na sincronização periódica. As queries WMI podem ser lentas (1–3 s);
// sempre rodar em thread de fundo (Task.Run) para não travar a UI.
//
// ==============================================================================

using System.Management;

namespace SgiSpi.Alertas;

/// <summary>
/// Dados de hardware coletados desta máquina via WMI.
/// Todos os campos são nullable: se a coleta falhar, o campo fica null.
/// </summary>
internal sealed record DadosHardware(
    string? Processador,
    string? RamTipo,
    string? RamQtd,
    string? ArmazenamentoTipo,
    string? ArmazenamentoQtd,
    string? Ip,
    string? Mac);

internal static class ColetorHardware
{
    /// <summary>
    /// Executa as queries WMI e retorna os dados de hardware desta máquina.
    /// Deve ser chamado em Task.Run() porque as queries WMI bloqueiam a thread.
    /// </summary>
    public static DadosHardware Coletar()
    {
        return new DadosHardware(
            Processador: ColetarProcessador(),
            RamTipo: ColetarRamTipo(),
            RamQtd: ColetarRamQtd(),
            ArmazenamentoTipo: ColetarArmazenamentoTipo(),
            ArmazenamentoQtd: ColetarArmazenamentoQtd(),
            Ip: ColetarIp(),
            Mac: ColetarMac());
    }

    /// <summary>
    /// Nome do processador principal (Win32_Processor.Name).
    /// Exemplo: "Intel(R) Core(TM) i5-1235U CPU @ 1.30GHz".
    /// Truncado em 120 caracteres para caber no campo do SGI.
    /// </summary>
    private static string? ColetarProcessador()
    {
        try
        {
            using var busca = new ManagementObjectSearcher("SELECT Name FROM Win32_Processor");
            foreach (ManagementObject obj in busca.Get())
            {
                var nome = obj["Name"]?.ToString()?.Trim();
                if (!string.IsNullOrEmpty(nome))
                    // Remove espaços duplos que aparecem em alguns modelos Intel
                    return string.Join(" ", nome.Split(' ', StringSplitOptions.RemoveEmptyEntries))[..Math.Min(120, nome.Length)];
            }
        }
        catch { /* WMI indisponível: continua sem o campo */ }
        return null;
    }

    /// <summary>
    /// Tipo de RAM detectado pelo SMBIOS (DDR4, DDR5, DDR3…).
    /// Win32_PhysicalMemory.SMBIOSMemoryType retorna um código numérico;
    /// mapeamos os mais comuns para a string do SGI.
    /// </summary>
    private static string? ColetarRamTipo()
    {
        try
        {
            using var busca = new ManagementObjectSearcher("SELECT SMBIOSMemoryType FROM Win32_PhysicalMemory");
            foreach (ManagementObject obj in busca.Get())
            {
                // Tabela SMBIOS: 24=DDR3, 26=DDR4, 34=DDR5, 29=LPDDR3, 32=LPDDR4, 35=LPDDR5
                var codigo = Convert.ToInt32(obj["SMBIOSMemoryType"] ?? 0);
                return codigo switch
                {
                    24 or 29 => "DDR3",
                    26 or 32 => "DDR4",
                    34 or 35 => "DDR5",
                    _ => null,
                };
            }
        }
        catch { /* continua sem o campo */ }
        return null;
    }

    /// <summary>
    /// Total de RAM instalada (soma de todos os pentes).
    /// Exemplo: "16 GB", "32 GB".
    /// </summary>
    private static string? ColetarRamQtd()
    {
        try
        {
            using var busca = new ManagementObjectSearcher("SELECT Capacity FROM Win32_PhysicalMemory");
            long totalBytes = 0;
            foreach (ManagementObject obj in busca.Get())
                totalBytes += Convert.ToInt64(obj["Capacity"] ?? 0L);
            if (totalBytes <= 0) return null;
            var totalGb = totalBytes / (1024.0 * 1024.0 * 1024.0);
            // Arredonda para potência de 2 mais próxima (4, 8, 16, 32, 64…)
            var arredondado = (int)Math.Pow(2, Math.Round(Math.Log2(totalGb)));
            return $"{arredondado} GB";
        }
        catch { return null; }
    }

    /// <summary>
    /// Tipo do armazenamento principal: "SSD" ou "HDD".
    /// Win32_DiskDrive.MediaType retorna texto como "Fixed hard disk media".
    /// Para SSDs sem MediaType adequado, checamos o modelo/nome do disco.
    /// </summary>
    private static string? ColetarArmazenamentoTipo()
    {
        try
        {
            using var busca = new ManagementObjectSearcher("SELECT MediaType, Model FROM Win32_DiskDrive");
            foreach (ManagementObject obj in busca.Get())
            {
                var tipo = obj["MediaType"]?.ToString() ?? "";
                var modelo = (obj["Model"]?.ToString() ?? "").ToUpperInvariant();
                // SSD se o MediaType disser ou se o modelo contiver "SSD", "NVME", "M.2"
                if (tipo.Contains("SSD", StringComparison.OrdinalIgnoreCase)
                    || modelo.Contains("SSD") || modelo.Contains("NVME") || modelo.Contains("M.2"))
                    return "SSD";
                return "HDD";
            }
        }
        catch { /* continua sem o campo */ }
        return null;
    }

    /// <summary>
    /// Capacidade do maior disco instalado (em GB).
    /// Exemplo: "256 GB", "512 GB", "1 TB".
    /// </summary>
    private static string? ColetarArmazenamentoQtd()
    {
        try
        {
            using var busca = new ManagementObjectSearcher("SELECT Size FROM Win32_DiskDrive");
            long maior = 0;
            foreach (ManagementObject obj in busca.Get())
                maior = Math.Max(maior, Convert.ToInt64(obj["Size"] ?? 0L));
            if (maior <= 0) return null;
            var gb = maior / (1024.0 * 1024.0 * 1024.0);
            if (gb >= 1000) return $"{(int)(gb / 1000)} TB";
            // Arredonda para múltiplo de 32 GB mais próximo (128, 256, 512…)
            var arredondado = (int)(Math.Round(gb / 32.0) * 32);
            return $"{arredondado} GB";
        }
        catch { return null; }
    }

    /// <summary>
    /// Primeiro endereço IPv4 não-loopback encontrado nos adaptadores de rede ativos.
    /// Ignora 169.254.x.x (APIPA) e 127.x.x.x (loopback).
    /// </summary>
    private static string? ColetarIp()
    {
        try
        {
            using var busca = new ManagementObjectSearcher(
                "SELECT IPAddress FROM Win32_NetworkAdapterConfiguration WHERE IPEnabled=True");
            foreach (ManagementObject obj in busca.Get())
            {
                var ips = obj["IPAddress"] as string[];
                if (ips is null) continue;
                foreach (var ip in ips)
                {
                    if (string.IsNullOrEmpty(ip)) continue;
                    if (ip.StartsWith("127.") || ip.StartsWith("169.254.") || ip.Contains(':')) continue;
                    return ip;
                }
            }
        }
        catch { /* continua sem o campo */ }
        return null;
    }

    /// <summary>
    /// Endereço MAC do adaptador com IP válido (mesmo adaptador do IP).
    /// Formato: XX:XX:XX:XX:XX:XX (maiúsculo, separado por dois-pontos).
    /// </summary>
    private static string? ColetarMac()
    {
        try
        {
            using var busca = new ManagementObjectSearcher(
                "SELECT MACAddress, IPAddress FROM Win32_NetworkAdapterConfiguration WHERE IPEnabled=True");
            foreach (ManagementObject obj in busca.Get())
            {
                var ips = obj["IPAddress"] as string[];
                if (ips is null) continue;
                foreach (var ip in ips)
                {
                    if (string.IsNullOrEmpty(ip) || ip.StartsWith("127.") || ip.StartsWith("169.254.") || ip.Contains(':')) continue;
                    var mac = obj["MACAddress"]?.ToString();
                    if (!string.IsNullOrEmpty(mac)) return mac.ToUpperInvariant();
                }
            }
        }
        catch { /* continua sem o campo */ }
        return null;
    }
}
