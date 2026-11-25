#!/usr/bin/env bash
# ==============================================================================
# AutoClip Studio - Bash Runner
# Otomatisasi pemotongan video YouTube ke format vertikal 9:16 (Shorts/TikTok/Reels)
# ==============================================================================

set -e

# Pastikan eksekusi selalu berada di direktori project
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Default values
URL=""
TOP=1
ASPECT="9:16"
MODE="blur_background"
MIN_DUR="25.0"
MAX_DUR="60.0"
SUB_LANG="id"
BITRATE="6000k"
PRESET="fast"
OUT_DIR="./output"
NO_SUBS=0
ANALYZE_ONLY=0
WORMHOLE=0
SEND=0
TEBAR=0
TEBAR_CAPTION=""
TEBAR_TARGET=""
TEBAR_SCHEDULE=""
TEBAR_DRAFT=0
JSON=0

# ANSI color codes
C_RESET="\033[0m"
C_CYAN="\033[1;36m"
C_GREEN="\033[1;32m"
C_YELLOW="\033[1;33m"
C_GRAY="\033[0;90m"
C_RED="\033[1;31m"

show_help() {
    cat << EOF
AutoClip Studio - Bash Runner

Penggunaan:
  ./clip.sh [URL] [OPSI...]

Opsi:
  -u, --url <url>         URL video YouTube
  -t, --top <int>         Jumlah klip terbaik yang ingin dihasilkan (default: 1)
  -a, --aspect <aspect>   Rasio aspek target (9:16, 1:1, 16:9) (default: 9:16)
  -m, --mode <mode>       Mode framing (blur_background, center_crop, fit) (default: blur_background)
      --min-dur <sec>     Durasi minimum klip dalam detik (default: 25.0)
      --max-dur <sec>     Durasi maksimum klip dalam detik (default: 60.0)
  -s, --sub-lang <code>   Bahasa subtitle prioritas (default: id)
  -b, --bitrate <bitrate> Target video bitrate (default: 6000k)
  -p, --preset <preset>   Preset FFmpeg (default: fast)
  -o, --out <dir>         Direktori tujuan penyimpanan (default: ./output)
      --no-subs           Nonaktifkan pembakaran subtitle
  -W, --wormhole          Kirim file klip langsung via Magic Wormhole setelah selesai
      --send              Kirim file yang ada di folder output via Magic Wormhole
  -T, --tebar             Publikasikan klip langsung ke akun sosial media via Tebar.app
      --tebar-caption <s> Caption kustom postingan Tebar
      --tebar-target <ids>Target akun Tebar (dipisah koma)
      --tebar-schedule <iso> Jadwal publikasi postingan Tebar (ISO 8601)
  -A, --analyze-only      Hanya analisis highlight tanpa download/render
  -j, --json              Output format JSON murni (cocok untuk bot/backend)
  -h, --help              Tampilkan bantuan ini

Contoh:
  ./clip.sh "https://www.youtube.com/watch?v=VIDEO_ID"
  ./clip.sh "https://www.youtube.com/watch?v=VIDEO_ID" --top 3 --sub-lang id
  ./clip.sh "https://www.youtube.com/watch?v=VIDEO_ID" --analyze-only
EOF
    exit 0
}

# Parse arguments
while [[ $# -gt 0 ]]; do
    case "$1" in
        -h|--help)
            show_help
            ;;
        -u|--url)
            URL="$2"
            shift 2
            ;;
        -t|--top)
            TOP="$2"
            shift 2
            ;;
        -a|--aspect)
            ASPECT="$2"
            shift 2
            ;;
        -m|--mode)
            MODE="$2"
            shift 2
            ;;
        --min-dur)
            MIN_DUR="$2"
            shift 2
            ;;
        --max-dur)
            MAX_DUR="$2"
            shift 2
            ;;
        -s|--sub-lang)
            SUB_LANG="$2"
            shift 2
            ;;
        -b|--bitrate)
            BITRATE="$2"
            shift 2
            ;;
        -p|--preset)
            PRESET="$2"
            shift 2
            ;;
        -o|--out|--out-dir)
            OUT_DIR="$2"
            shift 2
            ;;
        --no-subs)
            NO_SUBS=1
            shift
            ;;
        -W|--wormhole)
            WORMHOLE=1
            shift
            ;;
        --send)
            SEND=1
            shift
            ;;
        -T|--tebar)
            TEBAR=1
            shift
            ;;
        --tebar-caption)
            TEBAR_CAPTION="$2"
            shift 2
            ;;
        --tebar-target)
            TEBAR_TARGET="$2"
            shift 2
            ;;
        --tebar-schedule)
            TEBAR_SCHEDULE="$2"
            shift 2
            ;;
        --tebar-draft|--draft)
            TEBAR_DRAFT=1
            shift
            ;;
        -A|--analyze-only)
            ANALYZE_ONLY=1
            shift
            ;;
        -j|--json)
            JSON=1
            shift
            ;;
        -*)
            echo -e "${C_RED}Error: Opsi tidak dikenal: $1${C_RESET}" >&2
            exit 1
            ;;
        *)
            if [[ -z "$URL" ]]; then
                URL="$1"
                shift
            else
                echo -e "${C_RED}Error: Argumen tidak terduga: $1${C_RESET}" >&2
                exit 1
            fi
            ;;
    esac
done

# Jika opsi --send dipilih, kirim klip yang ada via Wormhole
if [[ $SEND -eq 1 ]]; then
    echo -e "\n${C_CYAN}>> [AutoClip Studio Wormhole Sender]${C_RESET}"
    uv run autoclip send
    exit $?
fi

# Prompt URL jika belum diisi
if [[ -z "$URL" ]]; then
    echo -e "\n${C_CYAN}>> [AutoClip Studio Bash Runner]${C_RESET}"
    read -r -p ">> Masukkan URL YouTube: " URL
fi

if [[ -z "$URL" ]]; then
    echo -e "${C_RED}Error: URL YouTube tidak boleh kosong!${C_RESET}" >&2
    exit 1
fi

SUB_LANG_INFO="$SUB_LANG (Indo -> English fallback -> Jika tidak ada: No Subtitle)"
if [[ $NO_SUBS -eq 1 ]]; then
    SUB_LANG_INFO="Dinonaktifkan"
fi

if [[ $JSON -eq 0 ]]; then
    echo -e "\n${C_GRAY}========================================================${C_RESET}"
    echo -e " Memproses URL      : ${C_GREEN}${URL}${C_RESET}"
    echo -e " Jumlah Klip (Top)  : ${C_YELLOW}${TOP}${C_RESET}"
    echo -e " Aspect Ratio       : ${C_YELLOW}${ASPECT} (${MODE})${C_RESET}"
    echo -e " Durasi Klip        : ${C_YELLOW}${MIN_DUR} s - ${MAX_DUR} s${C_RESET}"
    echo -e " Subtitle Bahasa    : ${C_YELLOW}${SUB_LANG_INFO}${C_RESET}"
    echo -e " Output Folder      : ${C_YELLOW}${OUT_DIR}${C_RESET}"
    echo -e "${C_GRAY}========================================================${C_RESET}\n"
fi

if [[ $ANALYZE_ONLY -eq 1 ]]; then
    CMD=("uv" "run" "autoclip" "analyze" "$URL")
    if [[ -n "$SUB_LANG" ]]; then
        CMD+=("--sub-lang" "$SUB_LANG")
    fi
    if [[ $JSON -eq 1 ]]; then
        CMD+=("--json")
    fi
    "${CMD[@]}"
    exit $?
fi

# Susun argumen untuk uv run autoclip clip
CMD=(
    "uv" "run" "autoclip" "clip" "$URL"
    "--top" "$TOP"
    "--aspect" "$ASPECT"
    "--mode" "$MODE"
    "--min-dur" "$MIN_DUR"
    "--max-dur" "$MAX_DUR"
    "--out" "$OUT_DIR"
    "--bitrate" "$BITRATE"
    "--preset" "$PRESET"
)

if [[ -n "$SUB_LANG" ]]; then
    CMD+=("--sub-lang" "$SUB_LANG")
fi

if [[ $NO_SUBS -eq 1 ]]; then
    CMD+=("--no-subs")
fi

if [[ $WORMHOLE -eq 1 ]]; then
    CMD+=("--wormhole")
fi

if [[ $TEBAR -eq 1 ]]; then
    CMD+=("--tebar")
    if [[ -n "$TEBAR_CAPTION" ]]; then
        CMD+=("--tebar-caption" "$TEBAR_CAPTION")
    fi
    if [[ -n "$TEBAR_TARGET" ]]; then
        CMD+=("--tebar-target" "$TEBAR_TARGET")
    fi
    if [[ -n "$TEBAR_SCHEDULE" ]]; then
        CMD+=("--tebar-schedule" "$TEBAR_SCHEDULE")
    fi
    if [[ $TEBAR_DRAFT -eq 1 ]]; then
        CMD+=("--tebar-draft")
    fi
fi

if [[ $JSON -eq 1 ]]; then
    CMD+=("--json")
fi

"${CMD[@]}"
EXIT_CODE=$?

if [[ $EXIT_CODE -eq 0 && $JSON -eq 0 ]]; then
    echo -e "\n${C_GREEN}[OK] Selesai! File MP4 tersimpan di: ${OUT_DIR}${C_RESET}\n"
fi

exit $EXIT_CODE
