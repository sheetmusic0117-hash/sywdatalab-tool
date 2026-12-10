// 聖遺物統計工具的啟動器（2026-12-09，取代「啟動統計工具.bat」：不閃主控台視窗、帶圖示）。
// tools/build_dist.py 用 Windows 內建的 C# 編譯器（.NET Framework 4 的 csc.exe）編成「聖遺物統計工具.exe」，放在可攜版最上層。
// 做的事和 bat 一樣：設定 STATS_DATA_DIR（沒設時用 %LOCALAPPDATA%\sywdatalab），用 python\pythonw.exe 啟動 tool\app\main.py，參數原樣傳過去。
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;
using System.Windows.Forms;

[assembly: AssemblyTitle("聖遺物統計工具")]
[assembly: AssemblyProduct("聖遺物統計工具")]
[assembly: AssemblyDescription("聖遺物統計工具 啟動器")]
[assembly: AssemblyCompany("sywdatalab")]

static class Launcher
{
    static string Quote(string a)
    {
        if (a.Length > 0 && a.IndexOfAny(new[] { ' ', '\t', '"' }) < 0) return a;
        var sb = new StringBuilder("\"");
        int bs = 0;
        foreach (char c in a)
        {
            if (c == '\\') { bs++; continue; }
            if (c == '"') { sb.Append('\\', bs * 2 + 1); sb.Append('"'); }
            else { sb.Append('\\', bs); sb.Append(c); }
            bs = 0;
        }
        sb.Append('\\', bs * 2);
        return sb.Append('"').ToString();
    }

    [STAThread]
    static int Main(string[] args)
    {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string py = Path.Combine(root, "python", "pythonw.exe");
        string main = Path.Combine(root, "tool", "app", "main.py");
        if (!File.Exists(py) || !File.Exists(main))
        {
            MessageBox.Show("找不到工具檔案（python\\pythonw.exe 或 tool\\app\\main.py）。\n請把下載的 zip 整個解壓縮後，再從解壓出來的資料夾執行。",
                            "聖遺物統計工具", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        var cmd = new StringBuilder("-E -s ").Append(Quote(main));
        foreach (string a in args) cmd.Append(' ').Append(Quote(a));
        var psi = new ProcessStartInfo(py, cmd.ToString());
        psi.UseShellExecute = false;
        psi.WorkingDirectory = root;
        if (string.IsNullOrEmpty(Environment.GetEnvironmentVariable("STATS_DATA_DIR")))
            psi.EnvironmentVariables["STATS_DATA_DIR"] =
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "sywdatalab");
        try { Process.Start(psi); }
        catch (Exception e)
        {
            MessageBox.Show("無法啟動工具：" + e.Message, "聖遺物統計工具", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        return 0;
    }
}
