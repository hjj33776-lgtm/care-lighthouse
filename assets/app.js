/* 간병등대 CARE LIGHTHOUSE — 2027 요양병원 간병급여 시범사업 본인부담·장기입원 계산기
   확정 전 정부안(보건복지부 2026-12-09 공청회) 기준.
   서버 전송 0 · 로그인 0 · 외부 요청은 웹폰트뿐. 체크리스트만 이 브라우저(localStorage)에 저장. */
(function () {
  'use strict';

  /* ── 정부안 수치 (2026-12-09 공청회) ─────────── */
  var D = {
    TIERS: [
      { n: 1, ratio: '1:1.2 이하', sub: '간병인 1인당 환자 1.2명 이하 · 3교대 기준 4.32명', fee: 85873 },
      { n: 2, ratio: '1:1.2 초과 ~ 1:1.4 이하', sub: '간병인 1인당 환자 1.4명 이하 · 3교대 기준 5.04명', fee: 73605 },
      { n: 3, ratio: '1:1.4 초과 ~ 1:1.6 이하', sub: '간병인 1인당 환자 1.6명 이하 · 3교대 기준 5.76명', fee: 64404 },
      { n: 4, ratio: '1:1.6 초과 ~ 1:1.8 이하', sub: '간병인 1인당 환자 1.8명 이하 · 3교대 기준 6.48명', fee: 57248 }
    ],
    MGMT: 2193,          // 간병관리료 (하루, 모든 단계 공통)
    FREE_DAYS: 120,      // 장기입원 기준
    STEP_DAYS: 60,       // 60일 단위
    CUT_PER_STEP: 2.5,   // 간병료 2.5% 감산 (60일마다, 5단계까지)
    CUT_MAX_STEPS: 5,    // 최대 12.5%
    UP1: 5,              // 부담률 +5%p (120일 초과 ~ 240일까지 60일마다)
    UP2: 10,             // 부담률 +10%p (240일 초과부터 60일마다)
    CAP: 70,             // 부담률 상한 70%
    MAX_DAYS: 1080,      // 36개월
    PRIVATE: { sharedLow: 600000, sharedHigh: 900000, oneToOne: 3700000 }
  };

  var DEFAULT = { type: 'ward', tier: 4, rate: 30, days: 30, coverage: 'general' };
  var state = { type: DEFAULT.type, tier: DEFAULT.tier, rate: DEFAULT.rate, days: DEFAULT.days, coverage: DEFAULT.coverage };
  var CHECK_KEY = 'lighthouse.checks.v1';
  var CHECK_TOTAL = 8;

  function $(id) { return document.getElementById(id); }
  function won(n) { return Math.round(n).toLocaleString('ko-KR') + '원'; }
  function comma(n) { return Math.round(n).toLocaleString('ko-KR'); }
  function pctStr(n) { return (Math.round(n * 10) / 10).toString(); }
  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

  /* ── 계산 엔진 ───────────────────────────────── */
  function stepOf(day) {
    if (day <= D.FREE_DAYS) return 0;
    return Math.floor((day - D.FREE_DAYS - 1) / D.STEP_DAYS) + 1;
  }
  function reductionPct(step) { return Math.min(step, D.CUT_MAX_STEPS) * D.CUT_PER_STEP; }
  function ratePct(step, base, coverage) {
    if (coverage === 'medical') return base;       // 의료급여: 부담률 상향 미적용 (정부안)
    if (step <= 0) return base;
    var inc = step <= 2 ? step * D.UP1 : 2 * D.UP1 + (step - 2) * D.UP2;
    return Math.min(D.CAP, base + inc);
  }
  function dayInfo(day, st) {
    st = st || state;
    var tier = D.TIERS[st.tier - 1];
    var step = stepOf(day);
    var red = reductionPct(step);
    /* 1원 = 1000 밀리원 정수 계산 — 부동소수 오차 없이 누적·반올림 */
    var feeMilli = tier.fee * (1000 - Math.round(red * 10));
    var totalMilli = feeMilli + D.MGMT * 1000;
    var rate = ratePct(step, st.rate, st.coverage);
    var patientMilli = Math.floor((totalMilli * rate + 50) / 100);
    var fee = Math.floor((feeMilli + 500) / 1000);
    var total = Math.floor((totalMilli + 500) / 1000);
    var patient = Math.floor((patientMilli + 500) / 1000);
    return { step: step, red: red, fee: fee, feeMilli: feeMilli, mgmt: D.MGMT, total: total, totalMilli: totalMilli,
      rate: rate, patient: patient, patientMilli: patientMilli, insurer: total - patient };
  }
  function buildCum(st) {
    var cum = new Array(D.MAX_DAYS + 1); cum[0] = 0;
    var cache = {};
    for (var d = 1; d <= D.MAX_DAYS; d++) {
      var s = stepOf(d);
      var info = cache[s] || (cache[s] = dayInfo(d, st));
      cum[d] = cum[d - 1] + info.patientMilli;
    }
    return cum;
  }
  function monthlyOf(cum, m) { return cum[m * 30] - cum[(m - 1) * 30]; }
  function rMilli(x) { return Math.floor((x + 500) / 1000); }

  /* ── 차트 ──────────────────────────────────── */
  var chartMeta = { W: 660, H: 300, padL: 58, padR: 14, padT: 20, padB: 34, mMax: 36, Y: null, Hpx: 0 };
  function niceStep(x) {
    var pow = Math.pow(10, Math.floor(Math.log(x) / Math.LN10));
    var f = x / pow;
    var n = f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10;
    return n * pow;
  }
  function axisLabel(v) {
    if (v === 0) return '0';
    var man = v / 10000;
    return (Math.abs(man - Math.round(man)) < 0.05 ? String(Math.round(man)) : man.toFixed(1)) + '만';
  }

  function renderChart(st, cum, info0) {
    var small = (window.innerWidth || 1280) < 560;
    var W = small ? 400 : 660, H = small ? 248 : 300;
    var padL = small ? 44 : 58, padR = small ? 10 : 14, padT = small ? 16 : 20, padB = small ? 28 : 34;
    var mMax = 36, fs = small ? 10 : 10.8;
    var vals = [0];
    var vmax = 0;
    for (var m = 1; m <= mMax; m++) { vals[m] = rMilli(monthlyOf(cum, m)); if (vals[m] > vmax) vmax = vals[m]; }
    var tick = niceStep(Math.max(vmax, 50000) / 4);
    var ymax = Math.ceil(vmax / tick) * tick;
    if (ymax - vmax < tick * 0.12) ymax += tick;
    var ticks = [];
    for (var t = 0; t <= ymax + 1; t += tick) { ticks.push(t); if (t >= ymax - 1) break; }

    function X(mm) { return padL + (mm / mMax) * (W - padL - padR); }
    function Y(v) { return padT + (1 - v / ymax) * (H - padT - padB); }

    var grid = '', yl = '';
    for (var i = 0; i < ticks.length; i++) {
      var v = ticks[i], y = Y(v);
      grid += '<line x1="' + padL + '" y1="' + y.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + y.toFixed(1) +
        '" stroke="rgba(20,32,58,' + (v === 0 ? '.22' : '.08') + ')" stroke-width="1"/>';
      yl += '<text x="' + (padL - 7) + '" y="' + (y + 3.6).toFixed(1) + '" text-anchor="end" font-size="' + fs + '" fill="#6E7E99">' + axisLabel(v) + '</text>';
    }

    var xSteps = small ? [0, 12, 24, 36] : [0, 6, 12, 18, 24, 30, 36];
    var xl = '';
    for (var k = 0; k < xSteps.length; k++) {
      var mk = xSteps[k];
      xl += '<text x="' + X(mk).toFixed(1) + '" y="' + (H - 8) + '" text-anchor="' + (mk === 0 ? 'start' : mk === mMax ? 'end' : 'middle') +
        '" font-size="' + fs + '" fill="#6E7E99">' + (mk === mMax ? mk + '개월' : mk === 0 ? '0' : String(mk)) + '</text>';
    }

    /* 계단 경로 */
    var dpath = 'M' + X(0).toFixed(1) + ' ' + Y(vals[1]).toFixed(1);
    for (var mm = 1; mm <= mMax; mm++) {
      dpath += ' H' + X(mm).toFixed(1);
      if (mm < mMax) dpath += ' V' + Y(vals[mm + 1]).toFixed(1);
    }
    var area = dpath + ' L' + X(mMax).toFixed(1) + ' ' + Y(0).toFixed(1) + ' L' + X(0).toFixed(1) + ' ' + Y(0).toFixed(1) + ' Z';

    /* 기준선: 기존 공동간병 60~90만원 */
    var refs = '';
    var priv = D.PRIVATE;
    if (priv.sharedLow < ymax) {
      refs += '<line x1="' + padL + '" y1="' + Y(priv.sharedLow).toFixed(1) + '" x2="' + (W - padR) + '" y2="' + Y(priv.sharedLow).toFixed(1) +
        '" stroke="#C9A96A" stroke-width="1.1" stroke-dasharray="4 4"/>' +
        (small ? '' : '<text x="' + (padL + 4) + '" y="' + (Y(priv.sharedLow) - 4).toFixed(1) + '" font-size="' + (fs - 0.6) + '" fill="#9A7B3E">공동간병 하한 60만</text>');
    }
    if (priv.sharedHigh < ymax) {
      refs += '<line x1="' + padL + '" y1="' + Y(priv.sharedHigh).toFixed(1) + '" x2="' + (W - padR) + '" y2="' + Y(priv.sharedHigh).toFixed(1) +
        '" stroke="#C9A96A" stroke-width="1.1" stroke-dasharray="4 4"/>' +
        (small ? '' : '<text x="' + (padL + 4) + '" y="' + (Y(priv.sharedHigh) - 4).toFixed(1) + '" font-size="' + (fs - 0.6) + '" fill="#9A7B3E">공동간병 상한 90만</text>');
    }

    /* 120일 · 240일 경계선 */
    var marks = '';
    marks += '<line x1="' + X(4).toFixed(1) + '" y1="' + padT + '" x2="' + X(4).toFixed(1) + '" y2="' + (H - padB) + '" stroke="#C4623F" stroke-opacity=".5" stroke-width="1.2" stroke-dasharray="3 4"/>';
    marks += '<text x="' + (X(4) + 4).toFixed(1) + '" y="' + (padT + 10) + '" font-size="' + (fs - 0.4) + '" font-weight="700" fill="#B4502E">120일</text>';
    marks += '<line x1="' + X(8).toFixed(1) + '" y1="' + padT + '" x2="' + X(8).toFixed(1) + '" y2="' + (H - padB) + '" stroke="#C4623F" stroke-opacity=".38" stroke-width="1.2" stroke-dasharray="3 4"/>';
    marks += '<text x="' + (X(8) + 4).toFixed(1) + '" y="' + (padT + 10) + '" font-size="' + (fs - 0.4) + '" font-weight="700" fill="#B4502E">240일</text>';

    /* 내 입원일 표시 */
    var mNow = state.days / 30;
    var xNow = X(clamp(mNow, 0, mMax));
    var mmNow = clamp(Math.ceil(state.days / 30), 1, mMax);
    var yNow = Y(vals[mmNow]);
    marks += '<line x1="' + xNow.toFixed(1) + '" y1="' + padT + '" x2="' + xNow.toFixed(1) + '" y2="' + (H - padB) + '" stroke="#DD8C1E" stroke-width="1.6" stroke-dasharray="2 3"/>';
    marks += '<circle cx="' + xNow.toFixed(1) + '" cy="' + yNow.toFixed(1) + '" r="4.6" fill="#DD8C1E" stroke="#fff" stroke-width="1.8"/>';

    var label = '장기입원 36개월 월별 본인부담 그래프. 1개월 ' + won(vals[1]) + ', 120일 뒤부터 오르기 시작해 ' +
      mMax + '개월째 ' + won(vals[mMax]) + '입니다.';
    var svg = '<svg class="chart-svg" id="chart-svg" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + label + '" data-w="' + W + '" data-h="' + H + '">' +
      '<defs><linearGradient id="larea" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F5B942" stop-opacity=".30"/><stop offset="1" stop-color="#F5B942" stop-opacity="0"/></linearGradient>' +
      '<linearGradient id="lline" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#F0A83A"/><stop offset=".45" stop-color="#DD8C1E"/><stop offset="1" stop-color="#17957A"/></linearGradient></defs>' +
      grid + refs + yl + xl +
      '<path d="' + area + '" fill="url(#larea)"/>' +
      marks +
      '<path class="chart-step" d="' + dpath + '" stroke="url(#lline)" pathLength="1" style="stroke-dasharray:1;stroke-dashoffset:0;animation:drawline .9s ease-out both"/>' +
      '</svg>';
    $('chart').innerHTML = svg;
    chartMeta = { W: W, H: H, padL: padL, padR: padR, padT: padT, padB: padB, mMax: mMax, ymax: ymax, vals: vals, cum: cum };
    $('chart-range').textContent = '1 ~ 36개월 · ' + state.days + '일 지점 표시';
    if ($('lg-now')) $('lg-now').textContent = '내 입원 ' + state.days + '일';
    bindChartTip();
  }

  function bindChartTip() {
    var wrap = $('chart-wrap'), tip = $('tip'), svg = $('chart-svg');
    if (!svg) return;
    var meta = chartMeta;
    function X(mm) { return meta.padL + (mm / meta.mMax) * (meta.W - meta.padL - meta.padR); }
    function Y(v) { return meta.padT + (1 - v / meta.ymax) * (meta.H - meta.padT - meta.padB); }
    function show(clientX) {
      var rect = svg.getBoundingClientRect();
      if (!rect.width) return;
      var px = (clientX - rect.left) / rect.width * meta.W;
      var mm = Math.round((px - meta.padL) / (meta.W - meta.padL - meta.padR) * meta.mMax);
      mm = clamp(mm, 1, meta.mMax);
      var a = dayInfo((mm - 1) * 30 + 1, state);
      tip.innerHTML = '<b>' + mm + '개월차 <i>(' + ((mm - 1) * 30 + 1) + '~' + (mm * 30) + '일)</i></b>' +
        '<span class="tv">' + won(meta.vals[mm]) + '</span>' +
        '<span>본인부담률 ' + pctStr(a.rate) + '%' + (a.rate === state.rate ? '' : ' (' + (state.coverage === 'medical' ? '상향 미적용' : '+' + pctStr(a.rate - state.rate) + '%p)')) + '</span>' +
        '<span>간병료 ' + comma(a.fee) + '원' + (a.red > 0 ? ' · 감산 −' + pctStr(a.red) + '%' : '') + '</span>' +
        '<span>하루 본인부담 ' + won(a.patient) + '</span>';
      tip.hidden = false;
      var leftPct = clamp(X(mm) / meta.W * 100, 12, 88);
      tip.style.left = leftPct + '%';
      tip.style.top = (Math.min(Y(meta.vals[mm]) / meta.H * 100, 66)) + '%';
      tip.classList.remove('tip-l', 'tip-r');
      if (leftPct > 72) tip.classList.add('tip-r');
      else if (leftPct < 30) tip.classList.add('tip-l');
    }
    function hide() { tip.hidden = true; }
    svg.addEventListener('pointermove', function (e) { show(e.clientX); });
    svg.addEventListener('pointerdown', function (e) { show(e.clientX); });
    svg.addEventListener('pointerleave', function (e) { if (e.pointerType === 'mouse') hide(); });
    svg.addEventListener('pointercancel', hide);
  }

  /* ── 렌더 ──────────────────────────────────── */
  var lastCum = null;
  function render() {
    var st = state;
    var tier = D.TIERS[st.tier - 1];
    var cum = buildCum(st);
    lastCum = cum;
    var info0 = dayInfo(1, st);
    var m1 = rMilli(monthlyOf(cum, 1));
    var total30 = info0.total * 30;
    var ins30 = total30 - m1;
    var cumDays = rMilli(cum[st.days]);
    var cum120 = rMilli(cum[Math.min(st.days, D.FREE_DAYS)]);
    var extra = cumDays - cum120;
    var infoNow = dayInfo(st.days, st);

    /* 컨트롤 상태 */
    qsa('.opt[data-type]').forEach(function (b) {
      var on = b.getAttribute('data-type') === st.type;
      b.classList.toggle('is-on', on); b.setAttribute('aria-checked', on ? 'true' : 'false');
    });
    qsa('.opt[data-tier]').forEach(function (b) {
      var on = Number(b.getAttribute('data-tier')) === st.tier;
      b.classList.toggle('is-on', on); b.setAttribute('aria-checked', on ? 'true' : 'false');
    });
    qsa('.seg-btn[data-rate]').forEach(function (b) {
      var on = Number(b.getAttribute('data-rate')) === st.rate;
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    $('days').value = st.days;
    var fill = ((st.days - 1) / (D.MAX_DAYS - 1) * 100).toFixed(1);
    $('days').style.setProperty('--fill', fill + '%');
    if (document.activeElement !== $('days-num')) $('days-num').value = st.days;
    $('days-out').textContent = st.days + '일';
    $('days-sub').textContent = '= ' + Math.ceil(st.days / 30) + '개월차 · ' + (Math.floor(st.days / 30)) + '개월 ' + (st.days % 30) + '일';
    qsa('.qchip[data-days]').forEach(function (b) {
      b.setAttribute('aria-pressed', Number(b.getAttribute('data-days')) === st.days ? 'true' : 'false');
    });
    $('coverage').value = st.coverage;

    /* 급여 유형 안내 */
    var covHint = $('cov-hint');
    if (st.coverage === 'medical') {
      covHint.className = 'hint warn';
      covHint.innerHTML = '<b>의료급여 수급권자</b> — 정부안은 ① <b>간병료 감산은 그대로 적용</b> ② <b>장기입원 본인부담률 상향은 적용하지 않기로</b> 했어요. ③ 추가 경감 비율은 <b>아직 미정</b>이라, 아래 금액은 경감 전(20/30% 기준) 참고값이에요. 실제 본인부담은 더 낮아질 수 있어요.';
    } else if (st.coverage === 'near') {
      covHint.className = 'hint warn';
      covHint.innerHTML = '<b>차상위계층</b> — 정부안은 “추가로 깎아준다”고만 밝혔고 <b>경감 비율은 미정</b>이에요. 장기입원 부담률 상향 예외 여부도 명시되지 않아 <b>일반 기준으로 계산</b>했어요. 실제 부담은 달라질 수 있어요.';
    } else {
      covHint.className = 'hint';
      covHint.innerHTML = '정부안은 <b>의료급여 수급권자·차상위계층</b>을 추가로 깎아준다고 밝혔어요(비율 미정). 해당되면 골라서 안내를 확인하세요.';
    }

    /* 결과 카드 */
    $('v-main').innerHTML = won(m1) + ' <span style="font-size:.5em;font-weight:700;color:#B9C9DE">/ 30일</span>';
    var typeTxt = st.type === 'hospital' ? '병원형' : '병동형';
    var covTxt = st.coverage === 'medical' ? ' · 의료급여(경감 전)' : st.coverage === 'near' ? ' · 차상위(일반 기준)' : '';
    $('v-sub').innerHTML = '<b>하루 ' + won(info0.patient) + '</b> × 30일 · 부담률 <b>' + pctStr(info0.rate) + '%</b> · ' +
      tier.n + '단계(' + tier.ratio.replace(' 이하', '') + ') 간병료 ' + comma(tier.fee) + '원 + 관리료 ' + comma(D.MGMT) + '원 · ' + typeTxt + covTxt;
    var other = st.rate === 30 ? 20 : 30;
    var m1other = (function () {
      var s2 = { type: st.type, tier: st.tier, rate: other, days: st.days, coverage: st.coverage };
      return rMilli(monthlyOf(buildCum(s2), 1));
    })();
    $('v-alt').innerHTML = '같은 조건에서 본인부담률 <b>' + other + '%</b>면 <b>' + won(m1other) + '</b> · <b>' + st.rate + '%</b>면 <b>' + won(m1) + '</b>이에요.';

    $('k-month').textContent = won(m1);
    $('k-month-s').textContent = '부담률 ' + pctStr(info0.rate) + '% · ' + tier.n + '단계 기준';
    $('k-day').textContent = won(info0.patient);
    $('k-day-s').textContent = '일 ' + comma(info0.total) + '원의 ' + pctStr(info0.rate) + '%';
    $('k-total').textContent = won(total30);
    $('k-total-s').textContent = '간병료 ' + comma(info0.fee * 30) + ' + 관리료 ' + comma(D.MGMT * 30);
    $('k-ins').textContent = won(ins30);
    $('k-ins-s').textContent = '건강보험(공단) 부담 ' + pctStr(100 - info0.rate) + '%';

    /* 30일 구성 */
    var brk = '' +
      '<li><span>간병료 <span class="sub">' + tier.n + '단계 · ' + tier.ratio + ' / 하루 ' + comma(tier.fee) + '원</span></span><b>' + won(tier.fee * 30) + '</b></li>' +
      '<li><span>간병관리료 <span class="sub">하루 ' + comma(D.MGMT) + '원 · 모든 단계 공통</span></span><b>' + won(D.MGMT * 30) + '</b></li>' +
      '<li class="sum"><span>하루 간병수가 <span class="sub">' + comma(info0.total) + '원 × 30일</span></span><b>' + won(total30) + '</b></li>' +
      '<li class="pay"><span>본인부담 ' + pctStr(info0.rate) + '% <span class="sub">환자가 내는 돈 · 30일 기준</span></span><b>' + won(m1) + '</b></li>' +
      '<li class="ins"><span>공단(건강보험) 부담 ' + pctStr(100 - info0.rate) + '% <span class="sub">30일 기준</span></span><b>' + won(ins30) + '</b></li>';
    if (st.coverage === 'medical') {
      brk += '<li><span>의료급여 추가 경감 <span class="sub">비율 미정 — 위 본인부담에서 더 깎일 수 있어요</span></span><b>미정</b></li>';
    } else if (st.coverage === 'near') {
      brk += '<li><span>차상위 추가 경감 <span class="sub">비율 미정 — 위 본인부담에서 더 깎일 수 있어요</span></span><b>미정</b></li>';
    }
    $('brk-list').innerHTML = brk;

    /* 입원 N일 누적 */
    $('st-days').textContent = st.days + '일';
    $('st-total').textContent = won(cumDays);
    $('st-avg').textContent = '1일 평균 ' + won(Math.round(cumDays / st.days));
    $('st-cum120').textContent = won(cum120);
    $('st-cum120-s').textContent = st.days > D.FREE_DAYS ? '120일까지 누적' : st.days + '일까지 누적';
    $('st-extra').textContent = won(extra);
    $('st-extra-s').textContent = st.days > D.FREE_DAYS ? ('120일 초과 ' + (st.days - D.FREE_DAYS) + '일 · 1일 평균 ' + won(Math.round(extra / (st.days - D.FREE_DAYS)))) : '120일을 넘기면 이 구간이 늘어나요';
    var stayNote = '입원 ' + st.days + '일째의 하루 본인부담은 <b>' + won(infoNow.patient) + '</b> (부담률 ' + pctStr(infoNow.rate) + '%' +
      (infoNow.red > 0 ? ', 간병료 감산 −' + pctStr(infoNow.red) + '%' : '') + ').';
    if (st.coverage === 'medical') stayNote += ' 의료급여 수급권자는 부담률이 오르지 않아요(정부안).';
    if (extra > 0 && st.coverage !== 'medical') stayNote += ' 120일 초과 구간에서 120일까지보다 <b>' + won(extra) + '</b> 더 내요.';
    $('stay-note').innerHTML = stayNote;

    /* 기존 사적 간병 비교 */
    var pv = D.PRIVATE, maxV = pv.oneToOne;
    var wOne = 100;
    var wSharedHi = pv.sharedHigh / maxV * 100;
    var wSharedLo = pv.sharedLow / maxV * 100;
    var wNew = clamp(m1 / maxV * 100, 0.6, 100);
    var htmlBars = '' +
      '<div class="cmp-row one"><div class="cl">1대1 간병<i>기존 · 한 달</i></div>' +
      '<div class="track"><span class="fill" style="width:' + wOne.toFixed(1) + '%"></span></div>' +
      '<div class="cv">' + comma(pv.oneToOne) + '원<small>월 370만원</small></div></div>' +
      '<div class="cmp-row shared"><div class="cl">공동간병<i>기존 · 한 달</i></div>' +
      '<div class="track"><span class="fill" style="left:' + wSharedLo.toFixed(1) + '%;width:' + (wSharedHi - wSharedLo).toFixed(1) + '%"></span></div>' +
      '<div class="cv">' + comma(pv.sharedLow) + '~' + comma(pv.sharedHigh) + '원<small>월 60~90만원</small></div></div>' +
      '<div class="cmp-row new"><div class="cl">2027 시범사업<i>내 조건 · 30일</i></div>' +
      '<div class="track"><span class="fill" style="width:' + wNew.toFixed(1) + '%"></span></div>' +
      '<div class="cv">' + comma(m1) + '원<small>내 부담</small></div></div>';
    $('cmp-bars').innerHTML = htmlBars;

    var save1 = pv.oneToOne - m1;
    var sumHtml = '1대1 간병(월 370만원)보다 <b>' + won(save1) + ' 적어요</b>. ';
    var over = false;
    if (m1 < pv.sharedLow) {
      sumHtml += '공동간병(월 60~90만원)과 견줘도 <b>하한보다 ' + won(pv.sharedLow - m1) + ', 상한보다 ' + won(pv.sharedHigh - m1) + ' 적어요</b>.';
    } else if (m1 <= pv.sharedHigh) {
      sumHtml += '공동간병 범위(60~90만원) <b>안에 들어와요</b> — 하한보다 +' + won(m1 - pv.sharedLow) + ', 상한보다 −' + won(pv.sharedHigh - m1) + '.';
    } else {
      over = true;
      sumHtml += '공동간병 상한(월 90만원)보다 <b>+' + won(m1 - pv.sharedHigh) + ' 많아요</b>. 120일을 넘겨 입원 기간이 길어지면 부담률이 올라서예요.';
    }
    var sumEl = $('cmp-sum');
    sumEl.className = 'cmp-sum' + (over ? ' over' : '');
    sumEl.innerHTML = sumHtml;

    /* 차트 */
    renderChart(st, cum, info0);

    /* 월별 표 (36개월) */
    var rows = '<tr><th>개월</th><th>일수</th><th>부담률</th><th>간병료 감산</th><th>월 본인부담(30일)</th></tr>';
    var nowMonth = Math.ceil(st.days / 30);
    for (var m = 1; m <= 36; m++) {
      var a = dayInfo((m - 1) * 30 + 1, st);
      rows += '<tr' + (m === nowMonth ? ' class="now"' : '') + '><td>' + m + '개월</td><td>' + ((m - 1) * 30 + 1) + '~' + (m * 30) + '일</td>' +
        '<td>' + pctStr(a.rate) + '%</td><td>' + (a.red > 0 ? '−' + pctStr(a.red) + '%' : '—') + '</td><td class="p">' + won(rMilli(monthlyOf(cum, m))) + '</td></tr>';
    }
    $('mtable').innerHTML = rows;
    $('mtable-cap').textContent = tier.n + '단계 · 본인부담 ' + st.rate + '% · ' + typeTxt + ' 기준 (30일 = 1개월)';

    /* 장기입원 구간표 */
    renderLongTable(st);
    /* 수가표 강조 */
    qsa('#rate-tbody tr').forEach(function (tr) {
      tr.classList.toggle('on', Number(tr.getAttribute('data-tier')) === st.tier);
    });
    /* 체크리스트 문구(유형별) */
    updateChecklistText(st);

    return { cum: cum, m1: m1, info0: info0 };
  }

  var STEPS = [
    { step: 0, range: '1 ~ 120일', day: 1 },
    { step: 1, range: '121 ~ 180일', day: 121 },
    { step: 2, range: '181 ~ 240일', day: 181 },
    { step: 3, range: '241 ~ 300일', day: 241 },
    { step: 4, range: '301 ~ 360일', day: 301 },
    { step: 5, range: '361 ~ 420일', day: 361 },
    { step: 6, range: '421 ~ 480일', day: 421 },
    { step: 7, range: '481일 이상', day: 481 }
  ];

  function renderLongTable(st) {
    var curStep = stepOf(st.days);
    var html = '';
    for (var i = 0; i < STEPS.length; i++) {
      var row = STEPS[i];
      var a = dayInfo(row.day, st);
      var tier = D.TIERS[st.tier - 1];
      var cutAmt = tier.fee - a.fee;
      var isNow = row.step === Math.min(curStep, 7);
      var rateTxt = pctStr(a.rate) + '%';
      if (st.coverage === 'medical' && row.step > 0) rateTxt += ' <span class="pill">상향 미적용</span>';
      if (row.step === 7) rateTxt += ' <span class="pill">상한</span>';
      var cutTxt = a.red > 0 ? '−' + pctStr(a.red) + '% <small>(−' + comma(cutAmt) + '원)</small>' : '—';
      html += '<tr' + (isNow ? ' class="now"' : '') + '>' +
        '<td>' + row.range + (isNow ? ' <span class="pill">지금</span>' : '') + '</td>' +
        '<td class="mut">' + cutTxt + '</td>' +
        '<td>' + rateTxt + '</td>' +
        '<td>' + comma(a.fee) + '원</td>' +
        '<td>' + won(a.patient) + '</td>' +
        '<td class="pay">' + won(rMilli(a.patientMilli * 30)) + '</td></tr>';
    }
    $('lstable').innerHTML = html;
    $('lstable-cap').textContent = tierName(st) + ' · 본인부담 ' + st.rate + '% 기준' + (st.coverage === 'medical' ? ' · 의료급여(부담률 상향 미적용)' : st.coverage === 'near' ? ' · 차상위(일반 기준)' : '');
  }
  function tierName(st) { var t = D.TIERS[st.tier - 1]; return t.n + '단계 · ' + t.ratio + ' · 하루 ' + comma(t.fee) + '원 + 관리료 ' + comma(D.MGMT) + '원'; }

  /* ── 체크리스트 ─────────────────────────────── */
  function loadChecks() {
    try {
      var raw = localStorage.getItem(CHECK_KEY);
      if (!raw) return [];
      var arr = JSON.parse(raw);
      return Array.isArray(arr) ? arr : [];
    } catch (e) { return []; }
  }
  function saveChecks(arr) {
    try { localStorage.setItem(CHECK_KEY, JSON.stringify(arr)); } catch (e) { /* 저장 불가 환경 */ }
  }
  function renderCheckProgress() {
    var boxes = qsa('.cl-item input[type=checkbox]');
    var n = 0;
    for (var i = 0; i < boxes.length; i++) if (boxes[i].checked) n++;
    $('cl-count').textContent = n + ' / ' + CHECK_TOTAL + ' 완료';
    $('cl-bar-i').style.width = (n / CHECK_TOTAL * 100).toFixed(1) + '%';
  }
  function initChecks() {
    var saved = loadChecks();
    var boxes = qsa('.cl-item input[type=checkbox]');
    for (var i = 0; i < boxes.length; i++) {
      boxes[i].checked = !!saved[i];
      boxes[i].addEventListener('change', function () {
        var arr = [];
        var bs = qsa('.cl-item input[type=checkbox]');
        for (var j = 0; j < bs.length; j++) arr[j] = bs[j].checked;
        saveChecks(arr);
        renderCheckProgress();
      });
    }
    $('cl-reset').addEventListener('click', function () {
      var bs = qsa('.cl-item input[type=checkbox]');
      for (var j = 0; j < bs.length; j++) bs[j].checked = false;
      saveChecks([]);
      renderCheckProgress();
      toast('체크리스트를 비웠어요');
    });
    renderCheckProgress();
  }
  function updateChecklistText(st) {
    var el = $('cl-type');
    if (el) {
      el.innerHTML = st.type === 'hospital'
        ? '이 병원이 <b>병원형</b> 시범사업 참여 병원(2027년 20곳)이고, <b>전체 입원병상</b>이 대상이에요'
        : '이 병원이 <b>병동형</b> 시범사업 참여 병원(2027년 315곳)이고, 입원 병상이 <b>전담병동(20병상 이상·4~6인실)</b>이에요';
    }
  }

  /* ── URL 해시 ───────────────────────────────── */
  function encodeState() {
    return 'v=1&y=' + (state.type === 'hospital' ? 'h' : 'w') + '&t=' + state.tier + '&r=' + state.rate + '&d=' + state.days + '&c=' + state.coverage;
  }
  function decodeHash() {
    var h = (location.hash || '').replace(/^#/, '');
    if (!h) return;
    try {
      var p = new URLSearchParams(h);
      if (p.get('y') === 'h' || p.get('y') === 'w') state.type = p.get('y') === 'h' ? 'hospital' : 'ward';
      var t = Number(p.get('t')); if (t >= 1 && t <= 4) state.tier = Math.round(t);
      var r = Number(p.get('r')); if (r === 20 || r === 30) state.rate = r;
      var d = Number(p.get('d')); if (d >= 1 && d <= D.MAX_DAYS) state.days = Math.round(d);
      var c = p.get('c'); if (c === 'general' || c === 'medical' || c === 'near') state.coverage = c;
    } catch (e) { /* 잘못된 해시는 무시 */ }
  }

  /* ── 토스트 ─────────────────────────────────── */
  var toastTimer = null;
  function toast(msg) {
    var el = $('toast');
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.classList.remove('show'); }, 2400);
  }

  /* ── 이벤트 ─────────────────────────────────── */
  function qsa(sel) { return Array.prototype.slice.call(document.querySelectorAll(sel)); }

  function bind() {
    qsa('.opt[data-type]').forEach(function (b) {
      b.addEventListener('click', function () { state.type = b.getAttribute('data-type'); render(); });
    });
    qsa('.opt[data-tier]').forEach(function (b) {
      b.addEventListener('click', function () { state.tier = Number(b.getAttribute('data-tier')); render(); });
    });
    qsa('.seg-btn[data-rate]').forEach(function (b) {
      b.addEventListener('click', function () { state.rate = Number(b.getAttribute('data-rate')); render(); });
    });
    $('days').addEventListener('input', function () {
      state.days = clamp(Math.round(Number(this.value) || 1), 1, D.MAX_DAYS); render();
    });
    $('days-num').addEventListener('input', function () {
      var v = Number(String(this.value).replace(/[^0-9]/g, ''));
      if (!v) return;
      state.days = clamp(Math.round(v), 1, D.MAX_DAYS); render();
    });
    $('days-num').addEventListener('blur', function () { this.value = state.days; });
    qsa('.qchip[data-days]').forEach(function (b) {
      b.addEventListener('click', function () { state.days = clamp(Number(b.getAttribute('data-days')), 1, D.MAX_DAYS); render(); });
    });
    $('coverage').addEventListener('change', function () { state.coverage = this.value; render(); });
    $('reset').addEventListener('click', function () {
      state = { type: DEFAULT.type, tier: DEFAULT.tier, rate: DEFAULT.rate, days: DEFAULT.days, coverage: DEFAULT.coverage };
      if (history.replaceState) history.replaceState(null, '', location.pathname + location.search);
      render();
      toast('예시값으로 되돌렸어요');
    });
    $('share-btn').addEventListener('click', function () {
      var url = location.origin + location.pathname + '#' + encodeState();
      if (history.replaceState) history.replaceState(null, '', '#' + encodeState());
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(url).then(function () { toast('이 조건 링크를 복사했어요'); },
          function () { toast('주소창의 링크를 복사해 주세요'); });
      } else { toast('주소창의 링크를 복사해 주세요'); }
    });
    $('print-btn').addEventListener('click', function () { window.print(); });
    var rt = null;
    window.addEventListener('resize', function () {
      clearTimeout(rt);
      rt = setTimeout(function () { if (lastCum) renderChart(state, lastCum, dayInfo(1, state)); }, 180);
    });
    window.addEventListener('hashchange', function () { decodeHash(); render(); });
  }

  function init() {
    decodeHash();
    bind();
    initChecks();
    $('print-date').textContent = new Date().toLocaleDateString('ko-KR', { year: 'numeric', month: 'long', day: 'numeric' });
    render();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();

  /* 외부 검증용 (읽기 전용) */
  window.CareLighthouse = {
    D: D,
    stepOf: stepOf,
    reductionPct: reductionPct,
    ratePct: ratePct,
    dayInfo: dayInfo,
    buildCum: buildCum,
    monthlyOf: monthlyOf,
    state: function () { return JSON.parse(JSON.stringify(state)); },
    setState: function (s) { Object.keys(s).forEach(function (k) { state[k] = s[k]; }); return render(); },
    render: render
  };
})();
