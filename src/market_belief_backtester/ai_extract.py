from __future__ import annotations

import csv
import hashlib
import json
import os
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEFAULT_DEEPSEEK_MODEL = "deepseek-chat"


KNOWN_ASSET_ALIASES: dict[str, list[str]] = {
    "XAUUSD": ["黄金", "现货黄金", "伦敦金", "金价", "gold"],
    "XAGUSD": ["白银", "银价", "silver"],
    "CL": ["原油", "wti", "美油", "纽约原油"],
    "BCO": ["布伦特", "布油", "brent"],
    "COPPER": ["伦铜", "comex铜", "铜期货"],
    "ALUMINUM": ["铝期货"],
    "SHFE_COPPER": ["沪铜"],
    "SHFE_ALUMINUM": ["沪铝"],
    "SHFE_ZINC": ["沪锌", "锌"],
    "SHFE_LEAD": ["沪铅", "铅"],
    "SHFE_NICKEL": ["沪镍", "镍"],
    "SHFE_TIN": ["沪锡", "锡"],
    "SHFE_GOLD": ["沪金", "上海黄金"],
    "SHFE_SILVER": ["沪银", "上海白银"],
    "SHFE_REBAR": ["螺纹钢", "螺纹"],
    "SHFE_HOT_COIL": ["热卷", "热轧卷板"],
    "SHFE_STAINLESS": ["不锈钢"],
    "SHFE_FUEL_OIL": ["燃料油", "燃油"],
    "SHFE_BITUMEN": ["沥青"],
    "SHFE_PULP": ["纸浆"],
    "SHFE_ALUMINA": ["氧化铝"],
    "SHFE_BUTADIENE_RUBBER": ["合成橡胶", "丁二烯橡胶"],
    "INE_CRUDE": ["国内原油", "上海原油", "sc原油"],
    "INE_LOW_SULFUR_FUEL": ["低硫燃料油", "低硫燃油", "低硫"],
    "INE_NO20_RUBBER": ["20号胶", "二十号胶"],
    "INE_COPPER": ["国际铜"],
    "INE_CONTAINER": ["集运欧线", "欧线集运", "集运"],
    "DCE_SOYBEAN_A": ["豆一", "黄大豆1号"],
    "DCE_SOYBEAN_B": ["豆二", "黄大豆2号"],
    "DCE_SOYMEAL": ["豆粕"],
    "DCE_SOY_OIL": ["豆油"],
    "DCE_PALM_OIL": ["棕榈油", "棕油"],
    "DCE_CORN": ["玉米"],
    "DCE_CORN_STARCH": ["玉米淀粉", "淀粉"],
    "DCE_EGG": ["鸡蛋"],
    "DCE_LLDPE": ["塑料", "lldpe"],
    "DCE_PVC": ["pvc"],
    "DCE_PP": ["聚丙烯", "pp"],
    "DCE_COKE": ["焦炭"],
    "DCE_COKING_COAL": ["焦煤"],
    "DCE_IRON_ORE": ["铁矿石", "铁矿"],
    "DCE_EG": ["乙二醇", "eg"],
    "DCE_EB": ["苯乙烯", "eb"],
    "DCE_LPG": ["液化石油气", "lpg"],
    "DCE_LIVE_HOG": ["生猪"],
    "CZCE_WHITE_SUGAR": ["白糖", "糖"],
    "CZCE_COTTON": ["棉花", "郑棉"],
    "CZCE_PTA": ["pta"],
    "CZCE_METHANOL": ["甲醇"],
    "CZCE_GLASS": ["玻璃"],
    "CZCE_RAPESEED_MEAL": ["菜粕"],
    "RAPESEED_OIL": ["菜油", "菜籽油", "郑油", "菜油期货", "菜籽油期货"],
    "CZCE_FERROSILICON": ["硅铁"],
    "CZCE_SILICOMANGANESE": ["锰硅"],
    "CZCE_APPLE": ["苹果期货"],
    "CZCE_RED_DATE": ["红枣"],
    "RUBBER": ["橡胶", "天然橡胶", "沪胶", "橡胶期货", "天然橡胶期货"],
    "UREA": ["尿素", "尿素期货"],
    "CZCE_SODA_ASH": ["纯碱"],
    "CZCE_POLYESTER_STAPLE": ["短纤"],
    "CZCE_PEANUT": ["花生"],
    "CZCE_PX": ["对二甲苯", "px"],
    "GFEX_INDUSTRIAL_SILICON": ["工业硅"],
    "GFEX_LITHIUM_CARBONATE": ["碳酸锂"],
    "GFEX_POLYSILICON": ["多晶硅"],
    "CFFEX_IF": ["沪深300股指期货", "if期货"],
    "CFFEX_IH": ["上证50股指期货", "ih期货"],
    "CFFEX_IC": ["中证500股指期货", "ic期货"],
    "CFFEX_IM": ["中证1000股指期货", "im期货"],
    "CFFEX_T": ["10年期国债期货", "十年国债期货"],
    "CFFEX_TF": ["5年期国债期货", "五年国债期货"],
    "CFFEX_TS": ["2年期国债期货", "两年国债期货"],
    "DXY": ["美元指数", "美指", "dxy"],
    "US10Y": ["10年期美债", "十年期美债", "美国10年期国债", "美债收益率"],
    "BTC": ["比特币", "btc", "bitcoin"],
    "ETH": ["以太坊", "eth", "ethereum"],
    "SPX": ["标普500", "标普", "s&p 500", "sp500"],
    "NDX": ["纳斯达克100", "纳指100", "nasdaq 100"],
    "IXIC": ["纳斯达克综合", "纳斯达克指数", "纳指"],
    "DJI": ["道琼斯", "道指"],
    "CSI300": ["沪深300"],
    "SSE": ["上证指数", "上证综指", "大盘", "a股大盘"],
    "SZSE": ["深证成指", "深成指"],
    "CHINEXT": ["创业板指", "创业板指数"],
    "STAR50": ["科创50"],
    "CSI500": ["中证500"],
    "CSI1000": ["中证1000"],
    "A50": ["上证50", "a50", "富时a50"],
    "CSI300ETF": ["沪深300etf", "300etf", "510300"],
    "DIVIDENDETF": ["高股息资产", "高股息", "红利etf", "红利低波", "510880"],
    "BANK_A": ["银行股", "银行板块", "银行etf", "中证银行", "银行"],
    "COAL_A": ["煤化工", "煤炭股", "煤炭板块", "煤炭etf"],
    "TECH_A": ["a股科技股", "科技股", "科技板块"],
    "CHIP_A": ["a股半导体", "芯片股", "半导体股", "半导体板块"],
    "ROBOT_A": ["具身智能", "机器人配件", "机器人板块"],
    "REAL_ESTATE_A": ["房地产", "地产股", "地产板块"],
    "NONFERROUS_A": ["有色金属", "有色板块"],
    "US_TECH": ["美股科技股", "美国科技股", "美股科技"],
    "US_DIVIDEND": ["美股高股息", "美国高股息", "美股高分红资产"],
    "MAOTAI": ["贵州茅台", "茅台"],
    "CATL": ["宁德时代"],
    "BYD_A": ["比亚迪a股", "比亚迪"],
    "PINGAN": ["中国平安", "平安"],
    "CMB": ["招商银行", "招行"],
    "WULIANGYE": ["五粮液"],
    "LONGI": ["隆基绿能", "隆基股份"],
    "EASTMONEY": ["东方财富"],
    "SERES": ["赛力斯"],
    "ZTE_A": ["中兴通讯"],
    "SMIC_A": ["中芯国际a股"],
    "FOXCONNIND": ["工业富联"],
    "IFLYTEK": ["科大讯飞"],
    "NIKKEI": ["日经", "日经225", "nikkei"],
    "TOPIX": ["东证指数", "topix"],
    "KOSPI": ["韩国综合", "韩国股市", "kospi", "韩股"],
    "KOSDAQ": ["kosdaq", "韩国创业板"],
    "SKHYNIX": ["sk海力士", "sk hynix", "海力士", "hynix"],
    "SAMSUNG": ["三星电子", "三星", "samsung electronics"],
    "SAMSUNGSDI": ["三星sdi", "samsung sdi"],
    "LGES": ["lg新能源", "lg energy solution"],
    "LGCHEM": ["lg化学", "lg chem"],
    "HYUNDAI": ["现代汽车", "hyundai"],
    "KIA": ["起亚", "kia"],
    "NAVER": ["naver"],
    "KAKAO": ["kakao", "韩国kakao"],
    "POSCO": ["posco", "浦项"],
    "HSI": ["恒生指数", "恒指"],
    "HSCEI": ["恒生国企", "国企指数", "h股指数"],
    "HSTECH": ["恒生科技", "恒科"],
    "TENCENT": ["腾讯", "腾讯控股"],
    "BABA_HK": ["阿里巴巴港股", "阿里港股", "9988", "阿里巴巴"],
    "MEITUAN": ["美团"],
    "XIAOMI": ["小米", "小米集团"],
    "BYD_HK": ["比亚迪港股", "比亚迪股份"],
    "HKEX": ["港交所", "香港交易所"],
    "AIA": ["友邦保险"],
    "SMIC_HK": ["中芯国际港股"],
    "JD_HK": ["京东港股", "京东集团"],
    "KUAISHOU": ["快手"],
    "LI_HK": ["理想汽车港股", "理想汽车"],
    "XPENG_HK": ["小鹏汽车港股", "小鹏汽车"],
    "NIO_HK": ["蔚来港股", "蔚来"],
    "CHINAMOBILE_HK": ["中国移动港股", "中国移动"],
    "CNOOC": ["中海油", "中国海洋石油"],
    "NVDA": ["英伟达", "nvidia"],
    "TSLA": ["特斯拉", "tesla"],
    "AAPL": ["苹果", "apple"],
    "MSFT": ["微软", "microsoft"],
    "AMD": ["amd", "超威"],
    "INTC": ["英特尔", "intel"],
    "MU": ["美光", "美光科技", "micron"],
    "AVGO": ["博通", "broadcom"],
    "TSM": ["台积电", "tsmc"],
    "ASML": ["阿斯麦", "asml"],
    "SMH": ["半导体etf", "smh"],
    "SOXX": ["soxx"],
    "GUANGXIEMEDIA": ["光线传媒"],
    "HENGDIANFILM": ["横店影视"],
}


@dataclass(frozen=True)
class Judgment:
    source_file: str
    published_at: str
    source_url: str
    summary: str
    asset: str
    direction: str
    horizon_days: int
    confidence: float
    evidence: str
    title: str = ""
    author: str = ""
    market: str = ""
    asset_name: str = ""
    horizon_label: str = ""
    key_claim: str = ""
    reasoning: str = ""
    risk_notes: str = ""
    is_actionable: bool = False
    source_type: str = ""


class DeepSeekExtractor:
    def __init__(
        self,
        api_key: str,
        base_url: str = DEFAULT_DEEPSEEK_BASE_URL,
        model: str = DEFAULT_DEEPSEEK_MODEL,
        timeout: int = 60,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    @classmethod
    def from_env(cls) -> "DeepSeekExtractor":
        api_key = os.environ.get("DEEPSEEK_API_KEY")
        if not api_key:
            raise RuntimeError("缺少 DEEPSEEK_API_KEY 环境变量")
        return cls(
            api_key=api_key,
            base_url=os.environ.get("DEEPSEEK_BASE_URL", DEFAULT_DEEPSEEK_BASE_URL),
            model=os.environ.get("DEEPSEEK_MODEL", DEFAULT_DEEPSEEK_MODEL),
        )

    def extract(self, post_text: str, source_file: str = "", prompt: str | None = None) -> list[Judgment]:
        system_prompt = prompt or SYSTEM_PROMPT
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": post_text[:20000]},
            ],
            "response_format": {"type": "json_object"},
            "max_tokens": 4096,
            "stream": False,
            "temperature": 0.1,
        }
        raw = self._post_chat_payload(payload)
        completion = json.loads(raw)
        content = completion["choices"][0]["message"]["content"]
        return parse_judgment_json(content, source_file)

    def resolve_unknown_assets(
        self,
        unresolved: list[dict[str, str]],
        known_assets: list[dict[str, str]],
    ) -> dict[str, dict[str, Any]]:
        if not unresolved:
            return {}
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": ASSET_RESOLUTION_PROMPT},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "known_assets": known_assets,
                            "unresolved": unresolved,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            "response_format": {"type": "json_object"},
            "max_tokens": 4096,
            "stream": False,
            "temperature": 0.0,
        }
        raw = self._post_chat_payload(payload)
        parsed = json.loads(raw)
        content = parsed["choices"][0]["message"]["content"]
        return parse_asset_resolution_json(content)

    def _post_chat_payload(self, payload: dict[str, Any]) -> str:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = Request(
            f"{self.base_url}/chat/completions",
            data=data,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
        except HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"DeepSeek 请求失败 HTTP {exc.code}: {body[:1000]}") from exc
        except URLError as exc:
            raise RuntimeError(f"DeepSeek 请求失败: {exc}") from exc
        return raw


def extract_posts_to_files(
    input_dir: str | Path,
    out_jsonl: str | Path,
    out_csv: str | Path,
    analysis_csv: str | Path,
    extractor: DeepSeekExtractor,
    prompt: str | None = None,
    cache_dir: str | Path = "work/ai_cache",
    errors_csv: str | Path = "outputs/ai_errors.csv",
    asset_map_csv: str | Path = "data/asset_map.csv",
    asset_resolution_csv: str | Path | None = None,
    limit: int | None = None,
    force: bool = False,
    progress: Callable[[str], None] | None = None,
) -> list[Judgment]:
    input_path = Path(input_dir)
    files = sorted((input_path / "text").glob("*.md")) if (input_path / "text").exists() else sorted(input_path.glob("*.md"))
    if limit is not None:
        files = files[:limit]
    prompt_text = prompt or SYSTEM_PROMPT

    cache_path = Path(cache_dir)
    cache_path.mkdir(parents=True, exist_ok=True)

    judgments: list[Judgment] = []
    errors: list[dict[str, str]] = []
    total = len(files)
    for index, file in enumerate(files, start=1):
        if progress:
            progress(f"DeepSeek 正在处理 ({index}/{total})：{file.name}")
        text = file.read_text(encoding="utf-8")
        cache_file = cache_path / f"{file.stem}_{_sha256_text(text)[:12]}.json"
        try:
            if cache_file.exists() and not force:
                content = cache_file.read_text(encoding="utf-8")
                file_judgments = parse_judgment_json(content, source_file=str(file))
            else:
                file_judgments = extractor.extract(text, source_file=str(file), prompt=prompt_text)
                cache_file.write_text(_judgments_to_json(file_judgments), encoding="utf-8")
            judgments.extend(file_judgments)
            message = f"完成：{file.name} -> {len(file_judgments)} 条判断"
            print(message)
            if progress:
                progress(message)
                for judgment in file_judgments[:8]:
                    asset_label = judgment.asset
                    if judgment.asset == "UNKNOWN" and judgment.asset_name:
                        asset_label = f"UNKNOWN（原名：{judgment.asset_name}）"
                    progress(
                        "  提取："
                        f"{asset_label} / {judgment.direction} / "
                        f"{judgment.horizon_days}天 / {judgment.summary or judgment.key_claim}"
                    )
                if len(file_judgments) > 8:
                    progress(f"  其余 {len(file_judgments) - 8} 条判断已写入 CSV。")
        except Exception as exc:
            errors.append({"source_file": str(file), "error": str(exc)})
            message = f"失败：{file.name} -> {exc}"
            print(message)
            if progress:
                progress(message)

    judgments, resolutions = resolve_unknown_judgments(
        judgments=judgments,
        extractor=extractor,
        asset_map_csv=asset_map_csv,
        cache_dir=cache_path,
        force=force,
        progress=progress,
    )

    write_judgments_jsonl(judgments, out_jsonl)
    write_analysis_csv(judgments, analysis_csv)
    write_statements_csv(judgments, out_csv)
    write_errors_csv(errors, errors_csv)
    write_asset_resolution_csv(
        resolutions,
        asset_resolution_csv or Path(analysis_csv).with_name("asset_resolutions.csv"),
    )
    return judgments


def load_prompt(path: str | Path | None = None) -> str:
    if path:
        return Path(path).read_text(encoding="utf-8")
    return SYSTEM_PROMPT


def parse_judgment_json(content: str, source_file: str = "") -> list[Judgment]:
    parsed = json.loads(content)
    items = parsed.get("judgments", [])
    if not isinstance(items, list):
        raise ValueError("AI 输出 JSON 中缺少 judgments 数组")

    judgments: list[Judgment] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        direction = _clean_direction(str(item.get("direction") or "neutral"))
        asset_name = str(item.get("asset_name") or "")
        summary = str(item.get("summary") or "")
        key_claim = str(item.get("key_claim") or item.get("summary") or "")
        evidence = str(item.get("evidence") or "")
        title = str(item.get("title") or "")
        asset = _resolve_known_asset(
            raw_asset=str(item.get("asset") or "UNKNOWN"),
            texts=[asset_name, summary, key_claim, evidence, title],
        )
        judgments.append(
            Judgment(
                source_file=source_file,
                published_at=str(item.get("published_at") or ""),
                source_url=str(item.get("source_url") or ""),
                summary=summary,
                asset=asset,
                direction=direction,
                horizon_days=_clean_horizon(item.get("horizon_days")),
                confidence=_clean_confidence(item.get("confidence")),
                evidence=evidence,
                title=title,
                author=str(item.get("author") or ""),
                market=str(item.get("market") or ""),
                asset_name=asset_name,
                horizon_label=str(item.get("horizon_label") or ""),
                key_claim=key_claim,
                reasoning=str(item.get("reasoning") or ""),
                risk_notes=str(item.get("risk_notes") or ""),
                is_actionable=_clean_bool(item.get("is_actionable")),
                source_type=str(item.get("source_type") or ""),
            )
        )
    return judgments


def parse_asset_resolution_json(content: str) -> dict[str, dict[str, Any]]:
    parsed = json.loads(content)
    items = parsed.get("resolutions", [])
    if not isinstance(items, list):
        raise ValueError("AI 输出 JSON 中缺少 resolutions 数组")
    resolutions: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        item_id = str(item.get("id") or "")
        if not item_id:
            continue
        asset = str(item.get("asset") or "UNKNOWN").upper().strip()
        resolutions[item_id] = {
            "asset": asset,
            "confidence": _clean_confidence(item.get("confidence")),
            "reason": str(item.get("reason") or ""),
            "proxy_name": str(item.get("proxy_name") or ""),
        }
    return resolutions


def resolve_unknown_judgments(
    judgments: list[Judgment],
    extractor: DeepSeekExtractor,
    asset_map_csv: str | Path,
    cache_dir: Path,
    force: bool = False,
    progress: Callable[[str], None] | None = None,
) -> tuple[list[Judgment], list[dict[str, str]]]:
    known_assets = load_asset_candidates(asset_map_csv)
    known_codes = {item["asset"] for item in known_assets}
    unresolved: list[dict[str, str]] = []
    index_by_id: dict[str, int] = {}
    for index, judgment in enumerate(judgments):
        if judgment.asset != "UNKNOWN":
            continue
        original_name = (judgment.asset_name or "").strip()
        if not original_name or original_name.upper() == "UNKNOWN":
            continue
        item_id = f"u{len(unresolved) + 1:04d}"
        index_by_id[item_id] = index
        unresolved.append(
            {
                "id": item_id,
                "original_name": original_name,
                "market": judgment.market,
                "direction": judgment.direction,
                "horizon_days": str(judgment.horizon_days),
                "summary": judgment.summary,
                "key_claim": judgment.key_claim,
                "evidence": judgment.evidence[:500],
                "title": judgment.title,
            }
        )

    if not unresolved:
        return judgments, []

    if progress:
        progress(f"开始二次标的映射：{len(unresolved)} 个 UNKNOWN 原名。")

    all_resolutions: dict[str, dict[str, Any]] = {}
    batch_size = 40
    for start in range(0, len(unresolved), batch_size):
        batch = unresolved[start : start + batch_size]
        cache_key = _sha256_text(
            json.dumps(
                {"known_assets": known_assets, "batch": batch, "prompt": ASSET_RESOLUTION_PROMPT},
                ensure_ascii=False,
                sort_keys=True,
            )
        )[:16]
        cache_file = cache_dir / f"asset_resolution_{cache_key}.json"
        if cache_file.exists() and not force:
            batch_resolutions = parse_asset_resolution_json(cache_file.read_text(encoding="utf-8"))
        else:
            batch_resolutions = extractor.resolve_unknown_assets(batch, known_assets)
            cache_file.write_text(
                json.dumps({"resolutions": [dict({"id": key}, **value) for key, value in batch_resolutions.items()]}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        all_resolutions.update(batch_resolutions)

    updated = list(judgments)
    audit_rows: list[dict[str, str]] = []
    for item in unresolved:
        item_id = item["id"]
        resolution = all_resolutions.get(item_id, {})
        asset = str(resolution.get("asset") or "UNKNOWN").upper().strip()
        confidence = float(resolution.get("confidence") or 0)
        reason = str(resolution.get("reason") or "")
        valid_assets = [part.strip().upper() for part in asset.replace("，", ",").split(",") if part.strip()]
        is_valid = bool(valid_assets) and all(part in known_codes for part in valid_assets)
        accepted = is_valid and asset != "UNKNOWN" and confidence >= 0.55
        old = judgments[index_by_id[item_id]]
        if accepted:
            new_asset = ",".join(valid_assets)
            updated[index_by_id[item_id]] = replace(old, asset=new_asset)
            if progress:
                progress(f"  映射：{item['original_name']} -> {new_asset}（置信度 {confidence:.2f}）{reason}")
        elif progress:
            progress(f"  保留 UNKNOWN：{item['original_name']}（置信度 {confidence:.2f}）{reason}")
        audit_rows.append(
            {
                "id": item_id,
                "original_name": item["original_name"],
                "resolved_asset": ",".join(valid_assets) if accepted else "UNKNOWN",
                "accepted": str(accepted),
                "confidence": f"{confidence:.3f}",
                "reason": reason,
                "source_file": old.source_file,
                "summary": old.summary,
            }
        )
    return updated, audit_rows


def load_asset_candidates(path: str | Path) -> list[dict[str, str]]:
    candidates: list[dict[str, str]] = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        for row in reader:
            asset = (row.get("asset") or "").strip().upper()
            if not asset:
                continue
            candidates.append(
                {
                    "asset": asset,
                    "name": (row.get("name") or "").strip(),
                    "symbol": (row.get("symbol") or "").strip(),
                    "note": (row.get("note") or "").strip(),
                }
            )
    return candidates


def write_judgments_jsonl(judgments: list[Judgment], path: str | Path) -> None:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as file:
        for judgment in judgments:
            file.write(json.dumps(judgment.__dict__, ensure_ascii=False) + "\n")


def write_analysis_csv(judgments: list[Judgment], path: str | Path) -> None:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "source_file",
                "title",
                "author",
                "published_at",
                "source_url",
                "source_type",
                "market",
                "asset_name",
                "asset",
                "direction",
                "horizon_label",
                "horizon_days",
                "confidence",
                "is_actionable",
                "key_claim",
                "summary",
                "reasoning",
                "risk_notes",
                "evidence",
            ],
        )
        writer.writeheader()
        for judgment in judgments:
            writer.writerow(judgment.__dict__)


def write_statements_csv(judgments: list[Judgment], path: str | Path) -> None:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "id",
                "author",
                "published_at",
                "source_url",
                "text",
                "asset",
                "direction",
                "horizon_days",
                "confidence",
            ],
        )
        writer.writeheader()
        for index, judgment in enumerate(judgments, start=1):
            writer.writerow(
                {
                    "id": f"ai_{index:05d}",
                    "author": judgment.author,
                    "published_at": judgment.published_at or datetime.now().isoformat(timespec="seconds"),
                    "source_url": judgment.source_url,
                    "text": judgment.summary or judgment.evidence,
                    "asset": judgment.asset,
                    "direction": judgment.direction,
                    "horizon_days": judgment.horizon_days,
                    "confidence": judgment.confidence,
                }
            )


def write_errors_csv(errors: list[dict[str, str]], path: str | Path) -> None:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["source_file", "error"])
        writer.writeheader()
        for error in errors:
            writer.writerow(error)


def write_asset_resolution_csv(rows: list[dict[str, str]], path: str | Path) -> None:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "id",
                "original_name",
                "resolved_asset",
                "accepted",
                "confidence",
                "reason",
                "source_file",
                "summary",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _judgments_to_json(judgments: list[Judgment]) -> str:
    return json.dumps(
        {"judgments": [judgment.__dict__ for judgment in judgments]},
        ensure_ascii=False,
        indent=2,
    )


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _clean_direction(value: str) -> str:
    normalized = value.strip().lower()
    mapping = {
        "看涨": "bullish",
        "上涨": "bullish",
        "多": "bullish",
        "bull": "bullish",
        "bullish": "bullish",
        "看跌": "bearish",
        "下跌": "bearish",
        "空": "bearish",
        "bear": "bearish",
        "bearish": "bearish",
        "震荡": "neutral",
        "中性": "neutral",
        "neutral": "neutral",
    }
    return mapping.get(normalized, "neutral")


def _clean_horizon(value: Any) -> int:
    try:
        days = int(value)
    except (TypeError, ValueError):
        return 30
    return min(max(days, 1), 365)


def _clean_confidence(value: Any) -> float:
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        return 0.5
    return min(max(confidence, 0.0), 1.0)


def _clean_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    normalized = str(value).strip().lower()
    return normalized in {"true", "yes", "1", "是", "可交易", "明确"}


def _resolve_known_asset(raw_asset: str, texts: list[str]) -> str:
    asset = raw_asset.strip().upper() or "UNKNOWN"
    if asset != "UNKNOWN":
        return asset

    joined = " ".join(text for text in texts if text).lower()
    matches: list[tuple[int, str]] = []
    for code, names in KNOWN_ASSET_ALIASES.items():
        for name in names:
            normalized = name.lower()
            if normalized in joined:
                matches.append((len(normalized), code))
                break
    if matches:
        return sorted(matches, reverse=True)[0][1]
    return "UNKNOWN"


ASSET_RESOLUTION_PROMPT = """你是金融标的映射助手。你的任务是把已经抽取出来但 asset=UNKNOWN 的中文原名，映射到候选行情表中的可回测标的。

你会收到 JSON：
{
  "known_assets": [{"asset": "BANK_A", "name": "银行ETF", "symbol": "512800.SS", "note": "..."}],
  "unresolved": [{"id": "u0001", "original_name": "银行股", "market": "A股", "summary": "..."}]
}

只输出 JSON，不要输出解释文字。格式必须是：
{
  "resolutions": [
    {
      "id": "u0001",
      "asset": "BANK_A",
      "proxy_name": "银行ETF",
      "confidence": 0.82,
      "reason": "原名是A股银行股，候选表中BANK_A是银行板块ETF代理"
    }
  ]
}

规则：
1. asset 只能从 known_assets[].asset 中选择，或写 UNKNOWN。不能编造新代码。
2. 宽泛板块优先映射成指数/ETF代理，不要强行映射到单一股票。例如银行股→银行ETF，高股息资产→红利/高股息ETF，美股科技股→美国科技股ETF。
3. 如果原名是投资方法、哲学概念、估值方法、游戏饰品、没有市场价格的主题，写 UNKNOWN。
4. 如果原文明确是多个可交易公司或主题，可以用英文逗号返回多个 asset，例如 GUANGXIEMEDIA,HENGDIANFILM。不要超过 3 个。
5. 置信度低于 0.55 的情况请写 UNKNOWN。
6. 不要给投资建议，只做标的映射。
"""


SYSTEM_PROMPT = """你是金融文本结构化助手。你的任务不是预测市场，而是把作者已经表达的市场判断抽取成机器可回测的结构。

请只输出 JSON，不要输出解释文字。JSON 格式必须是：
{
  "judgments": [
    {
      "title": "原文标题，优先使用 Markdown 头部 YAML 的 title",
      "author": "作者，优先使用 Markdown 头部 YAML 的 author",
      "published_at": "原文发布时间，优先使用文档头部 YAML 中的 published_at，ISO 8601 字符串",
      "source_url": "原文链接，优先使用文档头部 YAML 中的 url",
      "source_type": "answer、article、rss、web、csv、futu、truth-social、x-post、speech、press-release 等",
      "market": "市场分类，例如 黄金、美股、A股、港股、加密货币、宏观、其他",
      "asset_name": "中文标的名，例如 黄金、沪深300、纳斯达克、比特币",
      "summary": "一句中文概括，保留作者判断，不添加你自己的观点",
      "asset": "可交易标的代码，例如 XAUUSD、CSI300、SSE、NIKKEI、KOSPI、HSI、HSTECH、AAPL、SAMSUNG、SKHYNIX、SHFE_COPPER、DCE_IRON_ORE、CZCE_METHANOL、RAPESEED_OIL、RUBBER、UREA；不确定则写 UNKNOWN",
      "direction": "bullish、bearish、neutral 三选一",
      "horizon_label": "短线、中期、长期、不明确 四选一",
      "horizon_days": "整数天数；普通短线默认 7，中期默认 30，长期默认 180，不确定默认 30；但富途牛牛/futu 短评默认 1，最多默认 3",
      "confidence": "0 到 1；只表示原文判断强弱，不表示你相信它",
      "is_actionable": "true 或 false；作者是否表达了可回测的未来方向",
      "key_claim": "最核心的可回测判断，一句中文",
      "reasoning": "作者给出的理由，一句中文",
      "risk_notes": "作者提到的风险或反向条件，没有则空字符串",
      "evidence": "原文中支持该判断的一小段关键证据"
    }
  ]
}

抽取规则：
1. 如果一篇文章同时判断黄金、A股、美股等多个标的，可以输出多个 judgments。
2. 如果同一个标的同时出现不同时间尺度或不同方向的判断，必须拆成多个 judgments。例如“黄金长期看涨，但短期可能见顶/回调，建议逢低买入”要拆成“短期 bearish 或 neutral”和“长期 bullish”两条。
3. 如果一句话包含“短期/中期/长期”“先跌后涨”“先涨后跌”“逢低买入”“短期见顶但长期持有”等组合，不要合并成一条模糊判断。
4. 如果只是复盘过去、讲宏观背景、没有明确未来方向，direction 用 neutral，is_actionable 用 false，confidence 不超过 0.4。
5. 不要把作者没有说出的标的或方向补出来。
6. 不要给投资建议，只做文本压缩和结构化。
7. 如果原文在 Markdown 头部有 title、published_at、url、type、author，必须尽量复制到对应字段。
8. 输出必须是合法 JSON，不能有 Markdown 代码块。
9. 常见名称映射：SK海力士/SK Hynix/海力士 写 SKHYNIX；三星/三星电子写 SAMSUNG；日经/日经225写 NIKKEI；韩股/KOSPI写 KOSPI；恒生科技写 HSTECH；恒生指数写 HSI；上证/大盘写 SSE；创业板写 CHINEXT。
10. 国内商品期货优先映射到 asset_map.csv 里的交易所连续合约，不要写 UNKNOWN。常见例子：沪铜 SHFE_COPPER、沪铝 SHFE_ALUMINUM、螺纹钢 SHFE_REBAR、热卷 SHFE_HOT_COIL、铁矿 DCE_IRON_ORE、焦煤 DCE_COKING_COAL、焦炭 DCE_COKE、豆粕 DCE_SOYMEAL、豆油 DCE_SOY_OIL、棕榈油 DCE_PALM_OIL、菜油/菜籽油 RAPESEED_OIL、菜粕 CZCE_RAPESEED_MEAL、甲醇 CZCE_METHANOL、玻璃 CZCE_GLASS、纯碱 CZCE_SODA_ASH、尿素 UREA、橡胶/天然橡胶/沪胶 RUBBER、碳酸锂 GFEX_LITHIUM_CARBONATE、工业硅 GFEX_INDUSTRIAL_SILICON。
11. 如果 Markdown 头部 type 是 futu，或正文明显来自富途牛牛 profile/comment/post，请按盘中/盘前/短线交易语境处理：反弹、跳空、做空机会、止盈、止损、put/call、盘前、今天、等一下、再看看，默认 horizon_days=1；这几天/近几天/等几天/短期继续，默认 horizon_days=3；本周/周五前，默认 horizon_days=5；只有原文明说一周、一个月、半年、期权到期日等，才按原文给更长周期。不要把富途短评默认成 7 天或 30 天。
12. 对政治人物、公司高管、央行官员等发言同样适用：只抽取可回测的市场方向判断，例如“关税将打击美股/科技股”“美元将走强”“油价会下跌”。纯政治立场、辱骂、竞选口号、无法对应市场标的的内容不要强行生成 actionable 判断。
"""
