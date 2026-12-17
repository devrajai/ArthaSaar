#!/usr/bin/env python3
"""
build_learn.py - Learn card ke liye 32 lessons, har ek poora khola hua.

KYA ADD HOTA HAI. Base file mein har lesson ka concept, mistake aur exercise hai - woh outline hai.
Yahan har lesson par teen cheezein judti hain:
  why_it_matters   learner ko isse farq kyun padta hai
  worked_example   asli numbers ke saath ek chhota udaharan
  what_would_prove_it_wrong   isse galat kaun sabit karega, aur kaise

Aakhri wala sabse zaroori hai. Jo lesson apne aap ko galat sabit karne ka rasta nahi deta, woh teaching
nahi hai - woh yakeen hai.

REPO KE NUMBERS. Jahan is repo mein asli naap maujood hai, woh lesson mein aata hai - aur jahan nahi
hai, lesson kehta hai ki nahi hai. Jhooth se bachne ka yahi tareeka hai.

Usage
-----
  python build_learn.py --base data/learn_my_first_trade.json --out docs/learn_mft.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DEEP = {
"A1": {
 "why_it_matters": "Market mein galat shabd mehnga padta hai. 'Short' aur 'sell' ek nahi hain, aur 'SL' lagana aur 'SL-M' lagana do alag order hain. Jo aadha shabd jaanta hai woh poora paisa haarta hai.",
 "worked_example": "Tumhare paas 100 shares hain jo tumne ₹500 par liye. Price ₹480 hai. Tum 'sell' karte ho - woh tumhare apne shares bechna hai, loss book karna. Tum 'short' karte ho - woh 100 shares udhaar lekar bechna hai jo tumhare paas hain hi nahi, aur unhe baad mein khareed kar wapas dena hai. Dono mein screen par wahi 'SELL' button hai. Farq position mein hai, button mein nahi.",
 "what_would_prove_it_wrong": "Kuch nahi - yeh definitions hain, daava nahi. Par agar koi kahe ki short selling se hamesha fayda hota hai, woh daava hai aur galat sabit ho sakta hai.",
},
"A2": {
 "why_it_matters": "Market language - 'market weak hai', 'sentiment kharaab hai' - naapne layak nahi hoti. Woh ek feeling hai jo number ki tarah pesh ki jati hai. Learner ko yeh farq pehle din samajhna chahiye.",
 "worked_example": "'Market weak hai' ka koi matlab nahi jab tak tum na batao kitna weak. Nifty 0.2% neeche = 24 advances, 26 declines - yeh market weak nahi hai, yeh flat hai. Nifty 2% neeche = 3 advances, 47 declines - woh weak hai. Wahi shabd, do bilkul alag din.",
 "what_would_prove_it_wrong": "Agar 'weak' aur 'strong' labels agle din ke return ka anuman kar paate, toh woh language se zyada hoti. Repo ne sentiment labels test kiye aur unka forward edge noise se kam nikla.",
},
"A3": {
 "why_it_matters": "Media headline aur market reaction do alag cheezein hain. Headline kehti hai kya hua; market batata hai kya already price ho chuka tha. Learner ke liye sabse mehnga sabak yahi hai.",
 "worked_example": "Ek company ka result expectation se behtar aata hai aur stock girta hai. Yeh ulta nahi hai - result achha tha, par expectation usse bhi zyada achha tha. Market expectation ke against chalta hai, news ke against nahi.",
 "what_would_prove_it_wrong": "Agar headline sentiment aur next-day return ka sambandh strong hota, toh news padhna kaafi hota. Repo ne YouTube channel predictions ko actual market se compare kiya - hit rate coin-flip ke aas-paas tha.",
},
"A4": {
 "why_it_matters": "'Market weather' aur 'blue channel analysis' sunne mein technical lagte hain par inme koi defined input nahi hota. Learner ko poochhna chahiye: kaunsa input, kaunsa output, kaunsa window.",
 "worked_example": "Ek channel kehta hai 'market ka mausam kharaab hai, 3 din se'. Poochho: 3 din kis index par, kitne percent, kis baseline ke against? Nifty 3 din mein 0.4% gira - woh noise hai, mausam nahi. Wahi 3 din mein 4% gira - woh alag baat hai.",
 "what_would_prove_it_wrong": "Yeh labels tab asli hote jab woh agle hafte ke return ka anuman kar paate. Repo ne channel claims ka scoreboard banaya: 34 claims mein se 9 rules survive kiye (26.5%), aur ek bhi direction call nahi.",
},
"A5": {
 "why_it_matters": "War aur pandemic jaise events par sabse zyada confidently bola jata hai aur sabse kam naapa jata hai. Learner ko pata hona chahiye ki sample kitna chhota hai.",
 "worked_example": "2020 crash: Nifty ne ~40 din mein 38% gira. Uske baad 12 mahine mein ~90% chadha. Toh 'war/crisis mein bech do' ne woh 90% miss karaya. Par 2008 mein 60% gira aur 4 saal lage recover hone mein. Ek hi rule, do bilkul alag nateeje - aur sample do hai, do nahi do hazaar.",
 "what_would_prove_it_wrong": "Crisis events ka sample chhota hai (2-4 bade), toh koi bhi 'crisis rule' statistically kamzor hai. Agar 50 aise events hote aur rule kaam karta, tab baat alag hoti.",
},
"A6": {
 "why_it_matters": "IPO listing gain sabse zyada dikhaya jata hai aur sabse kam naapa jata hai. Listing day ka pop aur 1-saal ka return do alag cheezein hain.",
 "worked_example": "Repo ne 2,666 IPOs ka 250-session follow-through naapa: median -2.53%, aur 51.9% negative. Matlab listing gain ke baad, adhe se zyada IPOs ne apne listing price se neeche kiya. Listing day ka pop woh number hai jo dikhaya jata hai; yeh woh hai jo rehta hai.",
 "what_would_prove_it_wrong": "Agar median positive hota aur negative share 50% se kaafi neeche, toh IPO story sach hoti. Repo ka naap ulta kehta hai.",
},
"A7": {
 "why_it_matters": "Media result analysis aksar 'beat' ya 'miss' bolti hai bina baseline bataye. Learner ko poochhna chahiye: kis expectation ke against, aur kis window par.",
 "worked_example": "'Q2 profit 20% up' - kis se? Q2 last year se, ya Q1 se? Agar Q1 se, toh seasonality mix ho jati hai. Agar YoY se, toh ek saal ka base effect. Wahi 20% do bilkul alag kahaniyan banta hai.",
 "what_would_prove_it_wrong": "Agar 'beat/miss' labels agle quarter ke price move ka anuman kar paate, toh woh kaam ka hote. Aisa sambandh repo mein nahi mila.",
},
"B1": {
 "why_it_matters": "Seasonality asli hoti hai par chhoti hoti hai, aur usse zyada dikhayi jati hai. Learner ko pata hona chahiye ki seasonal edge aksar cost se chhota hota hai.",
 "worked_example": "Repo ne weekday effect naapa 419 tests par: Friday ka mean edge +0.036 points, Monday -0.006, Tuesday +0.034. Sab cost (0.17%) se chhote. Matlab hafte ka din asli hai par tradeable nahi.",
 "what_would_prove_it_wrong": "Agar kisi din ka edge cost se lagatar bada hota, toh woh asli hota. 419 tests mein aisa ek bhi nahi mila.",
},
"B2": {
 "why_it_matters": "Sentiment naapna mushkil hai kyunki woh aksar price se hi banti hai - toh price se sentiment nikaalna circular ho jata hai.",
 "worked_example": "India VIX 14.16 hai aur uski 10-saal percentile 64 hai. Matlab aaj ka VIX apne 10 saal ke 64% dino se zyada hai. Yeh naap hai. 'Market darr raha hai' naap nahi hai - woh usi number ka doosra naam hai.",
 "what_would_prove_it_wrong": "Agar VIX ke high levels ke baad market lagatar girta, toh woh signal hota. Repo ke crypto tests mein volatility regimes ka direction edge negative nikla.",
},
"B3": {
 "why_it_matters": "Numerology market claims ka sabse common kism hai aur sabse aasan test. Learner ko khud test karna aana chahiye.",
 "worked_example": "Test: kya jinka symbol length odd hai woh even se behtar perform karte hain? 2,666 stocks par yeh test chalaya ja sakta hai. Agar farq 0.05% hai aur cost 0.17%, toh farq shor hai.",
 "what_would_prove_it_wrong": "Numerology sach hoti agar uske predictions random se lagatar behtar hote. Repo ne astrology channel predictions ko actual market se compare kiya - hit rate coin-flip ke aas-paas.",
},
"B4": {
 "why_it_matters": "Technical analysis ke tools asli hain; unke baare mein claims aksar jhoothe hain. Farq samajhna zaroori hai - tool aur uspar ka daava alag cheezein hain.",
 "worked_example": "Repo ne 12 rules walk-forward chalaye. near_52w_high: net +9.26% par random entry +6.67% - edge 2.59 points, par universe survivors ka hai. above_200dma: +7.76% vs random +6.30%. Dono random ko beat karte hain, par survivorship bias inhe flatter karta hai.",
 "what_would_prove_it_wrong": "Har rule ka apna test hai. Rule galat sabit hota hai jab woh random entry se aage na nikle, cost ke baad.",
},
"B5": {
 "why_it_matters": "Fundamentals batate hain company kya kar rahi hai; woh batate nahi ki stock upar jayega. Learner ko yeh farq pehle din samajhna chahiye.",
 "worked_example": "Ek company ka revenue 20% badhta hai aur profit 20% badhta hai - par share count 30% badh gaya (dilution). Toh per-share profit gira. Screen par 'profit up 20%' dikhta hai; per-share par woh neeche hai.",
 "what_would_prove_it_wrong": "Agar fundamentals ke basis par chune gaye stocks lagatar index se aage nikalte, toh woh signal hote. Repo ke mutual fund tests mein 5-saal mein 57.3% funds ne Nifty ko beat kiya - matlab 42.7% nahi kar paye, aur woh bhi survivorship ke saath.",
},
"B6": {
 "why_it_matters": "Fake gurus ka business model yahi hai ki learner baseline na poochhe. Sabse sasta bachav: poochho 'kis window par, kitne sample par, baseline kya hai'.",
 "worked_example": "Koi kehta hai 'meri strategy 90% accurate hai'. Poochho: 90% kya - direction, ya price band? Kitne trades? Kis market mein? Agar woh 10 trades hain, 90% ka matlab 9 sahi - aur 10 trades par koi bhi 9 sahi kar sakta hai kismat se.",
 "what_would_prove_it_wrong": "Koi bhi asli strategy apna sample, apni window aur apna baseline bata sakti hai. Jo teeno se bachti hai, woh strategy nahi - woh pitch hai.",
},
"B7": {
 "why_it_matters": "Trading journal woh ek cheez hai jo har trader ke paas honi chahiye aur sabse kam hoti hai. Uske bina tum apni hi galtiyan dohraate ho.",
 "worked_example": "Har trade par likho: date, symbol, entry, exit, size, kyun liya (ek line), kya hua, aur kya galat tha. 50 trades ke baad tum dekhoge ki tumhari 3 galtiyan baar baar aa rahi hain - aur woh tumhare strategy se zyada mehngi hain.",
 "what_would_prove_it_wrong": "Agar journal rakhne se performance na badle, toh woh bekaar hai. Par woh khud testable hai: 50 trades journal ke saath, 50 bina.",
},
"C1": {
 "why_it_matters": "Broker chunna ek business decision hai, trading decision nahi. Charges, margin aur API ka farq tumhare return ko seedha khata hai.",
 "worked_example": "Repo ne brokers ke charges ka comparison banaya. Delivery par ₹0 brokerage, par STT 0.1% aur stamp duty 0.015% phir bhi lagti hai - toh 'zero brokerage' ka matlab zero cost nahi hai. Ek 0.17% round trip assumption in sab ko jodta hai.",
 "what_would_prove_it_wrong": "Koi bhi broker ka daava charges page par verify ho sakta hai. Jo broker apne charges saaf nahi likhta, woh comparison se bahar hai.",
},
"C2": {
 "why_it_matters": "Order punching - kisi aur ke account se order bhejna - fraud hai, chahe intention achha ho. Learner ko yeh saaf pata hona chahiye.",
 "worked_example": "SEBI ne 2025 mein retail algo trading ke rules banaye: har API order 'algo' tag hota hai, static IP mandatory hai, aur algo provider ko exchange par empanel hona padta hai. Yeh legal framework hai, suggestion nahi.",
 "what_would_prove_it_wrong": "Kuch nahi - yeh kanoon hai. Par kanoon badal sakta hai, aur learner ko latest circular khud dekhna chahiye.",
},
"C3": {
 "why_it_matters": "Buy aur sell order types ka farq samajhna zaroori hai kyunki galat type mehnga padta hai - market order fast hai par price control nahi, limit order price control deta hai par fill na hone ka risk.",
 "worked_example": "Tum ₹500 par khareedna chahte ho. Market order lagaya, stock ₹503 par khula - tum ₹503 par khareede. Limit order ₹500 lagaya, stock ₹503 par khula aur kabhi neeche nahi aaya - tumne kuch nahi khareeda. Dono 'buy' hain, dono theek hain, par nateeje alag.",
 "what_would_prove_it_wrong": "Yeh mechanics hain, daava nahi. Par 'market order hamesha behtar hai' ek daava hai aur galat hai.",
},
"C4": {
 "why_it_matters": "Stop loss ek risk tool hai, prediction nahi. Learner ko pata hona chahiye ki SL lagana aur SL-M lagana do alag cheezein hain.",
 "worked_example": "Tumne ₹500 par khareeda, SL ₹490 par lagaya. Stock ne ₹489.50 par gap-down khola. SL order ₹490 par trigger hua par fill ₹489.50 par hua - ya usse bhi neeche, agar gap bada tha. SL price guarantee nahi hai, trigger hai.",
 "what_would_prove_it_wrong": "Agar SL hamesha exact price par fill hota, toh gap risk nahi hota. Gap risk asli hai aur har gap-down din usse dikhata hai.",
},
"C5": {
 "why_it_matters": "Short selling ka mechanics samajhna zaroori hai kyunki uska loss theoretically unlimited hai - price upar jitna jayega, loss utna.",
 "worked_example": "Tumne 100 shares ₹500 par short kiye (₹50,000 mila). Stock ₹1,000 ho gaya. Wapas dene ke liye tumhe ₹1,00,000 chahiye - tumhara loss ₹50,000, jo tumhare poore capital se zyada ho sakta hai. Long position mein loss maximum 100% hota hai; short mein woh seema nahi hai.",
 "what_would_prove_it_wrong": "Yeh mechanics hain. Par 'short selling market ko girata hai' ek daava hai, aur uska test alag hai.",
},
"C6": {
 "why_it_matters": "MIS (intraday) position 3:20 par square off ho jati hai. Jo yeh nahi jaanta woh apni position kho deta hai bina soche.",
 "worked_example": "Tumne MIS mein ₹1,00,000 ki position li. 3:20 par broker usse square off karta hai - chahe tum ₹5,000 profit mein ho ya ₹5,000 loss mein. Agar us waqt price kharaab hai, tum woh price lete ho jo market de raha hai.",
 "what_would_prove_it_wrong": "Yeh broker ke rules hain, aur broker ke page par verify ho sakte hain. Jo broker square-off time saaf nahi batata, usse bacho.",
},
"C7": {
 "why_it_matters": "CNC (delivery) mein position raat bhar rehti hai par poora paisa dena padta hai. MIS mein kam margin lagta hai par position 3:20 par khatam. Yeh leverage ka farq hai, aur wahi sabse zyada traders ko maarta hai.",
 "worked_example": "₹1,00,000 ka stock: CNC mein ₹1,00,000 chahiye. MIS mein 5x margin par ₹20,000 chahiye. Ab stock 5% gira: CNC mein ₹5,000 loss (5% of your money), MIS mein ₹5,000 loss (25% of your money). Leverage ne loss ko paanch guna bana diya.",
 "what_would_prove_it_wrong": "Yeh arithmetic hai. Par 'MIS se zyada kamate hain' ek daava hai, aur leverage loss bhi utna hi badhata hai.",
},
"C8": {
 "why_it_matters": "Short selling penalty aur settlement penalties chhoti dikhti hain par chhoti account par bhaari padti hain.",
 "worked_example": "Agar tum short position ko settle nahi kar paate (delivery fail), exchange penalty lagata hai - aur woh fixed nahi, auction price par depend karta hai. Ek ₹10,000 ki position par ₹2,000 penalty lag sakti hai. Woh 20% hai, ek chhoti galti par.",
 "what_would_prove_it_wrong": "Yeh exchange rules hain. Learner ko apne broker ka penalty schedule khud padhna chahiye - woh har broker par alag likha hota hai.",
},
"D1": {
 "why_it_matters": "Panic selling mein sabse zyada paisa banta aur haarta hai. Learner ko pata hona chahiye ki panic kaise naapte hain, aur kya woh naap aage kuch batati hai.",
 "worked_example": "Nifty 2% neeche, advances 3 aur declines 47 - woh panic day hai. Repo ne gap-down naapa: 262,983 gap-down dinon mein se 67.5% ne wahi session mein gap bhara. Matlab panic day mein bhi, do-tihai se zyada baar price wapas aaya.",
 "what_would_prove_it_wrong": "Agar panic ke baad lagatar girawat aati, toh panic sell karna sahi hota. 67.5% fill rate ulta kehta hai - par woh baaki 32.5% hai jo sab kuch kha jata hai.",
},
"D2": {
 "why_it_matters": "Basket buying ka matlab hai ek saath kai stocks khareedna, aksar index ke hisaab se. Learner ko pata hona chahiye ki yeh diversification hai ya wahi risk doosre naam se.",
 "worked_example": "Agar tumne 10 bank stocks khareede, tumne diversify nahi kiya - tumne ek hi sector 10 baar khareeda. Bank Nifty 3% gira to tumhare 10 mein se 9 gire. Asli diversification tab hoti hai jab cheezein alag-alag chalti hain.",
 "what_would_prove_it_wrong": "Agar sector ke andar ke stocks ka correlation kam hota, toh 10 bank stocks diversification hote. Correlation repo mein naapa ja sakta hai - aur woh aksar 0.7 se upar hota hai.",
},
"D3": {
 "why_it_matters": "'Blood bath' ek label hai, naap nahi. Learner ko poochhna chahiye kitna, kis index par, kis baseline ke against.",
 "worked_example": "Nifty 1.5% neeche with 45 declines - kuch log isse blood bath kehte hain. Wahi 1.5% jab 10 saal ka average daily move 0.9% hai, woh 1.7 standard deviation hai - asaadharan par disaster nahi. Label se zyada number bolo.",
 "what_would_prove_it_wrong": "Agar 'blood bath' days ke baad lagatar bounce aata, toh label kaam ka hota. Repo ke gap tests kehte hain bounce aksar aata hai par 32.5% baar nahi.",
},
"D4": {
 "why_it_matters": "Advance-decline ratio sabse purana breadth measure hai aur sabse zyada galat padha jata hai. 1.0 ka matlab barabar hai, 2.0 ka matlab do advances par ek decline - par woh batata nahi ki kitna bada move hua.",
 "worked_example": "Nifty flat hai par advances 40 aur declines 10 - breadth strong hai. Yeh matlab hai ki bade stocks gir rahe hain aur chhote chadh rahe hain. Index flat dikhta hai par andar se woh broad rally hai. Ulta bhi hota hai: Nifty upar par advances 10, declines 40 - sirf 2-3 bhaari stocks usse upar kheench rahe hain.",
 "what_would_prove_it_wrong": "Agar breadth agle hafte ke return ka anuman kar paati, toh woh leading indicator hoti. Repo ne breadth ko test kiya aur uska edge noise se kam tha.",
},
"D5": {
 "why_it_matters": "Index weightage samajhna zaroori hai kyunki Nifty 50 ka 1% move 50 stocks ka average nahi hai - 3-4 bhaari stocks usse decide karte hain.",
 "worked_example": "Agar top 5 stocks ka Nifty mein 40% weight hai, toh woh 5 stocks 2.5% upar gaye aur baaki 45 flat rahe, Nifty 1% upar dikhega. Toh 'market upar hai' ka matlab 'market ka 40% hissa upar hai' - poora market nahi.",
 "what_would_prove_it_wrong": "Weightages NSE publish karta hai aur woh badalte rehte hain. Purani weightage se aaj ka index calculate karna galat hoga - aur wahi galti aksar hoti hai.",
},
"D6": {
 "why_it_matters": "Trend identify karna aasan lagta hai jab tak tum asli chart par nahi jaate. Learner ko pata hona chahiye ki trend ka definition hi window par depend karta hai.",
 "worked_example": "Ek stock 1 saal mein upar hai, 1 mahine mein neeche, 1 hafte mein upar. Toh trend kya hai? Teenon sach hain, kyunki trend ka koi absolute matlab nahi - woh window ke saath aata hai. Isliye 'trend upar hai' bina window bataye bekaar hai.",
 "what_would_prove_it_wrong": "Agar trend identification se agle period ka return predict hota, toh woh kaam ka hota. Repo ne momentum test kiya: 27 tests mein se 10 survive kiye, par edge chhota tha.",
},
"D7": {
 "why_it_matters": "Price behaviour - gap, range, close - woh raw material hai jisse sab indicators bante hain. Learner ko pehle woh dekhna chahiye, indicator baad mein.",
 "worked_example": "Repo ne 2 saal ke hourly data par teen cheezein naapin: gap-up 535,681 dinon mein 72.8% ne wahi session mein bhara; overnight return +0.3589%; intraday return -0.3120%. Matlab poora return raat mein banta hai aur din ka hissa negative hai.",
 "what_would_prove_it_wrong": "Agar intraday positive hota, toh day trading ka case banta. 2,447 stocks par woh negative nikla - par woh equal-weighted sample hai, jahan micro caps haavi hain.",
},
"D8": {
 "why_it_matters": "Total performance ka matlab hai return ke saath risk dekhna. 20% return jo 40% drawdown ke saath aaya, woh 12% return se bura hai jo 5% drawdown ke saath aaya.",
 "worked_example": "Do plans: A 20% CAGR par -40% drawdown, B 12% CAGR par -5% drawdown. ₹1,00,000 se A ₹1,20,000 banata hai par beech mein ₹60,000 tak girta hai - kai log wahin bech dete hain. B ₹1,12,000 banata hai aur woh bechne ka mann nahi karta. Realised return A ka aksar B se kam hota hai.",
 "what_would_prove_it_wrong": "Agar drawdown se koi farq na padta, toh sirf return dekhna kaafi hota. Behaviour gap asli hai - aur wahi reason hai ki mutual fund returns aur investor returns alag hote hain.",
},
"E1": {
 "why_it_matters": "Option stock list - jin stocks par options available hain - chhoti hoti hai aur badalti rehti hai. Learner ko pata hona chahiye ki list ka koi matlab nahi jab tak liquidity na dekho.",
 "worked_example": "Ek stock F&O list mein hai par uske options par spread ₹5 hai aur open interest 200 lots. Tum ₹5 kharch karke enter hote ho aur ₹5 kharch karke nikalte ho - 10% edge ke bawajood. Liquidity ke bina list bekaar hai.",
 "what_would_prove_it_wrong": "Agar F&O list mein hone se hi liquidity aa jati, toh list kaafi hoti. Spread dekhna padta hai - aur woh list se nahi aata.",
},
"E2": {
 "why_it_matters": "SL/SR aur indicators ke saath report likhna - yahi woh jagah hai jahan sabse zyada confident jhooth bante hain. Learner ko report likhna aana chahiye jo apne aap ko galat sabit kar sake.",
 "worked_example": "Ek achhi report: 'RELIANCE 20-din par +4.2%, Nifty +2.1% - 2.1 points aage. 20 din mein 13 upar, 7 neeche. Cost ke baad 2.0 points. Sample: 1 stock, 20 din - chhota hai.' Ek kharab report: 'RELIANCE strong hai, target ₹3,000.' Pehla testable hai, doosra nahi.",
 "what_would_prove_it_wrong": "Agar report mein baseline, sample aur window na ho, woh report nahi hai. Aur agar report ke baad usse galat sabit karne ka rasta na ho, woh analysis nahi - woh promotion hai.",
},
}


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the Learn card from the notebook outline.")
    ap.add_argument("--base", default="data/learn_my_first_trade.json")
    ap.add_argument("--out", default="docs/learn_mft.json")
    args = ap.parse_args()

    base = json.loads(Path(args.base).read_text(encoding="utf-8"))
    enriched, missing = 0, []
    for sec in base.get("sections", []):
        for les in sec.get("lessons", []):
            extra = DEEP.get(les["id"])
            if extra:
                les.update(extra)
                enriched += 1
            else:
                missing.append(les["id"])
            # every lesson carries the four questions a learner should be able to ask of any claim
            les["ask_this"] = [
                "What is the window?",
                "How many samples?",
                "What is the baseline?",
                "What would prove this wrong?",
            ]

    out = dict(base)
    out["enriched"] = enriched
    out["note"] = (base.get("note", "") + " Every lesson now carries why it matters, a worked "
                   "example with real numbers where this repo has them, and the test that would "
                   "falsify it. A lesson that cannot be falsified is not a lesson, it is a belief.")
    Path(args.out).write_text(json.dumps(out, separators=(",", ":")))
    print(f"lessons: {sum(len(s['lessons']) for s in out['sections'])} | enriched: {enriched}")
    if missing:
        print(f"  without deep content: {missing}")
    import os
    print(f"  -> {args.out} ({os.path.getsize(args.out)/1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
