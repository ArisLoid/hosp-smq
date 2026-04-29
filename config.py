import json
import os

DEFAULT_CONFIG = {
    "serial_port": "",
    "baud_rate": 9600,
    "data_bits": 8,
    "stop_bits": 1,
    "parity": "N",
    "timeout": 1,
    "auto_open_browser": True,
    "search_engine": "baidu",
    "history_file": "scan_history.json",
    "max_history": 100,
    "debounce_ms": 500,
    "reconnect_interval_ms": 3000,
    "max_reconnect_attempts": 5,
    "auto_reconnect": True,
}

CONFIG_FILE = "config.json"


def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                config = json.load(f)
            return {**DEFAULT_CONFIG, **config}
        except Exception:
            pass
    return DEFAULT_CONFIG.copy()


def save_config(config):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


def load_history(config):
    history_file = config.get("history_file", "scan_history.json")
    if os.path.exists(history_file):
        try:
            with open(history_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []


def save_history(config, history):
    history_file = config.get("history_file", "scan_history.json")
    max_history = config.get("max_history", 100)
    history = history[-max_history:]
    try:
        with open(history_file, "w", encoding="utf-8") as f:
            json.dump(history, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False
