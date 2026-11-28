import random
import sys
import time
from datetime import datetime, timezone

import requests
from fpdf import FPDF

# ===== DEFAULT SETTINGS =====
HANDLE = "Satvik_Katoch"   # Set to "" to disable solved-problem filtering
DEFAULT_BASE_X = 1400      # Window: [X-100, X, X, X+100]
NUM_WINDOWS = 20
START_DATE = "2023-01-01"  # Modern meta window (UTC)
END_DATE = "2026-12-31"
# ============================


def cf_get(endpoint: str, params: dict | None = None) -> dict:
    url = f"https://codeforces.com/api/{endpoint}"
    resp = requests.get(url, params=params, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    if data.get("status") != "OK":
        raise RuntimeError(data.get("comment", f"Codeforces API error on {endpoint}"))
    return data["result"]


def fetch_windows(base_x: int) -> list[list[dict]]:
    start_ts = int(datetime.fromisoformat(START_DATE).replace(tzinfo=timezone.utc).timestamp())
    end_ts = int(
        datetime.fromisoformat(END_DATE)
        .replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
        .timestamp()
    )

    print("1/3 Fetching contests...")
    contests = cf_get("contest.list", {"gym": "false"})
    valid_contests = {
        c["id"]
        for c in contests
        if c.get("phase") == "FINISHED"
        and "startTimeSeconds" in c
        and start_ts <= c["startTimeSeconds"] <= end_ts
    }

    solved_keys: set[tuple[int, str]] = set()
    solved_names: set[str] = set()
    if HANDLE:
        print(f"2/3 Fetching solved problems for {HANDLE}...")
        time.sleep(2.1)  # Respect Codeforces 1 req / 2 sec limit
        submissions = cf_get("user.status", {"handle": HANDLE})
        for sub in submissions:
            if sub.get("verdict") == "OK" and "problem" in sub:
                p = sub["problem"]
                if "contestId" in p and "index" in p:
                    solved_keys.add((p["contestId"], p["index"]))
                if "name" in p:
                    solved_names.add(p["name"])

    print("3/3 Fetching problemset...")
    time.sleep(2.1)
    problems = cf_get("problemset.problems")["problems"]

    r_low, r_mid, r_high = base_x - 100, base_x, base_x + 100
    pools: dict[int, list[dict]] = {r_low: [], r_mid: [], r_high: []}
    seen_names: set[str] = set()

    for p in problems:
        cid = p.get("contestId")
        rating = p.get("rating")
        name = p.get("name", "")
        idx = p.get("index", "")

        if cid not in valid_contests or rating not in pools:
            continue
        if (cid, idx) in solved_keys or name in solved_names or name in seen_names:
            continue

        seen_names.add(name)
        pools[rating].append(
            {
                "rating": rating,
                "url": f"https://codeforces.com/contest/{cid}/problem/{idx}",
            }
        )

    for bucket in pools.values():
        random.shuffle(bucket)

    count = min(
        NUM_WINDOWS,
        len(pools[r_low]),
        len(pools[r_mid]) // 2,
        len(pools[r_high]),
    )
    if count == 0:
        raise RuntimeError(f"Not enough unsolved problems in {START_DATE}..{END_DATE} for X={base_x}.")

    windows = []
    for i in range(count):
        windows.append(
            [
                pools[r_low][i],
                pools[r_mid][2 * i],
                pools[r_mid][2 * i + 1],
                pools[r_high][i],
            ]
        )
    return windows


def build_pdf(windows: list[list[dict]], base_x: int, filename: str) -> None:
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()

    # Header
    pdf.set_font("Helvetica", "B", 15)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 8, text=f"Codeforces Sliding Windows (X = {base_x})")
    pdf.ln(8)

    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(100, 116, 139)
    subtitle = (
        f"Split: {base_x - 100}, {base_x}, {base_x}, {base_x + 100}  |  "
        f"Windows: {len(windows)}  |  Range: {START_DATE} to {END_DATE}  |  "
        f"Handle: {HANDLE or 'None'}"
    )
    pdf.cell(0, 6, text=subtitle)
    pdf.ln(10)

    box_x = 12
    box_w = 186
    box_h = 58
    gap = 5

    for win_num, qs in enumerate(windows, start=1):
        if pdf.get_y() + box_h > 284:
            pdf.add_page()
            pdf.set_y(14)

        top_y = pdf.get_y()

        # Card border
        pdf.set_draw_color(203, 213, 225)
        pdf.set_fill_color(248, 250, 252)
        pdf.rect(box_x, top_y, box_w, box_h, style="DF")

        # Window title
        pdf.set_xy(box_x + 5, top_y + 3.5)
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(15, 23, 42)
        pdf.cell(0, 6.5, text=f"Window Number: {win_num}")
        pdf.ln(7.5)

        # Questions 1..4
        for q_idx, q in enumerate(qs, start=1):
            pdf.set_x(box_x + 5)
            pdf.set_font("Helvetica", "", 10)
            pdf.set_text_color(30, 41, 59)
            pdf.cell(0, 5.2, text=f"Rating of Question {q_idx}: {q['rating']}")
            pdf.ln(5.2)

            pdf.set_x(box_x + 5)
            label = f"Link of Question {q_idx}: "
            pdf.cell(pdf.get_string_width(label), 5.5, text=label)

            # Clickable blue underlined URL
            pdf.set_font("Helvetica", "U", 10)
            pdf.set_text_color(29, 78, 216)
            pdf.cell(pdf.get_string_width(q["url"]), 5.5, text=q["url"], link=q["url"])
            pdf.ln(6.2)

        pdf.set_y(top_y + box_h + gap)

    pdf.output(filename)
    print(f"Saved {len(windows)} windows to {filename}")


if __name__ == "__main__":
    base_x = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_BASE_X
    output_file = f"cf_windows_X{base_x}.pdf"
    windows = fetch_windows(base_x)
    build_pdf(windows, base_x, output_file)