import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import threading
from datetime import datetime
import webbrowser
import os
import sys
import queue
from typing import Optional, Tuple

from config import load_config, save_config, load_history, save_history
from serial_reader import SerialReader
from url_handler import process_scan_data, is_valid_url, format_url, open_url, open_search


class ScanApp:
    def __init__(self, root):
        self.root = root
        self.root.title("医疗机构扫码跳转工具")
        self.root.geometry("950x750")
        self.root.minsize(850, 650)

        self._queue = queue.Queue()
        self._process_queue_id: Optional[str] = None

        self.config = self._load_config_with_defaults()
        self.history = load_history(self.config)

        self.serial_reader = SerialReader()

        debounce_ms = self.config.get("debounce_ms", 500)
        self.serial_reader.set_debounce(debounce_ms)

        reconnect_interval = self.config.get("reconnect_interval_ms", 3000)
        max_reconnect = self.config.get("max_reconnect_attempts", 5)
        self.serial_reader.set_reconnect_params(reconnect_interval, max_reconnect)

        self.serial_reader.set_data_callback(self._on_data_received)
        self.serial_reader.set_error_callback(self._on_error)
        self.serial_reader.set_connection_callback(self._on_connection_changed)
        self.serial_reader.set_reconnect_callback(self._on_reconnect_attempt)

        self._setup_ui()
        self._refresh_ports()
        self._load_history_to_ui()

        self._start_queue_processor()

        self.root.protocol("WM_DELETE_WINDOW", self._on_closing)

    def _load_config_with_defaults(self) -> dict:
        config = load_config()
        defaults = {
            "debounce_ms": 500,
            "reconnect_interval_ms": 3000,
            "max_reconnect_attempts": 5,
            "auto_reconnect": True,
        }
        for key, value in defaults.items():
            if key not in config:
                config[key] = value
        return config

    def _setup_ui(self):
        self.main_frame = ttk.Frame(self.root, padding="10")
        self.main_frame.pack(fill=tk.BOTH, expand=True)

        self._create_config_frame()
        self._create_advanced_config_frame()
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
        baud_combo = ttk.Combobox(params_frame, textvariable=self.baud_var, width=10, 
                                    values=["9600", "19200", "38400", "57600", "115200"])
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

    def _create_advanced_config_frame(self):
        advanced_frame = ttk.LabelFrame(self.main_frame, text="高级设置", padding="10")
        advanced_frame.pack(fill=tk.X, pady=(0, 10))

        left_frame = ttk.Frame(advanced_frame)
        left_frame.pack(side=tk.LEFT, fill=tk.X, expand=True)

        ttk.Label(left_frame, text="防抖时间(ms):").pack(side=tk.LEFT, padx=5)
        self.debounce_var = tk.StringVar(value=str(self.config.get("debounce_ms", 500)))
        debounce_spin = ttk.Spinbox(left_frame, textvariable=self.debounce_var, from_=0, to=5000, width=8)
        debounce_spin.pack(side=tk.LEFT, padx=5)
        ttk.Label(left_frame, text="(0=禁用防抖)").pack(side=tk.LEFT, padx=5)

        right_frame = ttk.Frame(advanced_frame)
        right_frame.pack(side=tk.RIGHT, fill=tk.X, expand=True)

        self.auto_reconnect_var = tk.BooleanVar(value=self.config.get("auto_reconnect", True))
        ttk.Checkbutton(right_frame, text="自动重连", variable=self.auto_reconnect_var).pack(side=tk.LEFT, padx=5)

        ttk.Label(right_frame, text="重连间隔(ms):").pack(side=tk.LEFT, padx=5)
        self.reconnect_interval_var = tk.StringVar(value=str(self.config.get("reconnect_interval_ms", 3000)))
        reconnect_spin = ttk.Spinbox(right_frame, textvariable=self.reconnect_interval_var, from_=1000, to=30000, width=8)
        reconnect_spin.pack(side=tk.LEFT, padx=5)

        ttk.Label(right_frame, text="最大次数:").pack(side=tk.LEFT, padx=5)
        self.max_reconnect_var = tk.StringVar(value=str(self.config.get("max_reconnect_attempts", 5)))
        max_reconnect_spin = ttk.Spinbox(right_frame, textvariable=self.max_reconnect_var, from_=0, to=50, width=6)
        max_reconnect_spin.pack(side=tk.LEFT, padx=5)
        ttk.Label(right_frame, text="(0=禁用)").pack(side=tk.LEFT, padx=2)

    def _create_status_frame(self):
        status_frame = ttk.LabelFrame(self.main_frame, text="状态", padding="10")
        status_frame.pack(fill=tk.X, pady=(0, 10))

        left_frame = ttk.Frame(status_frame)
        left_frame.pack(side=tk.LEFT, fill=tk.X, expand=True)

        ttk.Label(left_frame, text="连接状态:").pack(side=tk.LEFT, padx=5)
        self.status_var = tk.StringVar(value="未连接")
        self.status_label = ttk.Label(left_frame, textvariable=self.status_var, foreground="red", font=("Arial", 10, "bold"))
        self.status_label.pack(side=tk.LEFT, padx=5)

        self.reconnect_var = tk.StringVar(value="")
        self.reconnect_label = ttk.Label(left_frame, textvariable=self.reconnect_var, foreground="orange")
        self.reconnect_label.pack(side=tk.LEFT, padx=20)

        right_frame = ttk.Frame(status_frame)
        right_frame.pack(side=tk.RIGHT, fill=tk.X, expand=True)

        ttk.Label(right_frame, text="最后扫码:").pack(side=tk.LEFT, padx=5)
        self.last_scan_var = tk.StringVar(value="无")
        self.last_scan_label = ttk.Label(right_frame, textvariable=self.last_scan_var, foreground="gray")
        self.last_scan_label.pack(side=tk.LEFT, padx=5)

    def _create_history_frame(self):
        history_frame = ttk.LabelFrame(self.main_frame, text="扫码历史", padding="10")
        history_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        columns = ("timestamp", "type", "content", "url", "status")
        self.history_tree = ttk.Treeview(history_frame, columns=columns, show="headings", height=12)

        self.history_tree.heading("timestamp", text="时间")
        self.history_tree.heading("type", text="类型")
        self.history_tree.heading("content", text="内容")
        self.history_tree.heading("url", text="链接")
        self.history_tree.heading("status", text="状态")

        self.history_tree.column("timestamp", width=150, stretch=tk.NO)
        self.history_tree.column("type", width=70, stretch=tk.NO)
        self.history_tree.column("content", width=200, stretch=tk.YES)
        self.history_tree.column("url", width=350, stretch=tk.YES)
        self.history_tree.column("status", width=70, stretch=tk.NO)

        scrollbar_y = ttk.Scrollbar(history_frame, orient=tk.VERTICAL, command=self.history_tree.yview)
        scrollbar_x = ttk.Scrollbar(history_frame, orient=tk.HORIZONTAL, command=self.history_tree.xview)
        self.history_tree.configure(yscrollcommand=scrollbar_y.set, xscrollcommand=scrollbar_x.set)

        self.history_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar_y.pack(side=tk.RIGHT, fill=tk.Y)

        self.history_tree.bind("<Double-1>", self._on_history_double_click)

    def _create_action_frame(self):
        action_frame = ttk.Frame(self.main_frame)
        action_frame.pack(fill=tk.X)

        btn_frame = ttk.Frame(action_frame)
        btn_frame.pack(fill=tk.X, pady=5)

        ttk.Button(btn_frame, text="打开选中链接", command=self._open_selected).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="复制选中链接", command=self._copy_selected_url).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="清除历史", command=self._clear_history).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="测试扫码", command=self._test_scan).pack(side=tk.LEFT, padx=5)

        ttk.Button(btn_frame, text="应用高级设置", command=self._apply_advanced_settings).pack(side=tk.RIGHT, padx=5)

        log_frame = ttk.LabelFrame(action_frame, text="日志", padding="5")
        log_frame.pack(fill=tk.BOTH, expand=True, pady=5)

        self.log_text = scrolledtext.ScrolledText(log_frame, height=6, wrap=tk.WORD, state=tk.DISABLED)
        self.log_text.pack(fill=tk.BOTH, expand=True)

        self._log("应用程序启动")

    def _log(self, message):
        def append_log():
            self.log_text.configure(state=tk.NORMAL)
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.log_text.insert(tk.END, f"[{timestamp}] {message}\n")
            self.log_text.see(tk.END)
            self.log_text.configure(state=tk.DISABLED)
            
            lines = int(self.log_text.index('end-1c').split('.')[0])
            if lines > 500:
                self.log_text.configure(state=tk.NORMAL)
                self.log_text.delete('1.0', f'{lines - 400}.0')
                self.log_text.configure(state=tk.DISABLED)

        if threading.current_thread() is threading.main_thread():
            append_log()
        else:
            self.root.after(0, append_log)

    def _refresh_ports(self):
        try:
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
        except Exception as e:
            self._log(f"刷新串口列表失败: {str(e)}")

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

            try:
                debounce_ms = int(self.debounce_var.get())
                if debounce_ms < 0:
                    debounce_ms = 0
            except ValueError:
                debounce_ms = 500

            try:
                reconnect_interval = int(self.reconnect_interval_var.get())
                if reconnect_interval < 1000:
                    reconnect_interval = 1000
            except ValueError:
                reconnect_interval = 3000

            try:
                max_reconnect = int(self.max_reconnect_var.get())
                if max_reconnect < 0:
                    max_reconnect = 0
            except ValueError:
                max_reconnect = 5

            self.config.update({
                "serial_port": self.port_var.get(),
                "baud_rate": int(self.baud_var.get()),
                "data_bits": int(self.databits_var.get()),
                "stop_bits": stopbits_value,
                "parity": parity_value,
                "auto_open_browser": self.auto_open_var.get(),
                "search_engine": engine_value,
                "debounce_ms": debounce_ms,
                "reconnect_interval_ms": reconnect_interval,
                "max_reconnect_attempts": max_reconnect,
                "auto_reconnect": self.auto_reconnect_var.get(),
            })

            if save_config(self.config):
                self._log("配置已保存")
                messagebox.showinfo("成功", "配置已保存")
            else:
                messagebox.showerror("错误", "保存配置失败")
        except Exception as e:
            self._log(f"保存配置失败: {str(e)}")
            messagebox.showerror("错误", f"保存配置失败: {str(e)}")

    def _apply_advanced_settings(self):
        try:
            try:
                debounce_ms = int(self.debounce_var.get())
                if debounce_ms < 0:
                    debounce_ms = 0
            except ValueError:
                debounce_ms = 500

            try:
                reconnect_interval = int(self.reconnect_interval_var.get())
                if reconnect_interval < 1000:
                    reconnect_interval = 1000
            except ValueError:
                reconnect_interval = 3000

            try:
                max_reconnect = int(self.max_reconnect_var.get())
                if max_reconnect < 0:
                    max_reconnect = 0
            except ValueError:
                max_reconnect = 5

            if not self.auto_reconnect_var.get():
                max_reconnect = 0

            self.serial_reader.set_debounce(debounce_ms)
            self.serial_reader.set_reconnect_params(reconnect_interval, max_reconnect)

            self._log(f"高级设置已应用: 防抖={debounce_ms}ms, 重连间隔={reconnect_interval}ms, 最大次数={max_reconnect}")
        except Exception as e:
            self._log(f"应用高级设置失败: {str(e)}")
            messagebox.showerror("错误", f"应用高级设置失败: {str(e)}")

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

                parity_map = {"无": "N", "奇": "O", "偶": "E"}
                parity_text = self.parity_var.get()
                parity = parity_map.get(parity_text, "N")

                if not self.auto_reconnect_var.get():
                    max_reconnect = 0
                else:
                    try:
                        max_reconnect = int(self.max_reconnect_var.get())
                    except ValueError:
                        max_reconnect = 5

                try:
                    reconnect_interval = int(self.reconnect_interval_var.get())
                except ValueError:
                    reconnect_interval = 3000

                self.serial_reader.set_reconnect_params(reconnect_interval, max_reconnect)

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
                self._log(f"连接失败: {str(e)}")
                messagebox.showerror("错误", f"连接失败: {str(e)}")

    def _on_connection_changed(self, connected):
        def update_ui():
            if connected:
                self.status_var.set("已连接")
                self.status_label.config(foreground="green")
                self.connect_btn.config(text="断开")
                self.reconnect_var.set("")
            else:
                self.status_var.set("未连接")
                self.status_label.config(foreground="red")
                self.connect_btn.config(text="连接")
        
        self.root.after(0, update_ui)

    def _on_reconnect_attempt(self, attempt: int, max_attempts: int):
        def update_ui():
            if max_attempts > 0:
                self.reconnect_var.set(f"重连中 ({attempt}/{max_attempts})...")
            else:
                self.reconnect_var.set(f"重连中 ({attempt})...")
            self._log(f"尝试重连: 第 {attempt} 次" + (f"/{max_attempts}" if max_attempts > 0 else ""))
        
        self.root.after(0, update_ui)

    def _on_error(self, error: str):
        self.root.after(0, lambda: self._log(f"[错误] {error}"))

    def _on_data_received(self, data):
        self._queue.put(("data", data))

    def _start_queue_processor(self):
        self._process_queue()

    def _process_queue(self):
        try:
            while True:
                try:
                    item = self._queue.get_nowait()
                    if item[0] == "data":
                        self._process_scan(item[1])
                except queue.Empty:
                    break
        except Exception as e:
            self._log(f"队列处理异常: {str(e)}")
        
        self._process_queue_id = self.root.after(50, self._process_queue)

    def _process_scan(self, text):
        self._log(f"收到扫码数据: {text}")
        
        engine_display = self.search_engine_var.get()
        engine_value = self.engine_value_map.get(engine_display, "baidu")
        
        try:
            result = process_scan_data(
                text, 
                self.auto_open_var.get(),
                engine_value
            )
            
            self.history.append(result)
            self._add_history_item(result)
            save_history(self.config, self.history)

            display_text = text[:30] + "..." if len(text) > 30 else text
            self.last_scan_var.set(display_text)
            
            if result["success"]:
                self._log(f"处理成功: {result['message']}")
            else:
                self._log(f"处理失败: {result['message']}")
        except Exception as e:
            self._log(f"处理扫码数据异常: {str(e)}")

    def _add_history_item(self, item):
        try:
            timestamp = item.get("timestamp", "")
            try:
                dt = datetime.fromisoformat(timestamp)
                timestamp = dt.strftime("%Y-%m-%d %H:%M:%S")
            except Exception:
                pass

            item_type = "URL" if item.get("is_url") else "文本"
            content = item.get("raw_text", "")[:40]
            url = item.get("url", "")[:60]
            status = "成功" if item.get("success") else "失败"

            self.history_tree.insert("", 0, values=(timestamp, item_type, content, url, status))

            children = self.history_tree.get_children()
            if len(children) > 100:
                for child in children[100:]:
                    self.history_tree.delete(child)
        except Exception as e:
            self._log(f"添加历史记录异常: {str(e)}")

    def _load_history_to_ui(self):
        try:
            for item in reversed(self.history[-50:]):
                self._add_history_item(item)
        except Exception as e:
            self._log(f"加载历史记录异常: {str(e)}")

    def _on_history_double_click(self, event):
        self._open_selected()

    def _get_selected_url(self) -> Tuple[bool, str]:
        selected = self.history_tree.selection()
        if not selected:
            return False, ""

        item = selected[0]
        values = self.history_tree.item(item, "values")
        
        if len(values) >= 4 and values[3]:
            return True, values[3]
        return False, ""

    def _open_selected(self):
        success, url = self._get_selected_url()
        if not success:
            if not self.history_tree.selection():
                messagebox.showwarning("提示", "请先选择一条记录")
            else:
                messagebox.showinfo("提示", "该记录没有可打开的链接")
            return

        try:
            webbrowser.open(url, new=2)
            self._log(f"手动打开链接: {url}")
        except Exception as e:
            self._log(f"打开链接失败: {str(e)}")
            messagebox.showerror("错误", f"打开链接失败: {str(e)}")

    def _copy_selected_url(self):
        success, url = self._get_selected_url()
        if not success:
            if not self.history_tree.selection():
                messagebox.showwarning("提示", "请先选择一条记录")
            else:
                messagebox.showinfo("提示", "该记录没有可复制的链接")
            return

        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(url)
            self._log(f"已复制链接: {url}")
            messagebox.showinfo("成功", "链接已复制到剪贴板")
        except Exception as e:
            self._log(f"复制链接失败: {str(e)}")
            messagebox.showerror("错误", f"复制链接失败: {str(e)}")

    def _clear_history(self):
        if messagebox.askyesno("确认", "确定要清除所有历史记录吗？"):
            try:
                self.history = []
                for item in self.history_tree.get_children():
                    self.history_tree.delete(item)
                save_history(self.config, self.history)
                self._log("历史记录已清除")
            except Exception as e:
                self._log(f"清除历史记录失败: {str(e)}")

    def _test_scan(self):
        test_window = tk.Toplevel(self.root)
        test_window.title("测试扫码")
        test_window.geometry("450x180")
        test_window.resizable(False, False)
        test_window.transient(self.root)
        test_window.grab_set()

        ttk.Label(test_window, text="输入测试内容 (URL或文本):").pack(pady=10)
        
        test_entry = ttk.Entry(test_window, width=55)
        test_entry.pack(pady=5, padx=10)
        test_entry.insert(0, "https://www.baidu.com")
        test_entry.focus()
        test_entry.select_range(0, tk.END)

        info_label = ttk.Label(test_window, text="提示: 输入URL会直接打开，输入文本会自动搜索", foreground="gray")
        info_label.pack(pady=5)

        btn_frame = ttk.Frame(test_window)
        btn_frame.pack(pady=10)

        def do_test():
            text = test_entry.get().strip()
            if text:
                test_window.destroy()
                self._process_scan(text)
            else:
                messagebox.showwarning("提示", "请输入测试内容")

        ttk.Button(btn_frame, text="测试", command=do_test, width=10).pack(side=tk.LEFT, padx=10)
        ttk.Button(btn_frame, text="取消", command=test_window.destroy, width=10).pack(side=tk.LEFT, padx=10)
        
        test_entry.bind("<Return>", lambda e: do_test())

    def _on_closing(self):
        try:
            if self._process_queue_id:
                self.root.after_cancel(self._process_queue_id)

            if self.serial_reader.is_connected:
                self.serial_reader.disconnect()
            
            self._save_config()
            save_history(self.config, self.history)
            
            self.root.destroy()
        except Exception as e:
            print(f"关闭程序异常: {e}")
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
