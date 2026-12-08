#!/usr/bin/env bash
# ==============================================================================
# MR. BIRIYANIWALA — Media Processing Pipeline
# Converts raw Google Flow downloads in assets/ into optimised web assets in media/
#
# Outputs:
#   media/hero/<dish>.mp4     1280w H.264 CRF 26, keyint=2 (desktop scroll-scrub)
#   media/hero/<dish>-m.mp4    720w H.264 CRF 27, keyint=2 (mobile scroll-scrub)
#   media/v/<name>.mp4        1280w H.264 CRF 26 (13 films: 8 dishes + 5 loops)
#   media/v/<name>.jpg        1280w first-frame poster JPEG
#   media/img/<name>.webp     1600w WebP ~q82 (10 Nano Banana stills)
#
# Usage:
#   bash scripts/process.sh
#
# Optional environment overrides (measured on 1920x1080 renders):
#   DELOGO_WIDE="x=1710:y=985:w=200:h=85"   # Wider box for black-bg Frames-to-Video
#   DELOGO_LOOP="x=1790:y=1005:w=120:h=65"  # Tighter box for Text-to-Video / storefront
#   DELOGO_STILL="x=1790:y=1005:w=120:h=65" # Box for Nano Banana stills
#   SKIP_DELOGO=1                           # Set to 1 if assets were exported clean
# ==============================================================================

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ASSETS_DIR="${ASSETS_DIR:-$ROOT_DIR/assets}"
MEDIA_DIR="${MEDIA_DIR:-$ROOT_DIR/media}"

if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffprobe >/dev/null 2>&1; then
  echo "Error: ffmpeg and ffprobe are required on PATH." >&2
  exit 1
fi

if [[ ! -d "$ASSETS_DIR" ]]; then
  echo "Error: assets directory not found at $ASSETS_DIR" >&2
  echo "Drop your raw Google Flow stills and videos into assets/ (see docs/ASSET-PROMPTS.md)." >&2
  exit 1
fi

# Delogo boxes calibrated for 1920x1080 Google Flow / Veo / Imagen renders.
# Frames-to-Video copies a marked start still's sparkle beside the new mark,
# so black-background hero clips clear a wider horizontal band.
DELOGO_WIDE="${DELOGO_WIDE:-x=1710:y=985:w=200:h=85}"
DELOGO_LOOP="${DELOGO_LOOP:-x=1790:y=1005:w=120:h=65}"
DELOGO_STILL="${DELOGO_STILL:-x=1790:y=1005:w=120:h=65}"
SKIP_DELOGO="${SKIP_DELOGO:-0}"

HERO_DISHES=(
  biryani-rise
  butter-chicken
  tandoori
  seekh
  paneer
  dal
  naan
  lassi
)

LOOP_FILMS=(
  spices
  ingredients
  gravy-pour
  steam
  storefront
)

STILLS=(
  handi-dum
  butter-chicken
  tandoori
  seekh
  paneer
  dal
  naan
  lassi
  feast
  embers
)

mkdir -p "$MEDIA_DIR/hero" "$MEDIA_DIR/v" "$MEDIA_DIR/img"

# Locate an asset by basename across common subdirs and extensions
find_asset() {
  local kind="$1"
  local name="$2"
  shift 2
  local exts=("$@")
  local dirs=("$ASSETS_DIR/$kind" "$ASSETS_DIR")

  for dir in "${dirs[@]}"; do
    for ext in "${exts[@]}"; do
      if [[ -f "$dir/$name.$ext" ]]; then
        printf '%s\n' "$dir/$name.$ext"
        return 0
      fi
    done
  done
  return 1
}

# Scale a 1920x1080 delogo spec (x=..:y=..:w=..:h=..) to the actual input dimensions
# so delogo never errors if a source file is e.g. 1280x720 or 3840x2160.
build_delogo_filter() {
  local input="$1"
  local spec="$2"

  if [[ "$SKIP_DELOGO" == "1" ]]; then
    printf ''
    return 0
  fi

  local dims iw ih
  dims="$(ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0:s=x "$input" | head -n1)"
  iw="${dims%x*}"
  ih="${dims#*x}"

  if [[ -z "$iw" || -z "$ih" ]]; then
    printf ''
    return 0
  fi

  local rx ry rw rh
  rx="$(sed -n 's/.*x=\([0-9]*\).*/\1/p' <<<"$spec")"
  ry="$(sed -n 's/.*y=\([0-9]*\).*/\1/p' <<<"$spec")"
  rw="$(sed -n 's/.*w=\([0-9]*\).*/\1/p' <<<"$spec")"
  rh="$(sed -n 's/.*h=\([0-9]*\).*/\1/p' <<<"$spec")"

  local sx sy sw sh
  sx=$(( rx * iw / 1920 ))
  sy=$(( ry * ih / 1080 ))
  sw=$(( rw * iw / 1920 ))
  sh=$(( rh * ih / 1080 ))

  # Clamp within [1, iw-2] / [1, ih-2] as required by ffmpeg delogo
  (( sx < 1 )) && sx=1
  (( sy < 1 )) && sy=1
  (( sw < 4 )) && sw=4
  (( sh < 4 )) && sh=4
  (( sx + sw >= iw )) && sw=$(( iw - sx - 1 ))
  (( sy + sh >= ih )) && sh=$(( ih - sy - 1 ))

  if (( sw > 2 && sh > 2 )); then
    printf 'delogo=x=%d:y=%d:w=%d:h=%d' "$sx" "$sy" "$sw" "$sh"
  fi
}

join_vf() {
  local a="$1"
  local b="$2"
  if [[ -n "$a" && -n "$b" ]]; then
    printf '%s,%s' "$a" "$b"
  elif [[ -n "$a" ]]; then
    printf '%s' "$a"
  else
    printf '%s' "$b"
  fi
}

processed=0
missing=0

echo "=== 1/3 Processing hero scrub clips (1280w CRF 26 + 720w CRF 27, keyint=2) ==="
for dish in "${HERO_DISHES[@]}"; do
  src=""
  if ! src="$(find_asset hero "$dish" mp4 mov webm mkv)"; then
    echo "  [skip] missing hero clip for '$dish' in $ASSETS_DIR/hero/"
    missing=$((missing + 1))
    continue
  fi

  delogo_vf="$(build_delogo_filter "$src" "$DELOGO_WIDE")"
  vf_desk="$(join_vf "$delogo_vf" "scale=1280:-2:flags=lanczos,format=yuv420p")"
  vf_mob="$(join_vf "$delogo_vf" "scale=720:-2:flags=lanczos,format=yuv420p")"

  echo "  -> hero/$dish.mp4 (1280w) & hero/$dish-m.mp4 (720w)"
  ffmpeg -y -v error -stats -i "$src" \
    -vf "$vf_desk" \
    -c:v libx264 -preset slow -crf 26 -profile:v high -level 4.1 \
    -x264-params "keyint=2:min-keyint=1:scenecut=0:bframes=0" \
    -an -movflags +faststart \
    "$MEDIA_DIR/hero/$dish.mp4"

  ffmpeg -y -v error -stats -i "$src" \
    -vf "$vf_mob" \
    -c:v libx264 -preset slow -crf 27 -profile:v main -level 4.0 \
    -x264-params "keyint=2:min-keyint=1:scenecut=0:bframes=0" \
    -an -movflags +faststart \
    "$MEDIA_DIR/hero/$dish-m.mp4"

  # Also emit the standard 1280w loop film + first-frame poster for media/v/
  echo "  -> v/$dish.mp4 + v/$dish.jpg"
  ffmpeg -y -v error -stats -i "$src" \
    -vf "$vf_desk" \
    -c:v libx264 -preset slow -crf 26 -profile:v high -level 4.1 \
    -an -movflags +faststart \
    "$MEDIA_DIR/v/$dish.mp4"

  ffmpeg -y -v error -i "$MEDIA_DIR/v/$dish.mp4" \
    -frames:v 1 -q:v 3 \
    "$MEDIA_DIR/v/$dish.jpg"

  processed=$((processed + 1))
done

echo "=== 2/3 Processing loop films (1280w CRF 26 + poster) ==="
for name in "${LOOP_FILMS[@]}"; do
  src=""
  if ! src="$(find_asset loops "$name" mp4 mov webm mkv)"; then
    echo "  [skip] missing loop clip for '$name' in $ASSETS_DIR/loops/"
    missing=$((missing + 1))
    continue
  fi

  box="$DELOGO_WIDE"
  if [[ "$name" == "storefront" ]]; then
    box="$DELOGO_LOOP"
  fi
  delogo_vf="$(build_delogo_filter "$src" "$box")"
  vf_film="$(join_vf "$delogo_vf" "scale=1280:-2:flags=lanczos,format=yuv420p")"

  echo "  -> v/$name.mp4 + v/$name.jpg"
  ffmpeg -y -v error -stats -i "$src" \
    -vf "$vf_film" \
    -c:v libx264 -preset slow -crf 26 -profile:v high -level 4.1 \
    -an -movflags +faststart \
    "$MEDIA_DIR/v/$name.mp4"

  ffmpeg -y -v error -i "$MEDIA_DIR/v/$name.mp4" \
    -frames:v 1 -q:v 3 \
    "$MEDIA_DIR/v/$name.jpg"

  processed=$((processed + 1))
done

echo "=== 3/3 Processing Nano Banana stills (WebP q82) ==="
for name in "${STILLS[@]}"; do
  src=""
  if ! src="$(find_asset stills "$name" png jpg jpeg webp)"; then
    echo "  [skip] missing still '$name' in $ASSETS_DIR/stills/"
    missing=$((missing + 1))
    continue
  fi

  delogo_vf="$(build_delogo_filter "$src" "$DELOGO_STILL")"
  vf_still="$(join_vf "$delogo_vf" "scale='min(1600,iw)':-2:flags=lanczos")"

  echo "  -> img/$name.webp"
  ffmpeg -y -v error -i "$src" \
    -vf "$vf_still" \
    -c:v libwebp -quality 82 -compression_level 6 \
    "$MEDIA_DIR/img/$name.webp"

  processed=$((processed + 1))
done

echo ""
echo "=== Summary ==="
echo "Processed groups: $processed | Missing sources: $missing"

if [[ -d "$MEDIA_DIR" ]]; then
  total_kb="$(du -sk "$MEDIA_DIR" | awk '{print $1}')"
  total_mb="$(awk -v kb="$total_kb" 'BEGIN { printf "%.2f", kb/1024 }')"
  echo "Total media/ size: ${total_mb} MB (target <= 50 MB)"
  if (( total_kb > 51200 )); then
    echo "Warning: media/ exceeds 50 MB (${total_mb} MB). Raise CRF slightly or trim clip durations." >&2
  fi
fi
