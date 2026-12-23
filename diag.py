import datetime as dt, json
from concurrent.futures import ThreadPoolExecutor
import utils.ttm_auto as t, utils.fetch_guidance as fg
ant = {}
for r in json.load(open("utils/ttm_diario.json")): ant[r["ticker"]] = r
sec = json.load(open("utils/contabil_sec.json"))
alvo = sorted({x for x in json.load(open("utils/guidance_tickers.json")) if t.config_ativo(x)["regra"] == "xbrl"} | {"KLAC"})
F = t.Fontes(); F.cik("AAPL")
def um(x):
    try:
        n = t.Fontes(F.rede); n._cik = F._cik; r = n.calcular_ttm(x); cik = F.cik(x)
        fatos = F.rede.json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json") if (x in sec or x in ("KLAC", "CRWD")) else None
        app = fg.lpa_ttm_sec(fatos, dt.date.today(), x) if fatos else None
        ev = t.base_acoes.desdobramentos(n._fatos_xbrl(cik, "EarningsPerShareDiluted", "USD/shares") or [], n._acoes_xbrl(cik))
        return x, r, app, [e for e in ev if e[0] > "2024"]
    except Exception as e:
        return x, None, repr(e)[:150], None
with ThreadPoolExecutor(4) as p:
    for x, r, app, ev in p.map(um, alvo):
        a = ant.get(x) or {}; r = r or {}
        print("#" + json.dumps([x, a.get("lpa_ttm"), r.get("lpa_ttm"), a.get("lucro_ttm"), r.get("lucro_ttm"), r.get("status"), r.get("pendencias"), ev,
              (sec.get(x) or {}).get("lpa_12m"), app.get("lpa_12m") if isinstance(app, dict) else app, r.get("nota_continuas"), r.get("tem_descontinuadas"), r.get("lpa_total"), r.get("lucro_total")]))
