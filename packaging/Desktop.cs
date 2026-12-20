using System;
using System.Drawing;
using System.IO;
using System.Net;
using System.Diagnostics;
using System.Windows.Forms;
using System.Threading;
class Desktop: Form {
    const string url="http://127.0.0.1:18716/";
    string root=AppDomain.CurrentDomain.BaseDirectory;
    Process server;
    Button open=new Button { Left=22,Top=93,Width=210,Height=42,Text="Открыть приложение", Enabled=false,BackColor=Color.Teal,ForeColor=Color.White,FlatStyle=FlatStyle.Flat };
    Label status=new Label { Left=22, Top=20, Width=405, Height=66,Text="Запускаем приложение…\nПри первом запуске это может занять пару минут." };
    void ShowApp(){
        string exe=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),@"Microsoft\Edge\Application\msedge.exe");
        if(File.Exists(exe))Process.Start(exe,"--app="+url);
        else Process.Start(url);
        WindowState=FormWindowState.Minimized;
    }
    Desktop(bool test){
        Text="Вижу класс"; Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        ClientSize=new Size(449,157);Font=new Font("Segoe UI",10);
        StartPosition=FormStartPosition.CenterScreen; FormBorderStyle=FormBorderStyle.FixedSingle;MaximizeBox=false;
        var stop=new Button {Left=251,Top=93,Width=175,Height=42,Text="Завершить работу"};
        stop.Click+=delegate{Close();};open.Click+=delegate{ShowApp();};
        Controls.AddRange(new Control[]{open,stop,status});
        var info=new ProcessStartInfo(Path.Combine(root,"python.exe"),"-B -X utf8 app.py"){
            WorkingDirectory=root,UseShellExecute=false,CreateNoWindow=true};
        info.EnvironmentVariables["VIZU_DESKTOP"]="1";
        info.EnvironmentVariables["YOLO_OFFLINE"]="true";
        info.EnvironmentVariables["YOLO_CONFIG_DIR"]=Path.Combine(root,".private");
        server=Process.Start(info);
        var timer=new System.Windows.Forms.Timer(){Interval=600};
        timer.Tick+=delegate{
            if(server.HasExited){
                timer.Stop(); open.Enabled=false;
                status.Text="Не удалось запустить приложение. Проверьте, свободен ли порт 18716. Журнал в папке .private.";
                return;
            }
            if(open.Enabled)return;
            try{
                var r=(HttpWebRequest)WebRequest.Create(url); r.Proxy=null; r.Timeout=500;r.AllowAutoRedirect=false;
                using(var reply=(HttpWebResponse)r.GetResponse()){
                    if(reply.Headers["X-Vizu"]!="desktop")return;
                }
            }catch(WebException){return;}
            open.Enabled=true;
            status.Text="Приложение работает на этом компьютере.\nДля остановки камер и моделей нажмите «Завершить работу».";
            if(!test) ShowApp();
        };
        timer.Start();
        FormClosed+=delegate{
            if(!server.HasExited){
                Process.Start(new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"taskkill.exe"),"/PID "+server.Id+" /T /F"){UseShellExecute=false,CreateNoWindow=true}).WaitForExit(7000);
            }
        };
    }
    [STAThread] static void Main(string[] args){
        if(args.Length==1 && args[0]=="--folder"){
            Application.EnableVisualStyles();
            using(var f=new FolderBrowserDialog()){
                f.Description="Выберите диск или папку для Qwen. Будет создана подпапка VizuClass-Models. Для готовой модели можно выбрать папку с mmproj-BF16.gguf.";
                if(f.ShowDialog()==DialogResult.OK){
                    byte[] data=System.Text.Encoding.UTF8.GetBytes(f.SelectedPath);
                    Console.OpenStandardOutput().Write(data,0,data.Length);
                }
            }
            return;
        }
        bool first;
        using(var mutex=new Mutex(true,@"Local\VizuClassDesktop",out first)){
            if(!first){Process.Start(url);return;}
            Application.EnableVisualStyles();Application.Run(new Desktop(args.Length>0 && args[0]=="--test"));
        }
    }
}
