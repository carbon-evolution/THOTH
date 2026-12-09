"""Rules added by the APAC incident audit (issue #10)."""
from cybernews import insights as I
from cybernews.classify import EntityMatcher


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
