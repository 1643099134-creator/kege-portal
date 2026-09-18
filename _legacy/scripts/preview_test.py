# 文档预览功能专项测试：遍历全部资料，逐个验证下载/原件预览/Office 副本预览
import json
import urllib.request as u
import urllib.error

NGINX = "http://localhost:8081"
CONVERTIBLE = {"doc", "docx", "xls", "xlsx", "ppt", "pptx"}

# 浏览器可直接内联渲染的类型（Content-Type 命中即可预览）
INLINE_RENDERABLE = ("application/pdf", "image/", "text/", "audio/", "video/")


def head_get(path):
    """返回 (status, content_type, content_disposition, size)"""
    try:
        r = u.urlopen(NGINX + path, timeout=60)
        h = {k.lower(): v for k, v in r.headers.items()}
        body = r.read()
        return r.status, h.get("content-type", ""), h.get("content-disposition", ""), len(body)
    except urllib.error.HTTPError as e:
        h = {k.lower(): v for k, v in e.headers.items()}
        return e.code, h.get("content-type", ""), h.get("content-disposition", ""), 0


def judge(ct):
    if ct == "application/pdf":
        return "可预览(PDF)"
    if ct.startswith("image/"):
        return "可预览(图片)"
    if ct.startswith("text/"):
        return "可预览(文本/HTML)"
    if ct.startswith("audio/"):
        return "可播放(音频)"
    if ct.startswith("video/"):
        return "可播放(视频)"
    if ct == "application/octet-stream":
        return "[降级]不可内联(octet-stream)"
    return "?未知(%s)" % ct


bundle = json.load(u.urlopen(NGINX + "/api/v1/materials/bundle", timeout=30))["data"]
mats = bundle["materials"]
print("资料总数：%d\n" % len(mats))

rows = []
ok_preview, degraded, failed = 0, 0, 0

for m in mats:
    mid, name, ext = m["id"], m["name"], m["ext"]
    short = (name[:26] + "…") if len(name) > 27 else name

    st_dl, ct_dl, cd_dl, sz = head_get("/api/v1/materials/%s/file" % mid)
    download_ok = st_dl == 200 and "attachment" in cd_dl

    # 原件预览
    st_pv, ct_pv, cd_pv, _ = head_get("/api/v1/materials/%s/file?preview=1" % mid)
    # Office 预览副本（若清单给出的 url 指向副本，则用该 url）
    st_cp, ct_cp, cd_cp = None, "", ""
    if "preview_copy=1" in (m.get("url") or ""):
        st_cp, ct_cp, cd_cp, _ = head_get(m["url"])

    if ext in CONVERTIBLE:
        usable = (st_cp == 200)
        final_ct = ct_cp if usable else "无副本"
        verdict = judge(final_ct) if usable else "[失败]无 PDF 副本(未转换)"
    else:
        usable = (st_pv == 200 and ct_pv != "application/octet-stream")
        final_ct = ct_pv
        verdict = judge(ct_pv)

    inline_ok = "inline" in (cd_cp if ext in CONVERTIBLE and st_cp == 200 else cd_pv)
    if usable:
        ok_preview += 1
        if final_ct == "application/octet-stream":
            degraded += 1
    else:
        failed += 1

    rows.append({
        "name": name, "ext": ext, "kind": m.get("kind"),
        "download": "OK" if download_ok else "FAIL(%s)" % st_dl,
        "orig_preview_ct": ct_pv,
        "copy_preview": (st_cp, ct_cp) if st_cp else None,
        "inline": inline_ok,
        "final_ct": final_ct,
        "verdict": verdict,
    })
    print("%-28s ext=%-5s 下载=%-4s 内联=%-5s 最终类型=%-35s %s" % (
        short, ext, "OK" if download_ok else st_dl, "是" if inline_ok else "否", final_ct[:35], verdict))

print("\n==== 预览能力汇总 ====")
by_ext = {}
for r in rows:
    by_ext.setdefault(r["ext"], []).append(r["verdict"].startswith("可") or r["verdict"].startswith("⚠"))
for ext in sorted(by_ext):
    vals = by_ext[ext]
    print("  .%-5s 共 %d 个，可预览/可渲染 %d 个" % (ext, len(vals), sum(1 for v in vals if v)))

print("\n可预览(含降级) %d 个 / 完全不可预览 %d 个 / 降级(octet-stream) %d 个" % (ok_preview, failed, degraded))
json.dump(rows, open(r"c:\Users\Administrator\Desktop\kege-portal-完整打包\docs\_preview_test_results.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
