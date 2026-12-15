# Запись обмена FieldLynx <-> NetExchange (LIMIT, 2026)
# FieldLynx подключается к этому скрипту на порт 1950, скрипт передаёт всё в NetExchange
# на порт 1951 и записывает оба направления в файл lynx_spy.log на рабочем столе.
param([int]$Listen = 1950, [string]$NxHost = "127.0.0.1", [int]$NxPort = 1951)

$code = @"
using System; using System.IO; using System.Net; using System.Net.Sockets;
using System.Text; using System.Threading;
public static class LynxSpy {
  static readonly object L = new object();
  static string LogPath;
  public static void Run(int listen, string host, int port, string logPath) {
    LogPath = logPath;
    var srv = new TcpListener(IPAddress.Any, listen);
    srv.Start();
    Console.WriteLine("Жду FieldLynx на порту " + listen + " -> NetExchange " + host + ":" + port);
    Console.WriteLine("Запись: " + logPath + "   (остановить: Ctrl+C)");
    int n = 0;
    while (true) {
      TcpClient c = srv.AcceptTcpClient();
      int id = ++n;
      TcpClient s;
      try { s = new TcpClient(host, port); }
      catch (Exception e) { Log(id, "НЕТ СВЯЗИ С NetExchange: " + e.Message, null, 0); c.Close(); continue; }
      Log(id, "CONNECT", null, 0);
      StartPump(c, s, id, "FL->NX");
      StartPump(s, c, id, "NX->FL");
    }
  }
  static void StartPump(TcpClient a, TcpClient b, int id, string dir) {
    var t = new Thread(delegate() { Pump(a, b, id, dir); });
    t.IsBackground = true; t.Start();
  }
  static void Pump(TcpClient a, TcpClient b, int id, string dir) {
    byte[] buf = new byte[65536];
    try {
      NetworkStream ia = a.GetStream(); NetworkStream ob = b.GetStream(); int k;
      while ((k = ia.Read(buf, 0, buf.Length)) > 0) { ob.Write(buf, 0, k); Log(id, dir, buf, k); }
      Log(id, dir + " CLOSE", null, 0);
    } catch (Exception e) { Log(id, dir + " END " + e.Message, null, 0); }
    finally { try { a.Close(); } catch {} try { b.Close(); } catch {} }
  }
  static void Log(int id, string dir, byte[] b, int k) {
    lock (L) {
      using (var f = new FileStream(LogPath, FileMode.Append, FileAccess.Write)) {
        byte[] head = Encoding.UTF8.GetBytes(String.Format("\r\n=== {0:HH:mm:ss.fff} #{1} {2} {3} bytes ===\r\n", DateTime.Now, id, dir, k));
        f.Write(head, 0, head.Length);
        if (b != null) f.Write(b, 0, k);
      }
      Console.WriteLine(String.Format("{0:HH:mm:ss} #{1} {2} {3} байт", DateTime.Now, id, dir, k));
    }
  }
}
"@
Add-Type -TypeDefinition $code -Language CSharp
$log = Join-Path ([Environment]::GetFolderPath("Desktop")) "lynx_spy.log"
[LynxSpy]::Run($Listen, $NxHost, $NxPort, $log)
