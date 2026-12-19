using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;

internal static class Program
{
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    private static extern int SetCurrentProcessExplicitAppUserModelID(string appId);

    [STAThread]
    private static int Main(string[] args)
    {
        try
        {
            SetCurrentProcessExplicitAppUserModelID("KursorAI.Desktop.Assistant");
        }
        catch
        {
        }

        string baseDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        string venvPyw = Path.Combine(baseDir, ".venv", "Scripts", "pythonw.exe");
        string script = Path.Combine(baseDir, "launch_app.pyw");
        string exe = File.Exists(venvPyw) ? venvPyw : "pythonw.exe";

        string extraArgs = args.Length > 0
            ? " " + string.Join(" ", Array.ConvertAll(args, QuoteArg))
            : string.Empty;

        var psi = new ProcessStartInfo
        {
            FileName = exe,
            Arguments = QuoteArg(script) + extraArgs,
            WorkingDirectory = baseDir,
            UseShellExecute = false,
            CreateNoWindow = true,
            WindowStyle = ProcessWindowStyle.Hidden,
        };
        Process.Start(psi);
        return 0;
    }

    private static string QuoteArg(string arg)
    {
        return "\"" + arg.Replace("\"", "\\\"") + "\"";
    }
}
