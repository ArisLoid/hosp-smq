import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import threading
from datetime import datetime
import webbrowser
import os
import sys

from config import load_config, save_config, load_history, save_history
from serial_reader import SerialReader
from url_handler import process_scan_data, is_valid_url, format_url, open_url, open_search


class ScanApp:
    def __init__(self, root):
        self.root = root
        self.root.title("医疗机构扫码跳转工具")
        self.root.geometry("900x700")
        self.root.minsize(800, 600)

        self.config = load_config()
        self.history = load_history(self.config)
        self.serial_reader = SerialReader()

        self.serial_reader.set_data_callback(self._on_data_received)
        self.serial_reader.set_error_callback(self._on_error)
        self.serial_reader.set_connection_callback(self._on_connection_changed)

        self._setup_ui()
        self._refresh_ports()
        self._load_history_to_ui()

        self.root.protocol("WM_DELETE_WINDOW", self._on_closing)

    def _setup_ui(self):
        self.main_frame = ttk.Frame(self.root, padding="10")
        self.main_frame.pack(fill=tk.BOTH, expand=True)

        self._create_config_frame()
        self._create_status_frame()
        self._create_history_frame()
        self._create_action_frame()

    def _create_config_frame(self):
        config_frame = ttk.LabelFrame(self.main_frame, text="串口配置", padding="10")
        config_frame.pack(fill=tk.X, pady=(0, 10))

        port_frame = ttk.Frame(config_frame)
        port_frame.pack(fill=tk.X, pady=5)

        ttk.Label(port_frame, text="端口:").pack(side=tk.LEFT, padx=5)
        
        self.port_var = tk.StringVar(value=self.config.get("serial_port", ""))
        self.port_combobox = ttk.Combobox(port_frame, textvariable=self.port_var, width=20)
        self.port_combobox.pack(side=tk.LEFT, padx=5)

        ttk.Button(port_frame, text="刷新", command=self._refresh_ports).pack(side=tk.LEFT, padx=5)

        params_frame = ttk.Frame(config_frame)
        params_frame.pack(fill=tk.X, pady=5)

        ttk.Label(params_frame, text="波特率:").pack(side=tk.LEFT, padx=5)
        self.baud_var = tk.StringVar(value=str(self.config.get("baud_rate", 9600)))
        baud_combo = ttk.Combobox(params_frame, textvariable=self.baud_var, width=10, values=["9600", "19200", "38400", "57600", "115200"])
        baud_combo.pack(side=tk.LEFT, padx=5)

        ttk.Label(params_frame, text="数据位:").pack(side=tk.LEFT, padx=5)
        self.databits_var = tk.StringVar(value=str(self.config.get("data_bits", 8)))
        databits_combo = ttk.Combobox(params_frame, textvariable=self.databits_var, width=8, values=["7", "8"])
        databits_combo.pack(side=tk.LEFT, padx=5)

        ttk.Label(params_frame, text="停止位:").pack(side=tk.LEFT, padx=5)
        self.stopbits_var = tk.StringVar(value=str(self.config.get("stop_bits", 1)))
        stopbits_combo = ttk.Combobox(params_frame, textvariable=self.stopbits_var, width=8, values=["1", "1.5", "2"])
        stopbits_combo.pack(side=tk.LEFT, padx=5)

        ttk.Label(params_frame, text="校验位:").pack(side=tk.LEFT, padx=5)
        parity_config = self.config.get("parity", "N")
        parity_display_map = {"N": "无", "O": "奇", "E": "偶"}
        self.parity_var = tk.StringVar(value=parity_display_map.get(parity_config, "无"))
        parity_combo = ttk.Combobox(params_frame, textvariable=self.parity_var, width=8, values=["无", "奇", "偶"])
        parity_combo.pack(side=tk.LEFT, padx=5)

        options_frame = ttk.Frame(config_frame)
        options_frame.pack(fill=tk.X, pady=5)

        self.auto_open_var = tk.BooleanVar(value=self.config.get("auto_open_browser", True))
        ttk.Checkbutton(options_frame, text="自动打开浏览器", variable=self.auto_open_var).pack(side=tk.LEFT, padx=5)

        ttk.Label(options_frame, text="搜索引擎:").pack(side=tk.LEFT, padx=5)
        search_engine_config = self.config.get("search_engine", "baidu")
        self.engine_display_map = {"baidu": "百度", "google": "谷歌", "bing": "必应", "360": "360", "sogou": "搜狗"}
        self.engine_value_map = {v: k for k, v in self.engine_display_map.items()}
        self.search_engine_var = tk.StringVar(value=self.engine_display_map.get(search_engine_config, "百度"))
        engine_combo = ttk.Combobox(options_frame, textvariable=self.search_engine_var, width=10, 
                                     values=["百度", "谷歌", "必应", "360", "搜狗"])
        engine_combo.pack(side=tk.LEFT, padx=5)

        ttk.Button(options_frame, text="保存配置", command=self._save_config).pack(side=tk.RIGHT, padx=5)
        self.connect_btn = ttk.Button(options_frame, text="连接", command=self._toggle_connection)
        self.connect_btn.pack(side=tk.RIGHT, padx=5)

    def _create_status_frame(self):
        status_frame = ttk.LabelFrame(self.main_frame, text="状态", padding="10")
        status_frame.pack(fill=tk.X, pady=(0, 10))

        self.status_var = tk.StringVar(value="未连接")
        ttk.Label(status_frame, text="连接状态:").pack(side=tk.LEFT, padx=5)
        self.status_label = ttk.Label(status_frame, textvariable=self.status_var, foreground="red", font=("Arial", 10, "bold"))
        self.status_label.pack(side=tk.LEFT, padx=5)

        self.last_scan_var = tk.StringVar(value="无")
        ttk.Label(status_frame, text="最后扫码:").pack(side=tk.LEFT, padx=5)
        self.last_scan_label = ttk.Label(status_frame, textvariable=self.last_scan_var, foreground="gray")
        self.last_scan_label.pack(side=tk.LEFT, padx=5)

    def _create_history_frame(self):
        history_frame = ttk.LabelFrame(self.main_frame, text="扫码历史", padding="10")
        history_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        columns = ("timestamp", "type", "content", "url", "status")
        self.history_tree = ttk.Treeview(history_frame, columns=columns, show="headings", height=10)

        self.history_tree.heading("timestamp", text="时间")
        self.history_tree.heading("type", text="类型")
        self.history_tree.heading("content", text="内容")
        self.history_tree.heading("url", text="链接")
        self.history_tree.heading("status", text="状态")

        self.history_tree.column("timestamp", width=150)
        self.history_tree.column("type", width=80)
        self.history_tree.column("content", width=200)
        self.history_tree.column("url", width=300)
        self.history_tree.column("status", width=80)

        scrollbar = ttk.Scrollbar(history_frame, orient=tk.VERTICAL, command=self.history_tree.yview)
        self.history_tree.configure(yscrollcommand=scrollbar.set)

        self.history_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.history_tree.bind("<Double-1>", self._on_history_double_click)

    def _create_action_frame(self):
        action_frame = ttk.Frame(self.main_frame)
        action_frame.pack(fill=tk.X)

        ttk.Button(action_frame, text="打开选中链接", command=self._open_selected).pack(side=tk.LEFT, padx=5)
        ttk.Button(action_frame, text="清除历史", command=self._clear_history).pack(side=tk.LEFT, padx=5)
        ttk.Button(action_frame, text="测试扫码", command=self._test_scan).pack(side=tk.LEFT, padx=5)

        self.log_text = scrolledtext.ScrolledText(action_frame, height=5, wrap=tk.WORD)
        self.log_text.pack(fill=tk.X, pady=10)
        self._log("应用程序启动")

    def _log(self, message):
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.log_text.insert(tk.END, f"[{timestamp}] {message}\n")
        self.log_text.see(tk.END)

    def _refresh_ports(self):
        ports = self.serial_reader.get_available_ports()
        port_names = [p["device"] for p in ports]
        
        current_value = self.port_var.get()
        if current_value and current_value in port_names:
            self.port_combobox['values'] = port_names
        else:
            self.port_combobox['values'] = port_names
            if port_names:
                self.port_combobox.current(0)
        
        if not ports:
            self._log("未检测到可用串口")
        else:
            self._log(f"检测到 {len(ports)} 个串口: {', '.join(port_names)}")

    def _save_config(self):
        try:
            stopbits = self.stopbits_var.get()
            if stopbits == "1.5":
                stopbits_value = 1.5
            else:
                stopbits_value = int(stopbits)

            parity_map = {"无": "N", "奇": "O", "偶": "E"}
            parity_display = self.parity_var.get()
            parity_value = parity_map.get(parity_display, "N")

            engine_display = self.search_engine_var.get()
            engine_value = self.engine_value_map.get(engine_display, "baidu")

            self.config.update({
                "serial_port": self.port_var.get(),
                "baud_rate": int(self.baud_var.get()),
                "data_bits": int(self.databits_var.get()),
                "stop_bits": stopbits_value,
                "parity": parity_value,
                "auto_open_browser": self.auto_open_var.get(),
                "search_engine": engine_value,
            })

            if save_config(self.config):
                messagebox.showinfo("成功", "配置已保存")
                self._log("配置已保存")
            else:
                messagebox.showerror("错误", "保存配置失败")
        except Exception as e:
            messagebox.showerror("错误", f"保存配置失败: {str(e)}")

    def _toggle_connection(self):
        if self.serial_reader.is_connected:
            self.serial_reader.disconnect()
            self.connect_btn.config(text="连接")
            self._log("已断开串口连接")
        else:
            try:
                stopbits = self.stopbits_var.get()
                if stopbits == "1.5":
                    stopbits_value = 1.5
                else:
                    stopbits_value = int(stopbits)

                parity_map = {
                    "无": "N",
                    "奇": "O",
                    "偶": "E"
                }
                parity_text = self.parity_var.get()
                parity = parity_map.get(parity_text, parity_text[0] if parity_text else "N")

                config = {
                    "serial_port": self.port_var.get(),
                    "baud_rate": int(self.baud_var.get()),
                    "data_bits": int(self.databits_var.get()),
                    "stop_bits": stopbits_value,
                    "parity": parity,
                    "timeout": 1,
                }

                if self.serial_reader.connect(config):
                    self.connect_btn.config(text="断开")
                    self._log(f"已连接到 {config['serial_port']}")
                else:
                    messagebox.showerror("错误", "连接串口失败")
            except Exception as e:
                messagebox.showerror("错误", f"连接失败: {str(e)}")

    def _on_connection_changed(self, connected):
        def update_ui():
            if connected:
                self.status_var.set("已连接")
                self.status_label.config(foreground="green")
                self.connect_btn.config(text="断开")
            else:
                self.status_var.set("未连接")
                self.status_label.config(foreground="red")
                self.connect_btn.config(text="连接")
        
        self.root.after(0, update_ui)

    def _on_error(self, error):
        self.root.after(0, lambda: self._log(f"错误: {error}"))

    def _on_data_received(self, data):
        self.root.after(0, lambda: self._process_scan(data))

    def _process_scan(self, text):
        self._log(f"收到扫码数据: {text}")
        
        engine_display = self.search_engine_var.get()
        engine_value = self.engine_value_map.get(engine_display, "baidu")
        
        result = process_scan_data(
            text, 
            self.auto_open_var.get(),
            engine_value
        )
        
        self.history.append(result)
        self._add_history_item(result)
        save_history(self.config, self.history)

        self.last_scan_var.set(f"{text[:20]}...")
        
        if result["success"]:
            self._log(f"处理成功: {result['message']}")
        else:
            self._log(f"处理失败: {result['message']}")

    def _add_history_item(self, item):
        timestamp = item.get("timestamp", "")
        try:
            dt = datetime.fromisoformat(timestamp)
            timestamp = dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            pass

        item_type = "URL" if item.get("is_url") else "文本"
        content = item.get("raw_text", "")[:30]
        url = item.get("url", "")[:50]
        status = "成功" if item.get("success") else "失败"

        self.history_tree.insert("", 0, values=(timestamp, item_type, content, url, status))

    def _load_history_to_ui(self):
        for item in self.history[-50:]:
            self._add_history_item(item)

    def _on_history_double_click(self, event):
        self._open_selected()

    def _open_selected(self):
        selected = self.history_tree.selection()
        if not selected:
            messagebox.showwarning("提示", "请先选择一条记录")
            return

        item = selected[0]
        values = self.history_tree.item(item, "values")
        
        if len(values) >= 4 and values[3]:
            url = values[3]
            webbrowser.open(url, new=2)
            self._log(f"手动打开链接: {url}")
        else:
            messagebox.showinfo("提示", "该记录没有可打开的链接")

    def _clear_history(self):
        if messagebox.askyesno("确认", "确定要清除所有历史记录吗？"):
            self.history = []
            for item in self.history_tree.get_children():
                self.history_tree.delete(item)
            save_history(self.config, self.history)
            self._log("历史记录已清除")

    def _test_scan(self):
        test_window = tk.Toplevel(self.root)
        test_window.title("测试扫码")
        test_window.geometry("400x150")
        test_window.resizable(False, False)

        ttk.Label(test_window, text="输入测试内容:").pack(pady=10)
        
        test_entry = ttk.Entry(test_window, width=50)
        test_entry.pack(pady=5)
        test_entry.insert(0, "https://www.baidu.com")
        test_entry.focus()

        def do_test():
            text = test_entry.get().strip()
            if text:
                test_window.destroy()
                self._process_scan(text)
            else:
                messagebox.showwarning("提示", "请输入测试内容")

        ttk.Button(test_window, text="测试", command=do_test).pack(pady=10)
        test_entry.bind("<Return>", lambda e: do_test())

    def _on_closing(self):
        if self.serial_reader.is_connected:
            self.serial_reader.disconnect()
        
        self._save_config()
        save_history(self.config, self.history)
        
        self.root.destroy()


def main():
    root = tk.Tk()
    
    try:
        root.iconbitmap(default='')
    except Exception:
        pass

    app = ScanApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
