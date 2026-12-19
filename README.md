# SF Express Batch Tracker / 顺丰批量查单

A small, dependency-free Python tool that extracts SF Express waybill numbers
and phone last-4 digits from messy chat text, queries a tracking provider,
and prints a clean status table (signed / delivering / latest trace / courier).

一个零依赖的 Python 小工具：从群聊里复制的杂乱文本中自动提取顺丰运单号和
手机号后四位，查询物流状态，输出整齐表格（是否签收 / 最新轨迹 / 快递员）。

## Usage / 用法

```bash
# Demo with built-in sample data (no key needed)
python3 sf_track.py --demo

# Self test
python3 sf_track.py --self-test

# Single parcel: waybill:last4
python3 sf_track.py SF1234567890123:5253

# Batch from a text file, also write CSV
python3 sf_track.py -f input.txt --csv out.csv

# Pipe chat text in
cat group.txt | python3 sf_track.py -
```

Input lines can be free-form chat text; the parser finds the waybill
(`SF` + 13 digits), the phone number or last-4, and optional name/item
fields separated by commas, tabs or `|`. Duplicates are removed.

## Providers / 查询接口

Set **one** provider's credentials as environment variables. With no key the
tool marks rows as pending — it never fabricates tracking data.

| Provider | Environment variables |
|---|---|
| Kdniao 快递鸟 | `KDNIAO_ID`, `KDNIAO_KEY` |
| Juhe 聚合数据 | `JUHE_KEY` |
| Kuaidi100 快递100 | `KUAIDI100_CUSTOMER`, `KUAIDI100_KEY` |
| SF Express 顺丰开放平台 | `SF_PARTNER_ID`, `SF_CHECKWORD` |

Notes from real-world testing:

- Kuaidi100's free web endpoint returns random fake data without a key —
  do not use it.
- SF's public website requires a captcha and phone last-4, so an API
  provider key is the reliable route for batch queries.

## Output / 输出

Markdown table sorted with unsigned parcels first, plus optional CSV
(`--csv`) with waybill, name, item, last4, status, latest trace, courier
name and courier phone.

## License

MIT
