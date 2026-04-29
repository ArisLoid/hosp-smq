import re
import webbrowser
from typing import Tuple
from datetime import datetime


URL_PATTERN = re.compile(
    r'^(https?|ftp|file)://'
    r'(?:(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+(?:[A-Z]{2,6}\.?|[A-Z0-9-]{2,}\.?)|'
    r'localhost|'
    r'\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}|'
    r'\[?[A-F0-9]*:[A-F0-9:]+\]?)'
    r'(?::\d+)?'
    r'(?:/?|[/?]\S+)$',
    re.IGNORECASE
)


def is_valid_url(text: str) -> bool:
    text = text.strip()
    if not text:
        return False
    
    if URL_PATTERN.match(text):
        return True
    
    if text.startswith("www."):
        return True
    
    domain_pattern = re.compile(
        r'^(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+(?:[A-Z]{2,})$',
        re.IGNORECASE
    )
    if domain_pattern.match(text) and "." in text:
        return True
    
    return False


def format_url(text: str) -> str:
    text = text.strip()
    
    if text.startswith("http://") or text.startswith("https://"):
        return text
    
    if text.startswith("www."):
        return "https://" + text
    
    if "." in text and not text.startswith("http"):
        return "https://" + text
    
    return text


def open_url(url: str) -> Tuple[bool, str]:
    try:
        formatted_url = format_url(url)
        webbrowser.open(formatted_url, new=2)
        return True, formatted_url
    except Exception as e:
        return False, str(e)


def get_search_url(query: str, engine: str = "baidu") -> str:
    query = query.strip()
    
    engines = {
        "baidu": "https://www.baidu.com/s?wd={}",
        "google": "https://www.google.com/search?q={}",
        "bing": "https://www.bing.com/search?q={}",
        "360": "https://www.so.com/s?q={}",
        "sogou": "https://www.sogou.com/web?query={}",
    }
    
    from urllib.parse import quote
    encoded_query = quote(query)
    
    template = engines.get(engine.lower(), engines["baidu"])
    return template.format(encoded_query)


def open_search(query: str, engine: str = "baidu") -> Tuple[bool, str]:
    try:
        search_url = get_search_url(query, engine)
        webbrowser.open(search_url, new=2)
        return True, search_url
    except Exception as e:
        return False, str(e)


def process_scan_data(text: str, auto_open_browser: bool = True, search_engine: str = "baidu") -> dict:
    result = {
        "raw_text": text,
        "is_url": False,
        "action": None,
        "success": False,
        "message": "",
        "url": "",
        "timestamp": datetime.now().isoformat(),
    }
    
    text = text.strip()
    if not text:
        result["message"] = "空内容"
        return result
    
    if is_valid_url(text):
        result["is_url"] = True
        result["action"] = "open_url"
        
        if auto_open_browser:
            success, url_or_error = open_url(text)
            result["success"] = success
            if success:
                result["url"] = url_or_error
                result["message"] = "已在浏览器中打开链接"
            else:
                result["message"] = f"打开链接失败: {url_or_error}"
        else:
            result["url"] = format_url(text)
            result["message"] = "检测到URL（自动打开已禁用）"
    else:
        result["is_url"] = False
        result["action"] = "search"
        
        if auto_open_browser:
            success, url_or_error = open_search(text, search_engine)
            result["success"] = success
            if success:
                result["url"] = url_or_error
                result["message"] = "已在浏览器中搜索"
            else:
                result["message"] = f"搜索失败: {url_or_error}"
        else:
            result["url"] = get_search_url(text, search_engine)
            result["message"] = "检测到非URL内容（自动打开已禁用）"
    
    return result
