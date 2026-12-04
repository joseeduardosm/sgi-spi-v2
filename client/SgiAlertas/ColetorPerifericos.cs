// ==============================================================================
// ARQUIVO: ColetorPerifericos.cs
// AUTOR: José Eduardo Santana Martins
//
// FINALIDADE:
// Detecta os periféricos conectados à máquina via WMI para que o usuário
// possa vincular monitores, impressoras e outros dispositivos como
// periféricos do bem no SGI.
//
// RESUMO TÉCNICO:
// - Periferico: record com tipo ("monitor", "impressora"), nome e identificador.
// - ColetorPerifericos.Coletar(): retorna lista de periféricos detectados.
// - Monitores: Win32_DesktopMonitor (nome via EDID quando disponível).
// - Impressoras locais: Win32_Printer com PortName não iniciando em "IP_".
// - Dispositivos USB HID e de armazenamento: Win32_PnPEntity.
// - Duplicatas removidas por nome (mesma chapa não aparece duas vezes).
//
// FINALIDADE DE NEGÓCIO:
// Facilita o vínculo de monitores e impressoras USB ao bem cadastrado,
// sem que o analista precise identificar os periféricos manualmente pelo
// painel traseiro ou pela etiqueta do equipamento.
//
// CONTEXTO NO SISTEMA:
// Usado por FormInventario.cs na etapa de periféricos. As queries WMI
// podem ser lentas; sempre rodar em Task.Run(). Os periféricos retornados
// são exibidos com checkboxes para o usuário selecionar quais vincular.
//
// ==============================================================================

using System.Management;

namespace SgiSpi.Alertas;

/// <summary>
/// Um periférico detectado nesta máquina.
/// O tipo indica a categoria ("monitor", "impressora").
/// O identificador é o PnPDeviceId ou EDID; usado só para deduplicação interna.
/// </summary>
internal sealed record Periferico(
    string Tipo,
    string Nome,
    string? Identificador);

internal static class ColetorPerifericos
{
    /// <summary>
    /// Coleta monitores e impressoras locais detectados pelo Windows.
    /// Deve ser chamado em Task.Run() porque as queries WMI bloqueiam a thread.
    /// </summary>
    public static List<Periferico> Coletar()
    {
        var resultado = new List<Periferico>();
        resultado.AddRange(ColetarMonitores());
        resultado.AddRange(ColetarImpressorasLocais());
        return resultado;
    }

    /// <summary>
    /// Monitores conectados (Win32_DesktopMonitor).
    /// O nome vem do EDID quando o driver informa; caso contrário usa "Monitor".
    /// </summary>
    private static IEnumerable<Periferico> ColetarMonitores()
    {
        var vistos = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        ManagementObjectCollection objetos;
        try
        {
            using var busca = new ManagementObjectSearcher("SELECT Name, PNPDeviceID FROM Win32_DesktopMonitor");
            // ToList() para fechar o searcher antes de iterar (evita ResourceNotFound em alguns cenários)
            objetos = busca.Get();
        }
        catch { yield break; }

        foreach (ManagementObject obj in objetos)
        {
            var nome = obj["Name"]?.ToString()?.Trim() ?? "Monitor";
            var id = obj["PNPDeviceID"]?.ToString() ?? "";
            // Ignora nomes genéricos demais que não identificam o monitor
            if (nome.Equals("Default Monitor", StringComparison.OrdinalIgnoreCase)) nome = "Monitor";
            if (!vistos.Add(nome)) continue;
            yield return new Periferico("monitor", nome, id);
        }
        objetos.Dispose();
    }

    /// <summary>
    /// Impressoras locais (não de rede): Win32_Printer com porta não-IP.
    /// Impressoras de rede (porta "IP_...") são ignoradas pois não são
    /// periféricos físicos desta máquina.
    /// </summary>
    private static IEnumerable<Periferico> ColetarImpressorasLocais()
    {
        var vistos = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        ManagementObjectCollection objetos;
        try
        {
            using var busca = new ManagementObjectSearcher("SELECT Name, PortName, Local FROM Win32_Printer");
            objetos = busca.Get();
        }
        catch { yield break; }

        foreach (ManagementObject obj in objetos)
        {
            var porta = obj["PortName"]?.ToString() ?? "";
            // Pula impressoras de rede (porta IP_ ou WSD)
            if (porta.StartsWith("IP_", StringComparison.OrdinalIgnoreCase)
                || porta.StartsWith("WSD", StringComparison.OrdinalIgnoreCase)
                || porta.Equals("nul", StringComparison.OrdinalIgnoreCase))
                continue;
            var nome = obj["Name"]?.ToString()?.Trim() ?? "Impressora";
            if (!vistos.Add(nome)) continue;
            yield return new Periferico("impressora", nome, porta);
        }
        objetos.Dispose();
    }
}
