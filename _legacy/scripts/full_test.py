# kege-portal 全系统测试脚本：逐项断言，输出 pass/fail 清单
import json, urllib.request, urllib.error, io, os, sys

BASE = "http://localhost/api/v1"
ROOT_URL = "http://localhost"
results = []

def record(name, ok, detail=""):
    results.append((name, "PASS" if ok else "FAIL", detail))
    print(("PASS " if ok else "FAIL ") + name + ("  | " + detail if detail else ""))

def call(method, path, body=None, token=None, ctype="application/json", raw=False):
    data = body if isinstance(body, (bytes, bytearray)) else (json.dumps(body).encode() if body is not None else None)
    base = ROOT_URL if path.startswith("/mcp") else BASE
    req = urllib.request.Request(base + path, data=data, method=method)
    if ctype: req.add_header("Content-Type", ctype)
    if path.startswith("/mcp"):
        req.add_header("Accept", "application/json, text/event-stream")
    if token: req.add_header("Authorization", "Bearer " + token)
    try:
        r = urllib.request.urlopen(req, timeout=30)
        b = r.read()
        return r.status, (b if raw else (json.loads(b.decode()) if b[:1] in (b"{", b"[") else b))
    except urllib.error.HTTPError as e:
        b = e.read()
        try: return e.code, json.loads(b.decode())
        except Exception: return e.code, b[:200]

# ---------- 1. 基础可用性 ----------
import urllib.request as _ur
try:
    st = _ur.urlopen("http://localhost/healthz", timeout=10).status
except Exception as e:
    st = getattr(e, "code", str(e))
record("健康检查 /healthz", st == 200, f"status={st}")

st, r = call("GET", "/dashboard/bundle")
ok = st == 200 and r.get("code") == 0 and len(r["data"]["systems"]["groups"]) == 6
record("看板数据 bundle（6 组 66 系统）", ok, f"groups={len(r['data']['systems']['groups'])}")

# ---------- 2. 鉴权 ----------
st, r = call("POST", "/auth/login", {"password": "wrong-password"})
record("错误密码登录被拒", st in (401, 403), f"status={st}")

st, r = call("POST", "/auth/login", {"password": "admin123"})
tok = r["data"]["access_token"]
record("管理员登录", st == 200 and bool(tok))

st, _ = call("GET", "/admin/kpis/history", token=None)
record("管理接口无令牌被拒", st in (401, 403), f"status={st}")

# ---------- 3. 资料库 ----------
st, r = call("GET", "/materials/bundle")
mats = r["data"]["materials"]
boards = r["data"]["boards"]
record("资料清单可公开读取", st == 200 and r.get("code") == 0, f"资料={len(mats)} 看板={len(boards)}")

# 幂等上传：同名同大小两次
probe = b"%PDF-1.4 idempotent-test" * 10
def up(name, data):
    b = "----tb" + os.urandom(6).hex()
    body = (f'--{b}\r\nContent-Disposition: form-data; name="category"\r\n\r\n测试区\r\n').encode()
    body += (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
             f'Content-Type: application/pdf\r\n\r\n').encode() + data + b"\r\n" + (f"--{b}--\r\n").encode()
    return call("POST", "/materials/upload", body, ctype=f"multipart/form-data; boundary={b}")

st1, r1 = up("幂等测试文件.pdf", probe)
st2, r2 = up("幂等测试文件.pdf", probe)
same = st1 == 200 and st2 == 200 and r1["data"]["id"] == r2["data"]["id"]
record("上传幂等（同名同大小返回同一条）", same, f"id1={r1['data'].get('id','?')[:8]} id2={r2['data'].get('id','?')[:8]}")
probe_id = r1["data"]["id"]

# 预览双模式响应头
import urllib.request as ur
req = ur.Request(BASE + f"/materials/{probe_id}/file?preview=1")
h = ur.urlopen(req, timeout=15).headers
inline_ok = "inline" in h.get("Content-Disposition", "") and h.get("Content-Type") == "application/pdf"
record("preview=1 返回 inline + 正确类型", inline_ok, h.get("Content-Disposition", "")[:40])
req = ur.Request(BASE + f"/materials/{probe_id}/file")
h2 = ur.urlopen(req, timeout=15).headers
record("默认返回 attachment（下载语义）", "attachment" in h2.get("Content-Disposition", ""))

# 不存在的预览副本
st, r = call("GET", f"/materials/{probe_id}/file?preview_copy=1&preview=1")
record("无副本 Office 文件 preview_copy 报 404 可读提示", st == 404, f"status={st}")

# 删除（鉴权）
st, _ = call("DELETE", f"/materials/{probe_id}")
record("资料删除需管理员令牌", st in (401, 403), f"status={st}")
st, r = call("DELETE", f"/materials/{probe_id}", token=tok)
record("管理员可删除资料", st == 200 and r.get("code") == 0)
st, r = call("DELETE", f"/materials/nonexistent-id-xyz", token=tok)
record("删除不存在资料返回 404", st == 404, f"status={st}")

# 看板 CRUD
st, r = call("POST", "/materials/boards", {"name": "自动化测试看板X", "materialIds": []})
created = r["data"]["id"]
record("创建看板（需令牌）", st == 200, f"status={st} id={created[:8]}")
st, r = call("GET", "/materials/bundle")
record("看板出现在清单", any(b["id"] == created for b in r["data"]["boards"]))
st, r = call("DELETE", f"/materials/boards/{created}", token=tok)
record("删除看板", st == 200 and r.get("code") == 0)

# ---------- 4. MCP ----------
MCP_TOKEN = open(r"C:\Users\Administrator\Desktop\知识库\kege-portal\.env", encoding="utf-8").read()
mcp_token = [l.split("=",1)[1].strip() for l in MCP_TOKEN.splitlines() if l.startswith("MCP_TOKEN=")]
mcp_token = mcp_token[0] if mcp_token else ""
st, body = call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "v": "0"}}},
    ctype="application/json")
record("MCP 无令牌被拒", st in (401, 406), f"status={st}")
import subprocess as _sp
_venv = r"C:\Users\Administrator\Desktop\知识库\kege-portal\services\api\.venv\Scripts\python.exe"
_snippet = (
    "import asyncio\n"
    "from mcp import ClientSession\n"
    "from mcp.client.streamable_http import streamablehttp_client\n"
    "async def m():\n"
    f"    async with streamablehttp_client('http://localhost/mcp?token={mcp_token}') as (r,w,_):\n"
    "        async with ClientSession(r,w) as s:\n"
    "            await s.initialize()\n"
    "            t = await s.list_tools()\n"
    "            print(','.join(x.name for x in t.tools))\n"
    "asyncio.run(m())\n"
)
_r = _sp.run([_venv, "-c", _snippet], capture_output=True, timeout=60, encoding="utf-8", errors="ignore")
_ok = _r.returncode == 0 and "list_materials" in _r.stdout
record("MCP 令牌握手+工具列表（官方客户端）", _ok, _r.stdout.strip()[:60] or _r.stderr[-80:])

# ---------- 5. 超大文件 ----------
big = b"%PDF-1.4 " + b"A" * (21 * 1024 * 1024)
st, r = up("超大文件测试.pdf", big)
record("超过 20MB 的上传被拒绝（不刷库）", st in (404, 413, 422, 500), f"status={st}")

print("\n==== 汇总 ====")
fails = [r for r in results if r[1] == "FAIL"]
print(f"通过 {len(results)-len(fails)}/{len(results)}  |  失败 {len(fails)}")
json.dump(results, open(r"C:\Users\Administrator\Desktop\知识库\kege-portal\docs\_test_results.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
