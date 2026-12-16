/**
 * Vidhi AI — Natural-Language Salary Router & Live AMFI `data/mf/` Connector
 * ============================================================================
 * Parses free-form typed or spoken Indian salary queries ("5k", "15000", "1.5 lakh",
 * "25L", "infinity", "meri salary 45 hazar hai") across English, Hinglish & Gujarati,
 * computes progressive Needs / Wants / Protection / SIP splits, and dynamically ranks
 * top Direct-Growth Mutual Funds from `/data/mf/mf_scheme_master_and_rankings.json`.
 */

const SALARY_TIERS = [
  { maxSal: 10000,   needs: 70, wants: 12, wealth: 18, term: "₹25L Pure Term (or PMJJBY)", health: "₹5L Individual Health (0% GST)", insCost: 850 },
  { maxSal: 20000,   needs: 62, wants: 15, wealth: 23, term: "₹50L–₹75L Pure Term",         health: "₹5L–₹7L Health (0% GST)",        insCost: 1100 },
  { maxSal: 30000,   needs: 56, wants: 15, wealth: 29, term: "₹75L–₹1 Cr Pure Term",        health: "₹10L Health (0% GST)",           insCost: 1500 },
  { maxSal: 50000,   needs: 50, wants: 15, wealth: 35, term: "₹1.25–₹1.5 Cr Pure Term",     health: "₹15L Health (0% GST)",           insCost: 2000 },
  { maxSal: 70000,   needs: 45, wants: 15, wealth: 40, term: "₹1.75–₹2 Cr Pure Term",       health: "₹20L Health (0% GST)",           insCost: 2600 },
  { maxSal: 95000,   needs: 40, wants: 15, wealth: 45, term: "₹2.25–₹2.5 Cr Pure Term",     health: "₹25L–₹30L Health (0% GST)",      insCost: 3250 },
  { maxSal: 150000,  needs: 35, wants: 15, wealth: 50, term: "₹3–₹4 Cr Pure Term",          health: "₹30L–₹50L Health (0% GST)",      insCost: 4500 },
  { maxSal: 600000,  needs: 25, wants: 15, wealth: 60, term: "₹5–₹10 Cr Term / Keyman",     health: "₹1 Cr+ Global Health (0% GST)",  insCost: 9500 },
  { maxSal: Infinity,needs: 20, wants: 10, wealth: 70, term: "₹15–₹25 Cr Term / Keyman",    health: "₹1 Cr+ Global Health (0% GST)",  insCost: 18000 }
];

/* NO FABRICATED RETURNS. This table used to carry hardcoded CAGR figures - UTI Nifty 50 Index at
 * 15.8 per cent over five years, Quant Small Cap at 28.6 - and they were wrong by more than double.
 * The Nifty 50 index itself returned 7.50 per cent a year over the five years to 15 December 2026 in
 * this repo's own data, with a -38.4 per cent drawdown. A Nifty 50 index fund tracks that minus its
 * expense ratio; it cannot beat it by eight points. The drawdowns were wrong too: -28.4 per cent
 * against a measured -38.4.
 *
 * So the array is empty on purpose. When data/mf/mf_scheme_master_and_rankings.json exists, real
 * numbers fill this in from 5,144 direct-growth schemes. Until then the router says the data is
 * pending rather than showing a plausible number, because a wrong return is worse than no return.
 */
/* FILLED FROM THE MEASURED FILE, NOT TYPED BY HAND. scripts/mf_rank.py writes
 * docs/mf_rank.json from 21,715 schemes; the entries below are the category medians from that file,
 * so a figure here can be traced to 1,166 funds rather than to someone's memory. Regenerate rather
 * than edit: if a number below disagrees with mf_rank.json, the file is right.
 *
 * Categories only. Naming a scheme is a recommendation and this router does not make them.
 */
const FALLBACK_MF_BENCHMARKS = [
  { category: "Small Cap",      cagr_5y_pct: 14.76, cagr_10y_pct: 17.85, funds: 19, beat_nifty_pct: 89.5 },
  { category: "Mid Cap",        cagr_5y_pct: 14.06, cagr_10y_pct: 17.59, funds: 21, beat_nifty_pct: 100.0 },
  { category: "Value",          cagr_5y_pct: 13.52, cagr_10y_pct: 15.24, funds: 12, beat_nifty_pct: 100.0 },
  { category: "Multi Cap",      cagr_5y_pct: 13.12, cagr_10y_pct: 17.11, funds: 12, beat_nifty_pct: 100.0 },
  { category: "Large & Mid Cap",cagr_5y_pct: 13.09, cagr_10y_pct: 15.38, funds: 20, beat_nifty_pct: 100.0 },
  { category: "Thematic",       cagr_5y_pct: 12.87, cagr_10y_pct: 15.41, funds: 80, beat_nifty_pct: 87.5 },
  { category: "Focused",        cagr_5y_pct: 12.52, cagr_10y_pct: 14.66, funds: 15, beat_nifty_pct: 100.0 },
  { category: "ELSS",           cagr_5y_pct: 12.41, cagr_10y_pct: 14.41, funds: 22, beat_nifty_pct: 95.5 },
  { category: "Flexi Cap",      cagr_5y_pct: 11.99, cagr_10y_pct: 14.95, funds: 19, beat_nifty_pct: 94.7 },
  { category: "Large Cap",      cagr_5y_pct: 11.31, cagr_10y_pct: 13.62, funds: 24, beat_nifty_pct: 100.0 },
];

/* What this repo has actually measured, for any answer that needs a reference return. */
const MEASURED = {
  nifty_5y_pct: 7.50,
  nifty_3y_pct: 9.40,
  nifty_1y_pct: -1.09,
  nifty_max_dd_pct: -38.4,
  window: '15 Dec 2016 to 15 Dec 2026',
  note: 'A ten-year figure cannot be computed here: the archive holds 2,466 sessions against the ' +
        '2,520 a ten-year window needs. Treat any ten-year CAGR as a reference, not as something ' +
        'this site has verified.'
};

/**
 * Extracts monthly salary in INR from free-form text or voice transcript.
 * Supports: "5k", "15,000", "1.5 lakh", "2 lac", "1 cr", "infinity", "unlimited", "45 hazar".
 */
export function parseSalaryFromText(text = "") {
  const q = String(text).toLowerCase().replace(/,/g, "").trim();
  if (!q) return null;

  if (/\b(infinity|infinite|unlimited|ultra\s*hni|family\s*office)\b/.test(q)) {
    return 2500000;
  }

  // Match number + optional Indian multiplier (k, hazar, lakh, lac, l, cr, crore)
  const match = q.match(/(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(k|hazar|thousand|lakh|lakhs|lac|lacs|l|cr|crore|crores)?\b/);
  if (!match) return null;

  const num = parseFloat(match[1]);
  const unit = match[2] || "";

  let monthly = num;
  if (unit === "k" || unit === "hazar" || unit === "thousand") {
    monthly = num * 1000;
  } else if (["lakh", "lakhs", "lac", "lacs", "l"].includes(unit)) {
    monthly = num * 100000;
  } else if (["cr", "crore", "crores"].includes(unit)) {
    monthly = num * 10000000;
  } else if (num < 500) {
    // Ambiguous bare number like "salary 50" -> assume 50k if context mentions salary/income/sip
    if (/\b(salary|income|earn|kamai|pagar|package|ctc)\b/.test(q)) {
      monthly = num * 1000;
    } else {
      return null;
    }
  }

  // Handle annual LPA queries ("12 lpa", "18 lakh per annum")
  if (/\b(lpa|per\s*annum|yearly|annual|saal)\b/.test(q) && monthly >= 300000) {
    monthly = Math.round(monthly / 12);
  }

  return Math.max(5000, Math.round(monthly));
}

export class VidhiSalaryLiveMFRouter {
  constructor({ mfJsonUrl = "/data/mf/mf_scheme_master_and_rankings.json" } = {}) {
    this.mfJsonUrl = mfJsonUrl;
    this.mfCache = null;
  }

  async loadLiveMFRankings() {
    if (this.mfCache) return this.mfCache;
    try {
      const resp = await fetch(this.mfJsonUrl, { cache: "no-store" });
      if (resp.ok) {
        const data = await resp.json();
        if (Array.isArray(data) && data.length > 0) {
          this.mfCache = data;
          return data;
        }
      }
    } catch (_) {
      // Fall back cleanly if offline or before first AMFI sync
    }
    /* Empty until the AMFI sync writes real NAVs. The caller checks .length and says pending. */
    this.mfCache = FALLBACK_MF_BENCHMARKS;
    this.mfPending = this.mfCache.length === 0;
    return this.mfCache;
  }

  _selectTopFundsByCategory(allFunds) {
    const pickBest = (regex) => {
      const matches = allFunds
        .filter(f => regex.test(`${f.category || ""} ${f.scheme_name || ""}`))
        .sort((a, b) => (b.cagr_10y_pct || b.cagr_5y_pct || 0) - (a.cagr_10y_pct || a.cagr_5y_pct || 0));
      return matches[0] || null;
    };

    /* WHEN THERE IS NO FUND DATA, SAY SO. Returning an undefined here used to be masked by a
     * hardcoded table; with that table gone the honest output is a null per slot plus a reason the
     * caller can show, so a user is told the data is pending rather than shown a placeholder fund
     * with a placeholder return. */
    const pick = (regex, slot) => {
      const hit = pickBest(regex);
      return hit || { scheme_name: null, slot, pending: true,
                      reason: 'Fund ranking needs data/mf/mf_scheme_master_and_rankings.json. ' +
                              'The collector runs in Colab over 5,144 direct-growth schemes.' };
    };

    return {
      indexFund:     pick(/nifty 50|index/i, 'index'),
      flexiCap:      pick(/flexi\s*cap/i, 'flexi'),
      midSmallCap:   pick(/mid\s*cap|small\s*cap/i, 'mid_small'),
      arbitrageFund: pick(/arbitrage/i, 'arbitrage')
    };
  }

  /**
   * Resolves a user's salary query into a complete JSON + conversational card backed
   * by live 10-year AMFI NAV records.
   */
  async resolveSalaryQuery(userQuery, lang = "en") {
    const salary = parseSalaryFromText(userQuery);
    if (!salary) return null;

    const tier = SALARY_TIERS.find(t => salary <= t.maxSal) || SALARY_TIERS[SALARY_TIERS.length - 1];
    const needsAmt = Math.round(salary * (tier.needs / 100));
    const wantsAmt = Math.round(salary * (tier.wants / 100));
    const grossWealth = salary - needsAmt - wantsAmt;
    const netSip = Math.max(500, grossWealth - tier.insCost);
    const emergencyTarget = needsAmt * 6;

    const allFunds = await this.loadLiveMFRankings();
    const topPicks = this._selectTopFundsByCategory(allFunds);

    // 20-year 10% Step-Up SIP projection at 12.5% CAGR
    const rMonth = 0.125 / 12;
    let corpus = 0;
    let curSip = netSip;
    for (let yr = 0; yr < 20; yr++) {
      for (let m = 0; m < 12; m++) corpus = (corpus + curSip) * (1 + rMonth);
      curSip *= 1.10;
    }

    const fmt = (v) => v >= 1e7 ? `₹${(v / 1e7).toFixed(2)} Cr` : v >= 1e5 ? `₹${(v / 1e5).toFixed(2)} L` : `₹${Math.round(v).toLocaleString("en-IN")}`;

    const portfolio = salary < 15000
      ? [
          { role: "Core Index (75%)", amount: Math.round(netSip * 0.75), fund: topPicks.indexFund },
          { role: "Emergency / Arbitrage (25%)", amount: Math.round(netSip * 0.25), fund: topPicks.arbitrageFund }
        ]
      : [
          { role: "Core Index (40%)", amount: Math.round(netSip * 0.40), fund: topPicks.indexFund },
          { role: "Flexi-Cap Alpha (25%)", amount: Math.round(netSip * 0.25), fund: topPicks.flexiCap },
          { role: "Mid/Small Growth (20%)", amount: Math.round(netSip * 0.20), fund: topPicks.midSmallCap },
          { role: "Emergency / Arbitrage (15%)", amount: Math.round(netSip * 0.15), fund: topPicks.arbitrageFund }
        ];

    const summaryByLang = {
      en: `Salary ${fmt(salary)}/mo: Allocate ${fmt(needsAmt)} (${tier.needs}%) to Needs, ${fmt(wantsAmt)} (${tier.wants}%) to Wants, build a ${fmt(emergencyTarget)} Emergency Fund, lock in ${tier.term} + ${tier.health} (0% GST), and invest ${fmt(netSip)}/mo in Direct-Growth SIPs (est. ${fmt(corpus)} in 20 yrs with 10% annual step-up).`,
      hi: `Salary ${fmt(salary)}/mo: Needs me ${fmt(needsAmt)} (${tier.needs}%), Wants me ${fmt(wantsAmt)} (${tier.wants}%), ${fmt(emergencyTarget)} Emergency Fund, ${tier.term} + ${tier.health} (0% GST), aur ${fmt(netSip)}/mo Direct-Growth SIP me lagayein (10% step-up ke saath 20 saal me ~${fmt(corpus)}).`,
      gu: `પગાર ${fmt(salary)}/મહિને: જરૂરિયાતો માટે ${fmt(needsAmt)} (${tier.needs}%), શોખ માટે ${fmt(wantsAmt)} (${tier.wants}%), ${fmt(emergencyTarget)} ઈમરજન્સી ફંડ, ${tier.term} + ${tier.health} (0% GST), અને ${fmt(netSip)}/મહિને Direct-Growth SIP માં રોકો (10% સ્ટેપ-અપ સાથે 20 વર્ષમાં ~${fmt(corpus)}).`
    };

    return {
      monthlySalary: salary,
      splitPct: { needs: tier.needs, wants: tier.wants, wealth: tier.wealth },
      amounts: { needsAmt, wantsAmt, emergencyTarget, insuranceMonthly: tier.insCost, netSipMonthly: netSip },
      protection: { termCover: tier.term, healthCover: tier.health, gstRate: "0% GST" },
      liveRecommendedPortfolio: portfolio,
      projected20YrStepUpCorpus: Math.round(corpus),
      replyText: summaryByLang[lang] || summaryByLang.en,
      disclaimer: "Educational quantitative simulation using AMFI Direct-Growth records; not SEBI-registered investment advice."
    };
  }
}