"""A small Meko client: MCP tools over Streamable HTTP (JSON responses), standard library only.

Meko serves its tools at <url>/mcp. Local Meko: `meko token --json` gives the URL and token.
Meko Cloud: set MEKO_URL and MEKO_TOKEN (an API key you make in the Meko Cloud web app).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol


class MekoError(RuntimeError):
    pass


class Meko(Protocol):
    def call(self, tool: str, **args: Any) -> Any: ...


def discover() -> tuple[str, str]:
    """(mcp_url, token) from MEKO_URL/MEKO_TOKEN, else from the local `meko token --json`."""
    url, token = os.environ.get("MEKO_URL"), os.environ.get("MEKO_TOKEN")
    if url and token:
        return url, token
    exe = os.environ.get("MEKO_BIN") or shutil.which("meko")
    if not exe:
        raise MekoError("Meko not found: install it (curl -fsSL https://mekodata.ai/install.sh | sh) or set MEKO_URL and MEKO_TOKEN")
    cmd = [exe, "token", "--json"]
    if os.environ.get("MEKO_HOME"):
        cmd += ["--data-dir", os.environ["MEKO_HOME"]]
    out = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if out.returncode != 0:
        raise MekoError(f"`meko token` failed: {out.stderr.strip() or out.stdout.strip()}")
    data = json.loads(out.stdout)
    data = data.get("data", data)
    return data.get("mcp_url") or data.get("url"), data["token"]


@dataclass
class HttpMeko:
    url: str
    token: str
    agent_id: str = "samepage"
    timeout: int = 60
    conversation_id: str = ""
    datapack_id: str = ""
    _id: int = 0

    @classmethod
    def from_env(cls, agent_id: str = "samepage") -> "HttpMeko":
        url, token = discover()
        return cls(url=url, token=token, agent_id=agent_id)

    def _rpc(self, method: str, params: dict) -> Any:
        self._id += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params}).encode()
        req = urllib.request.Request(self.url, data=body, method="POST", headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "Authorization": f"Bearer {self.token}",
            "MCP-Protocol-Version": "2025-06-18",
        })
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            raw = resp.read().decode()
        if raw.startswith("event:") or raw.startswith("data:"):
            raw = next(line[5:].strip() for line in raw.splitlines() if line.startswith("data:"))
        msg = json.loads(raw)
        if "error" in msg:
            raise MekoError(f"{method}: {msg['error']}")
        return msg["result"]

    def start(self, title: str, *, datapack: str | None = None, session_id: str | None = None,
              metadata: dict | None = None, create: bool = False) -> str:
        """Open (or reuse, by session_id) the conversation every later call is traced under.

        Meko ties each tool call to a conversation; the calls between two turns, plus each turn's
        reasoning and plan, are that turn's decision trace.
        """
        if datapack:
            if not self.conversation_id:  # every Meko tool, datapack_list too, needs a conversation
                self.conversation_id = self.call("conversation_create", title="samepage service",
                                                 session_id=f"samepage-service-{self.agent_id}")["id"]
            self.datapack_id = resolve_datapack(self, datapack, create=create)
        args: dict[str, Any] = {"title": title, "metadata": metadata or {}}
        if session_id:
            args["session_id"] = session_id
        if self.datapack_id:
            args["datapack_id"] = self.datapack_id
        conv = self.call("conversation_create", **args)
        self.conversation_id = conv["id"]
        return self.conversation_id

    def call(self, tool: str, **args: Any) -> Any:
        args.setdefault("agent_id", self.agent_id)
        if self.conversation_id and tool not in ("conversation_create", "conversation_list"):
            args.setdefault("conversation_id", self.conversation_id)
        if self.datapack_id and not tool.startswith(("datapack_list", "datapack_create")):
            args.setdefault("datapack_id", self.datapack_id)
        result = self._rpc("tools/call", {"name": tool, "arguments": args})
        text = "".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")
        if result.get("isError"):
            raise MekoError(f"{tool}: {text}")
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            raise MekoError(f"{tool}: {text}") from None
        if isinstance(data, dict) and "error" in data and len(data) <= 3:
            raise MekoError(f"{tool}: {data['error']}: {data.get('detail', '')}")
        return data


def resolve_datapack(client: "Meko", name: str, *, create: bool = False, description: str = "") -> str:
    """Datapack id for a name (or id); creates it when asked."""
    for dp in client.call("datapack_list", query=name, limit=200):
        if name in (dp.get("datapack_name"), dp.get("datapack_id")):
            return dp["datapack_id"]
    if not create:
        raise MekoError(f"datapack {name!r} not found; run `samepage seed` first")
    made = client.call("datapack_create", name=name, description=description)
    return made["datapack_id"]


@dataclass
class FakeMeko:
    """In-memory stand-in used by the tests and by --offline runs. Same tool names and reply shapes."""
    memories: list[dict] = field(default_factory=list)
    datapacks: dict[str, str] = field(default_factory=dict)
    conversations: dict[str, dict] = field(default_factory=dict)
    calls: list[tuple[str, dict]] = field(default_factory=list)
    promoted: list[dict] = field(default_factory=list)
    conversation_id: str = ""
    datapack_id: str = ""

    @staticmethod
    def _score(query: str, text: str) -> float:
        q = set(query.lower().replace(":", " ").split())
        words = set(text.lower().replace(",", " ").replace(":", " ").split())
        return round(len(q & words) / (len(q) or 1), 3)

    def start(self, title: str, *, datapack: str | None = None, session_id: str | None = None,
              metadata: dict | None = None, create: bool = False) -> str:
        if datapack:
            self.datapack_id = resolve_datapack(self, datapack, create=True)
        self.conversation_id = self.call("conversation_create", title=title)["id"]
        return self.conversation_id

    def call(self, tool: str, **args: Any) -> Any:
        if self.conversation_id and tool != "conversation_create":
            args.setdefault("conversation_id", self.conversation_id)
        self.calls.append((tool, args))
        if tool == "datapack_list":
            return [{"datapack_id": i, "datapack_name": n} for n, i in self.datapacks.items()]
        if tool == "datapack_create":
            i = f"dp{len(self.datapacks) + 1}"
            self.datapacks[args["name"]] = i
            return {"datapack_id": i, "name": args["name"]}
        if tool == "memory_add":
            mid = f"00000000-0000-4000-8000-{len(self.memories) + 1:012d}"
            meta = args.get("metadata") or {}
            if isinstance(meta, str):
                meta = json.loads(meta)
            self.memories.append({"id": mid, "memory": args["text"], "metadata": meta, "agent_id": args.get("agent_id")})
            return {"results": [{"id": mid, "memory": args["text"], "event": "ADD"}]}
        if tool in ("memory_search", "context_search"):
            q = set(args.get("query", "").lower().split())
            scored = []
            for m in self.memories:
                words = set(m["memory"].lower().replace(",", " ").split())
                s = len(q & words) / (len(q) or 1)
                if s > 0:
                    scored.append({**m, "score": round(s, 3)})
            scored.sort(key=lambda m: -m["score"])
            hits = scored[: int(args.get("limit", 8))]
            if tool == "memory_search":
                return {"results": hits}
            return {"results": {"memory": hits, "knowledge_base": [], "conversation": {"hits": [], "thread": []}}}
        if tool == "conversation_create":
            cid = f"{len(self.conversations) + 1:032x}"
            self.conversations[cid] = {"id": cid, "title": args.get("title"), "turns": []}
            return {"id": cid}
        if tool == "conversation_add_message":
            conv = self.conversations[args["conversation_id"]]
            conv["turns"].append(args)
            return {"status": "accepted", "message_id": f"m{len(conv['turns'])}", "conversation_id": conv["id"]}
        if tool == "memory_promote":
            ids = set(args["memory_ids"])
            moved = [mm for mm in self.memories if mm["id"] in ids]
            self.memories = [mm for mm in self.memories if mm["id"] not in ids]
            self.promoted += moved
            return {"inserted_ids": [mm["id"] for mm in moved], "updated_ids": [], "not_found_ids": []}
        if tool == "knowledgebase_search":
            hits = [{"id": p["id"], "chunk_text": p["memory"], "distance": 1 - self._score(args["query"], p["memory"]),
                     "metadata_filters": {"source": "memory", "memory_id": p["id"]}}
                    for p in self.promoted if self._score(args["query"], p["memory"]) > 0]
            hits.sort(key=lambda h: h["distance"])
            return {"results": hits[: int(args.get("limit", 8))], "count": len(hits)}
        if tool in ("datapack_update", "datapack_delete"):
            return {"message": "ok"}
        if tool == "datapack_describe":
            return {"collective_memory_count": len(self.promoted), "knowledge_chunk_count": len(self.promoted)}
        if tool == "knowledgebase_upload_file":
            return {"already_uploaded": False, "status": "completed"}
        raise MekoError(f"FakeMeko: unsupported tool {tool}")
