"""Convert the DkIT SCADA file to data/scada.parquet.

    python -m backend.ml.prepare_data path/to/VestasV52_10_min_raw_SCADA_DkIT_30_Jan2006-12_Mar2020.xlsx   (or the .csv)

Source: Byrne R., MacArtain P., Vestas V52 Wind Turbine, 10-minute SCADA Data, 2006-2020, Dundalk Institute of Technology,
Mendeley Data, https://doi.org/10.17632/tm988rs48k.2 (CC BY 4.0).
"""
import sys
from pathlib import Path
import pandas as pd
from .aasef_ml import DATA

REQUIRED = ["Timestamps", "WindSpeed", "StdDevWindSpeed", "WindDirRel", "Power", "Pitch", "GenRPM", "RotorRPM", "EnvirTemp",
            "NacelTemp", "GearOilTemp", "GearBearTemp", "GenTemp", "GenPh1Temp", "GenPh2Temp", "GenPh3Temp", "GenBearTemp"]


def read(src: Path) -> pd.DataFrame:
    if src.suffix.lower() in (".xlsx", ".xls"):
        df = pd.read_excel(src, engine="calamine")
    elif src.suffix.lower() in (".csv", ".txt"):
        df = pd.read_csv(src, sep=None, engine="python")
    else:
        sys.exit(f"Unsupported file type {src.suffix}: use the .xlsx or .csv from the DkIT dataset.")
    df.columns = [str(c).strip() for c in df.columns]
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        sys.exit(f"The file is missing expected DkIT column(s): {', '.join(missing)}")
    df["Timestamps"] = pd.to_datetime(df["Timestamps"])
    return df


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    df = read(Path(sys.argv[1]))
    DATA.mkdir(exist_ok=True)
    df.to_parquet(DATA / "scada.parquet", index=False)
    print("rows:", len(df), "->", DATA / "scada.parquet")
