// ==============================================================================
// ARQUIVO: Program.cs
// AUTOR: José Eduardo Santana Martins
//
// FINALIDADE:
// Ponto de entrada do SGI SPI Alertas: garante que só uma instância rode
// por sessão do Windows e inicializa o contexto da bandeja do sistema.
//
// RESUMO TÉCNICO:
// - Mutex "Local\SgiSpiAlertas" impede múltiplas instâncias por sessão.
// - ApplicationConfiguration.Initialize() aplica DPI e visuais do Windows.
// - Application.Run(AplicativoBandeja) inicia o loop de mensagens do WinForms.
//
// FINALIDADE DE NEGÓCIO:
// Garante que o agente de alertas e inventário fique ativo na bandeja após
// o logon do usuário no domínio, sem duplicar processos.
//
// CONTEXTO NO SISTEMA:
// Arquivo de entrada; depende de AplicativoBandeja.cs para o comportamento
// principal. Iniciado via GPO na sessão do Windows.
//
// ==============================================================================

namespace SgiSpi.Alertas;

internal static class Program
{
    [STAThread]
    private static void Main()
    {
        // "Local\" = uma instância por sessão do Windows (cada usuário tem a sua)
        using var exclusivo = new Mutex(true, @"Local\SgiSpiAlertas", out bool primeira);
        if (!primeira) return;

        ApplicationConfiguration.Initialize();
        Application.Run(new AplicativoBandeja());
    }
}
