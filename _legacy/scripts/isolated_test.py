# 隔离实例全量验收脚本（kege-portal 完整打包）
# 目标：nginx 网关 http://localhost:8081 ，API 直连 http://localhost:18001
# 覆盖：可用性 / 静态资源 / 看板数据 / 鉴权 / 资料 CRUD / 预览 / 上传限制 / 任务乐观锁 / 问卷审计 / MCP
import json, os, time, urllib.request, urllib.error

NGINX = "http://localhost:8081"
API = "http://localhost:18001"
V1 = NGINX + "/api/v1"
results = []


def record(name, ok, detail=""):
    results.append({"name": name, "result": "PASS" if ok else "FAIL", "detail": str(detail)})
    print(("PASS " if ok else "FAIL ") + name + ("  | " + detail if detail else ""))


def call(method, path, body=None, token=None, ctype="application/json", raw=False, base=None):
    base = base or V1
    if path.startswith("/api/v1/"):  # 接口返回的是全路径 URL，避免前缀重复
        base, path = NGINX, path
    data = body if isinstance(body, (bytes, bytearray)) else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(base + path, data=data, method=method)
    if ctype:
        req.add_header("Content-Type", ctype)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        r = urllib.request.urlopen(req, timeout=60)
        b = r.read()
        hdr = {k.lower(): v for k, v in r.headers.items()}
        if raw:
            return r.status, b, hdr
        try:
            return r.status, json.loads(b.decode()), hdr
        except Exception:
            return r.status, b[:200], hdr
    except urllib.error.HTTPError as e:
        b = e.read()
        eh = {k.lower(): v for k, v in e.headers.items()}
        try:
            return e.code, json.loads(b.decode()), eh
        except Exception:
            return e.code, b[:160], eh


def status_of(path, base=NGINX, follow=False):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    opener = urllib.request.build_opener(*([NoRedirect] if not follow else []))
    try:
        r = opener.open(base + path, timeout=20)
        return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception as e:
        return str(e)


# ---------- 1. 网关与静态资源 ----------
record("网关健康检查 /healthz = 200", status_of("/healthz") == 200, "status=%s" % status_of("/healthz"))
record("门户页 /portal.html = 200", status_of("/portal.html") == 200, "status=%s" % status_of("/portal.html"))
record("根路径 / 302 跳转门户", status_of("/") == 302, "status=%s" % status_of("/"))
record("管理后台 /admin/ = 200", status_of("/admin/") == 200, "status=%s" % status_of("/admin/"))
record("Swagger /docs = 200", status_of("/docs") == 200, "status=%s" % status_of("/docs"))
compat = status_of("/portal-compat.js")
record("静态资源 portal-compat.js 可达", compat == 200, "status=%s" % compat)

st, r, _ = call("GET", "/readyz", base=NGINX)
record("就绪探针 /readyz（DB 连通）", st == 200 and r.get("checks", {}).get("db") is True, "checks=%s" % r.get("checks") if isinstance(r, dict) else r)

# ---------- 2. 看板公开读（校验恢复数据） ----------
st, r, _ = call("GET", "/dashboard/bundle")
bundle = r["data"] if st == 200 and isinstance(r, dict) else {}
g = bundle.get("systems", {}).get("groups", [])
tk = bundle.get("tasks", [])
kp = bundle.get("kpis", {}).get("current", [])
ok = st == 200 and len(g) == 6 and len(bundle["systems"]["total"] if False else g) == 6 and bundle["systems"]["total"] == 66 and len(tk) == 22 and len(kp) == 4
record("看板 bundle（6 组/66 系统/22 任务/4 KPI）", ok,
       "groups=%s total=%s tasks=%s kpis=%s" % (len(g), bundle.get("systems", {}).get("total"), len(tk), len(kp)))

st, r, _ = call("GET", "/dashboard/systems")
record("公开接口 /dashboard/systems", st == 200 and len(r["data"]["groups"]) == 6, "groups=%s" % len(r["data"]["groups"]) if st == 200 else st)

st, r, _ = call("GET", "/dashboard/kpis")
record("公开接口 /dashboard/kpis（4 项）", st == 200 and len(r["data"]["current"]) == 4, "count=%s" % len(r["data"]["current"]) if st == 200 else st)

st, r, _ = call("GET", "/dashboard/tasks?track=domestic")
domestic = r["data"] if st == 200 else []
record("国内/海外任务分轨过滤", st == 200 and len(domestic) > 0 and all(t["track"] == "domestic" for t in domestic),
       "domestic=%s" % len(domestic) if st == 200 else st)

# ---------- 3. 鉴权 ----------
st, r, _ = call("POST", "/auth/login", {"password": "wrong-password"})
record("错误密码登录被拒 401", st == 401, "status=%s" % st)

st, r, _ = call("POST", "/auth/login", {"password": "admin123"})
tok = r["data"]["access_token"] if st == 200 else ""
record("管理员登录获取 JWT", st == 200 and len(tok) > 20, "status=%s" % st)

st, r, _ = call("GET", "/admin/kpis/history")
record("管理接口无令牌被拒 401", st == 401, "status=%s" % st)

st, r, _ = call("GET", "/admin/kpis/history", token="forged.token.value")
record("伪造令牌被拒 401", st == 401, "status=%s" % st)

st, r, _ = call("GET", "/admin/kpis/history", token=tok)
record("管理员令牌可读 KPI 历史", st == 200 and r.get("code") == 0, "status=%s" % st)

# ---------- 4. 资料库（恢复数据 + 上传/预览/删除） ----------
st, r, _ = call("GET", "/materials/bundle")
mats = r["data"]["materials"] if st == 200 else []
boards = r["data"]["boards"] if st == 200 else []
record("资料库公开读取", st == 200 and len(mats) > 0, "资料=%s 看板=%s" % (len(mats), len(boards)))

restored = mats[0] if mats else None
if restored:
    st, b, h = call("GET", restored.get("original_url") or ("/materials/%s/file" % restored["id"]), raw=True)
    record("备份资料可下载（attachment）", st == 200 and "attachment" in h.get("content-disposition", ""),
           "status=%s size=%s" % (st, len(b) if isinstance(b, bytes) else "?"))
    pmats = [m for m in mats if "preview_copy=1" in (m.get("url") or "")]
    if pmats:
        st, b, h = call("GET", pmats[0]["url"], raw=True)
        record("Office 预览副本 inline + PDF MIME", st == 200 and "inline" in h.get("content-disposition", "") and h.get("content-type") == "application/pdf",
               "ct=%s" % h.get("content-type"))
    else:
        record("Office 预览副本 inline + PDF MIME", False, "备份中无已生成预览副本的 Office 资料")
else:
    record("备份资料可下载（attachment）", False, "无资料")


def upload(name, data, fname_ctype="application/pdf"):
    b = "----tb" + os.urandom(6).hex()
    body = ('--%s\r\nContent-Disposition: form-data; name="category"\r\n\r\n测试区\r\n' % b).encode()
    body += ('--%s\r\nContent-Disposition: form-data; name="file"; filename="%s"\r\n'
             'Content-Type: %s\r\n\r\n' % (b, name, fname_ctype)).encode() + data + b"\r\n" + ("--%s--\r\n" % b).encode()
    return call("POST", "/materials/upload", body, ctype="multipart/form-data; boundary=%s" % b)


probe = b"%PDF-1.4 isolated-instance-test" * 20
st1, r1, _ = upload("隔离测试文件.pdf", probe)
st2, r2, _ = upload("隔离测试文件.pdf", probe)
same = st1 == 200 and st2 == 200 and r1["data"]["id"] == r2["data"]["id"]
record("上传幂等（同名同大小返回同一条）", same, "id1=%s id2=%s" % (r1["data"].get("id", "?")[:8] if st1 == 200 else st1, r2["data"].get("id", "?")[:8] if st2 == 200 else st2))
probe_id = r1["data"]["id"] if st1 == 200 else None

if probe_id:
    st, b, h = call("GET", "/materials/%s/file?preview=1" % probe_id, raw=True)
    record("上传文件 preview=1 返回 inline", st == 200 and "inline" in h.get("content-disposition", ""), "disp=%s" % h.get("content-disposition", "")[:40])
    st, b, h = call("GET", "/materials/%s/file" % probe_id, raw=True)
    record("默认下载语义 attachment", "attachment" in h.get("content-disposition", ""), "disp=%s" % h.get("content-disposition", "")[:40])
    st, r, _ = call("GET", "/materials/%s/file?preview_copy=1&preview=1" % probe_id)
    record("无 Office 副本时 preview_copy 报 404 可读提示", st == 404, "status=%s" % st)
    st, r, _ = call("DELETE", "/materials/%s" % probe_id)
    record("资料删除需管理员令牌", st in (401, 403), "status=%s" % st)

# Office → PDF 预览转换（LibreOffice）
# 构造真实的最小 docx（zip 容器），验证 LibreOffice 转换链路
import io, zipfile
_buf = io.BytesIO()
with zipfile.ZipFile(_buf, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("[Content_Types].xml",
               '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
               '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
               '<Default Extension="xml" ContentType="application/xml"/>'
               '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
               '</Types>')
    z.writestr("_rels/.rels",
               '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
               '</Relationships>')
    z.writestr("word/document.xml",
               '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
               '<w:body><w:p><w:r><w:t>kege 隔离测试文档</w:t></w:r></w:p></w:body></w:document>')
docx_probe = _buf.getvalue()
st, r, _ = upload("预览转换测试.docx", docx_probe, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
conv_id = r["data"]["id"] if st == 200 else None
converted = False
if conv_id:
    for _ in range(30):
        time.sleep(3)
        stc, rc, hc = call("GET", "/materials/%s/file?preview_copy=1&preview=1" % conv_id, raw=True)
        if stc == 200:
            converted = True
            break
record("Office→PDF 预览副本生成（LibreOffice）", converted, "converted=%s" % converted)

# ---------- 5. 看板 CRUD 与鉴权 ----------
st, r, _ = call("POST", "/materials/boards", {"name": "自动化隔离测试看板", "materialIds": []})
board_created_noauth = st == 200
created = r["data"]["id"] if board_created_noauth else None
record("创建看板应需管理员令牌", st == 401, "status=%s（200=接口未加鉴权依赖，存在越权风险）" % st)
if created:
    st, r, _ = call("GET", "/materials/bundle")
    record("新看板出现在清单", any(b["id"] == created for b in r["data"]["boards"]), "boards=%s" % len(r["data"]["boards"]))
    stn, rn, _ = call("PATCH", "/materials/boards/%s" % created, {"client": "无令牌改客户名"})
    record("更新看板应需管理员令牌", stn == 401, "status=%s（200=接口未加鉴权依赖）" % stn)
    st, r, _ = call("DELETE", "/materials/boards/%s" % created, token=tok)
    record("删除看板", st == 200, "status=%s" % st)

if probe_id:
    st, r, _ = call("DELETE", "/materials/%s" % probe_id, token=tok)
    record("管理员可删除资料", st == 200 and r.get("code") == 0, "status=%s" % st)
    st, r, _ = call("DELETE", "/materials/nonexistent-id-xyz", token=tok)
    record("删除不存在资料返回 404", st == 404, "status=%s" % st)
if conv_id:
    call("DELETE", "/materials/%s" % conv_id, token=tok)

# ---------- 6. 任务管理与乐观锁 ----------
st, r, _ = call("GET", "/admin/tasks", token=tok)
tasks = r["data"] if st == 200 else []
record("管理端任务列表（需令牌）", st == 200 and len(tasks) == 22, "tasks=%s" % len(tasks) if st == 200 else st)
if tasks:
    t0 = tasks[0]
    st, r, _ = call("PATCH", "/admin/tasks/%s" % t0["id"], {"version": t0.get("version", 0) + 99, "status": t0.get("status")}, token=tok)
    record("任务更新乐观锁（错误 version → 409）", st == 409, "status=%s" % st)
    st, r, _ = call("PATCH", "/admin/tasks/%s" % t0["id"], {"version": t0.get("version", 1), "status": t0.get("status")}, token=tok)
    record("任务更新（正确 version）", st == 200, "status=%s" % st)
    st, r, _ = call("PATCH", "/admin/tasks/%s" % t0["id"], {"version": t0.get("version", 1), "status": t0.get("status")})
    record("无令牌更新任务被拒 401", st == 401, "status=%s" % st)

# ---------- 7. 问卷与审计 ----------
survey = {"dept": "自动化", "name": "测试员", "phone": "13800000000",
          "a1": "A", "a2": "B", "a3": "C", "a4": "D", "b1": "A", "b2": "B", "b3": "C",
          "b4": "D", "b5": "A", "b6": "B", "c1": "C", "c2": "D", "c3": "A", "c4": "B", "d1": "D", "d2": "A"}
st, r, _ = call("POST", "/admin/surveys", survey)
record("问卷公开提交", st == 200 and r.get("code") == 0, "status=%s" % st)
st, r, _ = call("GET", "/admin/surveys?page=1&page_size=5", token=tok)
items = r["data"]["items"] if st == 200 else []
record("问卷列表（需令牌）含新提交", st == 200 and any(i.get("dept") == "自动化" for i in items), "items=%s" % len(items) if st == 200 else st)
st, r, _ = call("GET", "/admin/surveys")
record("问卷列表无令牌被拒 401", st == 401, "status=%s" % st)

st, r, _ = call("GET", "/admin/audit-logs", token=tok)
logs = r["data"] if st == 200 else []
record("审计日志（需令牌）已记录写操作", st == 200 and len(logs) > 0, "logs=%s" % len(logs) if st == 200 else st)

# ---------- 8. 上传限制 ----------
big = b"%PDF-1.4 " + b"A" * (21 * 1024 * 1024)
st, r, _ = upload("超大文件测试.pdf", big)
record("超过 20MB 上传被拒（网关层）", st in (413, 422, 500, 404), "status=%s" % st)
req = urllib.request.Request(API + "/api/v1/materials/upload", data=b"", method="POST")
b = "----tb" + os.urandom(6).hex()
body = ('--%s\r\nContent-Disposition: form-data; name="category"\r\n\r\n测试区\r\n' % b).encode()
body += ('--%s\r\nContent-Disposition: form-data; name="file"; filename="超大直连.pdf"\r\n'
         'Content-Type: application/pdf\r\n\r\n' % b).encode() + big + b"\r\n" + ("--%s--\r\n" % b).encode()
try:
    req = urllib.request.Request(API + "/api/v1/materials/upload", data=body, method="POST")
    req.add_header("Content-Type", "multipart/form-data; boundary=%s" % b)
    rr = urllib.request.urlopen(req, timeout=120)
    st_api = rr.status
except urllib.error.HTTPError as e:
    st_api = e.code
record("超过 20MB 上传被拒（API 层 413）", st_api == 413, "status=%s" % st_api)

# ---------- 9. MCP ----------
mcp_token = ""
env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
for line in open(env_path, encoding="utf-8"):
    if line.startswith("MCP_TOKEN="):
        mcp_token = line.split("=", 1)[1].strip()

init_body = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "iso-test", "version": "1"}}}
req = urllib.request.Request(NGINX + "/mcp", data=json.dumps(init_body).encode(), method="POST")
req.add_header("Content-Type", "application/json")
req.add_header("Accept", "application/json, text/event-stream")
try:
    urllib.request.urlopen(req, timeout=20)
    st_mcp_noauth = 200
except urllib.error.HTTPError as e:
    st_mcp_noauth = e.code
record("MCP 无令牌被拒 401", st_mcp_noauth == 401, "status=%s" % st_mcp_noauth)

req = urllib.request.Request(NGINX + "/mcp?token=%s" % mcp_token, data=json.dumps(init_body).encode(), method="POST")
req.add_header("Content-Type", "application/json")
req.add_header("Accept", "application/json, text/event-stream")
mcp_session = ""
mcp_ok, mcp_detail = False, ""
try:
    rr = urllib.request.urlopen(req, timeout=30)
    payload = rr.read().decode(errors="ignore")
    mcp_session = rr.headers.get("mcp-session-id", "")
    mcp_ok = "jsonrpc" in payload and ("protocolVersion" in payload or "serverInfo" in payload)
    mcp_detail = payload[:120].replace("\n", " ")
except Exception as e:
    mcp_detail = str(e)[:120]
record("MCP 带令牌 initialize 握手成功", mcp_ok, mcp_detail)

# tools/list（带令牌 + 会话 ID）
def mcp_post(payload_obj):
    rq = urllib.request.Request(NGINX + "/mcp?token=%s" % mcp_token,
                                data=json.dumps(payload_obj).encode(), method="POST")
    rq.add_header("Content-Type", "application/json")
    rq.add_header("Accept", "application/json, text/event-stream")
    if mcp_session:
        rq.add_header("mcp-session-id", mcp_session)
    return rq

try:
    urllib.request.urlopen(mcp_post({"jsonrpc": "2.0", "method": "notifications/initialized"}), timeout=20).read()
except Exception:
    pass
tools_ok, tools_detail = False, ""
try:
    rr = urllib.request.urlopen(mcp_post({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}), timeout=30)
    payload = rr.read().decode(errors="ignore")
    tools_ok = "list_materials" in payload
    tools_detail = payload[:160].replace("\n", " ")
except Exception as e:
    tools_detail = str(e)[:160]
record("MCP tools/list 返回看板工具", tools_ok, tools_detail)

# ---------- 汇总 ----------
fails = [x for x in results if x["result"] == "FAIL"]
print("\n==== 汇总 ====")
print("通过 %d/%d  |  失败 %d" % (len(results) - len(fails), len(results), len(fails)))
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "_isolated_test_results.json")
json.dump(results, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("结果已写入 %s" % os.path.abspath(out))
