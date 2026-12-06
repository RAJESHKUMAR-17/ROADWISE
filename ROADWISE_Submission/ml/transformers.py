"""
Shared Scikit-learn transformers for 2-input (Place + Date/Time) US Accidents
multi-class severity (1-4) prediction without data leakage.

All predictors are derived strictly from:
    1. Place -> geocoded (Start_Lat, Start_Lng, State, County, City, Timezone)
    2. Date/Time -> (start_hour, start_dayofweek, start_month, day_of_year, start_quarter)

No weather, road infrastructure, or post-crash variables are fabricated or
filled with arbitrary defaults.
"""

from __future__ import annotations

import math
from typing import Iterable

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin

INTAKE_COLUMNS = [
    "State",
    "County",
    "City",
    "Timezone",
    "Start_Lat",
    "Start_Lng",
    "start_hour",
    "start_dayofweek",
    "start_month",
    "day_of_year",
]

NUMERIC_FEATURE_COLUMNS = [
    "Start_Lat",
    "Start_Lng",
    "start_hour",
    "start_dayofweek",
    "start_month",
    "start_quarter",
    "day_of_year",
    "is_weekend",
    "is_rush_hour",
    "is_late_night",
    "is_daylight",
    "solar_elevation_deg",
    "hour_sin",
    "hour_cos",
    "month_sin",
    "month_cos",
    "dow_sin",
    "dow_cos",
    "grid_train_density",
    "fine_grid_train_density",
    "state_train_share",
    "county_train_share",
    "city_train_share",
]

CATEGORICAL_FEATURE_COLUMNS = [
    "State",
    "Timezone",
]


def _estimate_solar_elevation_deg(
    lat: np.ndarray,
    lng: np.ndarray,
    day_of_year: np.ndarray,
    local_hour: np.ndarray,
) -> np.ndarray:
    """
    Deterministic astronomical solar elevation angle (degrees) from
    coordinates, day-of-year, and local solar hour — replaces post-hoc
    Sunrise_Sunset cleanly from only Place + Date/Time.
    """
    gamma = 2.0 * np.pi * (day_of_year - 1.0) / 365.0
    decl = (
        0.006918
        - 0.399912 * np.cos(gamma)
        + 0.070257 * np.sin(gamma)
        - 0.006758 * np.cos(2.0 * gamma)
        + 0.000907 * np.sin(2.0 * gamma)
    )
    # Approximate standard meridian from longitude (15 deg per timezone)
    tz_meridian = np.round(lng / 15.0) * 15.0
    solar_time = local_hour + 0.5 + (lng - tz_meridian) / 15.0
    hour_angle = np.radians(15.0 * (solar_time - 12.0))
    lat_rad = np.radians(lat)
    sin_elev = np.sin(lat_rad) * np.sin(decl) + np.cos(lat_rad) * np.cos(decl) * np.cos(hour_angle)
    return np.degrees(np.arcsin(np.clip(sin_elev, -1.0, 1.0)))


class LocationTimeFeatureEngineer(BaseEstimator, TransformerMixin):
    """
    Derive cyclical temporal indicators, rush-hour/weekend flags, and
    astronomical daylight geometry purely from Place + Date/Time inputs.
    """

    def fit(self, X: pd.DataFrame, y: Iterable | None = None) -> "LocationTimeFeatureEngineer":
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        df = X.copy() if isinstance(X, pd.DataFrame) else pd.DataFrame(X, columns=INTAKE_COLUMNS)

        for col in ["State", "County", "City", "Timezone"]:
            if col not in df.columns:
                df[col] = "Unknown"
            df[col] = df[col].fillna("Unknown").astype(str).str.strip()

        df["State"] = df["State"].str.upper()

        df["Start_Lat"] = pd.to_numeric(df.get("Start_Lat"), errors="coerce").fillna(37.09)
        df["Start_Lng"] = pd.to_numeric(df.get("Start_Lng"), errors="coerce").fillna(-95.71)
        df["start_hour"] = pd.to_numeric(df.get("start_hour"), errors="coerce").fillna(12).clip(0, 23).astype(int)
        df["start_dayofweek"] = pd.to_numeric(df.get("start_dayofweek"), errors="coerce").fillna(0).clip(0, 6).astype(int)
        df["start_month"] = pd.to_numeric(df.get("start_month"), errors="coerce").fillna(1).clip(1, 12).astype(int)

        if "day_of_year" in df.columns:
            df["day_of_year"] = pd.to_numeric(df["day_of_year"], errors="coerce")
        else:
            df["day_of_year"] = np.nan
        fallback_doy = (df["start_month"] - 1) * 30 + 15
        df["day_of_year"] = df["day_of_year"].fillna(fallback_doy).clip(1, 366).astype(int)

        df["start_quarter"] = ((df["start_month"] - 1) // 3 + 1).astype(int)
        df["is_weekend"] = (df["start_dayofweek"] >= 5).astype(int)
        df["is_rush_hour"] = (
            (df["is_weekend"] == 0)
            & (df["start_hour"].isin([7, 8, 9, 16, 17, 18, 19]))
        ).astype(int)
        df["is_late_night"] = (
            (df["start_hour"] >= 22) | (df["start_hour"] <= 5)
        ).astype(int)

        elev = _estimate_solar_elevation_deg(
            df["Start_Lat"].to_numpy(dtype=float),
            df["Start_Lng"].to_numpy(dtype=float),
            df["day_of_year"].to_numpy(dtype=float),
            df["start_hour"].to_numpy(dtype=float),
        )
        df["solar_elevation_deg"] = elev
        df["is_daylight"] = (elev > 0.0).astype(int)

        df["hour_sin"] = np.sin(2.0 * np.pi * df["start_hour"] / 24.0)
        df["hour_cos"] = np.cos(2.0 * np.pi * df["start_hour"] / 24.0)
        df["month_sin"] = np.sin(2.0 * np.pi * (df["start_month"] - 1) / 12.0)
        df["month_cos"] = np.cos(2.0 * np.pi * (df["start_month"] - 1) / 12.0)
        df["dow_sin"] = np.sin(2.0 * np.pi * df["start_dayofweek"] / 7.0)
        df["dow_cos"] = np.cos(2.0 * np.pi * df["start_dayofweek"] / 7.0)

        return df


class TrainingFrequencyEncoder(BaseEstimator, TransformerMixin):
    """
    Compute spatial grid densities and regional crash exposure shares strictly
    from `X_train` during `.fit()` (zero target leakage, zero test leakage).
    """

    def fit(self, X: pd.DataFrame, y: Iterable | None = None) -> "TrainingFrequencyEncoder":
        df = X if isinstance(X, pd.DataFrame) else pd.DataFrame(X)
        n = max(len(df), 1)

        self.state_freq_ = (df["State"].astype(str).value_counts() / n).to_dict()
        county_key = df["State"].astype(str) + "||" + df["County"].astype(str)
        self.county_freq_ = (county_key.value_counts() / n).to_dict()
        city_key = df["State"].astype(str) + "||" + df["City"].astype(str)
        self.city_freq_ = (city_key.value_counts() / n).to_dict()

        coarse_lat = np.round(pd.to_numeric(df["Start_Lat"], errors="coerce").fillna(37.0), 1)
        coarse_lng = np.round(pd.to_numeric(df["Start_Lng"], errors="coerce").fillna(-95.0), 1)
        coarse_key = coarse_lat.astype(str) + "," + coarse_lng.astype(str)
        self.coarse_grid_ = (np.log1p(coarse_key.value_counts()) / math.log1p(n)).to_dict()

        fine_lat = np.round(pd.to_numeric(df["Start_Lat"], errors="coerce").fillna(37.0) * 50.0) / 50.0
        fine_lng = np.round(pd.to_numeric(df["Start_Lng"], errors="coerce").fillna(-95.0) * 50.0) / 50.0
        fine_key = fine_lat.astype(str) + "," + fine_lng.astype(str)
        self.fine_grid_ = (np.log1p(fine_key.value_counts()) / math.log1p(n)).to_dict()
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        df = X.copy() if isinstance(X, pd.DataFrame) else pd.DataFrame(X)
        df["state_train_share"] = df["State"].astype(str).map(self.state_freq_).fillna(0.0).astype(float)
        county_key = df["State"].astype(str) + "||" + df["County"].astype(str)
        df["county_train_share"] = county_key.map(self.county_freq_).fillna(0.0).astype(float)
        city_key = df["State"].astype(str) + "||" + df["City"].astype(str)
        df["city_train_share"] = city_key.map(self.city_freq_).fillna(0.0).astype(float)

        coarse_lat = np.round(pd.to_numeric(df["Start_Lat"], errors="coerce").fillna(37.0), 1)
        coarse_lng = np.round(pd.to_numeric(df["Start_Lng"], errors="coerce").fillna(-95.0), 1)
        coarse_key = coarse_lat.astype(str) + "," + coarse_lng.astype(str)
        df["grid_train_density"] = coarse_key.map(self.coarse_grid_).fillna(0.0).astype(float)

        fine_lat = np.round(pd.to_numeric(df["Start_Lat"], errors="coerce").fillna(37.0) * 50.0) / 50.0
        fine_lng = np.round(pd.to_numeric(df["Start_Lng"], errors="coerce").fillna(-95.0) * 50.0) / 50.0
        fine_key = fine_lat.astype(str) + "," + fine_lng.astype(str)
        df["fine_grid_train_density"] = fine_key.map(self.fine_grid_).fillna(0.0).astype(float)
        return df


# Compatibility aliases (used by ml/clustering.py & legacy references)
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
AccidentFeatureEngineer = LocationTimeFeatureEngineer
IntakeFeatureEngineer = LocationTimeFeatureEngineer
