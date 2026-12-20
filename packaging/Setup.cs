using System;
using System.IO;
using System.IO.Compression;
using System.Diagnostics;
using System.Windows.Forms;
using System.Drawing;
using System.Threading.Tasks;
class Setup : Form {
    Label title=new Label { Left=24, Top=23, Width=430, Height=34, Text="Установка приложения «Вижу класс»" };
    ProgressBar bar=new ProgressBar { Left=24,Top=70, Width=414, Height=18 };
    Label details=new Label { Left=24, Top=104, Width=430, Height=45, Text="Подготовка файлов…" };
    string path;
    bool test;
    Setup(string[] args){
        test=args.Length==1 && args[0]=="--test";
        path=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),test?"Вижу класс Тест "+Guid.NewGuid().ToString("N").Substring(0,6):"VizuClass");
        Text="Вижу класс"; Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        ClientSize=new Size(462,156); Font=new Font("Segoe UI",10);
        StartPosition=FormStartPosition.CenterScreen; FormBorderStyle=FormBorderStyle.FixedDialog; ControlBox=false;
        Controls.AddRange(new Control[]{title,bar,details});
        Shown+=async delegate {
            try{
                await Task.Run((Action)Extract);
                if(!test){
                    string target=Path.Combine(path,"VizuClass.exe");
                    dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
                    dynamic link=shell.CreateShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),"Вижу класс.lnk"));
                    link.TargetPath=target; link.WorkingDirectory=path; link.Save();
                    Process.Start(target);
                }
            } catch(Exception e){Environment.ExitCode=1;if(!test)MessageBox.Show("Закройте приложение, проверьте свободное место и повторите установку.\n"+e.Message,Text);}
            Close();
        };
    }
    void Extract(){
        string baseDir=Path.GetFullPath(path)+Path.DirectorySeparatorChar;
        using(var zip=ZipFile.OpenRead(Application.ExecutablePath)){
            int i=0, last=-1;
            foreach(var entry in zip.Entries){
                string file=Path.GetFullPath(Path.Combine(path,entry.FullName));
                if(!file.StartsWith(baseDir,StringComparison.OrdinalIgnoreCase))throw new InvalidDataException();
                Directory.CreateDirectory(Path.GetDirectoryName(file));
                entry.ExtractToFile(file,true);
                int percent=++i*100/zip.Entries.Count;
                if(percent!=last){
                    last=percent;
                    Invoke((Action)(()=>{bar.Value=percent;details.Text="Распаковка файлов · "+percent+" %";}));
                }
            }
        }
    }
    [STAThread] static void Main(string[] a){Application.EnableVisualStyles();Application.Run(new Setup(a));}
}
