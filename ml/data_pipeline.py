"""
Stage 3: US Accidents (`sobhanmoosavi/us-accidents`) Streaming Preprocessing Pipeline.

Reads the 2.85 GB `US_Accidents_March23.csv` (7.73M records) in memory-safe chunks
from `D:\\archive (4)\\US_Accidents_March23.csv` and stores processed outputs on `D:`
so C: disk space stays preserved.

Outputs:
    D:\\us_accidents_processed\\us_accidents_cleaned.csv  (chronological Source2 sample, ~120k rows)
    D:\\us_accidents_processed\\full_us_summary.json      (exact 7.73M-row US dataset audit & aggregates)
    data/processed/pipeline_audit.json                    (local repo audit metadata)

Target Definition:
    HIGH_SEVERITY = 1 if Severity >= 3 (significant traffic delay / severe emergency impact)
    HIGH_SEVERITY = 0 if Severity <= 2 (minor / moderate impact)

Leakage Policy:
    Post-incident columns (`End_Time`, `Distance(mi)`, `Description`, `End_Lat`, `End_Lng`,
    `duration_minutes`, `ID`, `Source`, `Severity`) are strictly excluded from supervised
    model predictors.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_RAW_PATH = Path(
    os.getenv("US_ACCIDENTS_RAW_PATH", "").strip()
    or r"D:\archive (4)\US_Accidents_March23.csv"
)
DEFAULT_CLEANED_PATH = Path(
    os.getenv("US_ACCIDENTS_CLEANED_PATH", "").strip()
    or r"D:\us_accidents_processed\us_accidents_cleaned.csv"
)
AUDIT_REPORT_PATH = PROJECT_ROOT / "data" / "processed" / "pipeline_audit.json"
REPO_SUMMARY_PATH = PROJECT_ROOT / "data" / "processed" / "full_us_summary.json"
_custom_summary_env = os.getenv("US_ACCIDENTS_SUMMARY_PATH", "").strip()
if _custom_summary_env:
    FULL_SUMMARY_PATH = Path(_custom_summary_env)
elif (DEFAULT_CLEANED_PATH.parent / "full_us_summary.json").exists():
    FULL_SUMMARY_PATH = DEFAULT_CLEANED_PATH.parent / "full_us_summary.json"
else:
    FULL_SUMMARY_PATH = REPO_SUMMARY_PATH

US_LAT_BOUNDS = (24.0, 49.5)
US_LNG_BOUNDS = (-125.0, -66.5)

ROAD_FEATURE_COLS = [
    "Amenity",
    "Bump",
    "Crossing",
    "Give_Way",
    "Junction",
    "No_Exit",
    "Railway",
    "Roundabout",
    "Station",
    "Stop",
    "Traffic_Calming",
    "Traffic_Signal",
]

WEATHER_NUMERIC_COLS = [
    "Temperature(F)",
    "Humidity(%)",
    "Pressure(in)",
    "Visibility(mi)",
    "Wind_Speed(mph)",
    "Precipitation(in)",
]

READ_COLUMNS = [
    "ID",
    "Source",
    "Severity",
    "Start_Time",
    "End_Time",
    "Start_Lat",
    "Start_Lng",
    "Distance(mi)",
    "Street",
    "City",
    "County",
    "State",
    "Zipcode",
    "Timezone",
    "Temperature(F)",
    "Humidity(%)",
    "Pressure(in)",
    "Visibility(mi)",
    "Wind_Direction",
    "Wind_Speed(mph)",
    "Precipitation(in)",
    "Weather_Condition",
    "Sunrise_Sunset",
    *ROAD_FEATURE_COLS,
]


def _normalize_weather_group(val: str) -> str:
    s = str(val or "").strip()
    if not s or s.lower() in {"nan", "none", "unknown"}:
        return "Unknown"
    low = s.lower()
    if any(k in low for k in ("thunder", "t-storm", "lightning")):
        return "Thunderstorm"
    if any(k in low for k in ("snow", "sleet", "ice", "freezing", "hail", "wintry", "blizzard")):
        return "Snow / Ice"
    if any(k in low for k in ("rain", "drizzle", "shower", "squall")):
        return "Rain"
    if any(k in low for k in ("fog", "mist", "haze", "smoke", "dust", "ash")):
        return "Fog / Low Visibility"
    if any(k in low for k in ("cloud", "overcast")):
        return "Cloudy"
    if any(k in low for k in ("clear", "fair")):
        return "Clear"
    if any(k in low for k in ("wind", "breezy", "gust")):
        return "Windy"
    return s


def _clean_text(series: pd.Series, default: str, upper: bool = False) -> pd.Series:
    s = series.astype("string").str.strip()
    is_bad = s.isna() | s.str.lower().isin({"", "nan", "none", "null", "n/a", "unknown"})
    s = s.mask(is_bad, default)
    if upper:
        s = s.str.upper()
    return s.astype(str)


def run_us_accidents_pipeline(
    raw_path: Path = DEFAULT_RAW_PATH,
    cleaned_path: Path = DEFAULT_CLEANED_PATH,
    audit_path: Path = AUDIT_REPORT_PATH,
    target_sample_rows: int = 120_000,
    chunksize: int = 400_000,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """
    Stream the full 7.73M US Accidents CSV in chunks:
      1. Compute exact full-US dataset statistics (49 states, Severity 1-4, monthly trends).
      2. Build a chronologically representative, consistent-telemetry (`Source2`, 2018-2022)
         cleaned dataset saved to D:\\us_accidents_processed\\us_accidents_cleaned.csv.
    """
    if not raw_path.exists():
        raise FileNotFoundError(f"US Accidents CSV not found at {raw_path}")

    cleaned_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.parent.mkdir(parents=True, exist_ok=True)

    full_total = 0
    full_invalid_dates = 0
    full_invalid_coords = 0
    full_sev_counts: dict[int, int] = {1: 0, 2: 0, 3: 0, 4: 0}
    full_state_agg: dict[str, list[int]] = {}  # state -> [total, high_sev]
    full_month_agg: dict[str, list[int]] = {}  # YYYY-MM -> [total, high_sev]
    full_hour_agg: dict[int, list[int]] = {h: [0, 0] for h in range(24)}
    full_weather_agg: dict[str, list[int]] = {}
    full_road_agg: dict[str, list[int]] = {c: [0, 0] for c in ROAD_FEATURE_COLS}
    full_city_agg: dict[tuple[str, str, str], list[float]] = {}  # (State, County, City) -> [cnt, high, lat_sum, lng_sum]

    # Collect per-year-month deterministic slices from consistent Source2 (2018-2022)
    # 60 months * 2,000 rows/month = 120,000 chronological records with zero label-policy drift.
    per_month_cap = max(target_sample_rows // 60, 500)
    month_buckets: dict[str, list[pd.DataFrame]] = {}
    month_counts: dict[str, int] = {}

    print(f"Streaming US Accidents CSV from {raw_path} (chunksize={chunksize:,})...")
    chunk_num = 0
    for chunk in pd.read_csv(
        raw_path, usecols=READ_COLUMNS, chunksize=chunksize, low_memory=False
    ):
        chunk_num += 1
        full_total += len(chunk)

        chunk["Start_Time_dt"] = pd.to_datetime(
            chunk["Start_Time"], format="mixed", errors="coerce"
        )
        chunk["End_Time_dt"] = pd.to_datetime(
            chunk["End_Time"], format="mixed", errors="coerce"
        )

        bad_dt = chunk["Start_Time_dt"].isna()
        full_invalid_dates += int(bad_dt.sum())
        chunk = chunk.loc[~bad_dt].copy()

        chunk["Start_Lat"] = pd.to_numeric(chunk["Start_Lat"], errors="coerce")
        chunk["Start_Lng"] = pd.to_numeric(chunk["Start_Lng"], errors="coerce")
        valid_geo = (
            chunk["Start_Lat"].between(*US_LAT_BOUNDS)
            & chunk["Start_Lng"].between(*US_LNG_BOUNDS)
        )
        full_invalid_coords += int((~valid_geo).sum())
        chunk = chunk.loc[valid_geo].copy()

        chunk["Severity"] = pd.to_numeric(chunk["Severity"], errors="coerce").fillna(2).astype(int)
        chunk["HIGH_SEVERITY"] = (chunk["Severity"] >= 3).astype(int)
        chunk["State"] = _clean_text(chunk["State"], "UNKNOWN", upper=True)
        chunk["County"] = _clean_text(chunk["County"], "Unknown")
        chunk["City"] = _clean_text(chunk["City"], "Unknown")
        chunk["Weather_Group"] = chunk["Weather_Condition"].map(_normalize_weather_group)

        # Full dataset severity counts
        for sev_val, cnt in chunk["Severity"].value_counts().items():
            if int(sev_val) in full_sev_counts:
                full_sev_counts[int(sev_val)] += int(cnt)

        # Full dataset state stats
        for st, grp in chunk.groupby("State"):
            cur = full_state_agg.get(st, [0, 0])
            cur[0] += int(len(grp))
            cur[1] += int(grp["HIGH_SEVERITY"].sum())
            full_state_agg[st] = cur

        # Full dataset monthly & hourly stats
        chunk["ym"] = chunk["Start_Time_dt"].dt.strftime("%Y-%m")
        chunk["hr"] = chunk["Start_Time_dt"].dt.hour.astype(int)
        for ym, grp in chunk.groupby("ym"):
            cur = full_month_agg.get(ym, [0, 0])
            cur[0] += int(len(grp))
            cur[1] += int(grp["HIGH_SEVERITY"].sum())
            full_month_agg[ym] = cur

        for hr, grp in chunk.groupby("hr"):
            full_hour_agg[int(hr)][0] += int(len(grp))
            full_hour_agg[int(hr)][1] += int(grp["HIGH_SEVERITY"].sum())

        for wg, grp in chunk.groupby("Weather_Group"):
            cur = full_weather_agg.get(wg, [0, 0])
            cur[0] += int(len(grp))
            cur[1] += int(grp["HIGH_SEVERITY"].sum())
            full_weather_agg[wg] = cur

        for rc in ROAD_FEATURE_COLS:
            rc_bool = chunk[rc].fillna(False).astype(bool)
            if rc_bool.any():
                full_road_agg[rc][0] += int(rc_bool.sum())
                full_road_agg[rc][1] += int(chunk.loc[rc_bool, "HIGH_SEVERITY"].sum())

        # Full dataset (State, County, City) hotspot accumulation
        city_grp = chunk.groupby(["State", "County", "City"], sort=False).agg(
            cnt=("HIGH_SEVERITY", "count"),
            high=("HIGH_SEVERITY", "sum"),
            lat_sum=("Start_Lat", "sum"),
            lng_sum=("Start_Lng", "sum"),
        )
        for idx, row in city_grp.iterrows():
            prev = full_city_agg.get(idx)
            if prev is None:
                full_city_agg[idx] = [
                    float(row["cnt"]),
                    float(row["high"]),
                    float(row["lat_sum"]),
                    float(row["lng_sum"]),
                ]
            else:
                prev[0] += float(row["cnt"])
                prev[1] += float(row["high"])
                prev[2] += float(row["lat_sum"])
                prev[3] += float(row["lng_sum"])

        # Chronological modeling sample: Source2 across 2018-01 .. 2022-12
        yr = chunk["Start_Time_dt"].dt.year
        s2_mask = (chunk["Source"] == "Source2") & (yr >= 2018) & (yr <= 2022)
        if s2_mask.any():
            sub_s2 = chunk.loc[s2_mask]
            for ym, grp in sub_s2.groupby("ym"):
                already = month_counts.get(ym, 0)
                if already >= per_month_cap:
                    continue
                need = per_month_cap - already
                take = grp.sample(n=min(need, len(grp)), random_state=42) if len(grp) > need else grp
                month_buckets.setdefault(ym, []).append(take)
                month_counts[ym] = already + len(take)

        print(f"  Processed chunk {chunk_num}: {full_total:,} rows scanned...")

    # Combine chronological modeling sample
    sampled_frames = [f for frames in month_buckets.values() for f in frames]
    df = pd.concat(sampled_frames, ignore_index=True)

    # Deduplicate on ID and exact timestamp+location
    initial_sample = len(df)
    df = df.drop_duplicates(subset=["ID"], keep="first")
    df = df.drop_duplicates(subset=["Start_Time_dt", "Start_Lat", "Start_Lng"], keep="first")
    dedup_removed = initial_sample - len(df)

    # Sort strictly chronologically
    df = df.sort_values("Start_Time_dt", kind="mergesort").reset_index(drop=True)

    # Clearance duration (analytics only, NEVER used as a supervised predictor)
    dur_min = (df["End_Time_dt"] - df["Start_Time_dt"]).dt.total_seconds() / 60.0
    dur_min = dur_min.where((dur_min >= 0) & (dur_min <= 1440.0), np.nan)
    df["duration_minutes"] = dur_min.round(2)

    # Clean categorical & numeric features
    df["Timezone"] = _clean_text(df["Timezone"], "US/Eastern")
    df["Zipcode"] = _clean_text(df["Zipcode"], "00000").str.slice(0, 5)
    df["Street"] = _clean_text(df["Street"], "Unknown Road")
    df["Weather_Condition"] = _clean_text(df["Weather_Condition"], "Fair")
    df["Wind_Direction"] = _clean_text(df["Wind_Direction"], "Calm")
    df["Sunrise_Sunset"] = _clean_text(df["Sunrise_Sunset"], "Day")
    df["Sunrise_Sunset"] = df["Sunrise_Sunset"].where(
        df["Sunrise_Sunset"].isin(["Day", "Night"]), "Day"
    )

    for col in WEATHER_NUMERIC_COLS:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # Plausible range sanitization
    df.loc[~df["Temperature(F)"].between(-60, 140), "Temperature(F)"] = np.nan
    df.loc[~df["Humidity(%)"].between(0, 100), "Humidity(%)"] = np.nan
    df.loc[~df["Pressure(in)"].between(24, 33), "Pressure(in)"] = np.nan
    df.loc[~df["Visibility(mi)"].between(0, 50), "Visibility(mi)"] = np.nan
    df.loc[~df["Wind_Speed(mph)"].between(0, 150), "Wind_Speed(mph)"] = np.nan
    df.loc[~df["Precipitation(in)"].between(0, 20), "Precipitation(in)"] = np.nan

    for rc in ROAD_FEATURE_COLS:
        df[rc] = df[rc].fillna(False).astype(int)

    # Temporal features
    df["start_hour"] = df["Start_Time_dt"].dt.hour.astype(int)
    df["start_dayofweek"] = df["Start_Time_dt"].dt.dayofweek.astype(int)
    df["start_day_name"] = df["Start_Time_dt"].dt.day_name()
    df["start_month"] = df["Start_Time_dt"].dt.month.astype(int)
    df["start_year"] = df["Start_Time_dt"].dt.year.astype(int)
    df["is_weekend"] = (df["start_dayofweek"] >= 5).astype(int)
    df["is_night"] = (df["Sunrise_Sunset"] == "Night").astype(int)
    df["is_rush_hour"] = (
        (df["is_weekend"] == 0)
        & (df["start_hour"].isin([7, 8, 9, 16, 17, 18, 19]))
    ).astype(int)
    df["road_feature_count"] = df[ROAD_FEATURE_COLS].sum(axis=1).astype(int)
    df["Start_Time"] = df["Start_Time_dt"].dt.strftime("%Y-%m-%d %H:%M:%S")

    keep_cols = [
        "ID",
        "Start_Time",
        "Severity",
        "HIGH_SEVERITY",
        "duration_minutes",
        "Start_Lat",
        "Start_Lng",
        "Street",
        "City",
        "County",
        "State",
        "Zipcode",
        "Timezone",
        "Temperature(F)",
        "Humidity(%)",
        "Pressure(in)",
        "Visibility(mi)",
        "Wind_Speed(mph)",
        "Precipitation(in)",
        "Weather_Condition",
        "Weather_Group",
        "Wind_Direction",
        "Sunrise_Sunset",
        "start_hour",
        "start_dayofweek",
        "start_day_name",
        "start_month",
        "start_year",
        "is_weekend",
        "is_night",
        "is_rush_hour",
        "road_feature_count",
        *ROAD_FEATURE_COLS,
    ]
    cleaned_df = df[keep_cols].copy()
    cleaned_df.to_csv(cleaned_path, index=False)

    # Build full 7.73M summary JSON (states, months, hours, weather, road flags, top US city hotspots)
    full_valid = sum(full_sev_counts.values())
    full_high = full_sev_counts[3] + full_sev_counts[4]

    state_rows = [
        {
            "state": st,
            "accident_count": cnt,
            "high_severity_count": hs,
            "high_severity_pct": round((hs / cnt) * 100.0, 2) if cnt else 0.0,
        }
        for st, (cnt, hs) in sorted(full_state_agg.items(), key=lambda kv: kv[1][0], reverse=True)
    ]

    city_hotspots = []
    for (st, county, city), (cnt, hs, lat_sum, lng_sum) in full_city_agg.items():
        if cnt < 100:
            continue
        c_int = int(cnt)
        h_int = int(hs)
        rate = h_int / c_int
        city_hotspots.append(
            {
                "state": st,
                "county": county,
                "city": city,
                "latitude": round(lat_sum / c_int, 5),
                "longitude": round(lng_sum / c_int, 5),
                "accident_count": c_int,
                "high_severity_count": h_int,
                "high_severity_pct": round(rate * 100.0, 2),
                "risk_level": "HIGH RISK" if rate >= 0.28 else "MEDIUM RISK" if rate >= 0.16 else "LOW RISK",
            }
        )
    city_hotspots.sort(key=lambda r: (r["accident_count"], r["high_severity_pct"]), reverse=True)

    full_summary = {
        "source_dataset": "US Accidents (sobhanmoosavi/us-accidents — US_Accidents_March23.csv)",
        "raw_file_path": str(raw_path),
        "cleaned_sample_path": str(cleaned_path),
        "full_dataset": {
            "total_raw_rows": int(full_total),
            "valid_rows": int(full_valid),
            "invalid_dates_removed": int(full_invalid_dates),
            "invalid_coords_removed": int(full_invalid_coords),
            "unique_states": len(state_rows),
            "severity_counts": {str(k): int(v) for k, v in full_sev_counts.items()},
            "high_severity_count": int(full_high),
            "high_severity_pct": round((full_high / max(full_valid, 1)) * 100.0, 2),
        },
        "state_breakdown": state_rows,
        "monthly_trend": [
            {
                "month": ym,
                "accident_count": vals[0],
                "high_severity_pct": round((vals[1] / vals[0]) * 100.0, 2) if vals[0] else 0.0,
            }
            for ym, vals in sorted(full_month_agg.items())
        ],
        "hourly_pattern": [
            {
                "hour": hr,
                "accident_count": vals[0],
                "high_severity_pct": round((vals[1] / vals[0]) * 100.0, 2) if vals[0] else 0.0,
            }
            for hr, vals in sorted(full_hour_agg.items())
        ],
        "weather_breakdown": [
            {
                "weather_group": wg,
                "accident_count": vals[0],
                "high_severity_pct": round((vals[1] / vals[0]) * 100.0, 2) if vals[0] else 0.0,
            }
            for wg, vals in sorted(full_weather_agg.items(), key=lambda kv: kv[1][0], reverse=True)
        ],
        "road_feature_breakdown": [
            {
                "feature": rc,
                "accident_count": vals[0],
                "high_severity_pct": round((vals[1] / vals[0]) * 100.0, 2) if vals[0] else 0.0,
            }
            for rc, vals in sorted(full_road_agg.items(), key=lambda kv: kv[1][0], reverse=True)
        ],
        "top_city_hotspots_full_us": city_hotspots[:800],
    }

    with open(FULL_SUMMARY_PATH, "w", encoding="utf-8") as f:
        json.dump(full_summary, f, indent=2)

    sample_high = int(cleaned_df["HIGH_SEVERITY"].sum())
    audit = {
        "source_dataset": "US Accidents (sobhanmoosavi/us-accidents)",
        "kaggle_slug": "sobhanmoosavi/us-accidents",
        "raw_file_path": str(raw_path),
        "cleaned_sample_path": str(cleaned_path),
        "full_summary_path": str(FULL_SUMMARY_PATH),
        "full_dataset_accounting": full_summary["full_dataset"],
        "modeling_sample_accounting": {
            "sampling_strategy": "Chronologically stratified Source2 (MapQuest) sample, 2018-01 to 2022-12, preventing Source1 post-2020 severity label policy shift.",
            "initial_sampled_rows": int(initial_sample),
            "duplicates_removed": int(dedup_removed),
            "final_labeled_rows": int(len(cleaned_df)),
            "high_severity_1_count": sample_high,
            "low_moderate_0_count": int(len(cleaned_df) - sample_high),
            "high_severity_rate": round(sample_high / max(len(cleaned_df), 1), 4),
            "unique_states": int(cleaned_df["State"].nunique()),
            "date_range": {
                "min_start_time": str(cleaned_df["Start_Time"].min()),
                "max_start_time": str(cleaned_df["Start_Time"].max()),
            },
        },
        "target_definition": "HIGH_SEVERITY = 1 if Severity >= 3 (major traffic delay / severe emergency response), else 0 (Severity 1-2).",
        "target_limitations": [
            "Severity (1-4) reflects traffic delay impact and incident scale as logged by traffic telemetry providers rather than direct clinical injury counts.",
            "Source1 (Bing) shifted severity assignment thresholds in late 2020 (dropping from ~21% to ~2.7% Severity >= 3); Source2 (MapQuest, 2018-2022) maintains a consistent 30%-35% Severity >= 3 distribution for reliable chronological modeling.",
            "Post-incident variables (End_Time, Distance(mi), Description, duration_minutes) are excluded from predictive modeling to avoid data leakage.",
        ],
    }

    with open(audit_path, "w", encoding="utf-8") as f:
        json.dump(audit, f, indent=2)

    print("\nUS Accidents Preprocessing Complete:")
    print(f"  Full CSV scanned: {full_total:,} rows across {len(state_rows)} states")
    print(f"  Modeling sample:  {len(cleaned_df):,} chronological rows -> {cleaned_path}")
    print(f"  High Severity (=1): {sample_high:,} ({audit['modeling_sample_accounting']['high_severity_rate']*100:.2f}%)")
    return cleaned_df, audit


def main() -> None:
    parser = argparse.ArgumentParser(description="US Accidents Data Preprocessing Pipeline")
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_CLEANED_PATH)
    parser.add_argument("--sample-rows", type=int, default=120_000)
    args = parser.parse_args()
    run_us_accidents_pipeline(
        raw_path=args.raw, cleaned_path=args.output, target_sample_rows=args.sample_rows
    )


if __name__ == "__main__":
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))
    main()
