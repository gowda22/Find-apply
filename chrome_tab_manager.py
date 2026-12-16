#!/usr/bin/env python3
import subprocess
import os
import time
import json
import shutil
import sys
import urllib.parse
import urllib.request
from pathlib import Path

IS_WINDOWS = os.name == 'nt'
IS_MAC = sys.platform == 'darwin'
USE_CDP = not IS_MAC
CDP_PORT = int(os.environ.get('JOB_APPLY_CDP_PORT', '9222'))
CDP_BASE = f'http://127.0.0.1:{CDP_PORT}'
WINDOW_ID_FILE = (os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')),
                                'FindApply', 'chrome_job_window_id.txt') if IS_WINDOWS else
                  (str(Path.home() / '.findapply' / 'chrome_job_window_id.txt') if USE_CDP else
                   '/tmp/chrome_job_window_id.txt'))

INITIAL_URLS = [
    "https://www.linkedin.com/jobs/",       # Tab 1: LinkedIn
    "about:blank",                           # Tab 2: Varoza / Spare
    "https://wellfound.com/jobs",           # Tab 3: Wellfound
    "about:blank",                           # Tab 4: Ashby
    "https://unstop.com/jobs",              # Tab 5: Unstop
    "about:blank",                           # Tab 6: Greenhouse
    "about:blank",                           # Tab 7: Spare
    "https://www.naukri.com/",               # Tab 8: Naukri
    "https://www.foundit.in/",              # Tab 9: Foundit
    "about:blank"                            # Tab 10: Spare
]

def _osa_str(s):
    """Quote a Python string as an AppleScript string literal."""
    return '"' + str(s).replace('\\', '\\\\').replace('"', '\\"') + '"'


def _chrome_pid():
    try:
        out = subprocess.run(['pgrep', '-x', 'Google Chrome'], capture_output=True, text=True, timeout=5).stdout.split()
        return out[0] if out else ""
    except Exception:
        return ""


def _cdp_targets():
    """Return page targets from the local, loopback-only Chrome DevTools endpoint."""
    try:
        with urllib.request.urlopen(f'{CDP_BASE}/json/list', timeout=2) as response:
            targets = json.loads(response.read().decode('utf-8'))
        return [t for t in targets if t.get('type') == 'page' and t.get('webSocketDebuggerUrl')]
    except Exception:
        return []


def _find_chrome():
    candidates = [
        shutil.which('chrome'), shutil.which('chrome.exe'),
        os.path.join(os.environ.get('PROGRAMFILES', ''), 'Google', 'Chrome', 'Application', 'chrome.exe'),
        os.path.join(os.environ.get('PROGRAMFILES(X86)', ''), 'Google', 'Chrome', 'Application', 'chrome.exe'),
        os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Google', 'Chrome', 'Application', 'chrome.exe'),
    ]
    return next((p for p in candidates if p and os.path.isfile(p)), None)


def _cdp_request(path, method='GET'):
    req = urllib.request.Request(f'{CDP_BASE}{path}', method=method)
    with urllib.request.urlopen(req, timeout=8) as response:
        raw = response.read().decode('utf-8', errors='replace')
    try:
        return json.loads(raw)
    except Exception:
        return raw


def _cdp_eval(target, expression, timeout=30):
    try:
        import websocket
    except ImportError as exc:
        raise RuntimeError('Missing websocket-client dependency; run pip install -r requirements.txt') from exc
    ws = websocket.create_connection(target['webSocketDebuggerUrl'], timeout=timeout,
                                     suppress_origin=True, http_proxy_host=None)
    try:
        ws.send(json.dumps({
            'id': 1, 'method': 'Runtime.evaluate',
            'params': {'expression': expression, 'awaitPromise': True, 'returnByValue': True,
                       'userGesture': True}
        }))
        deadline = time.time() + timeout
        while time.time() < deadline:
            packet = json.loads(ws.recv())
            if packet.get('id') == 1:
                result = packet.get('result', {}).get('result', {})
                if result.get('subtype') == 'error':
                    raise RuntimeError(result.get('description', 'JavaScript execution failed'))
                return result.get('value', '')
        raise TimeoutError('Timed out waiting for Chrome DevTools response')
    finally:
        ws.close()


def _ensure_cdp_browser():
    """Start an isolated Chrome profile with DevTools bound to loopback on Windows/Linux."""
    targets = _cdp_targets()
    if targets:
        try:
            import psutil
            profile_root = (Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'FindApply' / 'ChromeProfile'
                            if IS_WINDOWS else Path.home() / '.findapply' / 'ChromeProfile')
            expected_profile = str(profile_root).replace('/', '\\').lower() if IS_WINDOWS else str(profile_root)
            for proc in psutil.process_iter(['cmdline']):
                cmd = ' '.join(proc.info.get('cmdline') or [])
                normalized = cmd.replace('/', '\\').lower() if IS_WINDOWS else cmd
                if f'--remote-debugging-port={CDP_PORT}' in normalized and f'--user-data-dir={expected_profile}' in normalized:
                    return True
        except Exception:
            pass
        print(f'[ChromeManager] Port {CDP_PORT} is serving a different Chrome profile; refusing to control it. Set JOB_APPLY_CDP_PORT to a free port.')
        return False
    chrome = _find_chrome()
    if not chrome:
        print('[ChromeManager] Chrome executable was not found.')
        return False
    profile_root = (Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'FindApply' / 'ChromeProfile'
                    if IS_WINDOWS else Path.home() / '.findapply' / 'ChromeProfile')
    profile_root.mkdir(parents=True, exist_ok=True)
    command = [chrome, f'--remote-debugging-address=127.0.0.1',
               f'--remote-debugging-port={CDP_PORT}', f'--user-data-dir={profile_root}',
               '--no-first-run', '--new-window', INITIAL_URLS[0]]
    flags = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0) if IS_WINDOWS else 0
    try:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=flags)
    except Exception as exc:
        print(f'[ChromeManager] Could not start Chrome: {exc}')
        return False
    deadline = time.time() + 20
    while time.time() < deadline:
        if _cdp_targets():
            return True
        time.sleep(0.5)
    print('[ChromeManager] Chrome did not expose its local DevTools endpoint.')
    return False


def _cdp_tabs():
    if not _ensure_cdp_browser():
        return []
    targets = _cdp_targets()
    if len(targets) > len(INITIAL_URLS):
        # The dedicated profile is reserved for job automation; keep its first ten tabs stable.
        targets = targets[:len(INITIAL_URLS)]
    while len(targets) < len(INITIAL_URLS):
        index = len(targets)
        url = INITIAL_URLS[index]
        try:
            target = _cdp_request('/json/new?' + urllib.parse.quote(url, safe=':/?=&%'), method='PUT')
            if isinstance(target, dict) and target.get('type') == 'page':
                targets.append(target)
            else:
                break
        except Exception as exc:
            print(f'[ChromeManager] Could not create automation tab {index + 1}: {exc}')
            break
    return targets


def check_window(wid):
    """'VALID', 'TOO_FEW_TABS', 'NOT_FOUND', or 'UNKNOWN' (osascript slow/failed: don't recreate)."""
    if USE_CDP:
        targets = _cdp_targets()
        if not targets:
            return 'NOT_FOUND'
        return 'VALID' if len(targets) >= len(INITIAL_URLS) else 'TOO_FEW_TABS'
    if not wid:
        return "NOT_FOUND"
    ascript = f'''
    tell application "Google Chrome"
        try
            set w to window id {wid}
            set c to count of tabs of w
            if c >= 10 then
                return "VALID"
            else
                return "TOO_FEW_TABS"
            end if
        on error
            return "NOT_FOUND"
        end try
    end tell
    '''
    try:
        res = subprocess.run(['osascript', '-e', ascript], capture_output=True, text=True, timeout=10)
        out = res.stdout.strip()
        return out if out in ("VALID", "TOO_FEW_TABS", "NOT_FOUND") else "UNKNOWN"
    except Exception:
        return "UNKNOWN"


def _top_up_tabs(wid):
    ascript = f'''
    tell application "Google Chrome"
        repeat while (count of tabs of window id {wid}) < 10
            make new tab at end of tabs of window id {wid} with properties {{URL:"about:blank"}}
        end repeat
    end tell
    '''
    subprocess.run(['osascript', '-e', ascript], capture_output=True, text=True, timeout=15)


def create_job_window():
    if USE_CDP:
        targets = _cdp_tabs()
        if len(targets) < len(INITIAL_URLS):
            return None
        os.makedirs(os.path.dirname(WINDOW_ID_FILE), exist_ok=True)
        with open(WINDOW_ID_FILE, 'w', encoding='utf-8') as f:
            f.write('CDP')
        print(f'[ChromeManager] Connected to isolated Chrome automation profile ({len(targets)} tabs).')
        return 'CDP'
    urls_str = "{" + ", ".join(_osa_str(u) for u in INITIAL_URLS) + "}"
    ascript = f'''
    tell application "Google Chrome"
        set jobWin to make new window
        set wid to id of jobWin
        set URL of tab 1 of window id wid to item 1 of {urls_str}
        repeat with i from 2 to 10
            set targetUrl to item i of {urls_str}
            make new tab at end of tabs of window id wid with properties {{URL:targetUrl}}
        end repeat
        return wid
    end tell
    '''
    try:
        res = subprocess.run(['osascript', '-e', ascript], capture_output=True, text=True, timeout=15)
        wid = int(res.stdout.strip())
        with open(WINDOW_ID_FILE, 'w') as f:
            f.write(f"{wid} {_chrome_pid()}")
        print(f"[ChromeManager] Created dedicated Job Automation Window ID: {wid}")
        time.sleep(2)
        return wid
    except Exception as e:
        print(f"[ChromeManager] Error creating job window: {e}")
        return None


_WID = None  # cached for this process: avoids an extra osascript round-trip on every call


def get_job_window_id():
    global _WID
    if USE_CDP:
        targets = _cdp_tabs()
        if len(targets) >= len(INITIAL_URLS):
            _WID = 'CDP'
            return _WID
        return None
    if _WID:
        return _WID
    wid, saved_pid = None, ""
    try:
        with open(WINDOW_ID_FILE, 'r') as f:
            parts = f.read().split()
        if parts and parts[0].isdigit():
            wid = int(parts[0])
            saved_pid = parts[1] if len(parts) > 1 else ""
    except Exception:
        pass

    # Window ids restart when Chrome restarts, so an old id could point at one of your own windows.
    if wid and saved_pid and saved_pid != _chrome_pid():
        wid = None
    state = check_window(wid) if wid else "NOT_FOUND"
    if state == "TOO_FEW_TABS":
        _top_up_tabs(wid)
        state = "VALID"
    if state in ("VALID", "UNKNOWN"):
        _WID = wid
        return wid
    _WID = create_job_window()
    return _WID


def run_tab_js(tab_idx, js_code, timeout=30):
    if USE_CDP:
        targets = _cdp_tabs()
        if tab_idx < 1 or tab_idx > len(targets):
            return ''
        try:
            value = _cdp_eval(targets[tab_idx - 1], js_code, timeout=timeout)
            if isinstance(value, (dict, list)):
                return json.dumps(value, ensure_ascii=False)
            return str(value) if value is not None else ''
        except Exception as exc:
            print(f'[ChromeManager] Tab {tab_idx} CDP error: {exc}')
            return ''
    wid = get_job_window_id()
    if not wid:
        return ""
    
    tmp_path = f'/tmp/chrome_tab_{tab_idx}_exec_{os.getpid()}_{time.time_ns()}.js'
    try:
        with open(tmp_path, 'w', encoding='utf-8') as f:
            f.write(js_code)
    except Exception as e:
        print(f"[ChromeManager] Failed writing JS: {e}")
        return ""

    ascript = f'''
    set jsCode to (read POSIX file "{tmp_path}" as «class utf8»)
    tell application "Google Chrome"
        tell tab {tab_idx} of window id {wid}
            set r to execute javascript jsCode
            return r
        end tell
    end tell
    '''
    try:
        res = subprocess.run(['osascript', '-e', ascript], capture_output=True, text=True, timeout=timeout)
        return res.stdout.strip()
    except subprocess.TimeoutExpired:
        print(f"[ChromeManager] Tab {tab_idx} JS execution timed out ({timeout}s)")
        return ""
    except Exception as e:
        print(f"[ChromeManager] Tab {tab_idx} JS error: {e}")
        return ""
    finally:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass

def set_tab_url(tab_idx, url, timeout=15):
    if USE_CDP:
        targets = _cdp_tabs()
        if tab_idx < 1 or tab_idx > len(targets):
            return False
        try:
            import websocket
            ws = websocket.create_connection(targets[tab_idx - 1]['webSocketDebuggerUrl'], timeout=timeout,
                                             suppress_origin=True, http_proxy_host=None)
            try:
                ws.send(json.dumps({'id': 1, 'method': 'Page.navigate', 'params': {'url': url}}))
                while True:
                    packet = json.loads(ws.recv())
                    if packet.get('id') == 1:
                        return 'errorText' not in packet.get('result', {})
            finally:
                ws.close()
        except Exception as exc:
            print(f'[ChromeManager] Failed setting tab {tab_idx} URL: {exc}')
            return False
    wid = get_job_window_id()
    if not wid:
        return False
    ascript = f'''
    tell application "Google Chrome"
        tell tab {tab_idx} of window id {wid}
            set URL to {_osa_str(url)}
        end tell
    end tell
    '''
    try:
        res = subprocess.run(['osascript', '-e', ascript], capture_output=True, text=True, timeout=timeout)
        return res.returncode == 0
    except Exception as e:
        print(f"[ChromeManager] Failed setting tab {tab_idx} URL: {e}")
        return False

def get_tab_info(tab_idx):
    if USE_CDP:
        targets = _cdp_tabs()
        if tab_idx < 1 or tab_idx > len(targets):
            return ('', '')
        try:
            value = _cdp_eval(targets[tab_idx - 1], 'JSON.stringify([document.title, location.href])')
            title, url = json.loads(value or '[]')
            return (str(title), str(url))
        except Exception:
            return ('', '')
    wid = get_job_window_id()
    if not wid:
        return ("", "")
    ascript = f'''
    tell application "Google Chrome"
        tell tab {tab_idx} of window id {wid}
            return (URL as text) & linefeed & (title as text)
        end tell
    end tell
    '''
    try:
        res = subprocess.run(['osascript', '-e', ascript], capture_output=True, text=True, timeout=5)
        url, _, title = res.stdout.rstrip("\n").partition("\n")
        return (title.strip(), url.strip())
    except Exception:
        return ("", "")

if __name__ == '__main__':
    wid = get_job_window_id()
    print(f"Verified Job Window ID: {wid}")
    for i in range(1, 11):
        t, u = get_tab_info(i)
        print(f"Tab {i}: {t[:40]} ({u[:50]})")
