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
        ClientSize=new Size(462,220); Font=new Font("Segoe UI",10);
        StartPosition=FormStartPosition.CenterScreen; FormBorderStyle=FormBorderStyle.FixedDialog; MaximizeBox=false;
        Controls.AddRange(new Control[]{title,bar,details});
        var targetBox=new TextBox {Left=24, Top=62,Width=307,ReadOnly=true};
        var choose=new Button { Left=336, Top=58,Width=103, Height=34,Text="Изменить" };
        var install=new Button { Left=24,Top=161,Width=414,Height=40,Text="Установить",BackColor=Color.Teal,ForeColor=Color.White,FlatStyle=FlatStyle.Flat };
        bar.Visible=false;
        Controls.AddRange(new Control[]{targetBox,choose,install});
        Action refresh=delegate{
            targetBox.Text=path;
            install.Enabled=false;
            try{
                var drive=new DriveInfo(Path.GetPathRoot(path));
                long free=drive.AvailableFreeSpace;
                details.Text=String.Format("На диске {0} свободно {1:F1} ГБ. Нужно 1,6 ГБ.\nПапку для Qwen можно выбрать отдельно.",drive.Name,free/1e9);
                install.Enabled=free>=1600000000L && drive.DriveType!=DriveType.Network;
                if(path.Length>110){details.Text="Выберите более короткий путь к папке.";install.Enabled=false;}
            }catch{details.Text="Выберите папку на локальном диске.";}
        };
        choose.Click+=delegate{
            using(var f=new FolderBrowserDialog()){
                f.Description="Где создать папку VizuClass? Выберите диск или папку.";
                f.SelectedPath=Path.GetDirectoryName(path);
                if(f.ShowDialog(this)!=DialogResult.OK)return;
                path=String.Equals(Path.GetFileName(f.SelectedPath),"VizuClass",StringComparison.OrdinalIgnoreCase)?f.SelectedPath:Path.Combine(f.SelectedPath,"VizuClass");
                refresh();
            }
        };
        refresh();
        Shown+=delegate{if(test)install.PerformClick();};
        install.Click+=async delegate {
            ControlBox=false;
            choose.Visible=targetBox.Visible=install.Visible=false;
            bar.Visible=true;
            details.Text="Подготовка файлов…";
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
