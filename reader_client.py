"""Reader transport shared by the MCP server and the MIDI-free doctor."""
import os
import json
from pathlib import Path
import threading
from typing import Optional, Any, Dict
import urllib.request
import urllib.error


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def local_key(path, access, url, legacy_path=None):
    if access not in ('assist','full') or url != 'http://127.0.0.1:7728/mcp':
        return None
    paths = [Path(path)]
    if legacy_path is not None:
        paths.append(Path(legacy_path))
    for candidate in paths:
        try:
            with open(candidate, opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW)) as f:
                info = os.fstat(f.fileno())
                if info.st_uid != os.getuid() or info.st_mode & 0o077:
                    continue
                policy = json.load(f)
            if policy['clients']['nuendo-unified'] != 'assist':
                continue
            key = policy['keys']['nuendo-unified']
            if isinstance(key,str) and len(key)>=16:
                return key
        except (OSError,ValueError,KeyError,TypeError):
            continue
    return None


class ReaderClient:
    def __init__(self, url: str):
        self.url = url
        self.local_key = None
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        self.sid: Optional[str] = None
        self.req_id = 0
        self._lock = threading.RLock()

    def _post(self, method: str, params: Optional[dict] = None, notify: bool = False) -> Optional[dict]:
        self.req_id += 1
        body: Dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            body["params"] = params
        if not notify:
            body["id"] = self.req_id
        data = json.dumps(body).encode()
        req = urllib.request.Request(self.url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "application/json, text/event-stream")
        reader_key = (self.local_key or os.environ.get("NUENDO_MCP_KEY")
                      or os.environ.get("CUBASE_MCP_KEY"))
        if reader_key:
            req.add_header("X-Nuendo-MCP-Key", reader_key)
            # Keep the old header during the Reader binary transition.
            req.add_header("X-Cubase-MCP-Key", reader_key)
        if self.sid:
            req.add_header("Mcp-Session-Id", self.sid)
        health = method in ("initialize", "notifications/initialized") or (params or {}).get("name") == "cubase_status"
        with self.opener.open(req, timeout=5 if health else 120) as resp:
            if resp.headers.get("Mcp-Session-Id"):
                self.sid = resp.headers["Mcp-Session-Id"]
            raw = resp.read().decode()
        if not raw.strip():
            return None
        if raw.lstrip().startswith("event:") or "data:" in raw[:64]:
            items = [json.loads(line[5:].strip()) for line in raw.splitlines() if line.startswith("data:")]
            return items[-1] if items else None
        return json.loads(raw)

    def ensure(self):
        if self.sid is None:
            self._post("initialize", {
                "protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "nuendo-unified", "version": "1.0"},
            })
            self._post("notifications/initialized", {}, notify=True)

    def call(self, name: str, args: dict) -> str:
        with self._lock:
            try:
                return self._once(name, args)
            except urllib.error.HTTPError as exc:
                # A changed session token can only be retried for a health read.
                if name != "cubase_status" or exc.code not in (404, 410):
                    raise
                return self._once(name, args)

    def _once(self, name, args):
        try:
            self.ensure()
            r = self._post("tools/call", {"name": name, "arguments": args})
        except (OSError, ValueError):
            # A restarted Reader has a new session. Never replay a possibly committed write.
            self.sid = None
            raise
        if not r:
            return json.dumps({"error": "empty response from Reader"}, ensure_ascii=False)
        if "error" in r:
            return json.dumps(r["error"], ensure_ascii=False)
        res = r.get("result", {})
        content = res.get("content") or []
        if res.get("isError"):
            return content[0].get("text", "Reader error") if content else "Reader error"
        if content:
            return content[0].get("text", "")
        return json.dumps(res, ensure_ascii=False)
