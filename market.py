"""Load a single fundamentals snapshot and screen the selected companies."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
import re
from typing import Iterable, Tuple

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from threadpoolctl import threadpool_limits


# Course handout, cell 4, in its original order. The observation date is absent.
DEFAULT_SYMBOLS = tuple(
    "AAPL AMGN AMZN AXP BA CAT CRM CSCO CVX DIS GS HD HON IBM JNJ JPM KO MCD "
    "MMM MRK MSFT NKE NVDA PG SHW TRV UNH V VZ WMT".split()
)
SNAPSHOT_FILE = Path(__file__).with_name("data") / "course_snapshot.csv"
COURSE_SOURCE = "PeterLynch_Assignment.ipynb · Yahoo financial_data output (cell 5)"
COURSE_DATE = "Not recorded in the course notebook"
INPUTS = ("currentPrice", "revenuePerShare", "returnOnAssets", "operatingMargins")
CSV_REQUIRED = ("symbol", "as_of", "source", *INPUTS)
RAW_FIELDS = (
    "maxAge", "currentPrice", "targetHighPrice", "targetLowPrice", "targetMeanPrice",
    "targetMedianPrice", "recommendationMean", "recommendationKey", "numberOfAnalystOpinions",
    "totalCash", "totalCashPerShare", "ebitda", "totalDebt", "quickRatio", "currentRatio",
    "totalRevenue", "debtToEquity", "revenuePerShare", "returnOnAssets", "returnOnEquity",
    "grossProfits", "freeCashflow", "operatingCashflow", "earningsGrowth", "revenueGrowth",
    "grossMargins", "ebitdaMargins", "operatingMargins", "profitMargins", "financialCurrency",
)
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9.\-]{0,14}")


@dataclass
class Screen:
    table: pd.DataFrame
    longs: Tuple[str, ...]
    shorts: Tuple[str, ...]
    note: str


def csv_template() -> str:
    """Column header for a dated, single-source, USD-denominated snapshot."""
    return ",".join(CSV_REQUIRED) + "\n"


def _prepare(raw: pd.DataFrame, as_of: str, source: str) -> pd.DataFrame:
    symbols = raw["symbol"].str.strip().str.upper()
    if not symbols.map(lambda s: bool(SYMBOL.fullmatch(s))).all():
        raise ValueError("Each symbol must be 1–15 letters, digits, dots or hyphens.")
    if symbols.duplicated().any():
        raise ValueError("Duplicate symbol: " + ", ".join(symbols[symbols.duplicated()].unique()))
    table = raw.assign(symbol=symbols).set_index("symbol").reindex(columns=RAW_FIELDS)
    currency = table["financialCurrency"].fillna("").str.strip().str.upper()
    if not currency.isin(["USD", ""]).all():
        raise ValueError("Supply both share price and revenue per share in USD.")
    table["financialCurrency"] = "USD"
    for field in RAW_FIELDS:
        if field in ("financialCurrency", "recommendationKey"):
            continue
        values = table[field].replace({"": np.nan, "NA": np.nan, "N/A": np.nan, "NaN": np.nan})
        try:
            numeric = pd.to_numeric(values, errors="raise")
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Column {field} requires numeric values or blank cells.") from exc
        if np.isinf(numeric.to_numpy(dtype=float, na_value=np.nan)).any():
            raise ValueError(f"Column {field} contains an infinite value.")
        table[field] = numeric
    table.attrs.update(as_of=as_of, source=source)
    return table


def load_snapshot() -> pd.DataFrame:
    """Return the 20 printed companies. Ten omitted Dow columns have no observed values."""
    raw = pd.read_csv(SNAPSHOT_FILE, dtype=str, keep_default_na=False)
    return _prepare(raw, COURSE_DATE, COURSE_SOURCE)


def read_snapshot_csv(file) -> pd.DataFrame:
    """Read a CSV path or file-like object. A date describes observation, not fiscal year-end."""
    raw = pd.read_csv(file, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    missing = sorted(set(CSV_REQUIRED).difference(raw.columns))
    if missing:
        raise ValueError("Missing CSV columns: " + ", ".join(missing))
    unexpected = sorted(set(raw.columns).difference((*RAW_FIELDS, *CSV_REQUIRED)))
    if unexpected:
        raise ValueError("Unrecognized or repeated CSV columns: " + ", ".join(unexpected))
    if raw.empty:
        raise ValueError("Add at least one stock row under the CSV header.")
    metadata = {}
    for column in ("as_of", "source"):
        entries = raw[column].str.strip().unique()
        if len(entries) != 1 or not entries[0]:
            raise ValueError(f"Use one nonempty {column} for the entire snapshot.")
        metadata[column] = entries[0]
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", metadata["as_of"]):
            raise ValueError
        date.fromisoformat(metadata["as_of"])
    except ValueError as exc:
        raise ValueError("as_of requires a valid date in YYYY-MM-DD format.") from exc
    return _prepare(raw, **metadata)


def _minmax(values: pd.Series) -> pd.Series:
    """Use midpoint when all eligible peers have the same observation."""
    low, high = values.min(), values.max()
    return (values - low) / (high - low) if low < high else pd.Series(0.5, index=values.index)


def screen(frame: pd.DataFrame, symbols: Iterable[str]) -> Screen:
    """Fit four K-means clusters on observable, comparable firms in this selection."""
    selected = list(dict.fromkeys(s.strip().upper() for s in symbols if s.strip()))
    table = frame.reindex(selected).copy()
    table["salesYield"] = (table["revenuePerShare"].where(table["revenuePerShare"] >= 0)
                           / table["currentPrice"].where(table["currentPrice"] > 0))
    table["valueScore"] = np.nan
    table["qualityScore"] = np.nan
    table["cluster"] = pd.Series(pd.NA, index=table.index, dtype="Int64")
    table["signal"] = "Unrated"
    table["status"] = "No data in snapshot"
    observed = table.loc[table.index.isin(frame.index)]
    for symbol, row in observed.iterrows():
        missing = [name for name in INPUTS if pd.isna(row[name])]
        if missing:
            status = "Missing " + ", ".join(missing)
        elif row["currentPrice"] <= 0 or row["revenuePerShare"] < 0:
            status = "Requires positive price and nonnegative revenue per share"
        else:
            status = "Eligible"
        table.at[symbol, "status"] = status
    # Stable symbol order makes the seeded fit independent of UI selection order.
    eligible = table.loc[table["status"].eq("Eligible")].sort_index()
    if not eligible.empty:
        table.loc[eligible.index, "valueScore"] = _minmax(eligible["salesYield"])
        quality = (_minmax(eligible["returnOnAssets"]) + _minmax(eligible["operatingMargins"])) / 2
        table.loc[eligible.index, "qualityScore"] = quality
    points = table.loc[eligible.index, ["valueScore", "qualityScore"]]
    if len(points.drop_duplicates()) < 4:
        table.loc[eligible.index, "status"] = "Insufficient distinct peers"
        note = f"Four distinct eligible value–quality points are required. Found {len(points.drop_duplicates())}."
        return Screen(table, (), (), note)

    model = KMeans(n_clusters=4, random_state=100, n_init=20)
    with threadpool_limits(limits=1):
        labels = model.fit_predict(points)
    centers = model.cluster_centers_
    scores = centers.mean(axis=1)
    # Cluster numbers in the UI describe centroid rank. sklearn's label IDs are arbitrary.
    order = sorted(range(4), key=lambda i: (-scores[i], -centers[i, 0], -centers[i, 1]))
    ranks = {label: rank for rank, label in enumerate(order, start=1)}
    signals = {label: "Neutral" for label in order}
    if not np.isclose(scores[order[0]], scores[order[1]], rtol=0, atol=1e-10):
        signals[order[0]] = "Long"
    if not np.isclose(scores[order[-1]], scores[order[-2]], rtol=0, atol=1e-10):
        signals[order[-1]] = "Short"
    table.loc[points.index, "cluster"] = [ranks[label] for label in labels]
    table.loc[points.index, "signal"] = [signals[label] for label in labels]
    table.loc[points.index, "status"] = "Screened"
    longs = tuple(sorted(table.index[table.signal == "Long"]))
    shorts = tuple(sorted(table.index[table.signal == "Short"]))
    note = (f"Four clusters fitted on {len(points)} of {len(table)} selected companies. "
            "Long and short identify the highest and lowest mean centroid scores.")
    if not longs or not shorts:
        note += " A tied extreme has no directional signal."
    return Screen(table, longs, shorts, note)
