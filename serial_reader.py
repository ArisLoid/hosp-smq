import serial
import serial.tools.list_ports
import threading
import time
from typing import Callable, List, Optional, Dict, Any


class SerialReader:
    def __init__(self):
        self.ser: Optional[serial.Serial] = None
        self.is_connected = False
        self.read_thread: Optional[threading.Thread] = None
        self.running = False
        self.data_callback: Optional[Callable[[str], None]] = None
        self.error_callback: Optional[Callable[[str], None]] = None
        self.connection_callback: Optional[Callable[[bool], None]] = None

    @staticmethod
    def get_available_ports() -> List[Dict[str, Any]]:
        ports = []
        for port in serial.tools.list_ports.comports():
            ports.append({
                "device": port.device,
                "name": port.name,
                "description": port.description,
                "hwid": port.hwid,
            })
        return ports

    def connect(self, config: Dict[str, Any]) -> bool:
        try:
            if self.is_connected:
                self.disconnect()

            port = config.get("serial_port")
            if not port:
                if self.error_callback:
                    self.error_callback("未选择串口")
                return False

            self.ser = serial.Serial(
                port=port,
                baudrate=config.get("baud_rate", 9600),
                bytesize=config.get("data_bits", 8),
                parity=config.get("parity", "N"),
                stopbits=config.get("stop_bits", 1),
                timeout=config.get("timeout", 1),
            )

            self.is_connected = self.ser.is_open
            self.running = True

            if self.is_connected:
                self.read_thread = threading.Thread(target=self._read_loop, daemon=True)
                self.read_thread.start()

                if self.connection_callback:
                    self.connection_callback(True)
                return True
            else:
                if self.error_callback:
                    self.error_callback("无法打开串口")
                return False

        except serial.SerialException as e:
            if self.error_callback:
                self.error_callback(f"串口错误: {str(e)}")
            return False
        except Exception as e:
            if self.error_callback:
                self.error_callback(f"连接失败: {str(e)}")
            return False

    def disconnect(self):
        self.running = False
        if self.read_thread:
            self.read_thread.join(timeout=2)
            self.read_thread = None

        if self.ser:
            try:
                if self.ser.is_open:
                    self.ser.close()
            except Exception:
                pass
            self.ser = None

        self.is_connected = False
        if self.connection_callback:
            self.connection_callback(False)

    def _read_loop(self):
        buffer = ""
        while self.running and self.ser and self.ser.is_open:
            try:
                if self.ser.in_waiting > 0:
                    data = self.ser.read(self.ser.in_waiting)
                    if data:
                        try:
                            text = data.decode("utf-8")
                        except UnicodeDecodeError:
                            try:
                                text = data.decode("gbk")
                            except UnicodeDecodeError:
                                text = data.decode("latin-1")

                        buffer += text

                        lines = buffer.split("\n")
                        if len(lines) > 1:
                            for line in lines[:-1]:
                                line = line.strip()
                                if line:
                                    if self.data_callback:
                                        self.data_callback(line)
                            buffer = lines[-1]

                            if buffer.endswith("\r"):
                                buffer = buffer.strip()
                                if buffer:
                                    if self.data_callback:
                                        self.data_callback(buffer)
                                    buffer = ""
                else:
                    time.sleep(0.05)
            except serial.SerialException:
                self.running = False
                break
            except Exception:
                time.sleep(0.1)

        self.is_connected = False
        if self.connection_callback:
            self.connection_callback(False)

    def set_data_callback(self, callback: Callable[[str], None]):
        self.data_callback = callback

    def set_error_callback(self, callback: Callable[[str], None]):
        self.error_callback = callback

    def set_connection_callback(self, callback: Callable[[bool], None]):
        self.connection_callback = callback
