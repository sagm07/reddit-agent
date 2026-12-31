"""Flurro lead agent: find people asking about affiliate programs, and draft replies to edit.

    python agent.py check          measure the model on made-up posts
    python agent.py                one run
    python agent.py schedule       run by itself every few hours (Windows)
    python agent.py unschedule     stop running by itself

It never posts, votes or messages anyone.
"""
import argparse
import csv
import json
import pathlib
import sys
import time

import auto
import brain
import sources

HERE = pathlib.Path(__file__).resolve().parent
PLACEHOLDER = "YOUR_REDDIT_USERNAME"


def load_config(local=HERE / "out" / "local.json"):
    """config.json, with your own settings from out/local.json on top (never committed)."""
    config = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
    if local.exists():
        config.update(json.loads(local.read_text(encoding="utf-8")))
    return config


def ask_username(config, local=HERE / "out" / "local.json", ask=input):
    """Reddit wants to know who is reading. Asked once and kept on this computer."""
    if PLACEHOLDER not in config["user_agent"]:
        return config
    name = ask("Your Reddit username: ").strip()
    name = name[3:] if name.startswith("/u/") else name[2:] if name.startswith("u/") else name
    if not name:
        sys.exit("A Reddit username is needed.")
    local.parent.mkdir(exist_ok=True)
    local.write_text(json.dumps({"user_agent": config["user_agent"].replace(PLACEHOLDER, name)}), encoding="utf-8")
    return load_config(local)


def worth_reading(config, post):
    text = f"{post['title']} {post['text']}".lower()
    return any(word in text for word in config["keywords"])


def safe_cell(value):
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def append_csv(path, row):
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as handle:
        writer = csv.DictWriter(handle, list(row))
        if new:
            writer.writeheader()
        writer.writerow({key: safe_cell(value) for key, value in row.items()})


def day(post):
    return time.strftime("%Y-%m-%d", time.localtime(post["created"]))


def write_lead(out, post, reason, reply, warnings):
    note = f"**Check the draft:** {', '.join(warnings)}\n\n" if warnings else ""
    path = out / "leads.md"
    earlier = path.read_text(encoding="utf-8") if path.exists() else ""
    # Newest at the top.
    path.write_text(f"## {post['title'] or post['text'][:80]}\n\n{post['source']}, {day(post)}: {post['url']}\n\n"
                     f"**Why:** {reason}\n\n> {post['text'][:600]}\n\n{note}**Draft reply:**\n\n{reply}\n\n---\n\n" + earlier, encoding="utf-8")


def run_once(config, out, posts, ask=brain.chat, log=print):
    """Judge the unseen posts, save the leads, and return how many were found."""
    out.mkdir(exist_ok=True)
    seen_file = out / "seen.json"
    seen = set(json.loads(seen_file.read_text())) if seen_file.exists() else set()
    oldest = time.time() - config["max_age_days"] * 86400
    fresh = {p["id"]: p for p in posts if p["id"] not in seen and p["created"] >= oldest and worth_reading(config, p)}
    queue = sorted(fresh.values(), key=lambda p: -p["created"])[: config["max_posts_per_run"]]
    log(f"{len(posts)} posts fetched, {len(fresh)} new ones mention your keywords, reading {len(queue)}")
    found = failures = 0
    for number, post in enumerate(queue, 1):
        try:
            is_lead, reason = brain.judge(config, post, ask)
            if is_lead:
                reply, warnings = brain.draft(config, post, ask)
                write_lead(out, post, reason, reply, warnings)
        except Exception as exc:
            failures += 1
            log(f"  {number}/{len(queue)} could not judge, will retry next run: {exc}")
            if failures == 3:
                log("The model failed 3 times in a row. Is Ollama running?")
                break
            continue
        failures = 0
        found += is_lead
        append_csv(out / "all_posts.csv", {"date": day(post), "lead": "YES" if is_lead else "", "reason": reason,
                                           "source": post["source"], "title": post["title"],
                                           "text": post["text"][:1000], "url": post["url"]})
        seen.add(post["id"])
        seen_file.write_text(json.dumps(sorted(seen)))
        log(f"  {number}/{len(queue)} {'LEAD' if is_lead else '    '} {(post['title'] or post['text'])[:60]}")
    log(f"Found {found} lead(s). Open {out / 'leads.md'}" if found else "No new leads this time.")
    return found


def check(config, ask=brain.chat, log=print):
    """Score the made-up posts in cases.json, to see how far the model can be trusted."""
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    right = missed = wrong = errors = 0
    for case in cases:
        post = {"title": case["title"], "text": case["text"]}
        try:
            picked = worth_reading(config, post) and brain.judge(config, post, ask)[0]
        except Exception as exc:
            errors += 1
            log(f"  error: {case['title']}: {exc}")
            continue
        if picked == case["lead"]:
            right += 1
        elif case["lead"]:
            missed += 1
            log(f"  missed a lead: {case['title']}")
        else:
            wrong += 1
            log(f"  wrongly picked: {case['title']}")
    log(f"{right} of {len(cases)} right, {missed} missed, {wrong} wrongly picked, {errors} errors")
    return right, missed, wrong, errors


def log_to_file(path):
    """A scheduled run has no window, so everything goes to a log."""
    path.parent.mkdir(exist_ok=True)
    mode = "w" if path.exists() and path.stat().st_size > 1_000_000 else "a"
    sys.stdout = sys.stderr = open(path, mode, encoding="utf-8", buffering=1)
    print(f"\n=== {time.strftime('%Y-%m-%d %H:%M')}")


def one_run(config):
    if not auto.ensure_model_server(config):
        print("Ollama is not running, so nothing was judged. Is it installed?")
        return 0
    print("Fetching...")
    return run_once(config, HERE / "out", sources.fetch_reddit(config) + sources.fetch_hn(config))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", choices=["run", "check", "schedule", "unschedule"], default="run")
    parser.add_argument("--auto", action="store_true", help=argparse.SUPPRESS)  # used by the scheduled task
    parser.add_argument("--hours", type=int, choices=range(1, 24), default=3, metavar="N",
                        help="with schedule: hours between runs (default 3)")
    args = parser.parse_args(argv)
    if args.auto:
        log_to_file(HERE / "out" / "agent.log")
    config = load_config()
    if args.command == "unschedule":
        print("Automatic runs stopped." if auto.unschedule() else "There was no automatic run to stop.")
        return
    if args.command == "check":
        auto.ensure_model_server(config)
        check(config)
        return
    if not args.auto:
        config = ask_username(config)
    elif PLACEHOLDER in config["user_agent"]:
        print("Run schedule.bat once first, to save your Reddit username.")
        return
    if args.command == "schedule":
        if sys.platform != "win32":
            sys.exit("Scheduling is for Windows.")
        if not auto.schedule(HERE / "agent.py", args.hours):
            sys.exit("Windows did not accept the task. The message above says why.")
        print(f"Done. The agent starts in 2 minutes and then every {args.hours} hours while you are signed in.")
        return
    if one_run(config) and args.auto:
        auto.show(HERE / "out" / "leads.md")


if __name__ == "__main__":
    main()
