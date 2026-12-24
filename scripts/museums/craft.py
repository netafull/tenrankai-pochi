"""国立工芸館(石川県金沢市。東京国立近代美術館の工芸館が2020年に移転)。

一覧: WordPress REST /craft-museum/wp-json/wp/v2/exhibition を更新日時の新しい順に20件。1リクエスト。
本文の開催概要の欄から事実だけを取る(本文は保存しない)。個別ページは取らない。過去分(--backfill)は全ページ。
ID: 公式URLの末尾。
"""
import museum_common as mc  # noqa: F401
from museums import _wprest

MUSEUM = {
    "slug": "craft", "name": "国立工芸館", "short": "国立工芸館", "pref": "石川県", "city": "金沢市",
    "area": "金沢", "address": None,  # 番地は公式ページで未確認
    "official_url": "https://www.momat.go.jp/craft-museum/", "base_url": "https://www.momat.go.jp",
    "list_url": "https://www.momat.go.jp/craft-museum/exhibitions",
    "kind": "国立", "order": 35, "max_requests_per_run": 3, "min_entries": 2,
    "source_note": "公式サイトの展覧会データ(WordPress REST)",
    # 東京国立近代美術館(momat)と同じホスト www.momat.go.jp。momat で403が出たため同じ扱いで巡回だけ止める
    # (取り込み済みのデータは残す。残すか・再開するかは所有者の判断。消せば再開)
    "paused": "2026-12-24 に同じホスト(www.momat.go.jp)の東京国立近代美術館で403が出たため。再開は所有者の判断",
}
API = "https://www.momat.go.jp/craft-museum/wp-json/wp/v2/exhibition"
FIXTURE_MAP = {_wprest.list_url(API, 20): "craft-rest.json"}


def list_entries(get, today, backfill=False):
    return _wprest.crawl(get, API, 20, backfill, None, "https://www.momat.go.jp/craft-museum/exhibitions/")
