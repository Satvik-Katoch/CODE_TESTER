import argparse
import random
import time
from datetime import datetime, timezone

import requests
from fpdf import FPDF

# ===== DEFAULT SETTINGS (Editable or override via CLI flags) =====
DEFAULT_HANDLE = "Satvik_Katoch"   # Set "" to disable solved filtering
DEFAULT_RATING = 1400
DEFAULT_COUNT = 30
DEFAULT_START_DATE = "2023-01-01"  # YYYY-MM-DD (UTC)
DEFAULT_END_DATE = "2026-12-31"    # YYYY-MM-DD (UTC)
DEFAULT_ORDER = "random"           # "random", "newest", or "oldest"
# =================================================================


def cf_get(endpoint: str, params: dict | None = None) -> dict:
    url = f"https://codeforces.com/api/{endpoint}"
    resp = requests.get(url, params=params, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    if data.get("status") != "OK":
        raise RuntimeError(data.get("comment", f"Codeforces API error on {endpoint}"))
    return data["result"]


def fetch_problems(
    rating: int,
    count: int,
    start_date: str,
    end_date: str,
    handle: str,
    order: str,
    required_tag: str | None = None,
) -> list[dict]:
    start_ts = int(
        datetime.fromisoformat(start_date)
        .replace(hour=0, minute=0, second=0, tzinfo=timezone.utc)
        .timestamp()
    )
    end_ts = int(
        datetime.fromisoformat(end_date)
        .replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
        .timestamp()
    )
    if start_ts > end_ts:
        raise ValueError("Start date cannot be after end date.")

    print("1/3 Fetching contests...")
    contests = cf_get("contest.list", {"gym": "false"})
    contest_dates: dict[int, int] = {
        c["id"]: c["startTimeSeconds"]
        for c in contests
        if c.get("phase") == "FINISHED"
        and "startTimeSeconds" in c
        and start_ts <= c["startTimeSeconds"] <= end_ts
    }

    solved_keys: set[tuple[int, str]] = set()
    solved_names: set[str] = set()
    if handle:
        print(f"2/3 Fetching solved problems for {handle}...")
        time.sleep(1.5)
        submissions = cf_get("user.status", {"handle": handle})
        for sub in submissions:
            if sub.get("verdict") == "OK" and "problem" in sub:
                p = sub["problem"]
                if "contestId" in p and "index" in p:
                    solved_keys.add((p["contestId"], p["index"]))
                if "name" in p:
                    solved_names.add(p["name"])

    print("3/3 Fetching problemset...")
    time.sleep(1.5)
    raw_problems = cf_get("problemset.problems")["problems"]

    tag_filter = required_tag.strip().lower() if required_tag else None
    matched: list[dict] = []
    seen_names: set[str] = set()

    for p in raw_problems:
        cid = p.get("contestId")
        p_rating = p.get("rating")
        name = p.get("name", "")
        idx = p.get("index", "")
        tags = p.get("tags", [])

        if cid not in contest_dates or p_rating != rating:
            continue
        if (cid, idx) in solved_keys or name in solved_names or name in seen_names:
            continue
        if tag_filter and tag_filter not in [t.lower() for t in tags]:
            continue

        seen_names.add(name)
        ts = contest_dates[cid]
        matched.append(
            {
                "rating": p_rating,
                "timestamp": ts,
                "date": datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d"),
                "url": f"https://codeforces.com/contest/{cid}/problem/{idx}",
                "tags": tags,
            }
        )

    if not matched:
        tag_msg = f" with tag '{required_tag}'" if required_tag else ""
        raise RuntimeError(
            f"No unsolved {rating}-rated problems{tag_msg} found between {start_date} and {end_date}."
        )

    if order == "random":
        random.shuffle(matched)
    elif order == "newest":
        matched.sort(key=lambda x: x["timestamp"], reverse=True)
    elif order == "oldest":
        matched.sort(key=lambda x: x["timestamp"])

    if len(matched) < count:
        print(f"Note: Only {len(matched)} matching unsolved problems available (requested {count}).")

    return matched[:count]


def wrap_tags(pdf: FPDF, tags: list[str], max_w: float) -> list[str]:
    if not tags:
        return ["Tags: (none)"]
    lines: list[str] = []
    curr = "Tags: "
    for tag in tags:
        sep = "" if curr in ("Tags: ", "      ") else ", "
        candidate = curr + sep + tag
        if pdf.get_string_width(candidate) <= max_w or curr in ("Tags: ", "      "):
            curr = candidate
        else:
            lines.append(curr + ",")
            curr = "      " + tag
    lines.append(curr)
    return lines


def draw_table_header(pdf: FPDF) -> None:
    y = pdf.get_y()
    pdf.set_fill_color(241, 245, 249)
    pdf.set_draw_color(203, 213, 225)
    pdf.rect(12, y, 186, 8, style="DF")

    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(30, 41, 59)

    pdf.set_xy(19, y)
    pdf.cell(12, 8, text="#")
    pdf.set_xy(31, y)
    pdf.cell(18, 8, text="Rating")
    pdf.set_xy(49, y)
    pdf.cell(26, 8, text="Date")
    pdf.set_xy(77, y)
    pdf.cell(115, 8, text="Problem Link & Tags")

    pdf.set_y(y + 8)


def build_pdf(
    problems: list[dict],
    rating: int,
    start_date: str,
    end_date: str,
    handle: str,
    order: str,
    required_tag: str | None,
    filename: str,
) -> None:
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()

    # Title
    pdf.set_font("Helvetica", "B", 15)
    pdf.set_text_color(15, 23, 42)
    title_suffix = f" | Tag: {required_tag}" if required_tag else ""
    pdf.cell(0, 8, text=f"Codeforces Practice Sheet (Rating: {rating}{title_suffix})")
    pdf.ln(8)

    # Subtitle
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(100, 116, 139)
    subtitle = (
        f"Problems: {len(problems)}  |  Range: {start_date} to {end_date}  |  "
        f"Order: {order}  |  Handle: {handle or 'None'}"
    )
    pdf.cell(0, 6, text=subtitle)
    pdf.ln(9)

    draw_table_header(pdf)

    top_line_h = 6.8
    tag_line_h = 4.4
    bottom_pad = 2.0

    for idx, prob in enumerate(problems, start=1):
        pdf.set_font("Helvetica", "", 8.5)
        tag_lines = wrap_tags(pdf, prob["tags"], max_w=176)
        row_h = top_line_h + len(tag_lines) * tag_line_h + bottom_pad

        if pdf.get_y() + row_h > 282:
            pdf.add_page()
            pdf.set_y(14)
            draw_table_header(pdf)

        y = pdf.get_y()

        # Subtle alternating row shading + bottom border
        if idx % 2 == 0:
            pdf.set_fill_color(248, 250, 252)
            pdf.rect(12, y, 186, row_h, style="F")
        pdf.set_draw_color(226, 232, 240)
        pdf.line(12, y + row_h, 198, y + row_h)

        # Checkbox
        pdf.set_draw_color(148, 163, 184)
        pdf.rect(13.5, y + 1.8, 3.6, 3.6)

        # Top line: #, Rating, Date, Link
        pdf.set_font("Helvetica", "", 9.5)
        pdf.set_text_color(30, 41, 59)
        pdf.set_xy(19, y)
        pdf.cell(12, top_line_h, text=f"{idx}.")
        pdf.set_xy(31, y)
        pdf.cell(18, top_line_h, text=str(prob["rating"]))
        pdf.set_xy(49, y)
        pdf.cell(26, top_line_h, text=prob["date"])

        pdf.set_xy(77, y)
        pdf.set_font("Helvetica", "U", 9.5)
        pdf.set_text_color(29, 78, 216)
        link_w = pdf.get_string_width(prob["url"])
        pdf.cell(link_w, top_line_h, text=prob["url"], link=prob["url"])

        # Tags lines beneath
        pdf.set_font("Helvetica", "", 8.5)
        pdf.set_text_color(100, 116, 139)
        for line_i, t_line in enumerate(tag_lines):
            pdf.set_xy(19, y + top_line_h + line_i * tag_line_h)
            pdf.cell(176, tag_line_h, text=t_line)

        pdf.set_y(y + row_h)

    pdf.output(filename)
    print(f"Saved {len(problems)} problems to {filename}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a clickable PDF of unsolved Codeforces problems with visible tags."
    )
    parser.add_argument("-r", "--rating", type=int, default=DEFAULT_RATING, help="Target problem rating (e.g. 1500)")
    parser.add_argument("-n", "--count", type=int, default=DEFAULT_COUNT, help="Number of problems to include")
    parser.add_argument("-s", "--start", default=DEFAULT_START_DATE, help="Start date YYYY-MM-DD (UTC)")
    parser.add_argument("-e", "--end", default=DEFAULT_END_DATE, help="End date YYYY-MM-DD (UTC)")
    parser.add_argument(
        "-o",
        "--order",
        choices=["random", "newest", "oldest"],
        default=DEFAULT_ORDER,
        help="Problem ordering (default: random)",
    )
    parser.add_argument("-t", "--tag", default=None, help="Optional tag filter (e.g. 'greedy', 'dp', 'binary search')")
    parser.add_argument("--handle", default=DEFAULT_HANDLE, help="Codeforces handle to exclude solved problems ('' for none)")
    parser.add_argument("--output", default=None, help="Optional custom output PDF filename")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    if args.count <= 0:
        raise SystemExit("Error: --count must be greater than 0.")

    problems = fetch_problems(
        rating=args.rating,
        count=args.count,
        start_date=args.start,
        end_date=args.end,
        handle=args.handle,
        order=args.order,
        required_tag=args.tag,
    )
    tag_part = f"_{args.tag.replace(' ', '-')}" if args.tag else ""
    filename = args.output or f"cf_{args.rating}{tag_part}_x{len(problems)}_{args.start}_to_{args.end}.pdf"
    build_pdf(
        problems=problems,
        rating=args.rating,
        start_date=args.start,
        end_date=args.end,
        handle=args.handle,
        order=args.order,
        required_tag=args.tag,
        filename=filename,
    )