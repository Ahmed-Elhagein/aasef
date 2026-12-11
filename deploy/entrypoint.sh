#!/bin/sh
# serve  : start the API (prepares data and trains the models first if they are missing)
# train  : rebuild data and models from the SCADA file in the input folder, then exit
set -e
cd "${AASEF_HOME:-/app}"
INPUT="${AASEF_INPUT:-/input}"
MODELS=backend/ml/artifacts/aasef_models.joblib

fetch() {   # AASEF_SCADA_URL: direct download link to the DkIT .xlsx/.csv (for hosts that build from Git, e.g. Railway)
  case "$AASEF_SCADA_URL" in
    *.csv*|*.CSV*) EXT=csv ;;
    *) EXT=xlsx ;;
  esac
  mkdir -p "$INPUT" 2>/dev/null || INPUT=/tmp/aasef-input && mkdir -p "$INPUT"
  echo "[aasef] Downloading the SCADA file from AASEF_SCADA_URL"
   python -c "import sys,shutil,urllib.request as u; r=u.urlopen(u.Request(sys.argv[1], headers={'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36'})); shutil.copyfileobj(r, open(sys.argv[2], 'wb'))" "$AASEF_SCADA_URL" "$INPUT/scada.$EXT"
}

prepare() {
  SRC=$(ls "$INPUT"/*.xlsx "$INPUT"/*.csv 2>/dev/null | head -n 1 || true)
  if [ -z "$SRC" ] && [ -n "$AASEF_SCADA_URL" ]; then
    fetch
    SRC=$(ls "$INPUT"/scada.* 2>/dev/null | head -n 1 || true)
  fi
  if [ -n "$SRC" ]; then
    echo "[aasef] Preparing data from $SRC"
    python -m backend.ml.prepare_data "$SRC"
  elif [ "$AASEF_DEV_DATA" = "1" ]; then
    echo "[aasef] AASEF_DEV_DATA=1: using the development data generator (software check only, not turbine results)"
    python -m backend.ml.demo_data
  else
    echo "[aasef] No SCADA file found. Put the DkIT VestasV52 .xlsx or .csv in ./input (mounted at $INPUT) and start again." >&2
    exit 1
  fi
  echo "[aasef] Training models (about 2 minutes)"
  python -m backend.ml.train
}

case "$1" in
  train) prepare ;;
  serve)
    if [ ! -f "$MODELS" ] || [ ! -f data/features.parquet ]; then prepare; fi
    exec uvicorn backend.app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips="*" ;;
  *) exec "$@" ;;
esac
