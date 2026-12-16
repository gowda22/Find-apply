#!/usr/bin/env python3
"""Cross-platform Chrome tab manager (Windows/Linux via CDP, macOS via AppleScript)."""
import json
import os
import shutil
import subprocess
import sys
import time

import config

IS_WINDOWS = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"
USE_CDP = IS_WINDOWS or os.environ.get("JOB_APPLY_CDP") == "1" or not IS_MAC

CDP_PORT = int(os.environ.get("JOB_APPLY_CDP_PORT", "9229"))
CHROME_PROFILE_DIR = os.path.join(config.BASE_DIR, ".chrome_profile")
CDP_TABS_FILE = config.tmp_path("chrome_cdp_tabs.json")
WINDOW_ID_FILE = config.tmp_path("chrome_job_window_id.txt")


def _active_cdp_base():
    port = CDP_PORT
    dap = os.path.join(CHROME_PROFILE_DIR, "DevToolsActivePort")
    if os.path.isfile(dap):
        try:
            with open(dap, "r", encoding="utf-8") as f:
                first = f.readline().strip()
            if first.isdigit():
                port = int(first)
        except Exception:
            pass
    return f"http://127.0.0.1:{port}", port

INITIAL_URLS = [
    "https://www.linkedin.com/jobs/",       # Tab 1: LinkedIn
    "https://cutshort.io/",                  # Tab 2: Cutshort
    "https://wellfound.com/jobs",            # Tab 3: Wellfound
    "about:blank",                           # Tab 4: Ashby (direct ATS)
    "https://unstop.com/jobs",               # Tab 5: Unstop
    "about:blank",                           # Tab 6: Greenhouse (direct ATS)
    "https://in.indeed.com/",                # Tab 7: Indeed India
    "https://www.naukri.com/",               # Tab 8: Naukri (shared w/ Lever & Workable)
    "https://www.foundit.in/",               # Tab 9: Foundit
    "https://internshala.com/",              # Tab 10: Internshala
]


# ---------------------------------------------------------------------------
# Cross-platform Chrome DevTools Protocol (CDP) backend (Windows / Linux)
# ---------------------------------------------------------------------------

def find_chrome_binary():
    """Return path to Google Chrome executable, or None if not found."""
    env_bin = os.environ.get("JOB_APPLY_CHROME_BIN")
    if env_bin and os.path.isfile(env_bin):
        return env_bin
    for name in ("chrome", "chrome.exe", "google-chrome", "chromium"):
        found = shutil.which(name)
        if found:
            return found
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome",
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def _cdp_get_pages(timeout=3):
    import requests
    base, _ = _active_cdp_base()
    r = requests.get(f"{base}/json/list", timeout=timeout)
    r.raise_for_status()
    return [t for t in r.json() if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]


def _cdp_new_tab(url="about:blank", timeout=5):
    import requests
    base, _ = _active_cdp_base()
    endpoint = f"{base}/json/new?{url}"
    nt = None
    try:
        r = requests.put(endpoint, timeout=timeout)
        if r.status_code == 200:
            nt = r.json()
    except Exception:
        pass
    if nt is None:
        r = requests.get(endpoint, timeout=timeout)
        r.raise_for_status()
        nt = r.json()
    if url and url != "about:blank" and nt.get("url", "about:blank") in ("about:blank", "chrome://newtab/"):
        try:
            _cdp_navigate_target(nt, url, timeout=timeout)
        except Exception:
            pass
    return nt


def _cdp_is_alive():
    for _ in range(2):
        try:
            _cdp_get_pages(timeout=5)
            return True
        except Exception:
            time.sleep(0.5)
    return False


def _launch_cdp_chrome():
    chrome_bin = find_chrome_binary()
    if not chrome_bin:
        raise RuntimeError("Google Chrome executable not found. Install Chrome or set JOB_APPLY_CHROME_BIN.")
    os.makedirs(CHROME_PROFILE_DIR, exist_ok=True)
    # Only clean up if the profile has an orphaned/unresponsive Chrome process
    try:
        import psutil
        norm_prof = os.path.normcase(os.path.abspath(CHROME_PROFILE_DIR))
        for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
            if 'chrome' in (proc.info['name'] or '').lower():
                cmd_str = os.path.normcase(" ".join(proc.info['cmdline'] or []))
                if norm_prof in cmd_str:
                    proc.kill()
        time.sleep(1.0)
    except Exception:
        pass
    for stale in ("DevToolsActivePort", "lockfile", "SingletonLock"):
        sp = os.path.join(CHROME_PROFILE_DIR, stale)
        if os.path.exists(sp):
            try:
                os.remove(sp)
            except Exception:
                pass
    # Launch with about:blank so CDP comes up instantaneously; _ensure_cdp_tabs navigates INITIAL_URLS.
    cmd = [
        chrome_bin,
        f"--remote-debugging-port={CDP_PORT}",
        "--remote-debugging-address=127.0.0.1",
        "--remote-allow-origins=*",
        f"--user-data-dir={CHROME_PROFILE_DIR}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-session-crashed-bubble",
        "--hide-crash-restore-bubble",
        "--new-window",
        "about:blank",
    ]
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if IS_WINDOWS:
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(cmd, **kwargs)
    deadline = time.time() + 20
    while time.time() < deadline:
        try:
            pages = _cdp_get_pages(timeout=2)
            if pages:
                time.sleep(1.5)
                return _cdp_get_pages(timeout=3)
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError(f"Timed out waiting for Chrome CDP on port {CDP_PORT}")


_TAB_DOMAINS = [
    "linkedin.com",
    "cutshort.io",
    "wellfound.com",
    "ashbyhq.com",
    "unstop.com",
    "greenhouse.io",
    "indeed.com",
    "naukri.com",
    "foundit.in",
    "internshala.com",
]


def _ensure_cdp_tabs():
    if not _cdp_is_alive():
        _launch_cdp_chrome()

    pages = _cdp_get_pages(timeout=5)
    by_id = {p["id"]: p for p in pages}
    saved = config.load_json(CDP_TABS_FILE, [])
    if isinstance(saved, list) and saved:
        valid = [tid for tid in saved if tid in by_id]
    else:
        valid = []

    if not valid:
        # Match existing pages to INITIAL_URLS by domain first so restored tabs don't scramble slots
        slots = [None] * len(INITIAL_URLS)
        used = set()
        for idx, dom in enumerate(_TAB_DOMAINS):
            for p in pages:
                pid = p["id"]
                if pid in used:
                    continue
                if dom in (p.get("url") or "").lower():
                    slots[idx] = pid
                    used.add(pid)
                    break
        unused_blanks = [p["id"] for p in pages if p["id"] not in used and (p.get("url") or "") in ("", "about:blank", "chrome://newtab/")]
        unused_other = [p["id"] for p in pages if p["id"] not in used and p["id"] not in set(unused_blanks)]
        unused_pool = unused_blanks + unused_other
        for idx in range(len(INITIAL_URLS)):
            if slots[idx] is not None:
                continue
            target_url = INITIAL_URLS[idx]
            if unused_pool:
                pid = unused_pool.pop(0)
                slots[idx] = pid
                p = by_id[pid]
                cur_u = (p.get("url") or "").lower()
                if target_url != "about:blank" and _TAB_DOMAINS[idx] not in cur_u:
                    try:
                        _cdp_navigate_target(p, target_url, timeout=10)
                    except Exception:
                        pass
            else:
                nt = _cdp_new_tab(target_url)
                if nt.get("id"):
                    slots[idx] = nt["id"]
                time.sleep(0.15)
        valid = [tid for tid in slots if tid]

    while len(valid) < len(INITIAL_URLS):
        target_url = INITIAL_URLS[len(valid)]
        nt = _cdp_new_tab(target_url)
        if nt.get("id"):
            valid.append(nt["id"])
        time.sleep(0.15)

    valid = valid[:len(INITIAL_URLS)]
    if valid != saved:
        config.write_json_atomic(CDP_TABS_FILE, valid)
    return valid


def _cdp_target_for_tab(tab_idx):
    tabs = _ensure_cdp_tabs()
    idx = int(tab_idx) - 1
    if idx < 0 or idx >= len(tabs):
        return None
    tid = tabs[idx]
    for p in _cdp_get_pages(timeout=5):
        if p["id"] == tid:
            return p
    # Tab might have been closed manually; recreate it
    nt = _cdp_new_tab(INITIAL_URLS[idx])
    tabs[idx] = nt["id"]
    config.write_json_atomic(CDP_TABS_FILE, tabs)
    return nt


def _cdp_send(ws_url, method, params=None, timeout=30):
    import websocket
    ws = websocket.create_connection(ws_url, timeout=timeout)
    try:
        ws.send(json.dumps({"id": 1, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            ws.settimeout(max(0.5, deadline - time.time()))
            raw = ws.recv()
            msg = json.loads(raw)
            if msg.get("id") == 1:
                if "error" in msg:
                    raise RuntimeError(msg["error"].get("message", str(msg["error"])))
                return msg.get("result", {})
    finally:
        ws.close()
    raise TimeoutError(f"CDP timeout on {method}")


def _cdp_navigate_target(target, url, timeout=15):
    ws_url = target.get("webSocketDebuggerUrl")
    if not ws_url:
        return False
    _cdp_send(ws_url, "Page.navigate", {"url": url}, timeout=timeout)
    return True


def _cdp_run_js(tab_idx, js_code, timeout=30):
    target = _cdp_target_for_tab(tab_idx)
    if not target:
        return ""
    ws_url = target.get("webSocketDebuggerUrl")
    if not ws_url:
        return ""
    res = _cdp_send(
        ws_url,
        "Runtime.evaluate",
        {
            "expression": js_code,
            "returnByValue": True,
            "awaitPromise": True,
            "userGesture": True,
        },
        timeout=timeout,
    )
    if "exceptionDetails" in res:
        exc = res["exceptionDetails"]
        txt = exc.get("text") or (exc.get("exception") or {}).get("description") or "JS error"
        print(f"[ChromeManager] Tab {tab_idx} JS exception: {str(txt)[:160]}")
        return ""
    obj = res.get("result") or {}
    if obj.get("type") == "undefined" or "value" not in obj or obj.get("value") is None:
        return ""
    val = obj["value"]
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, str):
        return val
    if isinstance(val, (int, float)):
        return str(val)
    return json.dumps(val)


# ---------------------------------------------------------------------------
# macOS AppleScript backend (legacy compatibility)
# ---------------------------------------------------------------------------

def _osa_str(s):
    """Quote a Python string as an AppleScript string literal."""
    return '"' + str(s).replace('\\', '\\\\').replace('"', '\\"') + '"'


def _chrome_pid():
    try:
        out = subprocess.run(['pgrep', '-x', 'Google Chrome'], capture_output=True, text=True, timeout=5).stdout.split()
        return out[0] if out else ""
    except Exception:
        return ""


def check_window(wid):
    """'VALID', 'TOO_FEW_TABS', 'NOT_FOUND', or 'UNKNOWN'."""
    if USE_CDP:
        try:
            tabs = _ensure_cdp_tabs()
            return "VALID" if len(tabs) >= 10 else "TOO_FEW_TABS"
        except Exception:
            return "NOT_FOUND"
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
        tabs = _ensure_cdp_tabs()
        _, active_port = _active_cdp_base()
        print(f"[ChromeManager] Connected to Chrome CDP on port {active_port} ({len(tabs)} tabs)")
        return f"cdp:{active_port}"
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
        with open(WINDOW_ID_FILE, 'w', encoding='utf-8') as f:
            f.write(f"{wid} {_chrome_pid()}")
        print(f"[ChromeManager] Created dedicated Job Automation Window ID: {wid}")
        time.sleep(2)
        return wid
    except Exception as e:
        print(f"[ChromeManager] Error creating job window: {e}")
        return None


_WID = None


def get_job_window_id():
    global _WID
    if USE_CDP:
        try:
            tabs = _ensure_cdp_tabs()
            _, active_port = _active_cdp_base()
            _WID = f"cdp:{active_port}" if len(tabs) >= 10 else None
            return _WID
        except Exception as e:
            print(f"[ChromeManager] CDP error: {e}")
            return None

    if _WID:
        return _WID
    wid, saved_pid = None, ""
    try:
        with open(WINDOW_ID_FILE, 'r', encoding='utf-8') as f:
            parts = f.read().split()
        if parts and parts[0].isdigit():
            wid = int(parts[0])
            saved_pid = parts[1] if len(parts) > 1 else ""
    except Exception:
        pass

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
        try:
            return _cdp_run_js(tab_idx, js_code, timeout=timeout)
        except Exception as e:
            print(f"[ChromeManager] Tab {tab_idx} CDP JS error: {e}")
            return ""

    wid = get_job_window_id()
    if not wid:
        return ""

    tmp_path = config.tmp_path(f'chrome_tab_{tab_idx}_exec_{os.getpid()}_{time.time_ns()}.js')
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
        try:
            target = _cdp_target_for_tab(tab_idx)
            return bool(target and _cdp_navigate_target(target, url, timeout=timeout))
        except Exception as e:
            print(f"[ChromeManager] Failed setting tab {tab_idx} URL via CDP: {e}")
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
        try:
            target = _cdp_target_for_tab(tab_idx)
            if not target:
                return ("", "")
            return ((target.get("title") or "").strip(), (target.get("url") or "").strip())
        except Exception:
            return ("", "")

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
    import argparse
    parser = argparse.ArgumentParser(description="Find-apply Chrome tab manager")
    parser.add_argument("--daemon", action="store_true", help="Keep Chrome CDP process alive in background")
    parser.add_argument("--open-logins", action="store_true", help="Navigate portal tabs to login URLs")
    args = parser.parse_args()

    wid = get_job_window_id()
    print(f"Verified Job Window ID: {wid}", flush=True)
    if args.open_logins:
        login_urls = {
            1: "https://www.linkedin.com/login",
            2: "https://cutshort.io/",
            3: "https://wellfound.com/login",
            5: "https://unstop.com/auth/login",
            7: "https://secure.indeed.com/auth",
            8: "https://www.naukri.com/nlogin/login",
            9: "https://www.foundit.in/rio/login",
            10: "https://internshala.com/login/user",
        }
        for idx, url in login_urls.items():
            set_tab_url(idx, url)
        time.sleep(1.5)
    for i in range(1, 11):
        t, u = get_tab_info(i)
        print(f"Tab {i}: {t[:40]} ({u[:50]})", flush=True)
    if args.daemon:
        print("[ChromeManager] Daemon mode active; keeping automation Chrome alive.", flush=True)
        while True:
            time.sleep(30)
