#!/usr/bin/env python3
"""간병등대(CARE LIGHTHOUSE) 빌드 — index.src.html + assets + 공방 공통 레이어 → index.html.

사용: python3 work/venture/care_lighthouse/build.py
"""
from __future__ import annotations

import datetime
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
import pf_mate as M  # noqa: E402
from brand_marks import mark  # noqa: E402

DOMAIN = "https://lighthouse.pickteller.com/"
HERE = "lighthouse"

# 딸깍공방 23칩(22개 도구 + 허브). 순서·표기는 brand_sync.TOOLS 와 같다.
TOOLS = [
    ("tax", "환급시계", "tax", "TAXCLOCK"),
    ("forms", "서식자판기", "forms", "FORMS"),
    ("quote", "견적방패", "quote", "QUOTE SHIELD"),
    ("payout", "정산저울", "payout", "PAYOUT SCALE"),
    ("seller", "팔면얼마", "seller", "SELLER FEE"),
    ("homeshop", "진짜총액", "homeshop", "REAL PRICE"),
    ("care", "효도영수증", "care", "CARE BENEFIT"),
    ("stay", "요양갈림길", "stay", "CARE FORK"),
    ("pension", "연금 출발선", "pension", "PENSION START"),
    ("chairstack", "ChairStack", "chairstack", "DENTAL STACK"),
    ("lens", "혜택돋보기", "benefit", "BENEFIT LENS"),
    ("saju", "팔자나침반", "saju", "PALJA COMPASS"),
    ("vitals", "건강계기판", "vitals", "VITALS GAUGE"),
    ("imo", "이모딱지", "imo", "IMO DDAKJI"),
    ("exit", "퇴사나침반", "exit", "EXIT COMPASS"),
    ("lighthouse", "간병등대", "lighthouse", "CARE LIGHTHOUSE"),
    ("jeonse", "전세문턱", "jeonse", "JEONSE THRESHOLD"),
    ("customs", "직구통관체크", "customs", "CUSTOMS PASS"),
    ("rental", "보편문턱", "rental", "RENTAL THRESHOLD"),
    ("alba", "알바보험돋보기", "alba", "ALBA INSURANCE"),
    ("relocate", "이전수당", "move", "RELOCATE BENEFIT"),
    ("implant", "임플란트 문턱", "implant", "IMPLANT GATE"),
    ("hub", "딸깍공방", "pickteller.com", "PICKTELLER LAB"),
]

MATE_LINE = ("병원형·병동형, 간병인 배치, 본인부담률 20/30%, 입원일수만 고르면 <b>30일 본인부담</b>과 "
             "<b>120일 넘은 뒤의 부담 곡선</b>을 계산해 줄게요. 슬라이더를 움직여 보세요")
MATE_NOTE = ("2026-12-09 공청회 <b>확정 전 정부안</b>이에요. 건정심 심의 후 확정 · 이르면 2027 2분기 · 참여 병원 공모 전. "
             "의료·요양 판단이 아닌 참고용이에요.")
MATE_WORDS = [
    ("간병급여", "요양병원 <b>간병비</b>를 건강보험에서 대신 내주는 것. 2027년 시범사업으로 시작하는 <b>정부안</b>이에요."),
    ("간병수가", "하루 기준으로 매기는 값. <b>간병료</b>(간병인 몫) + <b>간병관리료</b>(전담간호사·교육·관리 몫)로 이뤄져요."),
    ("간병료", "간병인 1명이 맡는 환자 수에 따라 <b>4단계</b>로 달라요. 1:1.2 이하일 때 가장 비싸고(<b>85,873원</b>), 1:1.6~1.8이면 <b>57,248원</b>이에요."),
    ("간병관리료", "전담간호사 인건비·교육·행정 비용. 하루 <b>2,193원</b>으로 모든 단계 공통이에요."),
    ("본인부담률", "병원비 중 <b>환자가 내는 비율</b>. 정부안은 <b>20~30%</b>를 제시했고 공론화로 최종 결정한다고 했어요."),
    ("1:1.2 (간병인 1인당 환자 수)", "간병인 한 명이 평균 몇 명을 돌보는지를 나타내는 비율. 숫자가 <b>작을수록 촘촘하게</b> 돌보는 것이라 수가가 높아요."),
    ("장기입원 부담률 상향", "입원 <b>120일을 넘기면</b> 60일마다 본인부담률이 <b>5%p</b>(240일 넘으면 <b>10%p</b>)씩 올라 <b>최대 70%</b>에서 멈춰요."),
    ("간병료 감산", "120일을 넘기면 60일마다 간병료가 <b>2.5%씩</b> 줄어요. <b>5단계까지(최대 −12.5%)</b> 줄고, 간병관리료는 그대로예요."),
    ("병원형", "요양병원 <b>전체 입원병상</b>이 대상인 모형. 2027년 <b>20곳</b>. 전문특화형·의료집중형으로 나뉘어요."),
    ("병동형", "병원 안에 물리적으로 나눈 <b>전담병동</b>(20병상 이상·4~6인실)에서만 하는 모형. 2027년 <b>315곳</b>."),
    ("환자분류 (최고도·고도)", "요양병원 환자를 의료 필요도로 나눈 것. <b>2027년엔 최고도·고도</b>와 통합판정 요양병원군이 대상이고, 2028년부터 중도 일부로 넓혀요."),
    ("의료급여·차상위", "기초생활수급자·차상위 등. <b>추가로 깎아주는</b> 안이지만 비율은 <b>미정</b>이에요. 의료급여는 장기입원 부담률 상향을 적용하지 않아요."),
]


def family_bar(indent: str = "    ") -> str:
    rows = [f'{indent}<nav class="pf-family" aria-label="딸깍공방 무료 도구">']
    for key, name, sub, en in TOOLS:
        here = key == HERE
        if here:
            rows.append(f'{indent}  <a class="pf-tool is-here" aria-current="page" href="./" title="{name} — 간병등대">')
        elif key == "hub":
            rows.append(f'{indent}  <a class="pf-tool" target="_blank" rel="noopener" href="https://pickteller.com/" title="딸깍공방 — pickteller.com">')
        else:
            rows.append(f'{indent}  <a class="pf-tool" target="_blank" rel="noopener" href="https://{sub}.pickteller.com/" title="{name} — {sub}.pickteller.com">')
        rows.append(f'{indent}    <span class="pf-mark" aria-hidden="true">{mark(key, 30, suffix="nav")}</span>')
        rows.append(f'{indent}    <span class="pf-txt"><b>{name}</b><i>{en}</i></span>')
        rows.append(f"{indent}  </a>")
    rows.append(f"{indent}</nav>")
    return "\n".join(rows)


def main() -> int:
    src = (ROOT / "index.src.html").read_text(encoding="utf-8")
    css = (ROOT / "assets" / "app.css").read_text(encoding="utf-8")
    js = (ROOT / "assets" / "app.js").read_text(encoding="utf-8")
    mate = M.guide(MATE_LINE, note=MATE_NOTE, c1="#C98A22", c2="#F5C55A", sfx="lh") + "\n" + \
        M.words(MATE_WORDS, sfx="lh", c1="#C98A22", lead="어려운 용어 12개를 한 줄로 풀었습니다.")
    out = src
    out = out.replace("__APP_CSS__", css)
    out = out.replace("__PF_MATE_CSS__", M.CSS)
    out = out.replace("__PF_MOTION__", M.MOTION_JS)
    out = out.replace("__APP_JS__", js)
    out = out.replace("<!--PF_MATE-->", '<div class="pf-mate-wrap no-print">\n' + mate + "\n</div>")
    out = out.replace("<!--PF_BRAND_MARK-->", mark("lighthouse", 34, suffix="hd"))
    out = out.replace("<!--PF_FAMILY-->", family_bar())
    for ph in ("__APP_CSS__", "__APP_JS__", "<!--PF_MATE-->", "<!--PF_FAMILY-->", "<!--PF_BRAND_MARK-->", "__PF_MATE_CSS__"):
        if ph in out:
            raise SystemExit(f"자리표시자 남음: {ph}")
    (ROOT / "index.html").write_text(out, encoding="utf-8")

    (ROOT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {DOMAIN}sitemap.xml\n", encoding="utf-8")
    today = datetime.date.today().isoformat()
    (ROOT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f'  <url>\n    <loc>{DOMAIN}</loc>\n    <lastmod>{today}</lastmod>\n'
        '    <changefreq>weekly</changefreq>\n    <priority>1.0</priority>\n  </url>\n</urlset>\n',
        encoding="utf-8")
    (ROOT / ".nojekyll").write_text("", encoding="utf-8")
    print(f"index.html {len(out)/1024:.1f}KB · 패밀리 칩 {len(TOOLS)}개 · 용어 {len(MATE_WORDS)}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
