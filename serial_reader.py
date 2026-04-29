import serial
import serial.tools.list_ports
import threading
import time
from typing import Callable, List, Optional, Dict, Any
from datetime import datetime, timedelta


class SerialReader:
    DEFAULT_DEBOUNCE_MS = 500
    DEFAULT_RECONNECT_INTERVAL = 3000
    MAX_RECONNECT_ATTEMPTS = 5

    def __init__(self):
        self._lock = threading.RLock()
        self._running = False
        self._is_connected = False
        self._ser: Optional[serial.Serial] = None
        self._read_thread: Optional[threading.Thread] = None
        self._reconnect_thread: Optional[threading.Thread] = None

        self._data_callback: Optional[Callable[[str], None]] = None
        self._error_callback: Optional[Callable[[str], None]] = None
        self._connection_callback: Optional[Callable[[bool], None]] = None
        self._reconnect_callback: Optional[Callable[[int, int], None]] = None

        self._last_scan_data: Dict[str, datetime] = {}
        self._debounce_ms: int = self.DEFAULT_DEBOUNCE_MS

        self._current_config: Dict[str, Any] = {}
        self._reconnect_attempts: int = 0
        self._max_reconnect_attempts: int = self.MAX_RECONNECT_ATTEMPTS
        self._reconnect_interval_ms: int = self.DEFAULT_RECONNECT_INTERVAL
        self._stop_reconnect = threading.Event()

    @staticmethod
    def get_available_ports() -> List[Dict[str, Any]]:
        try:
            ports = []
            for port in serial.tools.list_ports.comports():
                ports.append({
                    "device": port.device,
                    "name": port.name,
                    "description": port.description,
                    "hwid": port.hwid,
                })
            return ports
        except Exception as e:
            print(f"获取串口列表失败: {e}")
            return []

    def set_debounce(self, ms: int):
        with self._lock:
            if ms < 0:
                ms = 0
            self._debounce_ms = ms

    def set_reconnect_params(self, interval_ms: int = 3000, max_attempts: int = 5):
        with self._lock:
            self._reconnect_interval_ms = max(1000, interval_ms)
            self._max_reconnect_attempts = max(0, max_attempts)

    def _should_process_data(self, data: str) -> bool:
        if not data or self._debounce_ms <= 0:
            return True

        with self._lock:
            now = datetime.now()
            cutoff = now - timedelta(milliseconds=self._debounce_ms)

            keys_to_remove = [k for k, v in self._last_scan_data.items() if v < cutoff]
            for k in keys_to_remove:
                del self._last_scan_data[k]

            if data in self._last_scan_data:
                last_time = self._last_scan_data[data]
                if last_time > cutoff:
                    return False

            self._last_scan_data[data] = now
            return True

    def _clear_debounce_cache(self):
        with self._lock:
            self._last_scan_data.clear()

    def connect(self, config: Dict[str, Any]) -> bool:
        with self._lock:
            if self._is_connected:
                self._internal_disconnect(notify_callback=False)

            self._current_config = config.copy()
            self._stop_reconnect.clear()
            self._reconnect_attempts = 0

            return self._internal_connect(config)

    def _internal_connect(self, config: Dict[str, Any]) -> bool:
        try:
            port = config.get("serial_port")
            if not port:
                self._notify_error("未选择串口")
                return False

            try:
                stop_bits = config.get("stop_bits", 1)
                if isinstance(stop_bits, str):
                    if stop_bits == "1.5":
                        stop_bits = 1.5
                    else:
                        stop_bits = float(stop_bits)
            except (ValueError, TypeError):
                stop_bits = 1

            parity_map = {"N": serial.PARITY_NONE, "O": serial.PARITY_ODD, "E": serial.PARITY_EVEN}
            parity = parity_map.get(str(config.get("parity", "N")).upper(), serial.PARITY_NONE)

            bytesize_map = {5: serial.FIVEBITS, 6: serial.SIXBITS, 7: serial.SEVENBITS, 8: serial.EIGHTBITS}
            try:
                bytesize = bytesize_map.get(int(config.get("data_bits", 8)), serial.EIGHTBITS)
            except (ValueError, TypeError):
                bytesize = serial.EIGHTBITS

            try:
                baudrate = int(config.get("baud_rate", 9600))
            except (ValueError, TypeError):
                baudrate = 9600

            try:
                timeout = float(config.get("timeout", 1))
            except (ValueError, TypeError):
                timeout = 1

            self._ser = serial.Serial(
                port=port,
                baudrate=baudrate,
                bytesize=bytesize,
                parity=parity,
                stopbits=stop_bits,
                timeout=timeout,
                inter_byte_timeout=0.01,
            )

            if self._ser.is_open:
                self._is_connected = True
                self._running = True

                self._read_thread = threading.Thread(target=self._read_loop, daemon=True, name="SerialReadThread")
                self._read_thread.start()

                self._notify_connection(True)
                self._clear_debounce_cache()

                return True
            else:
                self._notify_error(f"串口 {port} 打开失败")
                return False

        except serial.SerialException as e:
            error_msg = str(e)
            if "PermissionError" in error_msg or "拒绝访问" in error_msg:
                self._notify_error(f"串口 {config.get('serial_port')} 被占用，请检查是否被其他程序占用")
            elif "FileNotFoundError" in error_msg or "系统找不到" in error_msg:
                self._notify_error(f"串口 {config.get('serial_port')} 不存在，请检查设备连接")
            else:
                self._notify_error(f"串口错误: {error_msg}")
            return False

        except ValueError as e:
            self._notify_error(f"串口参数错误: {str(e)}")
            return False

        except Exception as e:
            self._notify_error(f"连接失败: {str(e)}")
            return False

    def disconnect(self):
        with self._lock:
            self._internal_disconnect(notify_callback=True)

    def _internal_disconnect(self, notify_callback: bool = True):
        self._stop_reconnect.set()

        if self._reconnect_thread and self._reconnect_thread.is_alive():
            self._reconnect_thread.join(timeout=2)
            self._reconnect_thread = None

        self._running = False

        if self._read_thread and self._read_thread.is_alive():
            try:
                self._read_thread.join(timeout=2)
            except Exception:
                pass
            self._read_thread = None

        if self._ser:
            try:
                if self._ser.is_open:
                    self._ser.cancel_read()
                    self._ser.close()
            except Exception:
                pass
            finally:
                self._ser = None

        was_connected = self._is_connected
        self._is_connected = False

        if was_connected and notify_callback:
            self._notify_connection(False)

        self._clear_debounce_cache()

    def _start_reconnect(self):
        with self._lock:
            if self._max_reconnect_attempts <= 0:
                self._notify_error("自动重连已禁用，连接已断开")
                return

            if self._reconnect_thread and self._reconnect_thread.is_alive():
                return

            self._stop_reconnect.clear()
            self._reconnect_attempts = 0
            self._reconnect_thread = threading.Thread(
                target=self._reconnect_loop,
                daemon=True,
                name="SerialReconnectThread"
            )
            self._reconnect_thread.start()

    def _reconnect_loop(self):
        while not self._stop_reconnect.is_set():
            with self._lock:
                if self._reconnect_attempts >= self._max_reconnect_attempts:
                    self._notify_error(f"重连失败，已尝试 {self._max_reconnect_attempts} 次")
                    break

                self._reconnect_attempts += 1
                self._notify_reconnect(self._reconnect_attempts, self._max_reconnect_attempts)

            try:
                config_copy = self._current_config.copy()
                if self._internal_connect(config_copy):
                    self._notify_error("重连成功")
                    break
            except Exception:
                pass

            if self._stop_reconnect.wait(self._reconnect_interval_ms / 1000.0):
                break

    def _read_loop(self):
        buffer = bytearray()
        last_activity_time = time.time()

        while self._running:
            try:
                with self._lock:
                    if not self._is_connected or not self._ser or not self._ser.is_open:
                        break

                    if self._ser.in_waiting > 0:
                        data = self._ser.read(self._ser.in_waiting)
                        if data:
                            buffer.extend(data)
                            last_activity_time = time.time()

                            decoded_lines = self._process_buffer(buffer)
                            for line in decoded_lines:
                                line = line.strip()
                                if line:
                                    if self._should_process_data(line):
                                        self._notify_data(line)
                                    else:
                                        self._notify_error(f"防抖过滤: 忽略重复数据 '{line[:30]}...'")
                    else:
                        if time.time() - last_activity_time > 0.5:
                            if buffer:
                                decoded_lines = self._process_buffer(buffer, force=True)
                                for line in decoded_lines:
                                    line = line.strip()
                                    if line:
                                        if self._should_process_data(line):
                                            self._notify_data(line)
                                buffer.clear()

                        time.sleep(0.02)

            except serial.SerialException as e:
                error_str = str(e)
                if "read failed" in error_str.lower() or "device" in error_str.lower():
                    with self._lock:
                        self._is_connected = False
                    self._notify_connection(False)
                    self._notify_error(f"串口连接断开: {error_str}")
                    self._start_reconnect()
                    break
                else:
                    self._notify_error(f"串口读取异常: {error_str}")
                    time.sleep(0.1)

            except Exception as e:
                self._notify_error(f"读取循环异常: {str(e)}")
                time.sleep(0.1)

    def _process_buffer(self, buffer: bytearray, force: bool = False) -> List[str]:
        lines = []
        while True:
            newline_pos = -1
            for i, b in enumerate(buffer):
                if b in (b'\n'[0], b'\r'[0]):
                    newline_pos = i
                    break

            if newline_pos >= 0:
                line_bytes = bytes(buffer[:newline_pos])
                buffer = buffer[newline_pos + 1:]

                while buffer and buffer[0] in (b'\n'[0], b'\r'[0]):
                    buffer = buffer[1:]

                if line_bytes:
                    try:
                        line = line_bytes.decode('utf-8')
                    except UnicodeDecodeError:
                        try:
                            line = line_bytes.decode('gbk')
                        except UnicodeDecodeError:
                            try:
                                line = line_bytes.decode('latin-1')
                            except UnicodeDecodeError:
                                line = line_bytes.hex()

                    lines.append(line)
            else:
                if force and buffer:
                    try:
                        line = bytes(buffer).decode('utf-8')
                    except UnicodeDecodeError:
                        try:
                            line = bytes(buffer).decode('gbk')
                        except UnicodeDecodeError:
                            line = bytes(buffer).decode('latin-1')
                    lines.append(line)
                    buffer.clear()
                break

        return lines

    def _notify_data(self, data: str):
        if self._data_callback:
            try:
                self._data_callback(data)
            except Exception as e:
                print(f"数据回调异常: {e}")

    def _notify_error(self, error: str):
        if self._error_callback:
            try:
                self._error_callback(error)
            except Exception as e:
                print(f"错误回调异常: {e}")

    def _notify_connection(self, connected: bool):
        if self._connection_callback:
            try:
                self._connection_callback(connected)
            except Exception as e:
                print(f"连接回调异常: {e}")

    def _notify_reconnect(self, attempt: int, max_attempts: int):
        if self._reconnect_callback:
            try:
                self._reconnect_callback(attempt, max_attempts)
            except Exception as e:
                print(f"重连回调异常: {e}")

    @property
    def is_connected(self) -> bool:
        with self._lock:
            return self._is_connected

    @property
    def reconnect_attempts(self) -> int:
        with self._lock:
            return self._reconnect_attempts

    def set_data_callback(self, callback: Callable[[str], None]):
        self._data_callback = callback

    def set_error_callback(self, callback: Callable[[str], None]):
        self._error_callback = callback

    def set_connection_callback(self, callback: Callable[[bool], None]):
        self._connection_callback = callback

    def set_reconnect_callback(self, callback: Callable[[int, int], None]):
        self._reconnect_callback = callback
