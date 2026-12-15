# Plani i radhës (9 dhjetor 2026)

Përmbledhje e asaj që folëm, që të vazhdojmë nga laptopi. Asnjë hap nuk prek para reale.

## 0. Marrëveshja për laptopin

Kur përdoruesi thotë **"dërgoje në kompjuter"**, mesazhi i dërgohet direkt Claude-it në VS Code (seanca
"Raportet e robotit kripto", Remote Control) me send_message. Pa këtë fjalë, asgjë nuk dërgohet atje.

## 1. Në laptop (Claude në VS Code)

Mesazhi për Claude-in në VS Code:

> Bëj `git pull origin main`. Pastaj mbyll dritaren e ekipit me Ctrl+C dhe nise përsëri me `start_ekipi.bat`.
> Mos e prek robotin e MT5. Pas 3 minutash më trego nëse skedari `crypto_bot_flow.jsonl` ka rreshta.

Kjo nis regjistrimin e rrjedhës së parave të MEXC (blerje/shitje aktive, libri i urdhrave, kontratat e hapura)
çdo minutë. Pas 3–4 javësh: `python -m crypto_bot rrjedha` tregon nëse paralajmërojnë lëvizjen.

## 2. Strategjitë e reja për analistin dhe turneun (simulim)

Të provuara në 3 vjet BTC 30m, komision 0.01% për anë (sa MEXC), rrezik 0.5% për tregti:

| | Hyrja | Dalja | Fiton | 3 vjet | Rënia max |
|---|---|---|---|---|---|
| **A** | shigjeta 4h Buy/Sell + 30m sapo del nga tërheqja | SL 2×ATR; mbyllje kur shigjeta 1h kthehet kundër, pas +1R | 34% | +67% | 13% |
| **B** | MA5/10/30/60 të renditura + SAR kthehet + shigjeta 4h | SL 2×ATR; SL ndjek SAR-in 1h pas +2R | 32% | +56% | 10% |
| **C** | 30m, 1h, 4h, 1D të gjitha Strong Buy/Sell | SL 4×ATR, TP 1R | 59% | +15% | 4% |

"Shigjeta" = vlerësimi si te MEXC (14 mesatare + 11 oshilatorë, nga −1 deri +1).

**U ndërtuan (9 dhjetor):** `crypto_bot/gauge.py` (shigjeta + SAR), strategjitë `shigjeta` (A), `masar` (B, me
stop ndjekës 1×ATR pas +1R në vend të SAR 1h) dhe `fuqia` (C), kandidatët `f_shigjeta30`, `f_masar30`, `f_fuqia30`
te analisti/turneu, familjet e reja te laboratori, `fee_pct` i Fokusit 0.01 (MT5 mbetet 0.04 për spread-in).

Me motorin e robotit (interes i përbërë, stop-i i prekur me hendek mbyllet te hapja e qiririt, jo te niveli):
A +80% (rënia 16%, 34% fitore), B +33% (rënia 9%, 53% fitore), C +17% (rënia 4%, 59% fitore), 3 vjet 30m.
B del më poshtë se në kërkim (+54%) sepse kërkimi e mbyllte stop-in ndjekës te niveli edhe kur çmimi hapej përtej
tij; shifra e robotit është ajo e ndershme (live, stop-i kontrollohet çdo minutë, pra diku mes të dyjave).

Ekipi aktual dhe roboti i MT5 mbeten siç janë; strategjitë e reja hyjnë në ekip vetëm nëse fitojnë live në turne.

## 3. Çfarë u provua dhe NUK ndihmoi (mos e përsërit)

- TP i afërt (0.5–1R) me komision 0.04%: humbje. Me 0.01% punon vetëm me hyrje të forta (strategjia C).
- Hyrjet në 5m dhe 1m: pa avantazh.
- Stop te hyrja pas 1R ose 0.75R në vend të 2R: pa përmirësim.
- Filtër ADX 4h > 20/25 për tregun anash: heq edhe tregtitë e mira, fitimi bie.
- SAR 30m si stop ndjekës: shumë i ngushtë.

## 4. Roboti i MT5 (demo) deri tani

**11 dhjetor:** MT5 kaloi nga A te `f_mtf30`. A nuk dha asnjë sinjal në 2 ditë (30m s'u tërhoq mbi ±0.3 gjatë
lëvizjeve të drejtpërdrejta) dhe, më e rëndësishmja, me koston e MT5 (0.04%) A del vetëm +35% (rënia 20%) në 3 vjet,
ndërsa f_mtf30 +77% (rënia 17%), me ~310 tregti në vend të ~940. A mbetet në turne (MEXC 0.01%).
12 dhjetor: përdoruesi vendosi ta mbajë f_mtf30 në MT5 si test afatgjatë (pa C, pa ndryshim daljesh). Provat:
dalje më të shpejta (TP 1–3R, stop ndjekës, stop te hyrja pas 1R) e përkeqësojnë f_mtf30 me koston e MT5; C me 0.04%
del +16% në 3 vjet, rënia 4%, 60% fitore. Hapi i ardhshëm i përmirësimit: MT5 të ndjekë analistin (pas testit).
A me prag tërheqjeje 0.1 doli +129% me 0.01% (+53% me 0.04%): kandidat për laboratorin, jo ende për MT5.
**13 dhjetor:** f_mtf30 në MT5 humbi dy herë rresht nga −1R (short 46,744 → stop 47,667; short 47,667 → stop 48,260,
−44.63 EUR, bilanci 9,891). Roboti punoi sipas rregullave (sinjali përputhet me MEXC). Provat në 3 vjet (kosto 0.04%):
- hyrje vetëm kur çmimi është *së paku* X ATR larg vijës 4h: pothuajse pa ndryshim (+75% deri +80%), u hoq;
- **pa hyrje kur çmimi është > 6 ATR larg vijës 4h** (i shtrirë tepër, rrezik kthimi): +88% (rënia 16%) kundrejt
  +76% (17%), më mirë në çdo vit (2024, 2025, 2026). 8 ATR: +84%; 5 ATR: +80%; 4 ATR e poshtë: shumë më keq.
  Do ta kishte ndaluar shortin e 11 dhjetorit (7 ATR larg), jo atë të 12 dhjetorit (5.4 ATR).
  U shtua si kandidat `f_mtf30_kufi` (`mtf_max_gap_atr` = 6) në turne; MT5 mbetet me f_mtf30 derisa ta provojë live.

**9 dhjetor, pasdite:** me kërkesën e përdoruesit, MT5 demo kaloi te strategjia A (`--kandidat f_shigjeta30` te
`start_mt5_demo.bat`), sepse strategjia e vjetër (1D/8h/4h të gjitha në një drejtim) nuk e kapi ngritjen
44.8k → 49.7k, ndërsa A dha blerje në 03:30 te ~47.35k. Qirinjtë e MT5 kthehen në UTC për shigjetën.
Komisioni i MT5 mbetet 0.04%. Për t'u kthyer te e vjetra: hiq `--kandidat f_shigjeta30` nga bat-i.


- 6 dhjetor: short 0.02 te 43,808 → u mbyll kur u kthye trendi 4h te 45,836: −37 EUR.
- 8 dhjetor: short 0.05 te 47,357 → arriti +1R (46,183), pastaj BTC u ngjit te 47,800;
  u mbyll +3.93 EUR sepse SL u zhvendos me dorë te 47,265.
- Tregu pas rënies 64k → 41k po ecën anash 46–48.5k: ky është terreni ku strategjitë e trendit humbin pak e nga pak.

## 4b. 14 dhjetor: dy ndryshimet e MT5 (U BËNË në kod; laptopi i merr me "dërgoje në kompjuter")

1. **Rilidhje automatike me MT5**: më 13 dhjetor MT5 u përditësua dhe u rindez; roboti përsëriste
   "Simboli 'BTCUSD' nuk gjendet në MT5" sepse lidhja e vjetër u këput. Roboti të rilidhet vetë
   (`mt5.initialize` + `symbol_select`) pa u rindezur me dorë. Bërë te `crypto_bot/mt5.py` (`reconnect`, `_retry`,
   `_positions`): kur MT5 kthen None, roboti rilidhet një herë dhe riprovon; "pa pozicione" me lidhje të këputur
   nuk merret më si "stop-i e mbylli" (gabim → cikli riprovon).
2. **Filtri 6 ATR edhe në MT5**: `--kandidat f_mtf30_kufi` te `start_mt5_demo.bat` (bërë). Pozicioni i hapur ruhet:
   skedari i gjendjes (`crypto_bot_state_mt5_live.json`) nuk varet nga kandidati dhe daljet janë të njëjta.

## 4c. 14 dhjetor: TP të shumëfishta, sniper, tregu anash, tregje të tjera (3 vjet, kosto 0.04%, rrezik 0.5%)

**U ndërtua:** `tp_levels` (një SL, disa TP; pas TP1 stop-i te hyrja; pjesa pa TP vrapon deri te sinjali i daljes)
në testet historike, te roboti live dhe në MT5 (mbyllje e pjesshme e vëllimit). Laboratori i kombinon vetë
(familjet mtf dhe fuqia). Kandidatë të rinj në turne:
- `f_fuqia30_tp3`: C me ⅓ 1R · ⅓ 2R · ⅓ 3R → +16%, rënia 4%, 59% fitore, çdo vit plus (vetëm BTC; ETH/SOL ~0).
- `f_mtf30_kufi_tp`: ½ te 2R + ½ vrapon → +52%, rënia 9%, 37% fitore (pa TP: +89%, rënia 16%, 18% fitore).

**Nuk funksionuan (mos i përsërit pa ide të re):**
- Sniper te nivelet (fund/maje e konfirmuar, prekje ose "sweep" me qiri refuzimi, me/pa trend 4h, stop 0–2.5 ATR,
  TP 2R/3R/⅓⅓⅓): −6% deri −82%; edhe pa kosto avantazhi është ~0R për tregti.
- Tregu anash (Bollinger 2/2.5 + RSI, vetëm kur 4h s'ka trend): −1% deri −59%.
- SL 1% / TP 2% me 10x: zeron llogarinë me çdo hyrje (C: +13% por rënie 92%).
- Hyrje me limit më mirë se sinjali: 0.25 ATR jep +112% kundrejt +87%, por është i brishtë (me mbushje pak më të
  vështirë bie në +77%). 0.15 ATR: +95% deri +100%. Përfitim i vogël; s'u ndërtua.

**Premtuese:** f_mtf30_kufi në BTC + ETH bashkë: +147% (rënia 24%) kundrejt BTC vetëm +89% (16%); SOL nuk ndihmon.
Kërkon që Fokus/MT5 të luajë më shumë se një simbol (ETHUSD në MT5) – hapi i radhës i mundshëm.
Kufiri ditor ekziston tashmë: `max_daily_loss_pct` 5% dhe `max_consecutive_losses` 3.

## 4d. Rregulli me shkallë 4R → +2R, 6R → +4R, 8R → +6R (U NDËRTUA 15 dhjetor: `lock_steps`)

Kur tregtia arrin +4R, stop-i kalon te +2R (fitim i kyçur). 3 vjet f_mtf30_kufi, kosto 0.04%: +96% (rënia 10%)
kundrejt +87% (11%) si tani; shkallë 4R→2R, 6R→4R, 8R→6R: +93%; mbyllja e ½ te 4R: +49% (jo).
U ndërtua `lock_steps` te manage_stop (testet historike, roboti live, stop-i në server MT5) dhe te laboratori.
Kandidati `f_mtf30_kufi_shkalle`: +97% (rënia 11%, 2025 +3%) kundrejt f_mtf30_kufi +90% (16%, 2025 −6%).
Kujdes: te f_mtf30 pa filtrin 6 ATR shkalla s'ndihmon (+73% kundrejt +78%). 15 dhjetor: shorti 0.07 @47,808.57 (f_mtf30_kufi) u mbrojt me dorë sipas rregullit: SL te +2R (46,531)
kur arriti 4R, pastaj te +4R (45,250) kur arriti 6.4R (fundi ~43,600). U mbyll nga SL te 45,250: ~+167 EUR (+4R).
Bilanci MT5: 10,058.18 EUR (nga 9,891.47).

## 5. Idetë nga biseda në chat (9 dhjetor) dhe provat e tyre

Biseda në chat supozonte një robot MQL5; roboti ynë është në Python (`crypto_bot`, lidhet me MT5 me
`MetaTrader5`), dhe i gjithë kodi dhe historia janë në këtë depo. Idetë e saj: TP te swing low/high-i i
fundit, mbyllje pas "sweep"-it (çmimi çan low-in e vjetër dhe qiriri mbyllet mbrapsht), trailing stop 1×ATR,
mbyllje e pjesshme, breakeven pas 1R. Provat në 3 vjet BTC 30m (SL 2×ATR, komision 0.01%, rrezik 0.5%):

| Strategjia | Dalja bazë | TP te swing-u | Mbyllje pas sweep-it | Trailing 1×ATR pas +1R |
|---|---|---|---|---|
| A (shigjeta 4h + 30m) | +56% | −10% deri −14% | −14% | +16% |
| **B (MA + SAR + 4h)** | +27% | +23% deri +24% | +41%, rënia 8.6% | **+54%, fiton 54%, rënia 8.2%, çdo vit plus** |
| Si roboti aktual (3 trende) | **+116%** | +30% deri +39% | +21% | +42% |

Përfundimi: trailing-u 1×ATR dhe mbyllja pas sweep-it i shkojnë mënyrës MA + SAR (B), por e dobësojnë
robotin aktual dhe strategjinë A. Mbyllja e pjesshme dhe breakeven pas 1R ishin provuar më parë: pa përmirësim.
Prandaj B ndërtohet me trailing 1×ATR pas +1R (ose SAR 1h: +56%); A dhe roboti aktual mbeten me daljet e tyre.
