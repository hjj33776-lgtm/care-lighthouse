#!/usr/bin/env python3
"""간병등대(CARE LIGHTHOUSE) 자동 검수 — 정적 문구·법적 고지·수치 독립 검산·화면 조작·폭 넘침·인쇄.

사용:
  python3 work/venture/care_lighthouse/check_lighthouse.py            # 로컬 (index.html + 로컬 서버)
  python3 work/venture/care_lighthouse/check_lighthouse.py --live     # https://lighthouse.pickteller.com/
  python3 work/venture/care_lighthouse/check_lighthouse.py --live https://hjj33776-lgtm.github.io/care-lighthouse/
"""
from __future__ import annotations

import functools
import http.server
import math
import os
import pathlib
import re
import socketserver
import sys
import threading
import urllib.request

os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/workspace/.pw-browsers")
os.environ.setdefault("LD_LIBRARY_PATH", "/workspace/.libs/root/usr/lib/x86_64-linux-gnu")
os.environ.setdefault("TMPDIR", "/workspace/tmp/pw")
os.environ.setdefault("FONTCONFIG_FILE", "/workspace/work/venture/fonts.conf")
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent
PORT = 8968
LIVE = "https://lighthouse.pickteller.com/"

# ── 독립 참조 모델 (정부안 수치를 이 스크립트에서 따로 계산) ──────────────
TIERS = {1: 85873, 2: 73605, 3: 64404, 4: 57248}
MGMT = 2193
FREE, STEPD, CUT, CUTMAX, UP1, UP2, CAP = 120, 60, 2.5, 5, 5, 10, 70


def jround(x: float) -> int:
    return int(math.floor(x + 0.5))


def step_of(day: int) -> int:
    if day <= FREE:
        return 0
    return (day - FREE - 1) // STEPD + 1


def red_of(step: int) -> float:
    return min(step, CUTMAX) * CUT


def rate_of(step: int, base: int, cov: str) -> int:
    if cov == "medical":
        return base
    if step <= 0:
        return base
    inc = step * UP1 if step <= 2 else 2 * UP1 + (step - 2) * UP2
    return min(CAP, base + inc)


def daily(day: int, tier: int, base: int, cov: str = "general"):
    st = step_of(day)
    red = red_of(st)
    fee_milli = TIERS[tier] * (1000 - int(round(red * 10)))
    total_milli = fee_milli + MGMT * 1000
    r = rate_of(st, base, cov)
    p_milli = (total_milli * r + 50) // 100
    return dict(step=st, red=red, fee=(fee_milli + 500) // 1000, rate=r, patient=(p_milli + 500) // 1000,
                patient_milli=p_milli, total=(total_milli + 500) // 1000)


def month_of(m: int, tier: int, base: int, cov: str = "general") -> int:
    s = sum(daily(d, tier, base, cov)["patient_milli"] for d in range((m - 1) * 30 + 1, m * 30 + 1))
    return (s + 500) // 1000


def cum_of(n: int, tier: int, base: int, cov: str = "general") -> int:
    s = sum(daily(d, tier, base, cov)["patient_milli"] for d in range(1, n + 1))
    return (s + 500) // 1000


# ── 결과 기록 ────────────────────────────────────────────────────────────
class Report:
    def __init__(self):
        self.passed = 0
        self.failed = []

    def check(self, cond: bool, name: str, detail: str = ""):
        if cond:
            self.passed += 1
        else:
            self.failed.append(f"{name}" + (f" — {detail}" if detail else ""))


# ── 정적 검사 ────────────────────────────────────────────────────────────
REQUIRED_PHRASES = [
    "확정 전 정부안", "2026-12-09 공청회", "건강보험정책심의위원회", "이르면 2027 2분기", "참여 병원 공모 전",
    "의료·요양 판단이 아닌", "진료비", "식대", "상급병실료", "미정", "의료급여", "차상위",
    "85,873", "73,605", "64,404", "57,248", "2,193", "59,441", "88,066",
    "356,646", "528,396", "534,969", "792,594", "120일", "240일", "70%", "2.5%", "5%p", "10%p",
    "335곳", "1,272곳", "26.3%", "370만원", "60~90만원",
    "형광",  # placeholder never present? replaced below
]
REQUIRED_PHRASES = [p for p in REQUIRED_PHRASES if p != "형광"]


def static_checks(html: str, rep: Report):
    for p in REQUIRED_PHRASES:
        rep.check(p in html, f"정적: 문구 '{p}'")
    # 법적 고지가 첫 화면·결과·인쇄물 자리 모두에 있는지
    hero = html.split("<!-- ── 딸깍이")[0]
    rep.check("확정 전 정부안(2026-12-09 공청회)" in hero, "정적: 히어로에 확정 전 정부안 고지")
    rep.check("건강보험정책심의위원회 심의 후 확정 · 이르면 2027 2분기" in hero, "정적: 히어로에 건정심·2027 2분기 고지")
    rep.check("참여 병원 공모 전" in hero, "정적: 히어로에 참여 병원 공모 전 고지")
    rep.check("확정 전 정부안" in html.split('class="verdict"')[1].split("</aside>")[0], "정적: 결과 카드에 확정 전 정부안 고지")
    rep.check("확정 전 정부안(2026-12-09 공청회)" in html.split('class="print-only print-head"')[1].split("</div>")[0], "정적: 인쇄 머리말에 정부안 고지")
    # 금지 표현
    for bad in ["보장합니다", "무조건", "100% 확정", "확정된 금액입니다", "복지부 공식"]:
        rep.check(bad not in html, f"정적: 금지 표현 '{bad}' 없음")
    # 외부 요청·추적 없음 (스크립트·링크)
    rep.check(not re.search(r"fetch\s*\(|XMLHttpRequest|sendBeacon|document\.cookie", html), "정적: 네트워크 전송·쿠키 코드 없음")
    rep.check(html.count("localStorage") <= 6, "정적: localStorage는 체크리스트에만 사용", str(html.count("localStorage")))
    hosts = set(re.findall(r"https?://([a-zA-Z0-9._-]+)", html))
    allowed = {"cdn.jsdelivr.net", "lighthouse.pickteller.com", "pickteller.com", "schema.org", "www.korea.kr", "www.mohw.go.kr",
               "www.yna.co.kr", "news.sbs.co.kr", "www.mt.co.kr", "www.newsis.com", "www.healthcarejournal.co.kr",
               "drnews.co.kr", "ootcha.kr", "dailymedi.com", "hbmnews.com", "moneypoint.co.kr", "www.nhis.or.kr",
               "stay.pickteller.com", "care.pickteller.com", "tax.pickteller.com", "forms.pickteller.com",
               "quote.pickteller.com", "payout.pickteller.com", "seller.pickteller.com", "homeshop.pickteller.com",
               "pension.pickteller.com", "chairstack.pickteller.com", "benefit.pickteller.com", "saju.pickteller.com",
               "vitals.pickteller.com", "imo.pickteller.com", "exit.pickteller.com", "jeonse.pickteller.com", "customs.pickteller.com", "rental.pickteller.com", "move.pickteller.com", "alba.pickteller.com", "implant.pickteller.com", "www.w3.org"}
    rep.check(hosts <= allowed, "정적: 링크 호스트가 허용 목록 안", str(sorted(hosts - allowed)))
    rep.check(html.count("pf-tool") >= 23, "정적: 패밀리 바 23칩(22개 도구 + 허브)")
    rep.check('is-here" aria-current="page" href="./" title="간병등대' in html, "정적: 패밀리 바 현재 칩 = 간병등대")
    rep.check("https://stay.pickteller.com/" in html and "https://care.pickteller.com/" in html, "정적: P13 효도영수증·P14 요양갈림길 링크")
    rep.check("https://customs.pickteller.com/" in html, "정적: 패밀리 바에 직구통관체크 링크")


# ── 엔진(JS) 대조 ─────────────────────────────────────────────────────────
ENGINE_JS = r"""
() => {
  const L = window.CareLighthouse;
  if (!L) return {error: 'no api'};
  const out = {step:{}, red:{}, rate:{}, combos:[], days:{}, cums:{}, months:{}};
  [1,120,121,180,181,240,241,300,301,360,361,420,421,480,481,1080].forEach(d => out.step[d] = L.stepOf(d));
  for (let s = 0; s <= 8; s++) {
    out.red[s] = L.reductionPct(s);
    out.rate['20_' + s] = L.ratePct(s, 20, 'general');
    out.rate['30_' + s] = L.ratePct(s, 30, 'general');
    out.rate['20m_' + s] = L.ratePct(s, 20, 'medical');
    out.rate['30m_' + s] = L.ratePct(s, 30, 'medical');
  }
  [1,2,3,4].forEach(tier => [20,30].forEach(rate => {
    const st = {type:'ward', tier, rate, days:30, coverage:'general'};
    const cum = L.buildCum(st);
    const d1 = L.dayInfo(1, st);
    out.combos.push({tier, rate, fee:d1.fee, total:d1.total, daily1:d1.patient, m1: Math.floor((L.monthlyOf(cum,1) + 500) / 1000)});
  }));
  const cases = [
    ['4_30_general', 4, 30, 'general'], ['4_20_general', 4, 20, 'general'],
    ['1_30_general', 1, 30, 'general'], ['1_20_general', 1, 20, 'general'],
    ['2_30_general', 2, 30, 'general'], ['3_20_general', 3, 20, 'general'],
    ['4_30_medical', 4, 30, 'medical'], ['4_20_medical', 4, 20, 'medical'],
    ['4_30_near', 4, 30, 'near']
  ];
  const daysList = [1, 30, 120, 121, 180, 181, 240, 241, 300, 301, 360, 361, 420, 480, 481, 540, 720, 1080];
  cases.forEach(([key, tier, rate, cov]) => {
    const st = {type:'ward', tier, rate, days:30, coverage:cov};
    const cum = L.buildCum(st);
    out.cums[key] = {};
    daysList.forEach(d => out.cums[key][d] = Math.floor((cum[d] + 500) / 1000));
    out.months[key] = [];
    for (let m = 1; m <= 36; m++) out.months[key].push(Math.floor((L.monthlyOf(cum, m) + 500) / 1000));
    out.days[key] = {};
    daysList.forEach(d => { const a = L.dayInfo(d, st); out.days[key][d] = {patient:a.patient, fee:a.fee, rate:a.rate, red:a.red}; });
  });
  return out;
}
"""


def engine_checks(eng: dict, rep: Report):
    if eng.get("error"):
        rep.check(False, "엔진: window.CareLighthouse 접근", eng["error"])
        return
    exp_step = {1: 0, 120: 0, 121: 1, 180: 1, 181: 2, 240: 2, 241: 3, 300: 3, 301: 4, 360: 4,
                361: 5, 420: 5, 421: 6, 480: 6, 481: 7, 1080: 16}
    for d, v in exp_step.items():
        rep.check(eng["step"].get(str(d)) == v, f"경계: stepOf({d}) = {v}", str(eng["step"].get(str(d))))
    for s in range(9):
        rep.check(abs(eng["red"][str(s)] - red_of(s)) < 1e-9, f"경계: 감산 step {s} = {red_of(s)}%", str(eng["red"].get(str(s))))
        for base in (20, 30):
            rep.check(eng["rate"][f"{base}_{s}"] == rate_of(s, base, "general"), f"경계: 부담률 {base}% step {s}", str(eng["rate"].get(f"{base}_{s}")))
            rep.check(eng["rate"][f"{base}m_{s}"] == rate_of(s, base, "medical"), f"경계: 의료급여 부담률 {base}% step {s} (상향 미적용)", str(eng["rate"].get(f"{base}m_{s}")))
    # 4단계 × 20/30% 30일 (공식 보도 수치 포함)
    official = {(1, 20): (528396, 88066), (1, 30): (792594, 88066), (2, 20): (454788, 75798), (2, 30): (682182, 75798),
                (3, 20): (399582, 66597), (3, 30): (599373, 66597), (4, 20): (356646, 59441), (4, 30): (534969, 59441)}
    for c in eng["combos"]:
        key = (c["tier"], c["rate"])
        m1, tot = official[key]
        rep.check(c["total"] == tot, f"수가: {c['tier']}단계 하루 간병수가 {tot}", str(c["total"]))
        rep.check(c["m1"] == m1, f"수가: {c['tier']}단계 {c['rate']}% 30일 {m1}", str(c["m1"]))
        rep.check(c["m1"] == month_of(1, c["tier"], c["rate"]), f"검산: month(1, {c['tier']}, {c['rate']}%)", str(c["m1"]))
    # 구간별 하루·누적·월별 대조
    times = 0
    for key, tier, rate, cov in [("4_30_general", 4, 30, "general"), ("4_20_general", 4, 20, "general"),
                                 ("1_30_general", 1, 30, "general"), ("1_20_general", 1, 20, "general"),
                                 ("2_30_general", 2, 30, "general"), ("3_20_general", 3, 20, "general"),
                                 ("4_30_medical", 4, 30, "medical"), ("4_20_medical", 4, 20, "medical"),
                                 ("4_30_near", 4, 30, "near")]:
        for d_s, got in eng["days"][key].items():
            d = int(d_s)
            e = daily(d, tier, rate, cov)
            times += 1
            rep.check(got["fee"] == e["fee"] and got["rate"] == e["rate"] and got["patient"] == e["patient"] and abs(got["red"] - e["red"]) < 1e-9,
                      f"검산: dayInfo({d}, {key})", f"got={got} exp={e}")
            rep.check(eng["cums"][key][d_s] == cum_of(d, tier, rate, cov), f"검산: 누적 {d}일 {key}",
                      f"{eng['cums'][key][d_s]} vs {cum_of(d, tier, rate, cov)}")
        for m in range(1, 37):
            rep.check(eng["months"][key][m - 1] == month_of(m, tier, rate, cov), f"검산: {m}개월 {key}",
                      f"{eng['months'][key][m - 1]} vs {month_of(m, tier, rate, cov)}")
    # 70% 상한
    rep.check(eng["rate"]["30_5"] == 70 and eng["rate"]["30_6"] == 70 and eng["rate"]["30_7"] == 70, "상한: 30% 기준 361일~ 70%")
    rep.check(eng["rate"]["20_6"] == 70 and eng["rate"]["20_7"] == 70, "상한: 20% 기준 421일~ 70%")
    rep.check(eng["rate"]["30m_7"] == 30 and eng["rate"]["20m_7"] == 20, "예외: 의료급여는 상한 적용 없음(부담률 그대로)")
    # 30% 기준 121~180 = 35% · 181~240 = 40% · 241~300 = 50% · 301~360 = 60% · 361~ = 70%
    rep.check(eng["rate"]["30_1"] == 35 and eng["rate"]["30_2"] == 40 and eng["rate"]["30_3"] == 50
              and eng["rate"]["30_4"] == 60 and eng["rate"]["30_5"] == 70, "부담률 구간(30% 기준)")
    # 기사 예시: 57,248원 · 121~180일 · 감산 -1,431원
    rep.check(eng["days"]["4_30_general"]["121"]["fee"] == 57248 - 1431, "예시: 4단계 121일 간병료 -1,431원",
              str(eng["days"]["4_30_general"]["121"]["fee"]))
    print(f"  · 엔진 대조 {times}개 시점 × 9조건 + 월별 36개월 × 9조건")


# ── 브라우저 검사 ─────────────────────────────────────────────────────────
class Server(socketserver.TCPServer):
    allow_reuse_address = True


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    httpd = Server(("127.0.0.1", PORT), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def num_fmt(n: int) -> str:
    return f"{n:,}원"


def browser_checks(base: str, rep: Report, live: bool):
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--force-color-profile=srgb"])
        ctx = b.new_context(viewport={"width": 1440, "height": 950}, device_scale_factor=1, locale="ko-KR")
        pg = ctx.new_page()
        errs, hosts = [], set()

        def on_req(r):
            u = re.match(r"https?://([^/]+)", r.url)
            if u:
                hosts.add(u.group(1).split(":")[0])
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("request", on_req)
        pg.goto(base, wait_until="load")
        pg.wait_for_timeout(900)

        rep.check(not errs, "브라우저: 콘솔·페이지 오류 0", str(errs[:3]))
        ext = hosts - {"127.0.0.1", "cdn.jsdelivr.net", "lighthouse.pickteller.com", "customs.pickteller.com", "hjj33776-lgtm.github.io"}
        rep.check(not ext, "브라우저: 외부 요청은 웹폰트뿐", str(sorted(ext)))

        # 엔진
        eng = pg.evaluate(ENGINE_JS)
        engine_checks(eng, rep)

        # 기본 화면 수치
        rep.check("534,969" in pg.inner_text("#v-main"), "기본: 30일 본인부담 534,969원", pg.inner_text("#v-main"))
        rep.check(pg.inner_text("#k-month") == "534,969원", "기본: KPI 30일 본인부담", pg.inner_text("#k-month"))
        rep.check(pg.inner_text("#k-day") == "17,832원", "기본: KPI 하루 본인부담", pg.inner_text("#k-day"))
        rep.check(pg.inner_text("#k-total") == "1,783,230원", "기본: KPI 30일 간병수가", pg.inner_text("#k-total"))
        rep.check(pg.inner_text("#k-ins") == "1,248,261원", "기본: KPI 30일 공단 부담", pg.inner_text("#k-ins"))
        rep.check("356,646" in pg.inner_text("#v-alt") and "534,969" in pg.inner_text("#v-alt"), "기본: 20%/30% 함께 표시", pg.inner_text("#v-alt"))
        vch = pg.inner_text(".vchips")
        rep.check("확정 전 정부안" in vch and "건강보험정책심의위원회" in vch or "건정심" in vch, "기본: 결과 칩 법적 고지", vch)
        rep.check("확정 전 정부안" in vch and "참여 병원 공모 전" in vch, "기본: 결과 칩 공모 전 고지")
        rep.check("미정" in pg.inner_text("#cov-hint") or "정부안" in pg.inner_text("#cov-hint"), "기본: 급여 유형 안내")

        # 비교 막대
        cmp_txt = pg.inner_text("#cmp-bars") + pg.inner_text("#cmp-sum")
        rep.check("3,700,000" in pg.inner_text("#cmp-bars"), "비교: 1대1 370만원 막대", pg.inner_text("#cmp-bars")[:80])
        rep.check("600,000" in pg.inner_text("#cmp-bars") and "900,000" in pg.inner_text("#cmp-bars"), "비교: 공동간병 60~90만원 막대")
        rep.check("3,165,031" in pg.inner_text("#cmp-sum"), "비교: 1대1 대비 절감액", pg.inner_text("#cmp-sum"))

        # 조작: 단계 1 + 부담률 20% → 792,594? (1단계 30% 792,594 / 1단계 20% 528,396)
        pg.click('.opt[data-tier="1"]')
        pg.wait_for_timeout(120)
        rep.check("792,594" in pg.inner_text("#v-main"), "조작: 1단계 선택 → 792,594원", pg.inner_text("#v-main"))
        pg.click('.seg-btn[data-rate="20"]')
        pg.wait_for_timeout(120)
        rep.check("528,396" in pg.inner_text("#v-main"), "조작: 20% 선택 → 528,396원", pg.inner_text("#v-main"))
        pg.click('.opt[data-tier="4"]')
        pg.click('.seg-btn[data-rate="30"]')
        pg.wait_for_timeout(120)
        rep.check("534,969" in pg.inner_text("#v-main"), "조작: 4단계·30% 복귀 → 534,969원", pg.inner_text("#v-main"))

        # 조작: 일수 직접 입력 121 → 1일 평균·누적 등 (JS 상태와 대조)
        pg.fill("#days-num", "121")
        pg.wait_for_timeout(150)
        st = pg.evaluate("window.CareLighthouse.state()")
        rep.check(st["days"] == 121, "조작: 입원일수 직접 입력 121", str(st["days"]))
        rep.check(pg.inner_text("#days-out").strip() == "121일", "조작: 121일 표시", pg.inner_text("#days-out"))
        rep.check(pg.inner_text("#st-extra") == num_fmt(cum_of(121, 4, 30) - cum_of(120, 4, 30)), "조작: 121일 120일 초과 추가 부담", pg.inner_text("#st-extra"))
        rep.check(pg.inner_text("#st-total") == num_fmt(cum_of(121, 4, 30)), "조작: 121일 누적 본인부담", pg.inner_text("#st-total"))
        rep.check(pg.inner_text("#st-cum120") == num_fmt(cum_of(120, 4, 30)), "조작: 121일 → 120일까지 누적", pg.inner_text("#st-cum120"))
        rep.check("내 입원 121일" in pg.inner_text(".legend"), "조작: 차트 범례에 내 입원일", pg.inner_text(".legend"))

        # 조작: 칩 360일 → 장기입원 표 now 행 = 301~360일
        pg.click('.qchip[data-days="360"]')
        pg.wait_for_timeout(150)
        now_row = pg.inner_text("#lstable tr.now")
        rep.check("301 ~ 360일" in now_row and "60%" in now_row, "조작: 360일 → 장기입원 표 현재 구간 301~360일·60%", now_row[:80])
        rep.check(pg.inner_text("#st-extra") == num_fmt(cum_of(360, 4, 30) - cum_of(120, 4, 30)), "조작: 360일 초과 부담", pg.inner_text("#st-extra"))
        rep.check(pg.inner_text("#st-cum120") == num_fmt(cum_of(120, 4, 30)), "조작: 360일 → 120일까지 누적", pg.inner_text("#st-cum120"))
        rep.check(pg.inner_text("#st-total") == num_fmt(cum_of(360, 4, 30)), "조작: 360일 누적 본인부담", pg.inner_text("#st-total"))

        # 조작: 급여 유형 의료급여 → 부담률 상향 미적용
        pg.select_option("#coverage", "medical")
        pg.wait_for_timeout(150)
        hint = pg.inner_text("#cov-hint")
        rep.check("상향은 적용하지 않기로" in hint and "미정" in hint, "조작: 의료급여 안내 문구", hint[:60])
        rep.check(pg.inner_text("#st-extra") == num_fmt(cum_of(360, 4, 30, "medical") - cum_of(120, 4, 30, "medical")), "조작: 의료급여 360일 추가 부담(상향 미적용)",
                  pg.inner_text("#st-extra"))
        lrow = pg.inner_text("#lstable tr.now")
        rep.check("30%" in lrow and "상향 미적용" in lrow, "조작: 의료급여 장기입원 표 부담률 30% 유지", lrow[:80])
        pg.select_option("#coverage", "near")
        pg.wait_for_timeout(120)
        rep.check("차상위" in pg.inner_text("#cov-hint") and "미정" in pg.inner_text("#cov-hint"), "조작: 차상위 안내 문구")
        pg.select_option("#coverage", "general")
        pg.wait_for_timeout(120)

        # 조작: 시범 유형 병원형 → 체크리스트 1번 문구 변경
        pg.click('.opt[data-type="hospital"]')
        pg.wait_for_timeout(120)
        rep.check("병원형" in pg.inner_text("#cl-type") and "20곳" in pg.inner_text("#cl-type"), "조작: 병원형 선택 → 체크리스트 문구", pg.inner_text("#cl-type"))
        pg.click('.opt[data-type="ward"]')

        # 조작: 차트 툴팁 (pointermove)
        svg = pg.locator("#chart-svg")
        svg.scroll_into_view_if_needed()
        pg.wait_for_timeout(400)
        box = svg.bounding_box()
        pg.mouse.move(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.45)
        pg.wait_for_timeout(200)
        tip_vis = pg.evaluate("!document.getElementById('tip').hidden")
        tip_txt = pg.inner_text("#tip")
        rep.check(tip_vis and "개월차" in tip_txt and "본인부담률" in tip_txt, "조작: 차트 툴팁 표시", f"{tip_vis} {tip_txt[:60]}")

        # 조작: 리셋
        pg.click("#reset")
        pg.wait_for_timeout(200)
        st = pg.evaluate("window.CareLighthouse.state()")
        rep.check(st == {"type": "ward", "tier": 4, "rate": 30, "days": 30, "coverage": "general"}, "조작: 리셋 → 기본값", str(st))
        rep.check("534,969" in pg.inner_text("#v-main"), "조작: 리셋 후 534,969원")

        # 조작: 체크리스트 저장(localStorage) + 새로고침 후 유지
        pg.check("#cl2")
        pg.wait_for_timeout(120)
        rep.check(pg.inner_text("#cl-count").startswith("1 / 8"), "체크리스트: 1/8 완료", pg.inner_text("#cl-count"))
        ls = pg.evaluate("localStorage.getItem('lighthouse.checks.v1')")
        rep.check(ls is not None and "true" in ls, "체크리스트: localStorage 저장", str(ls))
        pg.reload(wait_until="load")
        pg.wait_for_timeout(600)
        rep.check(pg.is_checked("#cl2"), "체크리스트: 새로고침 후 유지")
        pg.click("#cl-reset")
        pg.wait_for_timeout(120)
        rep.check(pg.inner_text("#cl-count").startswith("0 / 8"), "체크리스트: 비우기", pg.inner_text("#cl-count"))
        pg.evaluate("localStorage.removeItem('lighthouse.checks.v1')")

        # 조작: 조건 링크(해시) — 딥링크 복원
        pg.goto(base + "#v=1&y=h&t=1&r=20&d=240&c=general", wait_until="load")
        pg.wait_for_timeout(500)
        st = pg.evaluate("window.CareLighthouse.state()")
        rep.check(st["type"] == "hospital" and st["tier"] == 1 and st["rate"] == 20 and st["days"] == 240, "해시: 딥링크 복원", str(st))

        # 인쇄 미리보기
        pg.emulate_media(media="print")
        pg.wait_for_timeout(200)
        disp = pg.evaluate("""() => {
          const g = s => getComputedStyle(document.querySelector(s)).display;
          return {top:g('.top'), form:g('.form-panel'), verdict:g('.verdict'), chart:g('.chart-card'), ltable:g('.ltable-wrap'),
                  head:g('.print-head'), mate:g('.pf-mate-wrap'), faq:g('#faq'), prep:g('#prepare'), sources:g('#sources'), foot:g('.foot')};
        }""")
        rep.check(disp["top"] == "none" and disp["form"] == "none" and disp["mate"] == "none" and disp["foot"] == "none" and disp["faq"] == "none" and disp["sources"] == "none",
                  "인쇄: 조작·내비·FAQ·출처·푸터 숨김", str(disp))
        rep.check(disp["verdict"] != "none" and disp["chart"] != "none" and disp["ltable"] != "none" and disp["head"] != "none" and disp["prep"] != "none",
                  "인쇄: 결과·차트·구간표·머리말·체크리스트 표시", str(disp))
        pdf = b.new_context(viewport={"width": 1280, "height": 900}).new_page()
        pdf.goto(base + "#v=1&y=w&t=4&r=30&d=180&c=general", wait_until="load")
        pdf.wait_for_timeout(600)
        pdf.emulate_media(media="print")
        pdf.wait_for_timeout(200)
        pdf_path = ROOT / "screenshots" / ("print_live.pdf" if live else "print_local.pdf")
        pdf.pdf(path=str(pdf_path), format="A4", print_background=True, margin={"top": "0", "bottom": "0", "left": "0", "right": "0"})
        data = pdf_path.read_bytes()
        pages = len(re.findall(rb"/Type\s*/Page[^s]", data))
        rep.check(pages >= 1, "인쇄: PDF 생성", f"{pages}쪽 {len(data)}B")
        print(f"  · 인쇄 PDF: {pdf_path.name} {pages}쪽 {len(data)//1024}KB")
        ctx.close()

        # 폭별 넘침·잘림·콘솔
        for w in (320, 360, 390, 412, 768, 1280, 1440):
            c = b.new_context(viewport={"width": w, "height": 900}, device_scale_factor=1, locale="ko-KR",
                              is_mobile=w < 700, has_touch=w < 700)
            q = c.new_page()
            e2 = []
            q.on("console", lambda m: e2.append(m.text) if m.type == "error" else None)
            q.on("pageerror", lambda e: e2.append(str(e)))
            q.goto(base + "#v=1&y=w&t=4&r=30&d=360&c=general", wait_until="load")
            q.wait_for_timeout(700)
            sw = q.evaluate("document.documentElement.scrollWidth")
            iw = q.evaluate("window.innerWidth")
            rep.check(sw <= iw, f"폭 {w}px: 가로 스크롤 없음", f"scrollWidth={sw} innerWidth={iw}")
            rep.check(not e2, f"폭 {w}px: 콘솔 오류 0", str(e2[:2]))
            over = q.evaluate("""() => {
              const vw = window.innerWidth, bad = [];
              const skip = el => el.closest('.rates-scroll,.ltable-scroll,.tablewrap,.sources-wrap,.skip');
              document.querySelectorAll('body *').forEach(el => {
                if (skip(el)) return;
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden') return;
                const r = el.getBoundingClientRect();
                if (r.width === 0 || r.height === 0) return;
                if (r.right > vw + 1.5 || r.left < -1.5) {
                  const id = el.id ? '#' + el.id : (typeof el.className === 'string' && el.className ? '.' + el.className.split(' ')[0] : el.tagName);
                  bad.push(id + '[' + Math.round(r.left) + ',' + Math.round(r.right) + ']');
                }
              });
              return bad.slice(0, 8);
            }""")
            rep.check(not over, f"폭 {w}px: 화면 밖으로 넘친 요소 0", str(over))
            clipped = q.evaluate("""() => {
              const bad = [];
              document.querySelectorAll('body *').forEach(el => {
                if (el.closest('.rates-scroll,.ltable-scroll,.tablewrap,.sources-wrap,.pf-family')) return;
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden') return;
                if (el.children.length > 0) return;
                if ((cs.overflowX === 'hidden' || cs.overflowX === 'clip') && cs.textOverflow !== 'ellipsis' && el.scrollWidth > el.clientWidth + 1.5) {
                  const id = el.id ? '#' + el.id : (typeof el.className === 'string' && el.className ? '.' + el.className.split(' ')[0] : el.tagName);
                  bad.push(id + ' ' + el.scrollWidth + '>' + el.clientWidth);
                }
              });
              return bad.slice(0, 8);
            }""")
            rep.check(not clipped, f"폭 {w}px: 글자 잘림(overflow hidden) 0", str(clipped))
            # 차트 SVG 존재·viewBox
            vb = q.get_attribute("#chart-svg", "viewBox")
            rep.check(bool(vb), f"폭 {w}px: 차트 SVG 렌더", str(vb))
            c.close()
        b.close()


def main() -> int:
    args = sys.argv[1:]
    live = "--live" in args
    base = LIVE
    if live:
        idx = args.index("--live")
        if len(args) > idx + 1 and args[idx + 1].startswith("http"):
            base = args[idx + 1]
        if not base.endswith("/"):
            base += "/"
    rep = Report()
    if live:
        with urllib.request.urlopen(base, timeout=30) as r:
            html = r.read().decode("utf-8", "replace")
            rep.check(r.status == 200, "라이브: HTTP 200", str(r.status))
    else:
        html = (ROOT / "index.html").read_text(encoding="utf-8")
    static_checks(html, rep)

    httpd = None
    if live:
        browser_checks(base, rep, True)
    else:
        httpd = serve()
        try:
            browser_checks(f"http://127.0.0.1:{PORT}/index.html", rep, False)
        finally:
            httpd.shutdown()

    print(f"\n{'[LIVE] ' if live else '[LOCAL] '}{base}")
    print(f"PASS {rep.passed} / FAIL {len(rep.failed)}")
    for f in rep.failed[:60]:
        print("  FAIL:", f)
    return 1 if rep.failed else 0


if __name__ == "__main__":
    sys.exit(main())
