// Windows portable edition. All setup and verification runs through install.py.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

class Portable : Form
{
    readonly string app = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "app");
    readonly TextBox game = new TextBox { ReadOnly = true };
    readonly TextBox log = new TextBox { ReadOnly = true, Multiline = true, ScrollBars = ScrollBars.Vertical };
    readonly TabControl tabs = new TabControl();
    readonly DataGridView health = new DataGridView { ReadOnly = true, Dock = DockStyle.Fill,
        RowHeadersVisible = false, AllowUserToAddRows = false, AllowUserToDeleteRows = false,
        AllowUserToResizeRows = false, AllowUserToResizeColumns = false, MultiSelect = false,
        SelectionMode = DataGridViewSelectionMode.FullRowSelect, BackgroundColor = Color.White,
        BorderStyle = BorderStyle.None, CellBorderStyle = DataGridViewCellBorderStyle.SingleHorizontal,
        GridColor = Color.FromArgb(231,238,245), EnableHeadersVisualStyles = false };
    readonly TextBox detail = new TextBox { Multiline = true, ReadOnly = true, Dock = DockStyle.Bottom,
        ScrollBars = ScrollBars.Vertical, BorderStyle = BorderStyle.None, BackColor = Color.FromArgb(239,245,251),
        ForeColor = Color.FromArgb(30,61,99) };
    readonly Dictionary<string,DataGridViewRow> rows = new Dictionary<string,DataGridViewRow>();
    readonly JavaScriptSerializer json = new JavaScriptSerializer();
    Reading outcome;
    class Reading {
        public string log { get; set; }
        public string id { get; set; }
        public string label { get; set; }
        public string state { get; set; }
        public string summary { get; set; }
        public string detail { get; set; }
    }
    readonly Button pick = new Button { Text = "选择游戏" };
    readonly Button setup = new Button { Text = "安装 / 更新" };
    readonly Button check = new Button { Text = "仅诊断" };
    readonly Button open = new Button { Text = "打开管理中心" };
    readonly Button backup = new Button { Text = "备份存档" };
    readonly Button restore = new Button { Text = "迁移 / 恢复" };
    readonly Button stop = new Button { Text = "关闭服务", Enabled = false };
    readonly Button copy = new Button { Text = "复制网址", Enabled = false };
    Uri studio;
    readonly Label status = new Label { Text = "首次使用，请选择游戏文件夹里的 MDPro3.exe", AutoEllipsis = true };
    bool busy;
    string savedGame;

    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        Application.Run(new Portable());
    }

    Portable()
    {
        Text = "MDPro3 Agent Bridge   ·   Windows 便携版   1.0.0 RC11";
        Font = new Font("Microsoft YaHei UI", 10);
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(760, 616);
        BackColor = Color.FromArgb(244, 247, 252);
        MinimumSize = SizeFromClientSize(new Size(650, 485));
        Controls.AddRange(new Control[] { status, game, pick, tabs, setup, check, open, backup, restore, stop, copy });
        status.SetBounds(22, 16, 716, 30);
        status.Font = new Font(Font.FontFamily, 11, FontStyle.Bold);
        status.ForeColor = Color.FromArgb(16, 76, 146);
        game.SetBounds(22, 55, 590, 30);
        pick.SetBounds(624, 50, 114, 36);
        tabs.SetBounds(22, 100, 716, 392);
        tabs.TabPages.Add(" 环境检查 ");
        tabs.TabPages.Add(" 运行日志 ");
        tabs.TabPages[0].Controls.Add(health);
        tabs.TabPages[0].Controls.Add(detail);
        tabs.TabPages[1].Controls.Add(log);
        log.Dock = DockStyle.Fill;
        log.BackColor = Color.White;
        detail.Height = Font.Height * 3 + 8;
        detail.Text = "选择游戏并点击「安装 / 更新」或「仅诊断」后，这里会显示本次检查结果。";
        health.RowTemplate.Height = Font.Height + 12;
        health.ColumnHeadersHeight = Font.Height + 12;
        health.ColumnHeadersHeightSizeMode = DataGridViewColumnHeadersHeightSizeMode.DisableResizing;
        health.ColumnHeadersDefaultCellStyle.BackColor = Color.FromArgb(31,60,96);
        health.ColumnHeadersDefaultCellStyle.ForeColor = Color.White;
        health.DefaultCellStyle.Padding = new Padding(8,0,3,0);
        health.DefaultCellStyle.ForeColor = Color.FromArgb(28,50,79);
        health.DefaultCellStyle.SelectionBackColor = Color.FromArgb(218,235,254);
        health.DefaultCellStyle.SelectionForeColor = Color.FromArgb(11,62,124);
        health.Columns.Add("module","检测项目");
        health.Columns.Add("state","状态");
        health.Columns.Add("summary","结果   ·   选中一项查看下方建议");
        health.Columns[0].Width = Font.Height * 8;
        health.Columns[1].Width = Font.Height * 5;
        health.Columns[2].AutoSizeMode = DataGridViewAutoSizeColumnMode.Fill;
        foreach (DataGridViewColumn col in health.Columns) col.SortMode = DataGridViewColumnSortMode.NotSortable;
        health.SelectionChanged += delegate {
            if (health.SelectedRows.Count == 1) detail.Text = (string)health.SelectedRows[0].Tag;
        };
        tabs.SelectedIndex = 1;
        setup.SetBounds(22, 508, 136, 42);
        check.SetBounds(170, 508, 114, 42);
        open.SetBounds(566, 508, 172, 42);
        backup.SetBounds(22, 562, 136, 38);
        restore.SetBounds(170, 562, 114, 38);
        copy.SetBounds(430, 562, 140, 38);
        stop.SetBounds(582, 562, 156, 38);
        status.Anchor = game.Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right;
        pick.Anchor = AnchorStyles.Top | AnchorStyles.Right;
        tabs.Anchor = status.Anchor | AnchorStyles.Bottom;
        setup.Anchor = check.Anchor = backup.Anchor = restore.Anchor = AnchorStyles.Left | AnchorStyles.Bottom;
        copy.Anchor = stop.Anchor = open.Anchor = AnchorStyles.Right | AnchorStyles.Bottom;
        open.Enabled = false;
        open.BackColor = Color.FromArgb(224, 232, 241);
        open.EnabledChanged += delegate {
            open.BackColor = open.Enabled ? Color.FromArgb(11,105,92) : Color.FromArgb(224,232,241);
        };
        open.ForeColor = Color.White;
        open.FlatStyle = FlatStyle.Flat;
        log.Text = "1. 选择可信的 MDPro3.exe，不会启动游戏。\r\n\r\n2. 点「安装 / 更新」，等待资源检查完成。\r\n\r\n3. 打开管理中心，在「AI 对战大厅」邀请两位模型，或进入「教学工坊」摆场。\r\n\r\n下次可直接打开管理中心。游戏更新后先点「仅诊断」。";
        pick.Click += delegate { SelectGame(); };
        setup.Click += async delegate { await Verify(true); };
        check.Click += async delegate { await Verify(false); };
        open.Click += async delegate {
            if (studio != null) Browse();
            else await RunTool("headless/studio.py --no-browser --center", "正在核对资源并启动管理中心…", true);
        };
        backup.Click += async delegate { await Transfer(true); };
        restore.Click += async delegate { await Transfer(false); };
        stop.Click += async delegate { await StopStudio(); };
        copy.Click += delegate {
            try { Clipboard.SetText(studio.AbsoluteUri); status.Text = "请粘贴到本机浏览器。网址含控制密钥，请勿分享。"; }
            catch (Exception ex) { status.Text = "复制失败。" + ex.Message; }
        };
        FormClosing += (s,e) => {
            e.Cancel = busy;
            if (busy) status.Text = studio == null ? "正在处理，请稍候。" : "请先保存场景并点击「关闭服务」。";
        };
        string config = Path.Combine(app, @"headless\local-settings.json");
        if (!File.Exists(config)) return;
        try {
            var settings = json.Deserialize<Dictionary<string,string>>(File.ReadAllText(config));
            if (settings.ContainsKey("game") && File.Exists(Path.Combine(settings["game"], "MDPro3.exe"))) {
                game.Text = savedGame = settings["game"];
                open.Enabled = true;
                status.Text = "已找到游戏。更新或移动后请先诊断，缺少资源点「安装 / 更新」。";
            }
        } catch (Exception) {
            status.Text = "无法读取旧设置，请重新选择游戏并安装。";
        }
    }

    bool SelectGame()
    {
        using (var dialog = new OpenFileDialog { Title = "选择 MDPro3.exe", Filter = "MDPro3 游戏程序|MDPro3.exe" }) {
            if (dialog.ShowDialog(this) != DialogResult.OK) return false;
            if (!String.Equals(Path.GetFileName(dialog.FileName),"MDPro3.exe",StringComparison.OrdinalIgnoreCase)) {
                MessageBox.Show(this, "请选择游戏目录中的 MDPro3.exe。", "请选择游戏主程序");
                return false;
            }
            game.Text = Path.GetDirectoryName(dialog.FileName);
            rows.Clear();
            health.Rows.Clear();
            detail.Text = "请重新检测所选游戏。";
            tabs.SelectedIndex = 1;
            log.Text = "选择「安装 / 更新」准备本机环境。已有配置可先点「仅诊断」。";
            open.Enabled = false;
            status.Text = "请点击「安装 / 更新」并等待验证完成。";
            return true;
        }
    }

    ProcessStartInfo Python(string arguments)
    {
        var info = new ProcessStartInfo(Path.Combine(app, @"python\python.exe"), "-X utf8 " + arguments);
        info.UseShellExecute = false;
        info.WorkingDirectory = app;
        foreach (string key in new[] {"MDPRO3_GAME_DIR","MDPRO3_RUNTIME_DIR","MDPRO3_MEMORY_KEY"})
            info.EnvironmentVariables.Remove(key);
        return info;
    }

    bool ReadHealth(string line)
    {
        Reading item;
        try { item = json.Deserialize<Reading>(line); }
        catch (ArgumentException) { return false; }
        catch (InvalidOperationException) { return false; }
        if (item == null) return false;
        if (item.log != null) {
            log.AppendText(item.log.Replace("\n","\r\n") + "\r\n");
            return true;
        }
        if (item.id == null || item.label == null || item.summary == null || item.detail == null) return false;
        string state;
        Color color;
        switch (item.state) {
            case "pending": state = "待检查"; color = Color.SlateGray; break;
            case "ok": state = "通过"; color = Color.FromArgb(9,115,85); break;
            case "warn": state = "需确认"; color = Color.FromArgb(167,90,8); break;
            case "error": state = "未通过"; color = Color.Firebrick; break;
            case "optional": state = "可选"; color = Color.SlateGray; break;
            default: return false;
        }
        if (item.id == "setup") {
            outcome = item;
            if (item.state != "pending") log.AppendText(item.summary + "\r\n" + item.detail.Replace("\n","\r\n") + "\r\n");
            return true;
        }
        DataGridViewRow row;
        if (!rows.TryGetValue(item.id,out row)) return false;
        row.SetValues(item.label,state,item.summary == state ? "" : item.summary);
        row.Tag = item.label + "   " + item.summary + "\r\n" + item.detail.Replace("\n","\r\n");
        if (row.Selected) detail.Text = (string)row.Tag;
        row.Cells[1].Tag = item.state;
        row.Cells[1].Style.ForeColor = row.Cells[1].Style.SelectionForeColor = color;
        return true;
    }

    async Task Verify(bool install)
    {
        if (game.Text.Length == 0 && !SelectGame()) return;
        open.Enabled = false;
        tabs.SelectedIndex = 0;
        rows.Clear();
        health.Rows.Clear();
        foreach (var id in new[]{"client","cards","scripts","expansions","lesson","server","windbot","window","network"})
            rows.Add(id,health.Rows[health.Rows.Add()]);
        health.ClearSelection();
        outcome = null;
        detail.Text = "正在检查。选中检测项目可查看说明，完整记录见「运行日志」。";
        bool success = await RunTool("headless/install.py --health " + (install ? "--setup" : "--diagnose") + " \"" + game.Text + "\"",
                install ? "正在准备本机环境…" : "正在诊断，不会保存设置…", verify:true);
        health.ClearSelection();
        if (outcome != null && outcome.state == "error") {
            status.Text = outcome.summary;
            detail.Text = outcome.detail.Replace("\n","\r\n");
            return;
        }
        if (!success || outcome == null || (outcome.state != "ok" && outcome.state != "warn") ||
            !AllChecked()) {
            if (success) status.Text = "检测结果不完整，请重新检测或检查便携包版本。";
            detail.Text = status.Text;
            tabs.SelectedIndex = 1;
            return;
        }
        if (install) savedGame = game.Text;
        open.Enabled = String.Equals(savedGame,game.Text,StringComparison.OrdinalIgnoreCase);
        status.Text = open.Enabled ? outcome.summary : "更换游戏后请点击「安装 / 更新」保存。";
        detail.Text = outcome.detail.Replace("\n","\r\n");
    }

    bool AllChecked()
    {
        foreach (DataGridViewRow row in rows.Values)
            if (row.Cells[1].Tag == null || (string)row.Cells[1].Tag == "pending") return false;
        return true;
    }

    async Task Transfer(bool save)
    {
        using (FileDialog dialog = save ?
            (FileDialog)new SaveFileDialog { FileName="教学备份-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")+".zip",
                Filter="教学备份|*.zip", Title="另存为新文件，备份包含双方手牌，请勿公开", OverwritePrompt=false } :
            new OpenFileDialog { Filter="工坊备份或旧版启动器|*.zip;开始使用.exe", Title="选择自己的备份 ZIP 或旧版「开始使用.exe」（仅读取旁边的存档）" }) {
            if (dialog.ShowDialog(this) != DialogResult.OK) return;
            if (save && File.Exists(dialog.FileName)) {
                status.Text = "文件已存在，请换一个名称。"; return;
            }
            if (await RunTool("headless/studio_backup.py " + (save ? "--backup" : "--restore") + " \"" + dialog.FileName + "\"",
                save ? "正在备份场景与已结束的教学回放…" : "正在校验存档并合并，不会覆盖已有文件…"))
                status.Text = save ? "备份完成，请妥善保管。" : "迁移完成。进入管理中心后点「教学工坊」查看。";
        }
    }

    async Task<bool> RunTool(string command, string message, bool hosting = false, bool verify = false)
    {
        bool previous = open.Enabled;
        busy = true;
        pick.Enabled = setup.Enabled = check.Enabled = backup.Enabled = restore.Enabled = open.Enabled = false;
        status.Text = message;
        log.Clear();
        if (!verify) tabs.SelectedIndex = 1;
        bool valid = true;
        try {
            var info = Python("-u " + command);
            info.CreateNoWindow = info.RedirectStandardOutput = info.RedirectStandardError = true;
            info.StandardOutputEncoding = info.StandardErrorEncoding = Encoding.UTF8;
            using (var p = Process.Start(info)) {
                var errors = p.StandardError.ReadToEndAsync();
                string line;
                while ((line = await p.StandardOutput.ReadLineAsync()) != null) {
                    if (verify) {
                        if (!ReadHealth(line)) {
                            valid = false;
                            log.AppendText(line + "\r\n");
                        }
                    } else if (hosting && line.StartsWith("http://127.0.0.1:")) {
                        studio = new Uri(line);
                        open.Text = "重新打开网页";
                        open.Enabled = stop.Enabled = copy.Enabled = true;
                        try {
                            await Request(studio,false);
                            Browse();
                        } catch (WebException) {
                            status.Text = "管理中心暂未响应，请稍后点「重新打开网页」或关闭服务。";
                        }
                    } else log.AppendText(line + "\r\n");
                }
                string error = await errors;
                int start = error.IndexOf(": error: ",StringComparison.Ordinal);
                log.AppendText(start < 0 ? error : error.Substring(start + 9));
                await Task.Run(() => p.WaitForExit());
                if (p.ExitCode == 3 && command.StartsWith("headless/studio_backup.py")) {
                    status.Text = "部分完成，有项目被跳过。请查看清单并保留旧目录。";
                    return false;
                }
                if (!valid) {
                    status.Text = "无法读取检测结果，请检查便携包是否完整。";
                    return false;
                }
                if (p.ExitCode != 0 || (hosting && studio == null)) {
                    status.Text = hosting ? "管理中心未正常运行，请看下方提示并尝试「安装 / 更新」。" : "操作未完成，请查看下方提示。";
                    return false;
                }
            }
            if (hosting) status.Text = "服务已关闭，可以重新打开或备份存档。";
            return true;
        } catch (Exception ex) {
            status.Text = "启动失败，请检查是否完整解压及目录权限。";
            log.AppendText(ex.Message);
            return false;
        } finally {
            busy = false;
            studio = null;
            open.Text = "打开管理中心";
            stop.Enabled = copy.Enabled = false;
            open.Enabled = previous;
            pick.Enabled = setup.Enabled = check.Enabled = backup.Enabled = restore.Enabled = true;
        }
    }

    void Browse()
    {
        try {
            Process.Start(new ProcessStartInfo(studio.AbsoluteUri) { UseShellExecute = true });
            status.Text = "管理中心运行中。网页未打开时请点「复制网址」。";
        } catch (Exception) {
            status.Text = "未找到默认浏览器，请点「复制网址」后手动打开。";
        }
    }

    static async Task Request(Uri address, bool exit)
    {
        var request = WebRequest.CreateHttp(new Uri(address,exit ? "/api/exit" : address.AbsolutePath));
        request.Proxy = null;
        request.AllowAutoRedirect = false;
        request.KeepAlive = false;
        if (exit) {
            request.Method = "POST";
            request.Headers["X-Studio-Key"] = address.Fragment.Substring(1);
            request.ContentLength = 2;
            using (var stream = await request.GetRequestStreamAsync()) stream.Write(new byte[]{123,125},0,2);
        }
        using (var response = (HttpWebResponse)await request.GetResponseAsync()) {
            if (response.StatusCode != HttpStatusCode.OK) throw new WebException();
        }
    }

    async Task StopStudio()
    {
        if (MessageBox.Show(this,"请先保存摆场，结束教学或大厅对局。确定关闭管理中心和本次工坊？",
            "关闭服务",MessageBoxButtons.YesNo) != DialogResult.Yes) return;
        if (studio == null) return;
        stop.Enabled = false;
        try { await Request(studio,true); }
        catch (WebException ex) {
            if (ex.Response != null) ex.Response.Close();
            if (studio != null) {
                status.Text = "请先结束教学局，或在大厅取消等待中的房间。已开局请等终局。";
                stop.Enabled = true;
            }
        }
    }
}
