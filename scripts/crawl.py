#!/usr/bin/env python3
"""展覧会ポチの巡回エンジン。scripts/museums/<slug>.py の各館を順に巡回し、
data/exhibitions/<館>/<ID>.json に展覧会1件1ファイルで蓄積する。

1館の流れ:
  1. 一覧(サイトマップ・REST・RSS・一覧HTML)を取る(museums/<slug>.py の list_entries)。
  2. 歯止め: 一覧が0件・IDの形が不正・前回より大きく減った(drop_ratio 未満)・会期が読めない割合が高い
     → その館はデータを1件も書き換えずに「失敗」として止める。ほかの館は続ける。
  3. 個別ページを取るのは「新規」「一覧の更新日時(lastmod・modified)が変わった」「まだ個別ページを読んでいない開催中・開催予定」
     「開催中・開催予定で前回の確認から refresh_days 日たったもの」だけ。1館あたり detail_per_run 件まで(残りは翌日以降)。
  4. タイトル・会期・会場の変化は history に残す(仮称→正式名、会期変更)。一覧から消えた展覧会は消さない(アーカイブとして残す)。
取得の決まり: 同じホストへは request_interval_seconds(8秒以上)空ける。robots.txt をホストごとに1回確認する。
401・403・429・チャレンジ画面が出たらその館は即停止(回避しない)。robots.txt 自体が401・403でも同じく止める。
ブロックされたホストへは、その回はほかの館(同じホストの館。例: 東京国立近代美術館と国立工芸館)からもアクセスしない。
偽装UAは使わない。

ほかのモード:
  --offline DIR     tests/fixtures 等の保存ページ(各館の FIXTURE_MAP)で回す(ネットワークなし)
  --only a,b        指定した館だけ
  --backfill        過去分の取り込み(各館の一覧に過去の一覧ページを足す)。--detail-budget と併用。初期データ用
"""

from __future__ import annotations

import argparse
import datetime
import importlib
import inspect
import json
import re
import sys
import time
import urllib.parse
import urllib.robotparser
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import museum_common as mc  # noqa: E402
import periods  # noqa: E402
from fetch import BlockedError, NotFoundError, fetch  # noqa: E402
from fileio import atomic_write_text  # noqa: E402

CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
JST = datetime.timezone(datetime.timedelta(hours=9))
MIN_INTERVAL = 8.0
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
SLUG_RE = re.compile(r"^[a-z][a-z0-9]{1,30}$")
MUSEUMS_DIR = ROOT / "scripts" / "museums"
REQUIRED = ("slug", "name", "pref", "official_url", "base_url", "max_requests_per_run")
PREFS = ("東京都", "神奈川県", "埼玉県", "千葉県", "茨城県", "栃木県", "群馬県", "山梨県", "愛知県", "京都府", "大阪府",
         "石川県", "兵庫県", "奈良県", "福岡県")


def crawl_cfg() -> dict:
    return CONFIG.get("crawl", {})


def user_agent() -> str:
    return crawl_cfg().get("user_agent") or "TenrankaiPochi/1.0 (+https://tenrankai.netaful.jp/)"


class CrawlAbort(Exception):
    """その館の歯止めに当たった。その館のデータは書き換えない。"""


class RobotsDisallowedError(Exception):
    pass


class RequestLimitError(Exception):
    pass


class HostBlockedError(BlockedError):
    """同じ回にほかの館でブロックされたホストへのアクセス。リクエストせずに止める。"""


# ---------------------------------------------------------------------------
# 館の読み込み(プラグイン方式)
# ---------------------------------------------------------------------------

def validate_museum(mod: ModuleType, stem: str) -> None:
    m = getattr(mod, "MUSEUM", None)
    if not isinstance(m, dict):
        raise ValueError(f"museums/{stem}.py: MUSEUM(dict)がありません")
    missing = [k for k in REQUIRED if m.get(k) in (None, "")]
    if missing:
        raise ValueError(f"museums/{stem}.py: MUSEUM に不足があります: {missing}")
    if m["slug"] != stem or not SLUG_RE.match(stem):
        raise ValueError(f"museums/{stem}.py: slug はファイル名と同じ英小文字・数字にしてください")
    if m["pref"] not in PREFS:
        raise ValueError(f"museums/{stem}.py: pref({m['pref']})が PREFS にありません")
    for k in ("official_url", "base_url"):
        if not str(m[k]).startswith("https://"):
            raise ValueError(f"museums/{stem}.py: {k} は https:// で始めてください")
    if not callable(getattr(mod, "list_entries", None)):
        raise ValueError(f"museums/{stem}.py: list_entries(get, today) がありません")


def load_museums(only: list[str] | None = None) -> list[ModuleType]:
    """museums/*.py(先頭が _ のものは除く)を読み込む。壊れたモジュールは黙って飛ばさず例外にする。"""
    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    mods = []
    for f in sorted(MUSEUMS_DIR.glob("*.py")):
        if f.stem.startswith("_") or (only is not None and f.stem not in only):
            continue
        mod = importlib.import_module(f"museums.{f.stem}")
        validate_museum(mod, f.stem)
        mods.append(mod)
    mods.sort(key=lambda m: (int(m.MUSEUM.get("order", 100)), m.MUSEUM["slug"]))
    return mods


# ---------------------------------------------------------------------------
# 取得器
# ---------------------------------------------------------------------------

class Getter:
    """館ごとに get(url)->str を作る。1回の実行の上限・同じホストへの間隔・robots.txt(ホストごとに1回)をここで守る。
    ブロック(401・403・429・チャレンジ画面)が出たホストは blocked_hosts に残し、その回は館を問わずアクセスしない。"""

    def __init__(self, fetcher=fetch, sleep=time.sleep, monotonic=time.monotonic, limit_scale: float = 1.0):
        self.fetcher, self.sleep, self.monotonic = fetcher, sleep, monotonic
        self.last: dict[str, float] = {}
        self.counts: dict[str, int] = {}
        self.robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        self.blocked_hosts: dict[str, str] = {}   # ホスト → ブロックされた館とエラー
        self.limit_scale = limit_scale

    def _request(self, m: dict, url: str) -> str:
        slug = m["slug"]
        host = urllib.parse.urlsplit(url).netloc
        if host in self.blocked_hosts:
            raise HostBlockedError(f"同じホスト({host})が今回ブロックされたためアクセスしません: {self.blocked_hosts[host]}")
        limit = int(int(m["max_requests_per_run"]) * self.limit_scale)
        if self.counts.get(slug, 0) >= limit:
            raise RequestLimitError(f"{slug}: リクエスト上限({limit})に達しました")
        interval = max(float(crawl_cfg().get("request_interval_seconds", 8)), MIN_INTERVAL)
        last = self.last.get(host)
        if last is not None:
            wait = interval - (self.monotonic() - last)
            if wait > 0:
                self.sleep(wait)
        self.counts[slug] = self.counts.get(slug, 0) + 1
        try:
            return self.fetcher(url, user_agent())
        except BlockedError as e:
            self.blocked_hosts[host] = f"{slug}: {e}"
            raise
        finally:
            self.last[host] = self.monotonic()

    def _robots(self, m: dict, url: str) -> urllib.robotparser.RobotFileParser:
        p = urllib.parse.urlsplit(url)
        base = f"{p.scheme}://{p.netloc}"
        rp = self.robots.get(base)
        if rp is None:
            text = None
            try:
                text = self._request(m, base + "/robots.txt")
            except NotFoundError:
                pass
            # robots.txt の 401・403・429・チャレンジ画面は BlockedError のまま上げて、その館を止める。
            # (RFC 9309 は 401・403 を「全許可」とするが、このリポジトリはブロックが出たら止める決まり。AGENTS.md)
            if text and re.search(r"<\s*html", text[:500], re.I):
                text = None  # robots.txt の代わりにHTMLを返すサイト(京都国立近代美術館など)
            rp = urllib.robotparser.RobotFileParser()
            rp.parse((text or "User-agent: *\nAllow: /").splitlines())
            self.robots[base] = rp
        return rp

    def for_museum(self, m: dict):
        def get(url: str) -> str:
            if not self._robots(m, url).can_fetch(user_agent(), url):
                raise RobotsDisallowedError(f"robots.txt で許可されていません: {url}")
            return self._request(m, url)
        return get


class OfflineGetter:
    """ネットワークに触れない取得器。各館の FIXTURE_MAP({URL: ファイル名})を dir から読む。マップに無いURLは404。"""

    def __init__(self, fixtures_dir: Path | str, mods):
        self.dir = Path(fixtures_dir)
        self.maps = {m.MUSEUM["slug"]: dict(getattr(m, "FIXTURE_MAP", {}) or {}) for m in mods}
        self.counts: dict[str, int] = {}

    def for_museum(self, m: dict):
        slug = m["slug"]

        def get(url: str) -> str:
            self.counts[slug] = self.counts.get(slug, 0) + 1
            name = self.maps.get(slug, {}).get(url)
            if not name or not (self.dir / name).exists():
                raise NotFoundError(f"オフライン: fixture が無いURL: {url}")
            return (self.dir / name).read_text(encoding="utf-8")
        return get


# ---------------------------------------------------------------------------
# 保存
# ---------------------------------------------------------------------------

def load_json(path: Path, default):
    """ファイルが無いときだけ既定値。あるのに読めないときは止める(黙って空にしない)。"""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return default
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"JSON として読めません: {path} ({e})") from e


def save_json(path: Path, obj) -> None:
    atomic_write_text(path, json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


class Store:
    def __init__(self, data_dir: Path | str):
        self.dir = Path(data_dir)
        self.status_path = self.dir / "status.json"
        self.run_summary_path = self.dir / "run_summary.json"

    def path(self, museum: str, eid: str) -> Path:
        return self.dir / "exhibitions" / museum / f"{eid}.json"

    def load_museum(self, museum: str) -> dict[str, dict]:
        d = self.dir / "exhibitions" / museum
        out = {}
        if d.is_dir():
            for f in sorted(d.glob("*.json")):
                rec = load_json(f, None)
                if rec:
                    out[rec["id"]] = rec
        return out

    def save(self, rec: dict) -> None:
        save_json(self.path(rec["museum"], rec["id"]), rec)

    def status(self) -> dict:
        return load_json(self.status_path, {})

    def save_status(self, st: dict) -> None:
        save_json(self.status_path, st)


def load_all(data_dir: Path | str) -> list[dict]:
    d = Path(data_dir) / "exhibitions"
    out = []
    if d.is_dir():
        for f in sorted(d.glob("*/*.json")):
            rec = load_json(f, None)
            if rec:
                out.append(rec)
    return out


# ---------------------------------------------------------------------------
# 1件の組み立て
# ---------------------------------------------------------------------------

def is_ended(rec_or_period: dict, today: datetime.date) -> bool:
    end = rec_or_period.get("end")
    return bool(end) and end < today.isoformat()


def build_record(museum: str, e: mc.Entry, today: datetime.date) -> dict | None:
    """Entry から保存する事実をまとめる。タイトルか会期が無ければ None(まだ記録しない)。"""
    if not e.title or not e.period_text:
        return None
    per = periods.build_periods(e.period_text, e.period_extra or "", e.ref_year, today)
    if not per:
        return None
    title = mc.clean_title(e.title)[:200]
    # 館のパーサーが overview_facts を通さずに作った値(一覧から取った値など)も、同じ後始末をかける
    f = mc.sanitize_facts(e.facts or {})
    return {
        "museum": museum, "id": e.id, "url": e.url, "title": title, "category": e.category,
        "start": per["start"], "end": per["end"], "end_note": per["end_note"], "parts": per["parts"],
        "period_text": per["text"],
        "venue": f.get("venue"), "closed": f.get("closed"), "hours": f.get("hours"), "fee": f.get("fee"),
        "tentative": mc.tentative(title), "lastmod": e.lastmod,
    }


TRACKED = (("title", "タイトル"), ("start", "開始日"), ("end", "終了日"), ("end_note", "終了日"), ("parts", "前期・後期"),
           ("venue", "会場"))


def merge(old: dict | None, new: dict, today: str, detail_read: bool, initial: bool,
          detail_wins: tuple = ()) -> tuple[dict | None, list[dict]]:
    """保存済みの1件と新しい事実をあわせる。変更が無ければ (None, [])。変化は history に残す。
    個別ページを読まなかった日は、一覧から取れなかった項目(会場・休館日など)を前の値のまま残す。
    detail_wins は、個別ページの値を優先する項目。読まなかった日に一覧の値へ戻さない(次に個別ページを読んだ日に変わる)。"""
    if old is None:
        rec = dict(new)
        rec.update({"first_seen": today, "initial": initial, "detail_on": today if detail_read else None,
                    "updated_on": today, "history": []})
        return rec, []
    rec = dict(old)
    if not detail_read and old.get("detail_on") and detail_wins:
        new = {**new, **{k: old.get(k) for k in detail_wins}}
    for k, v in new.items():
        if k in ("venue", "closed", "hours", "fee") and not detail_read and v is None:
            continue
        if k == "lastmod" and v is None:
            continue
        if k == "parts" and not v and not detail_read and _same_period(old, new):
            # 前期・後期は個別ページにしか無い館がある。読まなかった日に消さない(会期が変わったら古い区切りは残さない)
            continue
        rec[k] = v
    if detail_read:
        rec["detail_on"] = today
    changes = []
    for k, label in TRACKED:
        if k == "venue" and not detail_read and new.get(k) is None:
            continue
        if old.get(k) != rec.get(k):
            changes.append({"field": label, "before": _show(old.get(k), k), "after": _show(rec.get(k), k)})
    # end と end_note は同じ「終了日」なので1つにまとめる
    seen, uniq = set(), []
    for c in changes:
        if c["field"] in seen:
            continue
        seen.add(c["field"])
        if c["field"] == "終了日":
            c = {"field": "終了日", "before": _end_show(old), "after": _end_show(rec)}
        uniq.append(c)
    if uniq:
        rec["history"] = list(old.get("history") or []) + [{"date": today, "changes": uniq}]
        rec["updated_on"] = today
    if rec == old:
        return None, []
    return rec, uniq


def _same_period(a: dict, b: dict) -> bool:
    return all(a.get(k) == b.get(k) for k in ("start", "end", "end_note"))


def _show(v, key):
    if key == "parts":
        return "、".join(f"{p['label']} {p['start']}～{p['end']}" for p in v or []) or "なし"
    return v if v not in (None, "") else "なし"


def _end_show(r: dict) -> str:
    return r.get("end") or r.get("end_note") or "なし"


# ---------------------------------------------------------------------------
# 1館の巡回
# ---------------------------------------------------------------------------

def _call(fn, *args, **kw):
    params = inspect.signature(fn).parameters
    return fn(*args, **{k: v for k, v in kw.items() if k in params})


def parse_detail(mod: ModuleType, html: str, e: mc.Entry, today: datetime.date) -> dict:
    """個別ページから {title?, period_text, period_extra, venue, closed, hours, fee}。館に parse_detail があればそれを使う。"""
    fn = getattr(mod, "parse_detail", None)
    if fn:
        return _call(fn, html, entry=e, today=today) or {}
    facts = mc.overview_facts(mc.html_to_lines(html))
    facts["title"] = mc.og_title(html) or mc.page_title(html)
    return facts


def detail_priority(e: mc.Entry, rec: dict | None, today: datetime.date, refresh_days: int):
    """個別ページを取る理由と優先度(小さいほど先)。取らなくてよければ None。"""
    if not e.need_detail:
        return None
    t = today.isoformat()
    period = periods.parse_period(e.period_text or "", e.ref_year, today) if e.period_text else None
    end = (period or {}).get("end") or (rec or {}).get("end")
    upcoming_or_current = not end or end >= t
    if rec is None:
        return (0 if upcoming_or_current else 3, "new")
    if e.lastmod and rec.get("lastmod") and e.lastmod != rec.get("lastmod"):
        return (1 if upcoming_or_current else 4, "modified")
    if upcoming_or_current and not rec.get("detail_on"):
        return (2, "no-detail")
    if upcoming_or_current and rec.get("detail_on"):
        age = (today - datetime.date.fromisoformat(rec["detail_on"])).days
        if age >= refresh_days:
            return (5, "refresh")
    return None


def crawl_museum(mod: ModuleType, get, store: Store, today: datetime.date, prev_status: dict,
                 detail_budget: int | None = None, backfill: bool = False, initial: bool = False) -> dict:
    """1館を巡回して保存する。歯止めに当たれば CrawlAbort(保存前に判定する)。"""
    m = mod.MUSEUM
    slug = m["slug"]
    ccfg = crawl_cfg()
    known = store.load_museum(slug)
    res = _call(mod.list_entries, get, today, known=known, backfill=backfill)
    entries = res.entries

    # --- 歯止め(一覧) ---
    if not entries:
        raise CrawlAbort("一覧が0件")
    ids = [e.id for e in entries]
    bad = [i for i in ids if not ID_RE.match(i)]
    if bad:
        raise CrawlAbort(f"IDの形が不正: {bad[:3]}")
    if len(set(ids)) != len(ids):
        dup = sorted({i for i in ids if ids.count(i) > 1})
        raise CrawlAbort(f"IDが重複: {dup[:3]}")
    min_entries = int(m.get("min_entries", 1))
    if len(entries) < min_entries:
        raise CrawlAbort(f"一覧の件数が少なすぎます({len(entries)}件 < {min_entries})")
    prev_listed = int(prev_status.get("listed") or 0)
    ratio = float(ccfg.get("drop_ratio", 0.5))
    if not backfill and prev_listed >= 4 and len(entries) < prev_listed * ratio:
        raise CrawlAbort(f"一覧の件数が前回({prev_listed}件)から大きく減りました({len(entries)}件)")

    # --- 個別ページ ---
    budget = int(detail_budget if detail_budget is not None else m.get("detail_per_run", ccfg.get("detail_per_run", 2)))
    refresh_days = int(ccfg.get("refresh_days", 14))
    queue = []
    for i, e in enumerate(entries):
        pr = detail_priority(e, known.get(e.id), today, refresh_days)
        if pr:
            queue.append((pr[0], i, e, pr[1]))
    queue.sort(key=lambda x: (x[0], x[1]))
    detail_read: set[str] = set()
    detail_failed: list[str] = []
    pending = 0
    for n, (_, _, e, why) in enumerate(queue):
        if n >= budget:
            pending = len(queue) - n
            break
        try:
            html = get(e.url)
        except NotFoundError:
            detail_failed.append(f"{e.id}(404)")
            continue
        except (RequestLimitError, RobotsDisallowedError) as ex:
            detail_failed.append(f"{e.id}({ex})")
            pending = len(queue) - n
            break
        try:
            facts = parse_detail(mod, html, e, today)
        except ValueError as ex:
            detail_failed.append(f"{e.id}({ex})")
            continue
        if facts.get("title") and (not e.title or m.get("detail_title_wins")):
            e.title = facts["title"]
        if facts.get("period_text") and (not e.period_text or m.get("detail_period_wins")):
            e.period_text, e.period_extra = facts["period_text"], facts.get("period_extra", "")
        elif facts.get("period_extra") and not e.period_extra:
            e.period_extra = facts["period_extra"]
        e.facts = {**(e.facts or {}), **{k: facts.get(k) for k in ("venue", "closed", "hours", "fee")}}
        detail_read.add(e.id)

    # --- 組み立てと歯止め(会期が読めない割合) ---
    built, unreadable = {}, []
    for e in entries:
        rec = build_record(slug, e, today)
        if rec:
            built[e.id] = rec
        elif e.period_text or e.id in detail_read:
            unreadable.append(e.id)
    tried = len(built) + len(unreadable)
    max_ratio = float(ccfg.get("max_unreadable_ratio", 0.5))
    if tried >= 4 and len(unreadable) / tried > max_ratio:
        raise CrawlAbort(f"会期・タイトルが読めない展覧会が多すぎます({len(unreadable)}/{tried}件)。書式が変わった可能性")

    # --- 反映 ---
    t = today.isoformat()
    new_ids, changed = [], []
    writes = []
    wins = (("title", "tentative") if m.get("detail_title_wins") else ()) + \
        (("start", "end", "end_note", "parts", "period_text") if m.get("detail_period_wins") else ())
    for eid, rec in built.items():
        merged, ch = merge(known.get(eid), rec, t, eid in detail_read, initial, wins)
        if merged is None:
            continue
        writes.append(merged)
        if eid not in known:
            new_ids.append(eid)
        elif ch:
            changed.append({"id": eid, "changes": ch})
    for rec in writes:
        store.save(rec)
    dropped = []
    for did in res.drop_ids:
        p = store.path(slug, did)
        if did in known and did not in built and ID_RE.match(did) and p.exists():
            p.unlink()
            dropped.append(did)
    return {"listed": len(entries), "complete": res.complete, "new": new_ids, "changed": changed,
            "details": len(detail_read), "detail_failed": detail_failed, "pending_details": pending,
            "unreadable": unreadable, "notes": list(res.notes), "dropped": dropped}


# ---------------------------------------------------------------------------
# 全館
# ---------------------------------------------------------------------------

def run(mods, getter, store: Store, today: datetime.date, detail_budget: int | None = None,
        backfill: bool = False, initial: bool = False) -> dict:
    status = store.status()
    summary = {"date": today.isoformat(), "museums": {}}
    t = today.isoformat()
    for mod in mods:
        slug = mod.MUSEUM["slug"]
        prev = status.get(slug) or {}
        if mod.MUSEUM.get("paused"):
            # 所有者の判断待ちで巡回を止めている館(403 が出た館など)。リクエストせず、データも変えない
            summary["museums"][slug] = {"status": "paused", "error": f"巡回停止中: {mod.MUSEUM['paused']}", "requests": 0,
                                        "fail_streak": prev.get("fail_streak", 0)}
            continue
        get = getter.for_museum(mod.MUSEUM)
        try:
            r = crawl_museum(mod, get, store, today, prev, detail_budget, backfill, initial)
            prev.update({"last_ok": t, "fail_streak": 0, "last_error": None})
            if not backfill:
                # 件数の急減の基準は毎日の一覧だけ。過去分込みの件数を入れると、翌日から毎回「急減」で止まる
                prev["listed"] = r["listed"]
            summary["museums"][slug] = {"status": "ok", **r}
        except BlockedError as e:
            prev.update({"fail_streak": int(prev.get("fail_streak") or 0) + 1, "last_error": f"blocked: {e}",
                         "last_fail": t})
            summary["museums"][slug] = {"status": "blocked", "error": str(e)}
        except CrawlAbort as e:
            prev.update({"fail_streak": int(prev.get("fail_streak") or 0) + 1, "last_error": f"abort: {e}",
                         "last_fail": t})
            summary["museums"][slug] = {"status": "aborted", "error": str(e)}
        except Exception as e:  # noqa: BLE001  1館の失敗を他館に波及させない
            prev.update({"fail_streak": int(prev.get("fail_streak") or 0) + 1,
                         "last_error": f"error: {type(e).__name__}: {e}", "last_fail": t})
            summary["museums"][slug] = {"status": "error", "error": f"{type(e).__name__}: {e}"}
        status[slug] = prev
        summary["museums"][slug]["requests"] = getattr(getter, "counts", {}).get(slug, 0)
        summary["museums"][slug]["fail_streak"] = prev.get("fail_streak", 0)
    store.save_status(status)
    save_json(store.run_summary_path, summary)
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="展覧会ポチの巡回")
    ap.add_argument("--data-dir", default=str(ROOT / "data"))
    ap.add_argument("--offline", help="保存ページのフォルダ(各館の FIXTURE_MAP を使う。ネットワークなし)")
    ap.add_argument("--only", help="カンマ区切りの館slug")
    ap.add_argument("--today", help="今日の日付(YYYY-MM-DD。テスト用)")
    ap.add_argument("--backfill", action="store_true", help="過去分の一覧も取る(初期データ用)")
    ap.add_argument("--detail-budget", type=int, help="1館あたりの個別ページ取得数の上限を上書き")
    ap.add_argument("--limit-scale", type=float, default=1.0, help="リクエスト上限の倍率(初期データ用)")
    ap.add_argument("--initial", action="store_true", help="初期取り込みとして記録(feed.json の新着に出さない)")
    ap.add_argument("--user-agent", help="UA の上書き(公開前の手元確認用。偽装UAには使わない)")
    args = ap.parse_args(argv)
    if args.user_agent:
        CONFIG.setdefault("crawl", {})["user_agent"] = args.user_agent
    today = datetime.date.fromisoformat(args.today) if args.today else datetime.datetime.now(JST).date()
    mods = load_museums(args.only.split(",") if args.only else None)
    getter = OfflineGetter(args.offline, mods) if args.offline else Getter(limit_scale=args.limit_scale)
    store = Store(args.data_dir)
    summary = run(mods, getter, store, today, args.detail_budget, args.backfill, args.initial)
    ok = 0
    for slug, r in summary["museums"].items():
        if r["status"] == "ok":
            ok += 1
            print(f"{slug}: ok 一覧{r['listed']}件 新規{len(r['new'])} 変更{len(r['changed'])} 個別{r['details']}"
                  f" 保留{r['pending_details']} 読めず{len(r['unreadable'])} req{r['requests']}")
            for d in r["detail_failed"]:
                print(f"::warning::{slug}: 個別ページの取得・解析に失敗: {d}")
        else:
            if r["status"] == "paused":
                print(f"{slug}: {r['error']}")
                continue
            tag = "error" if r["status"] in ("blocked", "error") else "warning"
            print(f"::{tag}::{slug}: {r['status']}(データは変更していません): {r['error']}")
    if ok == 0:
        print("::error::全館で失敗しました")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
