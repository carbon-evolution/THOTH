"""Rules added by the APAC incident audit (issues #10 and #11)."""
import io
import json
import zipfile
from types import SimpleNamespace

import pytest

from cybernews import insights as I
from cybernews.classify import Classifier, EntityMatcher
from cybernews.fetchers import dart


def test_full_width_latin_matches_ascii_alias():
    m = EntityMatcher([{"id": "kddi", "name": "KDDI", "aliases": ["KDDI"]},
                       {"id": "msad", "name": "MS&AD", "aliases": ["MS&AD"]}])
    assert m.find("ＫＤＤＩ、パスワード762万件流出") == ["kddi"]
    assert m.find("ＭＳ＆ＡＤ、不正アクセスで情報漏えい") == ["msad"]


def test_bilingual_outlet_names_are_one_outlet():
    assert I._outlet_key("데일리시큐 Dailysecu") == I._outlet_key("데일리시큐")
    assert I._outlet_key("IT Chosun") == I._outlet_key("IT조선")
    assert I._outlet_key("ZDNet Korea") == I._outlet_key("지디넷코리아")
    for name in ("KBS 뉴스", "SBS Biz", "iThome 資安"):  # unchanged keys
        assert I._outlet_key(name) == I._outlet_key(name).casefold()
    assert I._outlet_key("SBS Biz") != I._outlet_key("SBS")


def test_denials_and_capability_talk_are_not_incidents():
    for t in ("SingNet e-mail service disrupted over configuration issues; no cyberattack: Singtel",
              "Outage was not caused by a cyber-attack, bank says",
              "Gangguan layanan bukan akibat serangan siber",
              "AI 模型可能削弱網絡攻擊能力"):
        assert I.NOT_INCIDENT.search(t), t
    for t in ("Minister wouldn't rule out cyberattack behind outage", "Zero1 reports data breach"):
        assert not I.NOT_INCIDENT.search(t), t


def test_victim_verbs_in_apac_languages():
    for t in ("ข้อมูลผู้โดยสารการบินไทยถูกแฮ็ก", "Ngân hàng bị lộ dữ liệu khách hàng", "Toyota Indonesia Diserang Hacker",
              "85.000 Data Nasabah UOB-Kay Hian Bobol", "八達通遭網攻", "JoyRide na-hack"):
        assert I.VICTIM.search(t), t


def test_flags_is_a_disclosure_verb():
    assert I.DISCLOSED.search("Intellect Design Arena flags cyber attack on its systems")


def test_security_officer_change_filing_is_not_an_incident():
    assert I.FILING_NOT_INCIDENT.search("興采(4433) 公告本公司資訊安全主管異動")
    assert not I.FILING_NOT_INCIDENT.search("黑松(1234) 說明本公司線上商店平台委外服務廠商資安事件")


def test_tdnet_incident_notice_is_a_filing():
    t = "ニトリホールディングス[9843]：当社システムへの不正アクセスによる個人情報漏えいに関するお知らせ 2026年11月9日(適時開示)"
    m = I.TDNET.search(t)
    assert m and m["name"] == "ニトリホールディングス" and m["code"] == "9843"
    assert I.TDNET_INCIDENT.search(t) and I.TDNET_NOTICE.search(t)
    earnings = "ニトリホールディングス[9843]：2027年3月期 第2四半期決算短信 2026年11月9日(適時開示)"
    assert I.TDNET.search(earnings) and not I.TDNET_INCIDENT.search(earnings)
    assert I.FILER_TICKER.search("大聯大(3702) 重大訊息：本公司發生網路資安事件").group(1) == "3702"


# --- issue #11 ---

def test_broker_notes_on_who_gains_from_hacking_are_not_incidents():
    for t in ("메리츠證 “삼성SDS, AI 해킹에 보안 테마 수혜주로… 목표가 32만원”", "SK하이닉스, 저전력 D램 안전·보안 인증 획득",
              "SK쉴더스, 법무법인 동인과 MOU…“해킹 사고 대응 연계”", "양자암호 통신망 실증 착수"):
        assert I.NOT_INCIDENT.search(t), t
    for t in ("우리은행 전산망 뚫려…직원 1만 3437명 정보 유출", "Seymour council hit by ransomware", "Mountain View hospital breach"):
        assert not I.NOT_INCIDENT.search(t), t


def test_a_count_glued_to_a_name_does_not_hide_it():
    m = EntityMatcher([{"id": n.lower(), "name": n, "aliases": [n]} for n in ("DHC", "GMO", "KDDI", "COBOL", "WLX")])
    assert m.find("不正アクセスで漏えい拡大…ＤＨＣ１９１１万件など") == ["dhc"]
    assert m.find("GMO5,000円…情報漏えいの「お詫び」") == ["gmo"]
    assert m.find("KDDI2万件情報流出か") == ["kddi"]
    for product in ("COBOL2002 Developerの脆弱性", "ヤマハ「WLX202」は使用を停止", "WLX202 2万台"):
        assert m.find(product) == [], product


def test_hacked_to_death_is_not_cyber_news():
    c = Classifier({"en": {"cyberattack": ["hacked", "hackers"]}}, {"cyberattack": 3})
    for t in ("Journalist hacked to death in Bangladesh", "Serial killer who hacked 38 people to death arrested",
              "Husband hacked her to death"):
        assert c.classify(t).categories == {}, t
    for t in ("Bank hacked, customers bored to tears", "Hospital hacked. Patients close to death moved"):
        assert c.classify(t).categories, t


class _Dart:
    """OpenDART as it answered for LG Energy Solution on 2026-12-07: only the text names the attack."""
    ROWS = [("1", "LG에너지솔루션", "생산중단"), ("2", "다른회사", "생산중단"), ("3", "셋째", "현금ㆍ현물배당결정"),
            ("4", "넷째", "생산중단(자회사의 주요경영사항)")]
    broken = 0
    TEXT = {"1": "4. 생산중단사유 2026년 12월 6일 새벽 외부로부터의 사이버 공격 확인 후 생산활동 중단", "2": "4. 생산중단사유 정기 보수"}

    def __init__(self):
        self.r, self.opened = self, []
        self.memo = {}

    def set(self, k, v, ex=None):
        self.memo[k] = v.encode()

    def get(self, url, timeout=None):
        if url.startswith("cn:dart:"):
            return self.memo.get(url)
        if "document.xml" in url:
            no = url.rsplit("rcept_no=", 1)[1]
            self.opened.append(no)
            if self.broken:
                self.broken -= 1
                raise TimeoutError("slow")
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr("a.xml", self.TEXT[no])
            return SimpleNamespace(body=buf.getvalue())
        rows = [{"rcept_no": n, "corp_name": c, "report_nm": t, "rcept_dt": "20261207"} for n, c, t in self.ROWS]
        return SimpleNamespace(body=json.dumps({"status": "000", "total_page": 1, "list": rows}))


def test_dart_reads_production_halts_and_opens_each_filing_once(monkeypatch):
    monkeypatch.setenv("DART_API_KEY", "k")
    http, src = _Dart(), SimpleNamespace(timeout=None)
    for _ in range(2):
        [it] = dart.fetch(src, http, None)
        assert it["title"] == "LG에너지솔루션 공시: 생산중단" and "사이버 공격" in it["summary"]
    assert http.opened == ["1", "2"]


def test_dart_survives_a_slow_document_and_tries_it_again(monkeypatch):
    monkeypatch.setenv("DART_API_KEY", "k")
    http, src = _Dart(), SimpleNamespace(timeout=None)
    http.broken = 1
    assert dart.fetch(src, http, None) == []
    assert len(dart.fetch(src, http, None)) == 1
    monkeypatch.setattr(dart, "MAX_FAILED", 0)
    http.memo, http.broken = {}, 1
    with pytest.raises(RuntimeError, match="slow"):
        dart.fetch(src, http, None)
