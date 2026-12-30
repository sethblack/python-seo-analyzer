#!/usr/bin/env python3

import argparse
import inspect
import json
import os
import sys

from .analyzer import analyze
from . import __version__


def _safe_print(text, stream=None):
    """Write text to stdout/stream without crashing on ASCII or legacy terminals."""
    target = sys.stdout if stream is None else stream
    try:
        print(text, file=target)
    except UnicodeEncodeError:
        encoding = getattr(target, "encoding", None) or "utf-8"
        safe_text = text.encode(encoding, errors="replace").decode(encoding, errors="replace")
        print(safe_text, file=target)


def main():
    module_path = os.path.dirname(inspect.getfile(analyze))
    arg_parser = argparse.ArgumentParser(
        description="Analyze SEO aspects of a website."
    )
    arg_parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    arg_parser.add_argument("site", help="URL of the site you are wanting to analyze.")
    arg_parser.add_argument(
        "-s", "--sitemap", help="URL of the sitemap to seed the crawler with."
    )
    arg_parser.add_argument(
        "-f",
        "--output-format",
        help="Output format.",
        choices=[
            "json",
            "html",
        ],
        default="json",
    )

    arg_parser.add_argument(
        "--analyze-headings",
        default=False,
        action="store_true",
        help="Analyze heading tags (h1-h6).",
    )
    arg_parser.add_argument(
        "--analyze-extra-tags",
        default=False,
        action="store_true",
        help="Analyze other extra additional tags.",
    )
    arg_parser.add_argument(
        "--no-follow-links",
        default=True,
        action="store_false",
        help="Analyze all the existing inner links as well (might be time consuming).",
    )
    arg_parser.add_argument(
        "--run-llm-analysis",
        default=False,
        action="store_true",
        help="Run LLM analysis on the content.",
    )
    arg_parser.add_argument(
        "--max-pages",
        default=None,
        type=int,
        help="Maximum number of pages to crawl. Useful for large sites.",
    )

    args = arg_parser.parse_args()

    output = analyze(
        args.site,
        args.sitemap,
        analyze_headings=args.analyze_headings,
        analyze_extra_tags=args.analyze_extra_tags,
        follow_links=args.no_follow_links,
        run_llm_analysis=args.run_llm_analysis,
        max_pages=args.max_pages,
    )

    if args.output_format == "html":
        from jinja2 import Environment
        from jinja2 import FileSystemLoader

        env = Environment(
            loader=FileSystemLoader(os.path.join(module_path, "templates"))
        )
        template = env.get_template("index.html")
        output_from_parsed_template = template.render(result=output)
        _safe_print(output_from_parsed_template)
    elif args.output_format == "json":
        print(json.dumps(output, indent=4, separators=(",", ": ")))


if __name__ == "__main__":
    main()
