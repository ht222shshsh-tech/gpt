#!/usr/bin/env python3
# SF track: waybill+phone last4 -> status/signed/courier -> table
# Usage: sf_track.py SF1234567890123:5253 | -f input.txt | cat group.txt | sf_track.py -
# Keys (one of): KDNIAO_ID+KDNIAO_KEY (free), JUHE_KEY (free), KUAIDI100_CUSTOMER+KUAIDI100_KEY, SF_PARTNER_ID+SF_CHECKWORD
# No key: marks pending, never fabricates. Kuaidi100 free web API returns fake data (tested).
import argparse, base64, csv, hashlib, json, os, re, sys, time
import urllib.parse, urllib.request, uuid

WAYBILL_RE = re.compile(r"\b(SF\d{13}|\d{12,15})\b", re.I)
PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")
COURIER_RE = re.compile(r"快递员【([^，,】]+)[，,]\s*电话[:：]?\s*(\d{7,15})】|【([^，,】]{2,4})[，,]\s*电话[:：]?\s*(1\d{10})】")

def parse_lines(text):
    rows, seen = [], set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = WAYBILL_RE.search(line)
        if not m:
            continue
        waybill = m.group(1).upper()
        if waybill in seen:
            continue
        seen.add(waybill)
        parts = [p.strip() for p in re.split(r"[,，\t|]", line)]
        pm = PHONE_RE.search(line)
        last4 = pm.group(1)[-4:] if pm else ""
        if not last4:
            for p in parts:
                if re.fullmatch(r"\d{4}", p):
                    last4 = p
        name = parts[2] if len(parts) > 2 and not WAYBILL_RE.search(parts[2]) else ""
        item = parts[3] if len(parts) > 3 else ""
        rows.append({"waybill": waybill, "last4": last4, "name": name, "item": item})
    return rows

def extract_courier(traces):
    for t in traces:
        m = COURIER_RE.search(t.get("context", ""))
        if m:
            return (m.group(1) or m.group(3) or ""), (m.group(2) or m.group(4) or "")
    return "", ""

def signed_of(state, ischeck, traces):
    if str(ischeck) == "1" or str(state) == "3":
        return "已签收"
    if traces and re.search(r"已签收|签收成功|本人签收", traces[0].get("context", "")):
        return "已签收"
    if str(state) == "4":
        return "派送失败"
    if str(state) == "2":
        return "派送中"
    return "未签收"

def query_kuaidi100(waybill, last4):
    customer, key = os.environ.get("KUAIDI100_CUSTOMER"), os.environ.get("KUAIDI100_KEY")
    if not (customer and key):
        return None
    param = json.dumps({"com": "shunfeng", "num": waybill, "phone": last4,
                        "needCourierInfo": True, "resultv2": "1"}, ensure_ascii=False)
    sign = hashlib.md5((param + key + customer).encode()).hexdigest().upper()
    data = urllib.parse.urlencode({"customer": customer, "sign": sign, "param": param}).encode()
    req = urllib.request.Request("https://poll.kuaidi100.com/poll/query.do", data=data,
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=20) as r:
        d = json.loads(r.read().decode("utf-8", "replace"))
    traces = [{"time": x.get("time", ""), "context": x.get("context", "")} for x in d.get("data", [])]
    courier, cphone = extract_courier(traces)
    return {"state": d.get("state", ""), "ischeck": d.get("ischeck", ""), "traces": traces,
            "courier": d.get("courierName") or courier,
            "courier_phone": d.get("courierPhone") or cphone,
            "error": "" if traces else d.get("message", "无轨迹")}

def query_sf(waybill, last4):
    partner, checkword = os.environ.get("SF_PARTNER_ID"), os.environ.get("SF_CHECKWORD")
    if not (partner and checkword):
        return None
    msg = json.dumps({"language": "zh-CN", "trackingType": "1",
                      "trackingNumber": [waybill], "checkPhoneNo": last4}, ensure_ascii=False)
    ts = str(int(time.time() * 1000))
    digest = base64.b64encode(hashlib.md5((msg + ts + checkword).encode()).digest()).decode()
    form = {"partnerID": partner, "requestID": uuid.uuid4().hex,
            "serviceCode": "EXP_RECE_SEARCH_ROUTES", "timestamp": ts,
            "msgDigest": digest, "msgData": msg}
    req = urllib.request.Request("https://sfapi.sfexpress.com/std/service",
                                 data=urllib.parse.urlencode(form).encode())
    with urllib.request.urlopen(req, timeout=20) as r:
        d = json.loads(r.read().decode("utf-8", "replace"))
    try:
        routes = d["apiResultData"]["msgData"]["routeResps"][0]["routes"]
    except Exception:
        return {"state": "", "ischeck": "", "traces": [], "courier": "",
                "courier_phone": "", "error": str(d)[:200]}
    traces = [{"time": x.get("acceptTime", ""), "context": x.get("remark", "")}
              for x in reversed(routes)]
    courier, cphone = extract_courier(traces)
    return {"state": "", "ischeck": "", "traces": traces, "courier": courier,
            "courier_phone": cphone, "error": ""}


def query_kdniao(waybill, last4):
    eid, key = os.environ.get("KDNIAO_ID"), os.environ.get("KDNIAO_KEY")
    if not (eid and key):
        return None
    rd = json.dumps({"ShipperCode": "SF", "LogisticCode": waybill, "CustomerName": last4}, ensure_ascii=False)
    sign = base64.b64encode(hashlib.md5((rd + key).encode()).hexdigest().encode()).decode()
    form = {"RequestData": rd, "EBusinessID": eid, "RequestType": os.environ.get("KDNIAO_TYPE", "1002"),
            "DataType": "2", "DataSign": sign}
    req = urllib.request.Request("https://api.kdniao.com/Ebusiness/EbusinessOrderHandle.aspx",
                                 data=urllib.parse.urlencode(form).encode())
    with urllib.request.urlopen(req, timeout=20) as r:
        d = json.loads(r.read().decode("utf-8", "replace"))
    traces = [{"time": x.get("AcceptTime", ""), "context": x.get("AcceptStation", "")}
              for x in reversed(d.get("Traces", []))]
    courier, cphone = extract_courier(traces)
    return {"state": str(d.get("State", "")), "ischeck": "1" if str(d.get("State")) == "3" else "0",
            "traces": traces, "courier": courier, "courier_phone": cphone,
            "error": "" if traces else d.get("Reason", "无轨迹")}

def query_juhe(waybill, last4):
    key = os.environ.get("JUHE_KEY")
    if not key:
        return None
    q = urllib.parse.urlencode({"key": key, "com": "sf", "no": waybill, "senderPhone": last4})
    with urllib.request.urlopen("https://v.juhe.cn/exp/index?" + q, timeout=20) as r:
        d = json.loads(r.read().decode("utf-8", "replace"))
    lst = (d.get("result") or {}).get("list") or []
    traces = [{"time": x.get("datetime", ""), "context": x.get("remark", "")} for x in reversed(lst)]
    courier, cphone = extract_courier(traces)
    return {"state": "", "ischeck": "", "traces": traces, "courier": courier,
            "courier_phone": cphone, "error": "" if traces else d.get("reason", "无轨迹")}

def enrich(row, demo=False):
    if demo:
        res = {"state": "2", "ischeck": "0", "courier": "演示快递员",
               "courier_phone": "13800000000", "error": "",
               "traces": [{"time": "2026-12-16 09:00:00",
                           "context": "快件正在派送中，快递员【演示快递员，电话:13800000000】"}]}
    else:
        res = None
        for fn in (query_kdniao, query_juhe, query_kuaidi100, query_sf):
            try:
                res = fn(row["waybill"], row["last4"])
            except Exception as e:
                res = {"state": "", "ischeck": "", "traces": [], "courier": "",
                       "courier_phone": "", "error": "查询失败:%s" % e}
            if res:
                break
        if res is None:
            res = {"state": "", "ischeck": "", "traces": [], "courier": "",
                   "courier_phone": "", "error": "待查(需密钥)"}
    traces = res["traces"]
    row["status"] = signed_of(res["state"], res["ischeck"], traces) if traces else res["error"]
    row["latest"] = "%s %s" % (traces[0]["time"], traces[0]["context"]) if traces else ""
    row["courier"] = res["courier"]
    row["courier_phone"] = res["courier_phone"]
    return row

def table(rows):
    rows = sorted(rows, key=lambda r: r["status"] == "已签收")
    out = ["| 运单 | 姓名 | 物品 | 状态 | 最新物流 | 快递员 | 快递员电话 |",
           "|---|---|---|---|---|---|---|"]
    for r in rows:
        cells = [r["waybill"], r["name"], r["item"], r["status"], r["latest"],
                 r["courier"], r["courier_phone"]]
        out.append("| " + " | ".join(c.replace("|", "/") for c in cells) + " |")
    return "\n".join(out)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("items", nargs="*")
    ap.add_argument("-f", "--file")
    ap.add_argument("--csv")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        rows = parse_lines("示例用户 SF1234567890123 13800005253 示例物品\nSF1234567890124,1234,示例收件人,示例物品")
        assert rows[0]["last4"] == "5253" and rows[1]["name"] == "示例收件人", rows
        r = enrich(dict(rows[0]), demo=True)
        assert r["courier"] == "演示快递员" and r["status"] == "派送中", r
        print(table([r]))
        print("SELF-TEST OK")
        return
    if a.demo:
        rows = parse_lines("SF1234567890123,5253,示例用户,示例物品")
    elif a.file:
        rows = parse_lines(open(a.file, encoding="utf-8").read())
    elif a.items == ["-"]:
        rows = parse_lines(sys.stdin.read())
    else:
        rows = parse_lines("\n".join(x.replace(":", ",") for x in a.items))
    if not rows:
        print("没提取到运单。用法: sf_track.py SFxxxxxxxxxxxxx:后四位")
        sys.exit(2)
    rows = [enrich(r, demo=a.demo) for r in rows]
    print(table(rows))
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=["waybill", "name", "item", "last4", "status",
                                              "latest", "courier", "courier_phone"])
            w.writeheader()
            w.writerows(rows)
        print("\nCSV: " + a.csv)

if __name__ == "__main__":
    main()
