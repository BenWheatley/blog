#!/usr/bin/python3
# -*- coding: utf-8 -*-

import os
import sys
import errno
import re
from datetime import datetime
import argparse
import rebuild_indexes

# Block-level HTML tags that must never be wrapped in <p>.
# Includes all HTML5 semantic/structural block elements.
_BLOCK_TAGS = {
    'address', 'article', 'aside', 'blockquote', 'canvas', 'dd', 'details',
    'dialog', 'div', 'dl', 'dt', 'fieldset', 'figcaption', 'figure', 'footer',
    'form', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'header', 'hgroup', 'hr',
    'li', 'main', 'nav', 'noscript', 'ol', 'p', 'pre', 'script', 'section',
    'style', 'summary', 'table', 'tbody', 'td', 'tfoot', 'th', 'thead', 'tr',
    'ul',
}

# Matches an opening or closing tag whose name is a block-level element.
_BLOCK_TAG_RE = re.compile(
    r'^\s*</?(' + '|'.join(_BLOCK_TAGS) + r')[\s>]',
    re.IGNORECASE,
)

# Matches a self-closing <auto .../> tag and captures the flags attribute value.
_AUTO_TAG_RE = re.compile(
    r'<auto\s+flags=["\']([^"\']*)["\'\s]*/?>',
    re.IGNORECASE,
)


def _apply_flag_p(text):
    """Wrap plain-text paragraph blocks in <p>…</p>.

    A "paragraph block" is a run of one or more non-empty lines that:
      - does not start with a block-level HTML tag, and
      - is separated from adjacent blocks by at least one blank line.

    Lines that open (or close) a block-level element are emitted verbatim so
    that existing HTML structure is never disturbed.
    """
    # Split into chunks separated by blank lines, preserving the blank lines
    # themselves so we can reassemble faithfully.
    chunks = re.split(r'(\n{2,})', text)

    out = []
    for chunk in chunks:
        # Pass blank-line separators through unchanged.
        if re.fullmatch(r'\n+', chunk):
            out.append(chunk)
            continue

        # A chunk may contain multiple lines; check every line.
        lines = chunk.split('\n')

        # If *any* line in the chunk looks like a block tag, emit it as-is.
        if any(_BLOCK_TAG_RE.match(line) for line in lines):
            out.append(chunk)
            continue

        # Plain text block – skip if entirely empty/whitespace.
        stripped = chunk.strip()
        if not stripped:
            out.append(chunk)
            continue

        out.append(f'<p>{stripped}</p>')

    return ''.join(out)


def process_auto_markup(content):
    """Detect and process all <auto flags="…" /> tags in *content*.

    Each tag is consumed (removed from the output) and the flags it lists are
    applied to the entire content string in the order they appear in the flags
    attribute.  Currently defined flags:

        p – wrap paragraph-looking text blocks in <p>…</p>
    """
    flags_found = set()

    def collect_flags(match):
        flags_found.update(match.group(1))  # each character is a flag
        return ''                            # remove the tag from content

    # Strip all <auto .../> tags and collect every flag mentioned.
    content = _AUTO_TAG_RE.sub(collect_flags, content)

    # Apply flags in a deterministic order (alphabetical).
    for flag in sorted(flags_found):
        if flag == 'p':
            content = _apply_flag_p(content)
        # Future flags go here.

    return content


def main(template_path, output_dir, no_warn=False, verbose=False, force_update=False):
    # Read the template file
    with open(template_path, 'r') as template_file:
        template_content = template_file.read()

    if verbose:
        print(f"{'-' * 80}\nBegin output\n{'-' * 80}")

    # Iterate through content files
    for subdir, _, files in os.walk(output_dir):
        for file in files:
            if file.endswith(".content"):
                content_file_path = os.path.join(subdir, file)

                # Extract date information from the filename
                _, year_str, month_str, _ = content_file_path.split(os.sep)
                file_base_name = os.path.splitext(os.path.basename(content_file_path))[0]

                # Read and process content
                with open(content_file_path, 'r') as content_file:
                    raw_content = content_file.read()

                processed_content = process_auto_markup(raw_content)

                # Inject into template
                result = template_content.replace(
                    '<div class="content"></div>',
                    f'<div class="content">{processed_content}</div>',
                )

                # Print date, hyphens, and result
                if verbose:
                    print(f"{year_str}-{month_str}-{file_base_name}\n{'-' * 80}\n{result}\n{'-' * 80}")

                # Create or warn about existing HTML file
                html_output_path = os.path.join(output_dir, f"{year_str}/{month_str}/{file_base_name}.html")
                file_exists = os.path.exists(html_output_path)
                if file_exists and no_warn == False:
                    print("\033[91mWarning: The file {} already exists.\033[0m".format(html_output_path), file=sys.stderr)
                if (not file_exists) or force_update:
                    try:
                        os.makedirs(os.path.dirname(html_output_path))
                    except OSError as e:
                        if e.errno != errno.EEXIST:
                            raise
                    with open(html_output_path, 'w') as html_file:
                        html_file.write(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Process content files with a template.")
    parser.add_argument("--template", default="template.html", help="Path to the template file")
    parser.add_argument("--output", default=".", help="Output directory")
    parser.add_argument("--force-update", action="store_true", help="Force update HTML files if they already exist")
    parser.add_argument("--verbose", action="store_true", help="Verbose output")
    parser.add_argument("--no-warn", action="store_true", help="Don't show warnings")
    args = parser.parse_args()

    template_path = args.template
    output_dir = args.output

    if not os.path.isfile(template_path):
        print(f"Error: Template file {template_path} not found.")
        sys.exit(1)

    if not os.path.isdir(output_dir):
        print(f"Error: Output directory {output_dir} not found.")
        sys.exit(1)

    main(template_path, output_dir, no_warn=args.no_warn, verbose=args.verbose, force_update=args.force_update)

    rebuild_indexes.main()