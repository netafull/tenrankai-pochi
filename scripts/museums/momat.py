"""東京国立近代美術館。

一覧: WordPress REST /wp-json/wp/v2/exhibition を更新日時(modified)の新しい順に20件。1リクエスト。
本文の「会期」「休館日」「開館時間」「観覧料」「会場」の欄から事実だけを取る(本文は保存しない)。個別ページは取らない。
区分は exhibition_type(企画展・所蔵作品展・コレクションによる小企画)。
過去分(--backfill)は50件ずつ全ページ。ID: 公式URLの末尾(例 572・r8-2)。
"""
import museum_common as mc  # noqa: F401
from museums import _wprest

MUSEUM = {
    "slug": "momat", "name": "東京国立近代美術館", "short": "東京国立近代美術館", "pref": "東京都", "city": "千代田区",
    "area": "竹橋", "address": "東京都千代田区北の丸公園3-1",
    "official_url": "https://www.momat.go.jp/", "base_url": "https://www.momat.go.jp",
    "list_url": "https://www.momat.go.jp/exhibitions",
    "kind": "国立", "order": 30, "max_requests_per_run": 3, "min_entries": 5,
    "source_note": "公式サイトの展覧会データ(WordPress REST)",
    # 2026-12-24 の初期取り込み中、個別ページ(/exhibitions/572)で HTTP 403。回避せず止め、再開は所有者の判断(消せば再開)
    "paused": "2026-12-24 に403が出たため。再開は所有者の判断",
}
API = "https://www.momat.go.jp/wp-json/wp/v2/exhibition"
TYPES = {100: "企画展", 101: "所蔵作品展", 253: "コレクションによる小企画"}
FIXTURE_MAP = {_wprest.list_url(API, 20): "momat-rest.json"}


def list_entries(get, today, backfill=False):
    return _wprest.crawl(get, API, 20, backfill, TYPES, "https://www.momat.go.jp/exhibitions/")
