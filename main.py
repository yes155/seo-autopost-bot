import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

from app.pipeline import run


def main():
    parser = argparse.ArgumentParser(description="Daily SEO social autopost pipeline")
    parser.add_argument(
        "--config",
        default="config/config.yaml",
        help="path to config yaml",
    )
    parser.add_argument("--dry-run", action="store_true", help="do not post, only report")
    parser.add_argument("--only", nargs="*", default=None, help="platform names to target")
    parser.add_argument("--posts", type=int, default=1, help="posts to publish this run")
    parser.add_argument("--json", action="store_true", help="print summary as json")
    args = parser.parse_args()

    summary, results, notices = run(
        args.config, dry_run=args.dry_run, only=args.only, count=args.posts
    )
    if args.json:
        print(json.dumps({"summary": summary, "results": results, "notices": notices}))
        return
    print(f"candidates: {summary['items']}  |  posts sent: {summary['posted']}")
    for line in results:
        print(" -", line)
    for line in notices:
        print(" !", line)


if __name__ == "__main__":
    main()